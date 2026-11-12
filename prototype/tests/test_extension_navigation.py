"""Synthetic bridge and real loopback HTTP; never Chrome or account access."""
import os
import tempfile
import threading
import unittest
from unittest import mock

from imperium.browser_bridge import BrowserBridge
from imperium.extension_navigation import ExtensionNavigation
from imperium.native_bridge_service import NativeService, NativeClient
from imperium.runtime import RuntimeFault
from imperium.web import create_server
from tests import test_web_chat as helpers


class ExtensionNavigationTests(unittest.TestCase):
    def setUp(self):
        self.bridge = BrowserBridge('a' * 32)
        self.session = self.bridge.connect(self.bridge.origin)['session']
        self.navigation = ExtensionNavigation(self.bridge)
        self.addCleanup(self.navigation.close)

    def prepare(self):
        return self.navigation.prepare('open doordash')['id']

    def poll(self):
        return self.bridge.exchange(self.session, {'type': 'poll'})

    def test_prepare_has_no_effect_launch_once_and_claim_is_not_page_evidence(self):
        identity = self.prepare()
        self.assertEqual(self.poll(), {'type': 'idle'})
        self.assertEqual(self.navigation.launch(identity)['status'], 'extension-queued')
        self.navigation.launch(identity)
        command = self.poll()
        self.assertEqual(self.poll(), {'type': 'idle'})
        self.assertEqual(self.navigation.status(identity)['status'], 'extension-dispatched')
        self.bridge.exchange(self.session, dict(type='result', id=command['id'], status='opened', tab_id=9))
        result = self.navigation.launch(identity)
        self.assertEqual(result['status'], 'extension-reported-opened')
        self.assertEqual(result['tab_id'], 9)
        self.assertEqual(result['page'], 'not-observed')
        result['status'] = 'forged'
        self.assertEqual(self.navigation.status(identity)['status'], 'extension-reported-opened')

    def test_cancel_before_launch_and_queued_work_preserves_connection(self):
        first = self.prepare()
        self.navigation.cancel()
        self.assertEqual(self.navigation.launch(first)['status'], 'not-sent')
        second = self.prepare()
        self.navigation.launch(second)
        self.navigation.cancel()
        self.assertEqual(self.navigation.status(second)['status'], 'not-sent')
        self.assertEqual(self.poll(), {'type': 'idle'})
        third = self.prepare()
        self.navigation.launch(third)
        self.assertEqual(self.poll()['type'], 'navigate')

    def test_dispatched_cancel_late_ack_cannot_revive_or_retry(self):
        identity = self.prepare()
        self.navigation.launch(identity)
        command = self.poll()
        self.navigation.cancel()
        self.bridge.exchange(self.session, dict(type='result', id=command['id'], status='opened', tab_id=1))
        self.assertEqual(self.navigation.launch(identity)['status'], 'extension-unknown')
        self.assertEqual(self.poll(), {'type': 'idle'})

    def test_unavailable_never_falls_back_or_retries(self):
        self.bridge.disconnect(self.session)
        identity = self.prepare()
        with mock.patch('imperium.browser_navigation._spawn') as spawn:
            self.assertEqual(self.navigation.launch(identity)['status'], 'extension-unavailable')
            self.session = self.bridge.connect(self.bridge.origin)['session']
            self.assertEqual(self.navigation.launch(identity)['status'], 'extension-unavailable')
            spawn.assert_not_called()
        self.assertEqual(self.poll(), {'type': 'idle'})

    def test_closed_and_invalid_ids_refused(self):
        for identity in (None, [], 'unknown'):
            with self.assertRaises(RuntimeFault): self.navigation.status(identity)
        self.navigation.close()
        with self.assertRaises(RuntimeFault): self.prepare()

    def test_queue_expires_without_ui_at_exact_boundary_no_late_dispatch(self):
        now = [10.0]
        bridge = BrowserBridge('b' * 32, clock=lambda: now[0])
        session = bridge.connect(bridge.origin)['session']
        navigation = ExtensionNavigation(bridge)
        self.addCleanup(navigation.close)
        identity = navigation.prepare('open doordash')['id']
        navigation.launch(identity)
        now[0] = 14.999
        self.assertEqual(navigation.status(identity)['status'], 'extension-queued')
        now[0] = 15.0
        self.assertEqual(bridge.exchange(session, {'type': 'poll'}), {'type': 'idle'})
        self.assertEqual(navigation.launch(identity)['status'], 'not-sent')
        now[0] = 120.0
        self.assertEqual(bridge.exchange(session, {'type': 'poll'}), {'type': 'idle'})

    def test_id_cancel_does_not_cancel_other_operation_or_extend_deadline(self):
        first, second = self.prepare(), self.prepare()
        self.navigation.launch(first)
        self.navigation.launch(second)
        self.assertEqual(self.navigation.cancel_operation(first)['status'], 'not-sent')
        command = self.poll()
        self.assertEqual(self.navigation.cancel_operation(second)['status'], 'extension-unknown')
        self.bridge.exchange(self.session, dict(type='result', id=command['id'], status='opened', tab_id=1))
        self.assertEqual(self.navigation.status(second)['status'], 'extension-unknown')
        self.assertEqual(self.poll(), {'type': 'idle'})

    def test_deadline_sweep_skips_expired_head_and_does_not_expire_dispatch(self):
        now = [0.0]
        bridge = BrowserBridge('b' * 32, clock=lambda: now[0])
        session = bridge.connect(bridge.origin)['session']
        first = bridge.prepare('open doordash')
        now[0] = 1.0
        second = bridge.prepare('open doordash')
        now[0] = 5.001
        self.assertEqual(bridge.exchange(session, {'type': 'poll'})['id'], second['id'])
        self.assertEqual(bridge.status(first['id'])['status'], 'not-sent')
        now[0] = 6.001
        self.assertEqual(bridge.status(second['id'])['status'], 'dispatched')

    def test_poll_just_before_deadline_and_concurrent_cancel_has_no_replay(self):
        now = [0.0]
        bridge = BrowserBridge('c' * 32, clock=lambda: now[0])
        session = bridge.connect(bridge.origin)['session']
        operation = bridge.prepare('open doordash')
        now[0] = 4.999
        self.assertEqual(bridge.exchange(session, {'type': 'poll'})['id'], operation['id'])
        now[0] = 5.001
        self.assertEqual(bridge.status(operation['id'])['status'], 'dispatched')
        for _ in range(10):
            identity = self.prepare()
            self.navigation.launch(identity)
            barrier = threading.Barrier(3)
            outcomes = []
            def poll():
                barrier.wait()
                outcomes.append(self.poll())
            def cancel():
                barrier.wait()
                self.navigation.cancel_operation(identity)
            threads = [threading.Thread(target=poll), threading.Thread(target=cancel)]
            for thread in threads: thread.start()
            barrier.wait()
            for thread in threads:
                thread.join(2)
                self.assertFalse(thread.is_alive())
            self.assertIn(self.navigation.status(identity)['status'], ('not-sent', 'extension-unknown'))
            self.assertEqual(len(outcomes), 1)
            self.assertEqual(self.poll(), {'type': 'idle'})

    def test_navigation_and_bridge_caps_have_restart_status(self):
        for _ in range(64): self.prepare()
        self.assertEqual(self.navigation.prepare('open doordash'), {'status': 'extension-limit'})
        other = ExtensionNavigation(self.bridge)
        self.addCleanup(other.close)
        for _ in range(64): self.bridge.prepare('open doordash')
        identity = other.prepare('open doordash')['id']
        self.assertEqual(other.launch(identity)['status'], 'extension-limit')

    def test_bind_failure_closes_adopted_service(self):
        import socket
        listener = socket.socket()
        self.addCleanup(listener.close)
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        service = NativeService('b' * 32)
        self.addCleanup(service.close)
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch('imperium.web.LocalRuntime', return_value=helpers.Predictor()):
                with self.assertRaises(OSError):
                    create_server(directory, listener.getsockname()[1], native_service=service)
        self.assertFalse(os.path.exists(service.path))


