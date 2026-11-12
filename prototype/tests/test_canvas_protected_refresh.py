"""Protected rotation protocol using a synthetic atomic backend and token exchange."""
import json
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import unittest

from imperium.canvas_connection_setup import (
    CanvasAuthFault, CanvasExactItemStore, CanvasProtectedRefresh, CanvasPublicAuthorization, CanvasPublicClient,
    _CanvasCredential,
)

ORIGIN = 'https://school.example.test'
CALLBACK = 'https://publisher.example.test/oauth/canvas'
SCOPE = ('url:GET|/api/v1/courses',)


class AtomicFixture:
    def __init__(self):
        self.records = {}
        self.lock = threading.Lock()
        self.fail_commit = False

    def read(self, locator):
        with self.lock:
            return self.records.get(locator)

    def compare_and_swap(self, locator, old, new):
        with self.lock:
            if self.records.get(locator) != old:
                return False
            if self.fail_commit and new and json.loads(new)['phase'] == 'ready':
                raise OSError('PRIVATE_BACKEND_ERROR')
            if new is None:
                self.records.pop(locator, None)
            else:
                self.records[locator] = new
            return True


class ProtectedRefreshTests(unittest.TestCase):
    def setUp(self):
        self.client = CanvasPublicClient(ORIGIN, '1234', CALLBACK, SCOPE)
        self.backend = AtomicFixture()
        self.allowed = {'retain-refresh', 'rotate-refresh', 'forget-refresh'}
        self.protected = CanvasProtectedRefresh(self.client, '42', self.backend, self.admitted)
        self.protected._remember(_CanvasCredential('UNSAVED_ACCESS', 'OLD_REFRESH', '42', 200))
        self.calls = []
        self.refresh = 'NEXT_REFRESH'
        self.user = 42

    def admitted(self, binding, operation):
        self.assertEqual(binding, (ORIGIN, '1234', CALLBACK, SCOPE, '42'))
        return operation in self.allowed

    def exchange(self, origin, fields, *, cancel, timeout):
        self.assertEqual(origin, ORIGIN)
        self.assertEqual(fields['grant_type'], 'refresh_token')
        marker = json.loads(self.backend.read(self.protected._locator))
        self.assertEqual(marker['phase'], 'in-flight')
        self.assertNotIn('refresh', marker)
        self.calls.append(fields['refresh_token'])
        return json.dumps(dict(access_token='NEXT_ACCESS', refresh_token=self.refresh,
                               expires_in=60, token_type='Bearer', user={'id':self.user})).encode()

    def auth(self, exchange=None):
        auth = CanvasPublicAuthorization(self.client, exchange or self.exchange, _clock=lambda:100)
        self.addCleanup(auth.close)
        return auth

    def test_resume_commits_before_publication_and_refresh_uses_the_same_slot(self):
        auth = self.auth()
        first = auth.resume_protected(self.protected, expected_generation=0)
        self.assertEqual((first['phase'], first['user_id'], first['generation']), ('connected','42',1))
        self.assertIn('protected refresh configured', first['credential_retention'])
        self.assertNotIn('NEXT_ACCESS', repr(first))
        self.assertNotIn('NEXT_ACCESS', repr(self.backend.records))
        self.refresh = 'THIRD_REFRESH'
        second = auth.refresh(expected_generation=1)
        self.assertEqual(first['connection_id'], second['connection_id'])
        self.assertEqual(self.calls, ['OLD_REFRESH','NEXT_REFRESH'])
        auth.disconnect(expected_generation=1)
        self.assertIsNotNone(self.backend.read(self.protected._locator))
        self.protected.forget()
        self.assertIsNone(self.backend.read(self.protected._locator))

    def test_response_lost_leaves_no_replay_after_restart(self):
        def lost(origin, fields, **kwargs):
            self.exchange(origin, fields, **kwargs)
            raise TimeoutError('PRIVATE_PROVIDER_ERROR')
        first = self.auth(lost)
        with self.assertRaises(CanvasAuthFault) as raised:
            first.resume_protected(self.protected, expected_generation=0)
        self.assertIsNone(raised.exception.__context__)
        self.assertEqual(first.snapshot()['phase'], 'reconnect-required')
        restarted = self.auth()
        with self.assertRaises(CanvasAuthFault):
            restarted.resume_protected(self.protected, expected_generation=0)
        self.assertEqual(self.calls, ['OLD_REFRESH'])
        self.assertNotIn('OLD_REFRESH', repr(self.backend.records))

    def test_persistence_failure_blocks_result_and_preserves_marker(self):
        self.backend.fail_commit = True
        auth = self.auth()
        with self.assertRaises(CanvasAuthFault):
            auth.resume_protected(self.protected, expected_generation=0)
        self.assertEqual(auth.snapshot()['phase'], 'reconnect-required')
        self.assertEqual(json.loads(self.backend.read(self.protected._locator))['phase'], 'in-flight')

    def test_forget_during_exchange_prevents_resurrection(self):
        def forget(origin, fields, **kwargs):
            result = self.exchange(origin, fields, **kwargs)
            self.protected.forget()
            return result
        auth = self.auth(forget)
        with self.assertRaises(CanvasAuthFault):
            auth.resume_protected(self.protected, expected_generation=0)
        self.assertIsNone(self.backend.read(self.protected._locator))

    def test_changed_principal_or_same_refresh_never_commits(self):
        for user, refresh in ((43, 'NEXT_REFRESH'), (42, 'OLD_REFRESH')):
            with self.subTest(user=user):
                self.user, self.refresh = user, refresh
                auth = self.auth()
                with self.assertRaises(CanvasAuthFault):
                    auth.resume_protected(self.protected, expected_generation=0)
                self.assertEqual(json.loads(self.backend.read(self.protected._locator))['phase'], 'in-flight')
                self.protected.forget()
                self.protected._remember(_CanvasCredential('UNSAVED_ACCESS', 'OLD_REFRESH', '42', 200))

    def test_denied_admission_keeps_exact_slot_and_never_dispatches(self):
        before = dict(self.backend.records)
        self.allowed.remove('rotate-refresh')
        auth = self.auth()
        with self.assertRaises(CanvasAuthFault):
            auth.resume_protected(self.protected, expected_generation=0)
        self.assertEqual(self.backend.records, before)
        self.assertEqual(self.calls, [])

    def test_cross_item_record_never_dispatches_or_deletes(self):
        other = CanvasProtectedRefresh(self.client, '43', self.backend, lambda *args: True)
        self.backend.records[other._locator] = self.backend.records[self.protected._locator]
        before = dict(self.backend.records)
        auth = self.auth()
        with self.assertRaises(CanvasAuthFault):
            auth.resume_protected(other, expected_generation=0)
        with self.assertRaises(CanvasAuthFault):
            other.forget()
        self.assertEqual(self.backend.records, before)
        self.assertEqual(self.calls, [])


    def connect(self, auth):
        begin = auth.begin(expected_generation=0, human_confirmed=True)
        from urllib.parse import parse_qs, urlsplit
        state = parse_qs(urlsplit(begin['authorization_url']).query)['state'][0]
        return auth.complete(CALLBACK + '?state=' + state + '&code=SYNTHETIC_CODE')

    def test_first_save_binds_current_principal_and_preserves_session_on_conflict(self):
        def exchange(origin, fields, **kwargs):
            if fields['grant_type'] == 'authorization_code':
                return json.dumps(dict(access_token='FIRST_ACCESS', refresh_token='FIRST_REFRESH',
                                       expires_in=60, token_type='Bearer', user={'id':42})).encode()
            self.assertEqual(fields['refresh_token'], 'FIRST_REFRESH')
            return json.dumps(dict(access_token='NEXT_ACCESS', refresh_token='NEXT_REFRESH',
                                   expires_in=60, token_type='Bearer', user={'id':42})).encode()

        auth = self.auth(exchange)
        state = self.connect(auth)
        args = dict(expected_generation=state['generation'], connection_id=state['connection_id'])
        existing = dict(self.backend.records)
        with self.assertRaises(CanvasAuthFault):
            auth.retain_protected(self.protected, **args)
        self.assertEqual(self.backend.records, existing)
        self.assertEqual(auth.snapshot(), state)
        self.protected.forget()
        with self.assertRaises(CanvasAuthFault):
            auth.retain_protected(self.protected, **dict(args, connection_id='wrong'))
        other = CanvasProtectedRefresh(self.client, '43', self.backend, lambda *args: True)
        with self.assertRaises(CanvasAuthFault):
            auth.retain_protected(other, **args)
        self.allowed.remove('retain-refresh')
        with self.assertRaises(CanvasAuthFault):
            auth.retain_protected(self.protected, **args)
        self.assertEqual(self.backend.records, {})
        self.allowed.add('retain-refresh')
        saved = auth.retain_protected(self.protected, **args)
        self.assertEqual(saved['connection_id'], state['connection_id'])
        self.assertIn('protected refresh configured', saved['credential_retention'])
        self.assertNotIn('FIRST_ACCESS', repr(self.backend.records))
        self.assertNotIn('FIRST_REFRESH', repr(saved))
        auth.disconnect(expected_generation=state['generation'])
        new = self.auth(exchange)
        self.assertEqual(new.resume_protected(self.protected, expected_generation=0)['user_id'], '42')

    def test_first_save_rechecks_generation_after_admission(self):
        def exchange(*args, **kwargs):
            return json.dumps(dict(access_token='FIRST_ACCESS', refresh_token='FIRST_REFRESH',
                                   expires_in=60, token_type='Bearer', user={'id':42})).encode()

        auth = self.auth(exchange)
        state = self.connect(auth)

        def admitted(binding, operation):
            auth.disconnect(expected_generation=state['generation'])
            return True

        protected = CanvasProtectedRefresh(self.client, '42', AtomicFixture(), admitted)
        with self.assertRaises(CanvasAuthFault):
            auth.retain_protected(protected, expected_generation=state['generation'],
                                  connection_id=state['connection_id'])
        self.assertEqual(protected._backend.records, {})
        self.assertEqual(auth.snapshot()['phase'], 'disconnected')


