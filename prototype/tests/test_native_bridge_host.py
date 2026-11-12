import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from imperium.browser_bridge import encode_frame, read_frame
from imperium.native_bridge_host import load_configuration, DeadlinePipe
from imperium.native_bridge_service import NativeService
from imperium.runtime import RuntimeFault


class HostTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory(prefix='imperium-host-test-');self.addCleanup(self.directory.cleanup)
        self.service=NativeService('a'*32);self.addCleanup(self.service.close)
        self.config=self.service.configuration();self.path=Path(self.directory.name)/'connection.json'
        self.path.write_text(json.dumps(self.config));self.path.chmod(0o600)

    def test_owned_private_config_and_two_exact_origin_spellings(self):
        for origin in (self.config['origin'],self.config['origin'][:-1]):
            self.assertEqual(load_configuration(str(self.path),origin),self.config)
        for origin in (self.config['origin']+'evil',self.config['origin']+'/',self.config['origin'].upper(),None):
            with self.assertRaises(RuntimeFault):load_configuration(str(self.path),origin)

    def test_symlink_permission_duplicate_and_unknown_key_refusal(self):
        link=self.path.with_name('link.json');link.symlink_to(self.path)
        with self.assertRaises(OSError):load_configuration(str(link),self.config['origin'])
        self.path.chmod(0o644)
        with self.assertRaises(RuntimeFault):load_configuration(str(self.path),self.config['origin'])
        self.path.chmod(0o600)
        for body in ('{"token":"a","token":"b"}',json.dumps(dict(self.config,extra=1))):
            self.path.write_text(body)
            with self.assertRaises((RuntimeFault,ValueError)):load_configuration(str(self.path),self.config['origin'])

    def run_host(self, interpreter, body, origin=None):
        return subprocess.run([interpreter,'-m','imperium.native_bridge_host','--config',str(self.path),origin or self.config['origin']],
            input=body,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3)

    def test_real_host_stdio_hello_then_eof_has_no_navigation(self):
        for py in ('/usr/bin/python3','/usr/local/bin/python3.14'):
            result=self.run_host(py,encode_frame({'type':'hello','version':1}))
            self.assertEqual(result.returncode,0,result.stderr)
            frames=io.BytesIO(result.stdout);reply=read_frame(frames)
            self.assertEqual(reply['type'],'hello');self.assertFalse(reply['accounts'])
            self.assertIsNone(read_frame(frames));self.assertEqual(result.stderr,b'')
            self.assertEqual(self.service.bridge._operations,{})

    def test_malformed_or_wrong_origin_has_no_stdout_or_stderr_diagnostics(self):
        for body,origin in ((b'\x01',None),(encode_frame({'type':'hello','version':True}),None),
                            (encode_frame({'type':'hello','version':1}),'chrome-extension://'+'b'*32+'/')):
            result=self.run_host('/usr/bin/python3',body,origin)
            self.assertEqual(result.returncode,1);self.assertEqual(result.stdout,b'');self.assertEqual(result.stderr,b'')

    def test_fifo_config_is_refused_without_waiting_for_a_writer(self):
        fifo=self.path.with_name('configuration.fifo');os.mkfifo(fifo,0o600)
        with self.assertRaises(RuntimeFault):load_configuration(str(fifo),self.config['origin'])

    def test_wrong_token_has_no_diagnostic_leak(self):
        self.path.write_text(json.dumps(dict(self.config,token='b'*64)))
        result=self.run_host('/usr/bin/python3',encode_frame({'type':'hello','version':1}))
        self.assertEqual(result.returncode,1);self.assertEqual((result.stdout,result.stderr),(b'',b''))


class PipeDeadlineTests(unittest.TestCase):
    def setUp(self):
        self.read_fd,self.input_write=os.pipe();self.output_read,self.write_fd=os.pipe()
        for fd in (self.read_fd,self.input_write,self.output_read,self.write_fd):self.addCleanup(os.close,fd)
        self.frames=DeadlinePipe(self.read_fd,self.write_fd,seconds=0.03)

    def test_partial_header_has_an_absolute_deadline(self):
        os.write(self.input_write,b'\x10')
        with self.assertRaisesRegex(RuntimeFault,'native-stdio-timeout'):self.frames.receive()

    def test_blocked_output_has_a_deadline(self):
        while True:
            try:os.write(self.write_fd,b'x'*4096)
            except BlockingIOError:break
        with self.assertRaisesRegex(RuntimeFault,'native-stdio-timeout'):self.frames.send({'type':'idle'})


if __name__=='__main__':unittest.main()