class ExtensionHTTPTests(unittest.TestCase):
    post = helpers.ChatHTTPTests.post

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.service = NativeService('a' * 32)
        self.predictor = helpers.Predictor()
        with mock.patch('imperium.web.LocalRuntime', return_value=self.predictor):
            self.server = create_server(self.temporary.name, 0, native_service=self.service)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = NativeClient(self.service.configuration(), self.service.bridge.origin)
        self.session = self.client.exchange({'type': 'hello', 'version': 1})['session']

    def tearDown(self):
        self.client.close()
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()
        self.temporary.cleanup()
        self.assertFalse(os.path.exists(self.service.path))

    def test_authenticated_http_to_paired_ipc_and_clear_no_model_or_live_browser(self):
        self.assertEqual(self.post({'cmd': 'browser-prepare', 'text': 'open doordash'}, token='wrong')[0], 403)
        prepared = self.post({'cmd': 'browser-prepare', 'text': 'open doordash'})[1]
        identity = prepared['id']
        self.assertEqual(self.client.exchange({'type': 'poll', 'session': self.session})['type'], 'idle')
        self.assertEqual(self.post({'cmd': 'browser-launch', 'id': identity})[1]['status'], 'extension-queued')
        command = self.client.exchange({'type': 'poll', 'session': self.session})
        self.client.exchange(dict(type='result', session=self.session, id=command['id'], status='opened', tab_id=5))
        result = self.post({'cmd': 'browser-operation', 'id': identity})[1]
        self.assertEqual(result['status'], 'extension-reported-opened')
        self.assertEqual(result['page'], 'not-observed')
        self.assertEqual(self.post({'cmd': 'browser-cancel', 'id': identity})[1]['status'], 'extension-reported-opened')
        self.assertEqual(self.post({'cmd': 'browser-cancel', 'id': identity, 'bridge_id': command['id']})[0], 400)
        self.assertEqual(self.post({'cmd': 'browser-cancel', 'id': identity}, token='wrong')[0], 403)
        self.assertEqual(self.post({'cmd': 'browser-operation', 'id': identity, 'url': 'https://evil.invalid'})[0], 400)
        second = self.post({'cmd': 'browser-prepare', 'text': 'open doordash'})[1]['id']
        self.post({'cmd': 'browser-launch', 'id': second})
        self.post({'cmd': 'chat-clear'})
        self.assertEqual(self.post({'cmd': 'browser-operation', 'id': second})[1]['status'], 'not-sent')
        self.assertEqual(self.predictor.starts, 0)
        self.assertEqual(self.predictor.requests, [])
        self.assertEqual(self.server.broker.effects(), [])