class ExactItemStoreTests(unittest.TestCase):
    locator = 'canvas-refresh-v1:' + 'a' * 64

    def setUp(self):
        class Items:
            raw = None

            def read(self, locator):
                return self.raw

            def create(self, locator, raw):
                if self.raw is not None:
                    return False
                self.raw = raw
                return True

            def update(self, locator, raw):
                if self.raw is None:
                    return False
                self.raw = raw
                return True

            def delete(self, locator):
                self.raw = None
                return True

        directory = self.enter_directory()
        self.items = Items()
        self.store = CanvasExactItemStore(str(directory), self.items)
        self.lock_path = directory / 'canvas-refresh.lock'

    def enter_directory(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name).resolve()

    def test_exact_item_and_stale_value_do_not_replace_current_record(self):
        loc = self.locator
        self.assertTrue(self.store.compare_and_swap(loc, None, b'first'))
        self.assertFalse(self.store.compare_and_swap(loc, None, b'duplicate'))
        self.assertFalse(self.store.compare_and_swap(loc, b'old', None))
        self.assertTrue(self.store.compare_and_swap(loc, b'first', b'next'))
        self.assertEqual(self.store.read(loc), b'next')
        self.assertTrue(self.store.compare_and_swap(loc, b'next', None))
        self.assertIsNone(self.store.read(loc))
        self.assertEqual(self.lock_path.read_bytes(), b'')
        with self.assertRaises(CanvasAuthFault):
            self.store.read('unscoped')
        self.items.raw = b'x' * 8193
        with self.assertRaises(CanvasAuthFault):
            self.store.read(loc)

    def test_cross_process_contention_refuses_before_item_access(self):
        self.assertIsNone(self.store.read(self.locator))
        code = ("import fcntl, sys; f = open(sys.argv[1], 'rb'); "
                "fcntl.flock(f, fcntl.LOCK_EX); print('held', flush=True); sys.stdin.read()")
        with subprocess.Popen([sys.executable, '-I', '-S', '-B', '-c', code, str(self.lock_path)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                self.assertTrue(select.select([child.stdout], [], [], 5)[0])
                self.assertEqual(child.stdout.readline(), b'held\n')
                with self.assertRaises(CanvasAuthFault):
                    self.store.compare_and_swap(self.locator, None, b'blocked')
                self.assertIsNone(self.items.raw)
            finally:
                child.stdin.close()
                child.wait(timeout=5)
        self.assertTrue(self.store.compare_and_swap(self.locator, None, b'released'))

    def test_symlink_lock_refuses_before_item_access(self):
        self.lock_path.symlink_to('another-item')
        with self.assertRaises(CanvasAuthFault):
            self.store.compare_and_swap(self.locator, None, b'blocked')
        self.assertIsNone(self.items.raw)
