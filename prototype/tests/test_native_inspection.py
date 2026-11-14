"""Explicit inspection backend only; disposable stores, no native UI grant or adoption."""
import hashlib,json,os,select,subprocess,threading,unittest
from pathlib import Path
from unittest.mock import patch
from imperium.broker import Broker
from imperium.runtime import RuntimeFault
from tools.owned_runtime import OwnedRuntime
from tools.owned_state import StateLease,inspect_state
from tools.build_native_shell import build
from tests import test_owned_runtime as fixtures
from tests import test_native_build


class NativeInspectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):fixtures.RuntimeTests.setUpClass()
    def setUp(self):
        self.fixture=fixtures.RuntimeTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.root=self.fixture.root;self.state=self.fixture.state
        self.digest=self.fixture.fake("raise AssertionError('inspection must not execute launcher')")
        self.runtime=OwnedRuntime(self.fixture.release,self.digest,self.state);self.addCleanup(self.runtime.close)
    def existing(self):
        lease=StateLease(self.state,self.digest);lease.create();lease.close()
        Broker(self.state)
    def snapshot(self):
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.state.iterdir() if p.is_file()}
    def test_explicit_read_only_result_and_no_retained_lease_or_authority(self):
        self.existing();before=self.snapshot()
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            result=self.runtime.inspect_existing();spawn.assert_not_called()
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(result['profile'],'owned-state-inspection-v1')
        for name in ['ready_to_start','semantic_rows_validated','consent_renewed']:self.assertIs(result[name],False)
        self.assertNotIn('compatibility',result);self.assertIsNone(self.runtime._lease)
        self.assertEqual(self.runtime.inspect_existing(),result)
        with StateLease(self.state,self.digest) as lease:lease.adopt(inspect_state(self.state,self.digest))
        self.assertFalse(self.runtime.status()['owned_handle'])
    def test_missing_state_or_bad_release_never_creates_state(self):
        with self.assertRaises(RuntimeFault):self.runtime.inspect_existing()
        self.assertFalse(self.state.exists())
        self.existing();before=self.snapshot();self.runtime.record_sha='0'*64
        with self.assertRaises(RuntimeFault):self.runtime.inspect_existing()
        self.assertEqual(self.snapshot(),before)
    def test_recovery_reported_and_existing_start_still_refuses(self):
        self.existing();Broker(self.state).quarantine_restore();before=self.snapshot()
        self.assertTrue(self.runtime.inspect_existing()['recovery_required'])
        self.assertEqual(self.snapshot(),before)
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            with self.assertRaises(RuntimeFault):self.runtime.start()
            spawn.assert_not_called()
        self.assertEqual(self.snapshot(),before)
    def test_closed_active_or_live_handle_refuse(self):
        self.existing();ticket=inspect_state(self.state,self.digest)
        with StateLease(self.state,self.digest) as lease:
            lease.adopt(ticket);lease.mark_active()
        with self.assertRaises(RuntimeFault):self.runtime.inspect_existing()
        self.runtime._child=object()  # refusal must not consult or act on this sentinel
        try:
            with self.assertRaises(RuntimeFault):self.runtime.inspect_existing()
        finally:self.runtime._child=None
        self.runtime.close()
        with self.assertRaises(RuntimeFault):self.runtime.inspect_existing()
    def test_borrowed_clean_lease_remains_owned(self):
        self.existing();lease=StateLease(self.state,self.digest);lease.adopt(inspect_state(self.state,self.digest))
        self.runtime._lease=lease
        self.runtime.inspect_existing();self.assertIs(self.runtime._lease,lease)
        with self.assertRaises(RuntimeFault):inspect_state(self.state,self.digest)
    def test_stop_during_inspection_discards_result_and_releases_temporary_lease(self):
        from tools.state_preflight import inspect_closed_pair
        self.existing();before=self.snapshot();entered=threading.Event();release=threading.Event();errors=[]
        def blocked(*args):
            result=inspect_closed_pair(*args);entered.set()
            if not release.wait(4):raise AssertionError('fixture deadline')
            return result
        def inspect():
            try:self.runtime.inspect_existing();errors.append('late success')
            except RuntimeFault:errors.append('cancelled')
        with patch('tools.state_preflight.inspect_closed_pair',side_effect=blocked):
            worker=threading.Thread(target=inspect);worker.start();self.assertTrue(entered.wait(3))
            stopped=threading.Thread(target=self.runtime.stop);stopped.start()
            try:self.assertTrue(self.runtime._cancel.wait(3))
            finally:release.set();worker.join(5);stopped.join(5)
        self.assertFalse(worker.is_alive());self.assertFalse(stopped.is_alive());self.assertEqual(errors,['cancelled'])
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.runtime.inspect_existing()['phase'],'clean')
    def test_pre_cancelled_request_and_bad_catalog_refuse_without_result(self):
        self.existing();event=threading.Event();event.set()
        with self.assertRaises(RuntimeFault):self.runtime.inspect_existing(event)
        from tools.owned_runtime import _read
        from tools.state_preflight import CATALOG_FILE
        def bad_catalog(path):
            return b'bad' if str(path).endswith(CATALOG_FILE) else _read(path)
        with patch('tools.owned_runtime._read',side_effect=bad_catalog):
            with self.assertRaises(RuntimeFault):self.runtime.inspect_existing()
    def test_real_verified_bootstrap_explicit_inspect_pipe_and_eof(self):
        app=self.root/'Inspect.app'
        record=build(app,self.fixture.release,self.digest,self.state,test_native_build.pins())
        self.existing();before=self.snapshot()
        resources=app/'Contents/Resources'
        process=subprocess.Popen(['/usr/bin/python3','-I','-S','-B',str(resources/'bootstrap.py'),record['review_sha256'],record['completion_sha256']],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={},cwd='/')
        def read():
            self.assertTrue(select.select([process.stdout],[],[],8)[0]);raw=process.stdout.readline(8193)
            self.assertLessEqual(len(raw),8192);return json.loads(raw)
        try:
            self.assertEqual(read()['status']['phase'],'stopped')
            process.stdin.write(b'{"id":1,"command":"inspect"}\n');process.stdin.flush()
            packet=read();self.assertEqual(set(packet),{'profile','id','ok','inspection','reason'})
            self.assertEqual(packet['profile'],'owned-state-inspection-response-v1');self.assertIs(packet['ok'],True)
            self.assertEqual(packet['inspection']['state_path'],str(self.state));self.assertIs(packet['inspection']['ready_to_start'],False)
            process.stdin.write(b'{"id":2,"command":"status"}\n');process.stdin.flush()
            self.assertFalse(read()['status']['owned_handle'])
            process.stdin.close();process.wait(timeout=8);self.assertEqual(process.returncode,0)
            self.assertEqual(process.stderr.read(),b'');self.assertEqual(self.snapshot(),before)
        finally:
            if process.poll() is None:process.kill();process.wait(timeout=3)
            for stream in (process.stdin,process.stdout,process.stderr):stream.close()

    def test_temporary_close_error_is_sticky_uncertain_and_not_retried(self):
        self.existing();original=StateLease.close;calls=[]
        def closed_then_error(lease):
            original(lease);calls.append(lease)
            if len(calls)==2:raise OSError('synthetic post-close uncertainty')
        with patch.object(StateLease,'close',closed_then_error):
            with self.assertRaises(RuntimeFault):self.runtime.inspect_existing()
        self.assertEqual(len(calls),2)
        self.assertTrue(self.runtime._poisoned)
        self.assertEqual(self.runtime.status()['phase'],'cleanup-uncertain')
        with self.assertRaises(RuntimeFault):self.runtime.inspect_existing()

    def test_borrowed_lease_cannot_redirect_fixed_configured_state(self):
        other=self.root/'other-state'
        lease=StateLease(other,self.digest);lease.create();Broker(other)
        self.runtime._lease=lease
        with self.assertRaises(RuntimeFault):self.runtime.inspect_existing()
        self.assertFalse(self.state.exists())
