"""Peer probes: scoped selected-source startup over private Unix + loopback HTTP.

Disposable state/config directories, patched Predictor (no model), fake origins.
No Chrome, registration, account or installation. Local consent is not a
browser/OS/account permission or identity proof.
"""
import http.client
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest import mock

from imperium import native_web
from imperium.native_bridge_host import load_configuration
from imperium.native_bridge_service import NativeClient
from imperium.runtime import RuntimeFault
from imperium.scoped_browser_selection import ScopedBrowserSelection
from imperium.web import create_server
from tests import test_web_chat as helpers
from tests.test_browser_selection import packet

SOURCE = 'https://canvas.example.test'
NATIVE = 'chrome-extension://' + 'a' * 32 + '/'


def request(server, payload, headers=None):
    port = server.bound_port
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
    base = {'Content-Type': 'application/json', 'Origin': 'http://127.0.0.1:' + str(port),
            'Sec-Fetch-Site': 'same-origin', 'X-Imperium-Session': server.token}
    base.update(headers or {})
    try:
        connection.request('POST', '/api', json.dumps(payload), {k: v for k, v in base.items() if v is not None})
        response = connection.getresponse()
        return response.status, json.loads(response.read().decode())
    finally:
        connection.close()


class LiveBase(unittest.TestCase):
    source = SOURCE

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-scoped-web-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.predictor = helpers.Predictor()
        options = {'source_origin': self.source} if self.source else {}
        with mock.patch('imperium.web.LocalRuntime', return_value=self.predictor):
            self.app = native_web.PairedApplication(str(self.root / 'state'), 0, 'a' * 32, str(self.root / 'native'), **options)
        self.server = self.app.server
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.config = load_configuration(self.app.publication.path, NATIVE)

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(3)
        self.app.close()
        self.assertFalse(self.thread.is_alive())
        self.assertEqual(self.predictor.starts, 0)

    def post(self, payload, headers=None):
        return request(self.server, payload, headers)

    def status(self):
        return self.post({'cmd': 'browser-read-status'})[1]

    def issue(self, generation):
        return self.post({'cmd': 'browser-read-issue', 'generation': generation, 'human_confirmed': True, 'acknowledged': True})


class FreshnessAndAuthTests(LiveBase):
    def test_one_displayed_generation_admits_exactly_one_concurrent_issue(self):
        displayed = self.status()['generation']
        results = []
        def worker():
            results.append(self.issue(displayed)[1]['status'])
        threads = [threading.Thread(target=worker) for _ in range(4)]   # within the HTTP worker cap
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
            self.assertFalse(thread.is_alive())
        self.assertEqual(sorted(results), ['browser-read-consent'] + ['rejected'] * 3)
        after = self.status()
        self.assertEqual((after['phase'], after['generation']), ('active', displayed + 2))
        self.assertEqual(self.issue(displayed)[1]['status'], 'rejected')            # stale replay
        self.assertEqual(self.issue(after['generation'] + 1)[1]['status'], 'rejected')  # future/guessed

    def test_origin_fetch_site_and_content_type_refusals_change_nothing(self):
        before = self.status()
        body = {'cmd': 'browser-read-issue', 'generation': before['generation'], 'human_confirmed': True, 'acknowledged': True}
        for headers in ({'Origin': 'https://canvas.example.test'}, {'Origin': None}, {'Sec-Fetch-Site': 'cross-site'},
                        {'Sec-Fetch-Site': None}, {'Content-Type': 'text/plain'}, {'X-Imperium-Session': None}):
            code, reply = self.post(body, headers)
            self.assertEqual(code, 403, headers)
            self.assertEqual(reply['status'], 'refused', headers)
        self.assertEqual(self.status(), before)
        self.assertEqual(self.post({'cmd': 'browser-read-revoke'}, {'Origin': 'http://evil.example'})[0], 403)

    def test_consent_responses_are_closed_and_carry_no_transport_secrets(self):
        secrets = [self.server.token, self.config['token'], self.config['socket'], self.app.publication.path,
                   str(self.root)]
        replies = [self.status(), self.issue(self.status()['generation'])[1], self.post({'cmd': 'browser-read-revoke'})[1]]
        for reply in replies:
            self.assertEqual(set(reply), {'status', 'origin', 'scope', 'phase', 'generation', 'remaining_seconds', 'authority'})
            self.assertEqual((reply['origin'], reply['authority']), (SOURCE, 'local-consent-only'))
            dumped = json.dumps(reply)
            for secret in secrets:
                self.assertNotIn(secret, dumped)


