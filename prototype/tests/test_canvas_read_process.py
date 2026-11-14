import base64
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from imperium.canvas_read import CanvasReadClient, CanvasReadFault
from imperium.canvas_read_process import CanvasProcessTransport, CanvasWorkerFault, _frame, _reply

ROOT = Path(__file__).resolve().parents[1]
ORIGIN, PATH, TOKEN = 'https://school.example.edu', '/api/v1/courses/71', 'SYNTHETIC_87_TOKEN'
GOOD = dict(status=200, content_type='application/json', encoding=None,
            body=base64.b64encode(b'{"fixture":true}').decode())


class CanvasProcessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.script = Path(self.temp.name)/'owned_fixture.py'
        self.children, self.commands, self.options = [], [], []
        self.cancel = threading.Event()

    def driver(self, code):
        self.script.write_text(code)
        def factory(command, **kw):
            self.commands.append(command)
            self.options.append(kw.copy())
            child=subprocess.Popen([sys.executable,'-I','-S',str(self.script)],**kw)
            self.children.append(child)
            return child
        return CanvasProcessTransport(_popen=factory)

    def read(self, driver, timeout=1):
        return driver.read(ORIGIN,PATH,TOKEN,timeout,cancel=self.cancel)

    def assert_reaped(self):
        self.assertTrue(self.children)
        self.assertTrue(all(p.poll() is not None for p in self.children))
        self.assertTrue(all(p.stdin.closed and p.stdout.closed for p in self.children))

    def test_actual_child_worker_protocol_success_no_token_in_command_env_or_result(self):
        code=f'''import sys
sys.path.insert(0,{str(ROOT)!r})
from imperium.canvas_read_process import worker_main
def get(origin,path,token,timeout):
 assert origin=={ORIGIN!r} and path=={PATH!r} and token=={TOKEN!r}
 return 200,'application/json',None,b'{{"fixture":true}}'
raise SystemExit(worker_main(_get=get))
'''
        result=self.read(self.driver(code))
        self.assertEqual(result,(200,'application/json',None,b'{"fixture":true}'))
        self.assertNotIn(TOKEN,repr(result))
        self.assertNotIn(TOKEN,repr(self.commands))
        self.assertEqual(self.options[0]['env'],{})
        self.assertEqual(self.options[0]['cwd'],'/')
        self.assertIs(self.options[0]['close_fds'],True)
        self.assertEqual(self.options[0]['stderr'],subprocess.DEVNULL)
        self.assertEqual(self.commands[0][1:3],['-I','-S'])
        self.assertEqual(self.children[0].returncode,0)
        self.assert_reaped()

    def test_rate_limited_child_is_retired_and_next_approved_read_can_start(self):
        def worker(response):
            return f'''import sys
sys.path.insert(0, {str(ROOT)!r})
from imperium.canvas_read_process import worker_main
raise SystemExit(worker_main(_get=lambda **kw: {response!r}))
'''

        driver = self.driver(worker((429, 'application/json', None, b'CANARY')))
        with self.assertRaisesRegex(CanvasWorkerFault, '^canvas-worker-unavailable$'):
            self.read(driver)
        self.assertEqual(len(self.children), 1)
        self.assert_reaped()

        expected = (200, 'application/json', None, b'{}')
        self.script.write_text(worker(expected))
        self.assertEqual(self.read(driver), expected)
        self.assertEqual(len(self.children), 2)
        self.assert_reaped()

    def test_no_response_stall_is_killed_and_reaped(self):
        driver=self.driver('import time; time.sleep(30)')
        start=time.monotonic()
        with self.assertRaises(CanvasWorkerFault):self.read(driver,.15)
        self.assertLess(time.monotonic()-start,2)
        self.assert_reaped()
        self.assertLess(self.children[0].returncode,0)

    def test_actual_child_full_body_boundary_drains_pipe_without_deadlock(self):
        for size in [65536,65537]:
            code=f'''import sys
sys.path.insert(0,{str(ROOT)!r})
from imperium.canvas_read_process import worker_main
raise SystemExit(worker_main(_get=lambda **kw:(200,'application/json',None,b'x'*{size})))
'''
            driver=self.driver(code)
            if size==65536:
                self.assertEqual(len(self.read(driver)[3]),65536)
                self.assertEqual(self.children[-1].returncode,0)
            else:
                with self.assertRaises(CanvasWorkerFault):self.read(driver)
                self.assertEqual(self.children[-1].returncode,1)
            self.assert_reaped()

    def test_partial_header_and_partial_body_stalls_are_killed(self):
        for output in [b'\x00\x00',struct.pack('>I',100)+b'{']:
            driver=self.driver(f'import os,time;os.write(1,{output!r});time.sleep(30)')
            with self.assertRaises(CanvasWorkerFault):self.read(driver,.15)
            self.assert_reaped()

    def test_valid_reply_then_stall_does_not_publish_before_exit(self):
        packet=_frame(GOOD,90000)
        driver=self.driver(f'import os,time;os.write(1,{packet!r});time.sleep(30)')
        with self.assertRaises(CanvasWorkerFault):self.read(driver,.15)
        self.assert_reaped()

    def test_trickling_stdout_cannot_extend_parent_deadline(self):
        code='import os,time\nwhile True:\n os.write(1,b"\\x00")\n time.sleep(.02)\n'
        driver=self.driver(code)
        start=time.monotonic()
        with self.assertRaises(CanvasWorkerFault):self.read(driver,.18)
        self.assertLess(time.monotonic()-start,2)
        self.assert_reaped()

    def test_cancel_and_close_while_child_running_discard_and_reap(self):
        for action in ['event','close']:
            self.cancel.clear()
            driver=self.driver('import time;time.sleep(30)')
            outcomes=[]
            def run():
                try:outcomes.append(self.read(driver,2))
                except CanvasWorkerFault:outcomes.append('refused')
            thread=threading.Thread(target=run);thread.start()
            stop=time.monotonic()+1
            while len(self.children)<(1 if action=='event' else 2) and time.monotonic()<stop:
                threading.Event().wait(.005)
            self.assertTrue(thread.is_alive())
            if action=='event':self.cancel.set()
            else:driver.close()
            thread.join(2)
            self.assertFalse(thread.is_alive());self.assertEqual(outcomes,['refused'])
            self.assert_reaped()

    def test_bad_frame_oversize_trailing_bytes_nonzero_exit_and_diagnostics_refuse(self):
        packet=_frame(GOOD,90000)
        codes=[f'import os;os.write(1,{struct.pack(">I",90001)!r})',
               'import os;os.write(1,b"PRIVATE_CANARY")',
               f'import os;os.write(1,{packet+b"x"!r})',
               f'import os;os.write(1,{packet!r});raise SystemExit(3)',
               'import sys;sys.stderr.write("PRIVATE_CANARY");raise SystemExit(1)']
        for code in codes:
            with self.subTest(code=code[:40]):
                try:self.read(self.driver(code))
                except CanvasWorkerFault as error:
                    self.assertEqual(str(error),'canvas-worker-unavailable')
                    self.assertIsNone(error.__context__)
                else:self.fail('must refuse')
                self.assert_reaped()

    def test_response_bounds_base64_duplicate_and_closed_schema(self):
        for value in [dict(GOOD,body='!'),dict(GOOD,status=True),dict(GOOD,extra=TOKEN),
                      dict(GOOD,body=base64.b64encode(b'x'*65537).decode()),
                      dict(GOOD,body='')]:
            packet=_frame(value,90000)
            with self.assertRaises(ValueError):_reply(packet)
        data=b'{"status":200,"status":200}'
        with self.assertRaises(ValueError):_reply(struct.pack('>I',len(data))+data)

    def test_invalid_request_or_preset_cancel_never_spawns(self):
        driver=self.driver('raise SystemExit(99)')
        for origin,path,token,seconds in [('http://school.example.edu',PATH,TOKEN,1),
                (ORIGIN,'/api/v1/users',TOKEN,1),(ORIGIN,PATH,'bad\nheader',1),
                (ORIGIN,PATH,TOKEN,6),(ORIGIN,PATH,TOKEN,float('nan'))]:
            with self.assertRaises(CanvasWorkerFault):driver.read(origin,path,token,seconds,cancel=self.cancel)
        self.cancel.set()
        with self.assertRaises(CanvasWorkerFault):self.read(driver)
        self.assertEqual(self.children,[])

    def test_worker_rejects_invalid_wire_with_silent_stdio_and_no_network(self):
        command=[sys.executable,'-I','-S',str(ROOT/'imperium/canvas_read_process.py')]
        invalids=[b'',struct.pack('>I',8193),_frame({'origin':ORIGIN},8192),
                  _frame(dict(origin='http://school.example.edu',path=PATH,token=TOKEN,timeout=1),8192),
                  _frame(dict(origin=ORIGIN,path='/api/v1/users',token=TOKEN,timeout=1),8192)]
        for packet in invalids:
            result=subprocess.run(command,input=packet,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  env={},cwd='/',timeout=2)
            self.assertEqual(result.returncode,1)
            self.assertEqual(result.stdout,b'');self.assertEqual(result.stderr,b'')

    def test_default_client_composition_uses_owned_driver_with_same_cancel(self):
        seen=[]
        class Driver:
            def read(self,origin,path,token,timeout,*,cancel):
                seen.append((origin,path,token,cancel));return 200,'application/json',None,b'{}'
            def close(self):seen.append('close')
        with patch('imperium.canvas_read_process.CanvasProcessTransport',Driver):
            client=CanvasReadClient(ORIGIN,lambda *a:True,lambda origin:TOKEN)
        page=client.read('course',71,cancel=self.cancel)
        self.assertEqual(page.content,b'{}')
        self.assertEqual(seen[0],(ORIGIN,PATH,TOKEN,self.cancel))
        client.close();self.assertEqual(seen[-1],'close')

    def test_real_child_protocol_composes_with_actual_client_current_scope_checks(self):
        code=f'''import sys
sys.path.insert(0,{str(ROOT)!r})
from imperium.canvas_read_process import worker_main
raise SystemExit(worker_main(_get=lambda **kw:(200,'application/json',None,b'{{"id":71}}')))
'''
        driver=self.driver(code)
        checks=[]
        def current(origin,operation,path):
            checks.append((origin,operation,path))
            return (origin,operation,path)==(ORIGIN,'course',PATH)
        with patch('imperium.canvas_read_process.CanvasProcessTransport',return_value=driver):
            client=CanvasReadClient(ORIGIN,current,lambda origin:TOKEN)
        page=client.read('course',71,cancel=self.cancel)
        self.assertEqual(page.content,b'{"id":71}')
        self.assertEqual(checks,[(ORIGIN,'course',PATH)]*4)
        self.assert_reaped()

    def test_client_close_after_child_received_token_kills_and_reaps_no_publication(self):
        marker=Path(self.temp.name)/'entered-get'
        code=f'''import sys,time
from pathlib import Path
sys.path.insert(0,{str(ROOT)!r})
from imperium.canvas_read_process import worker_main
def get(**kw):
 assert kw['token']=={TOKEN!r}
 Path({str(marker)!r}).write_text('entered')
 time.sleep(30)
 return 200,'application/json',None,b'{{}}'
raise SystemExit(worker_main(_get=get))
'''
        driver=self.driver(code)
        with patch('imperium.canvas_read_process.CanvasProcessTransport',return_value=driver):
            client=CanvasReadClient(ORIGIN,lambda *a:True,lambda origin:TOKEN)
        outcomes=[]
        def run():
            try:outcomes.append(client.read('course',71,cancel=self.cancel))
            except CanvasReadFault:outcomes.append('refused')
        thread=threading.Thread(target=run);thread.start()
        end=time.monotonic()+2
        while not marker.exists() and time.monotonic()<end:
            threading.Event().wait(.005)
        self.assertTrue(marker.exists())
        client.close();thread.join(2)
        self.assertFalse(thread.is_alive());self.assertEqual(outcomes,['refused'])
        self.assertLess(self.children[0].returncode,0);self.assert_reaped()

    def test_cleanup_failure_poison_prevents_new_workers(self):
        driver=self.driver('raise SystemExit(1)')
        real=driver._popen
        def factory(*args,**kw):
            process=real(*args,**kw)
            original_wait=process.wait
            def fail_wait(*args,**kw):
                original_wait(timeout=1) # actually reap fixture, then simulate bookkeeping failure
                raise OSError('PRIVATE_CANARY')
            process.wait=fail_wait
            return process
        driver._popen=factory
        with self.assertRaises(CanvasWorkerFault):self.read(driver)
        count=len(self.children)
        with self.assertRaises(CanvasWorkerFault):self.read(driver)
        self.assertEqual(len(self.children),count)
        self.assertIsNotNone(driver._unreaped)


if __name__=='__main__':unittest.main()