class LiveSessionTests(LiveBase):
    def test_revoke_invalidates_an_open_native_source_session_and_rebinds_on_new_grant(self):
        self.issue(self.status()['generation'])
        client = NativeClient(self.config, NATIVE)
        try:
            hello = client.exchange({'type': 'selection-hello', 'version': 1})
            self.post({'cmd': 'browser-read-revoke'})
            with self.assertRaises(RuntimeFault):
                client.exchange({'type': 'selection', 'session': hello['session'],
                                 'id': '00000000-0000-4000-8000-000000000011', 'packet': packet()})
        finally:
            client.close()
        self.assertEqual(self.post({'cmd': 'browser-selection-pending'})[1]['status'], 'browser-selection-unavailable')
        self.issue(self.status()['generation'])
        fresh = NativeClient(self.config, NATIVE)
        try:
            hello = fresh.exchange({'type': 'selection-hello', 'version': 1})
            receipt = fresh.exchange({'type': 'selection', 'session': hello['session'],
                                      'id': '00000000-0000-4000-8000-000000000012', 'packet': packet()})
        finally:
            fresh.close()
        saved = self.post({'cmd': 'browser-selection-confirm', 'id': receipt['preview_id'], 'human_confirmed': True, 'acknowledged': True})[1]
        self.assertTrue(saved['eligible'])
        self.assertEqual(len(self.server.broker.inspect_state(100)['sources']), 1)


class NavigationCompatibilityTests(LiveBase):
    source = None

    def test_old_four_argument_path_has_no_read_routes_and_rejects_selection_hello(self):
        self.assertIsNone(self.server.browser_selections)
        for command in ({'cmd': 'browser-read-status'}, {'cmd': 'browser-read-revoke'},
                        {'cmd': 'browser-read-issue', 'generation': 0, 'human_confirmed': True, 'acknowledged': True}):
            self.assertEqual(self.post(command)[1], {'status': 'browser-read-unavailable'})
        self.assertEqual(self.post({'cmd': 'browser-selection-pending'})[1]['status'], 'browser-selection-unavailable')
        source = NativeClient(self.config, NATIVE)
        try:
            with self.assertRaises(RuntimeFault):
                source.exchange({'type': 'selection-hello', 'version': 1})
        finally:
            source.close()
        nav = NativeClient(self.config, NATIVE)
        try:
            hello = nav.exchange({'type': 'hello', 'version': 1})
            self.assertEqual(nav.exchange({'type': 'poll', 'session': hello['session']})['type'], 'idle')
        finally:
            nav.close()
        self.assertEqual(self.server.broker.inspect_state(100)['sources'], [])


class ConstructionFailureTests(unittest.TestCase):
    def build(self, root, made, **patches):
        real = ScopedBrowserSelection
        def factory(broker, origin):
            scoped = real(broker, origin)
            made.append(scoped)
            return scoped
        context = [mock.patch('imperium.web.LocalRuntime', return_value=helpers.Predictor()),
                   mock.patch.object(native_web, 'ScopedBrowserSelection', side_effect=factory)]
        context += [mock.patch.object(target, name, **kwargs) for target, name, kwargs in patches.get('extra', [])]
        for item in context:
            item.start()
        try:
            native_web.PairedApplication(str(root / 'state'), patches.get('port', 0), patches.get('extension', 'a' * 32),
                                         str(root / 'native'), source_origin=SOURCE)
        finally:
            for item in reversed(context):
                item.stop()

    def test_receiver_publication_and_bind_failures_unwind_without_publishing(self):
        from imperium.native_configuration import PublishedConfiguration
        cases = {
            'receiver (bad extension id)': (RuntimeFault, {'extension': 'B' * 32}),
            'publication': (RuntimeFault, {'extra': [(PublishedConfiguration, 'publish', {'side_effect': RuntimeFault('synthetic-publish')})]}),
        }
        holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        holder.bind(('127.0.0.1', 0))
        holder.listen(1)
        self.addCleanup(holder.close)
        cases['loopback bind in use'] = (OSError, {'port': holder.getsockname()[1]})
        for label, (expected, patches) in cases.items():
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                made = []
                with self.assertRaises(Exception, msg=label) as caught:
                    self.build(root, made, **patches)
                self.assertIsInstance(caught.exception, expected, label)        # not masked by cleanup
                self.assertEqual(len(made), 1, label)                           # scope built before the failure
                self.assertEqual(made[0].snapshot()['phase'], 'closed', label)  # and closed by the unwind
                self.assertFalse((root / 'native' / 'connection.json').exists(), label)
                self.assertEqual(list((root / 'native').glob('.connection-*')), [], label)

    def test_attach_native_service_is_startup_only_and_single(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with mock.patch('imperium.web.LocalRuntime', return_value=helpers.Predictor()):
                app = native_web.PairedApplication(str(root / 'state'), 0, 'a' * 32, str(root / 'native'), source_origin=SOURCE)
            try:
                navigation = app.server.navigation
                with self.assertRaises(RuntimeFault):
                    app.server._attach_native_service(app.service)
                self.assertIs(app.server.navigation, navigation)
                self.assertIs(app.server.navigation._bridge, app.service.bridge)
            finally:
                app.close()
            self.assertFalse((root / 'native' / 'connection.json').exists())


if __name__ == '__main__':
    unittest.main()
