"""Real reviewed-source launcher/owned runtime with public synthetic publisher.

No callback is submitted to the provider: only status/begin/quiesce lifecycle.
"""
import array
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.client import HTTPConnection
from urllib.parse import parse_qs, urlsplit
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from imperium.canvas_connection_setup import CanvasProtectedRefresh, CanvasPublicClient
from imperium.source_release import build_source_release
from imperium.native_web import CanvasControlFault, _read_auth_initialization, _control_receive, _control_send, owned_start_arguments
from imperium.runtime import RuntimeFault
from tools.owned_runtime import OwnedRuntime,_release_canvas_client

CLIENT=CanvasPublicClient('https://school.example.test','1234','https://publisher.example.test/oauth/canvas',('url:GET|/api/v1/courses',))
class OwnedCanvasLaunchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve();self.runtimes=[]
    def tearDown(self):
        for runtime in self.runtimes:
            try:runtime.close()
            except RuntimeFault:pass
    def build(self,client=CLIENT, gmail_client_id=None, *, protected_canvas=False, storage_socket=None):
        release=self.root/'release';config=self.root/'config';state=self.root/'state'
        record=build_source_release(release,config,CLIENT.origin,canvas_client=client,gmail_client_id=gmail_client_id,protected_canvas=protected_canvas)
        digest=hashlib.sha256((release/'release.json').read_bytes()).hexdigest()
        runtime=OwnedRuntime(release,digest,state,storage_socket=storage_socket);self.runtimes.append(runtime)
        return release,record,digest,runtime,state,config
    def test_optional_public_descriptor_and_actual_owned_launcher_channel(self):
        release,record,digest,runtime,state,config=self.build()
        self.assertEqual(len(record['payload_sha256']),107)
        self.assertIn('bundle/canvas-public-client.json',record['files_sha256'])
        self.assertEqual(_release_canvas_client(release,digest),CLIENT)
        status=runtime.start();self.assertEqual(status['phase'],'running-reported');self.assertEqual(len(status),10)
        self.assertEqual(runtime.canvas_auth_request('status')['phase'],'disconnected')
        begin=runtime.canvas_auth_request('begin',generation=0,human_confirmed=True)
        self.assertIn(CLIENT.origin+'/login/oauth2/auth?',begin['authorization_url'])
        current=runtime.canvas_auth_request('status');self.assertIsNone(current['user_id']);self.assertFalse(current['account_read']);self.assertFalse(current['processing'])
        ack=runtime.canvas_auth_request('quiesce');self.assertTrue(ack['auth_closed']);self.assertTrue(ack['owned_child_cleanup_confirmed'])
        ack['owned_child_cleanup_confirmed']=False # returned UI data must not mutate the cached observation
        stopped=runtime.stop();self.assertEqual(stopped['phase'],'stopped');self.assertFalse(stopped['owned_handle'])
        self.assertFalse((config/'connection.json').exists())
    def test_workspace_publisher_through_reviewed_owned_launcher(self):
        release = self.root / 'workspace-release'
        publisher = {'profile': 'workspace-desktop-publisher-v1',
                     'client_id': '123-test.apps.googleusercontent.com',
                     'purposes': ['gmail-inbox', 'calendar-read', 'gmail-send']}
        record = build_source_release(release, self.root / 'config', CLIENT.origin,
                                      workspace_publisher=publisher)
        self.assertIn('imperium/gmail_inbox.py', record['payload_sha256'])
        self.assertIn('imperium/google_calendar.py', record['payload_sha256'])
        digest = hashlib.sha256((release / 'release.json').read_bytes()).hexdigest()
        runtime = OwnedRuntime(release, digest, self.root / 'state')
        self.runtimes.append(runtime)
        ready = runtime.start()
        self.assertEqual(ready['phase'], 'running-reported')
        target = urlsplit(ready['url'])
        connection = HTTPConnection(target.hostname, target.port, timeout=3)
        self.addCleanup(connection.close)
        connection.request('GET', '/')
        page = connection.getresponse().read()
        self.assertIn(b'name="imperium-setup-accounts" content="google-workspace workspace-gmail-inbox '
                      b'workspace-calendar-read workspace-consent-gmail-send"', page)
        with self.assertRaises(RuntimeFault):
            runtime.canvas_auth_request('gmail-activity')
        status = runtime.canvas_auth_request('workspace-status')
        self.assertEqual(status['phase'], 'disconnected')
        self.assertEqual(status['requested_purposes'], publisher['purposes'])
        self.assertEqual(status['granted_purposes'], [])
        with self.assertRaises(RuntimeFault):
            runtime.canvas_auth_request('workspace-begin', generation=status['generation'],
                                        human_confirmed=False)
        begin = runtime.canvas_auth_request('workspace-begin', generation=status['generation'],
                                            human_confirmed=True)
        self.assertEqual(parse_qs(urlsplit(begin['authorization_url']).query)['client_id'],
                         [publisher['client_id']])
        disconnected = runtime.canvas_auth_request('workspace-disconnect',
                                                   generation=begin['generation'],
                                                   human_confirmed=True)
        self.assertEqual(disconnected['phase'], 'disconnected')
        self.assertEqual(runtime.stop()['phase'], 'stopped')

    def test_workspace_canvas_launch_exposes_both_reviewed_sources(self):
        publisher = dict(profile='workspace-desktop-publisher-v1',
                         client_id='123-test.apps.googleusercontent.com', purposes=['gmail-send'])
        release = self.root / 'combined'
        build_source_release(release, self.root / 'config', CLIENT.origin, canvas_client=CLIENT,
                             workspace_publisher=publisher)
        digest = hashlib.sha256((release / 'release.json').read_bytes()).hexdigest()
        runtime = OwnedRuntime(release, digest, self.root / 'state')
        self.runtimes.append(runtime)
        ready = runtime.start()
        self.assertEqual(runtime.canvas_auth_context()['publisher']['origin'], CLIENT.origin)
        self.assertEqual(runtime.canvas_auth_request('workspace-status')['requested_purposes'], ['gmail-send'])
        target = urlsplit(ready['url'])
        connection = HTTPConnection(target.hostname, target.port, timeout=3)
        self.addCleanup(connection.close)
        connection.request('GET', '/')
        self.assertIn(b'content="canvas google-workspace workspace-gmail-send"', connection.getresponse().read())
        self.assertEqual(runtime.stop()['phase'], 'stopped')

    def test_combined_pilot_serves_all_three_connection_routes(self):
        from unittest.mock import patch

        app = '123456789012345678'
        discord = dict(origin='https://publisher.example.test', callback_path='/discord/callback')
        workspace = dict(profile='workspace-desktop-publisher-v1',
                         client_id='123-test.apps.googleusercontent.com', purposes=['gmail-inbox'])
        release = self.root / 'pilot'
        build_source_release(release, self.root / 'config', CLIENT.origin, canvas_client=CLIENT,
                             workspace_publisher=workspace, discord_application_id=app,
                             discord_oauth_publisher=discord)
        digest = hashlib.sha256((release / 'release.json').read_bytes()).hexdigest()
        runtime = OwnedRuntime(release, digest, self.root / 'state')
        self.runtimes.append(runtime)
        target = urlsplit(runtime.start()['url'])
        connection = HTTPConnection(target.hostname, target.port, timeout=3)
        self.addCleanup(connection.close)
        connection.request('GET', '/')
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        page = response.read()
        self.assertIn(b'content="canvas google-workspace workspace-gmail-inbox"', page)
        self.assertIn(b'name="imperium-discord-oauth" content="available"', page)
        self.assertIn(b'type="button" id="setup-discord-connect"', page)
        self.assertEqual(runtime.canvas_auth_request('status')['phase'], 'disconnected')
        self.assertEqual(runtime.canvas_auth_request('workspace-status')['phase'], 'disconnected')
        self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'disconnected'})

        canvas = runtime.canvas_auth_request('begin', generation=0, human_confirmed=True)
        self.assertEqual(urlsplit(canvas['authorization_url']).netloc, urlsplit(CLIENT.origin).netloc)
        google = runtime.canvas_auth_request('workspace-begin', generation=0, human_confirmed=True)
        self.assertEqual(urlsplit(google['authorization_url']).netloc, 'accounts.google.com')
        self.assertEqual(google['requested_purposes'], ['gmail-inbox'])
        authorization_url = 'https://discord.com/oauth2/authorize?client_id=' + app
        with patch('imperium.discord_install.begin_publisher_setup',
                   return_value={'authorization_url': authorization_url, 'receipt': 'r' * 43}) as start:
            self.assertEqual(runtime.discord_setup_request('discord-begin'),
                             {'phase': 'awaiting-consent', 'authorization_url': authorization_url})
        start.assert_called_once_with(discord['origin'], app, callback_path=discord['callback_path'])
        self.assertEqual(runtime.stop()['phase'], 'stopped')

    def test_workspace_init_refuses_substituted_purposes(self):
        publisher = {'profile': 'workspace-desktop-publisher-v1',
                     'client_id': '123-test.apps.googleusercontent.com',
                     'purposes': ['calendar-read']}
        owner, child = socket.socketpair()
        with owner, child:
            _control_send(owner, threading.Event(), {
                'profile': 'workspace-owned-channel-init-v1',
                'epoch': 'a' * 32,
                'publisher': dict(publisher, purposes=['gmail-send']),
            })
            with self.assertRaises(CanvasControlFault):
                _read_auth_initialization(child, workspace_publisher=publisher)

    def test_reviewed_launch_inherits_protected_storage_socket_until_stop(self):
        owner, receiver = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(owner.close)
        self.addCleanup(receiver.close)
        _, _, _, runtime, _, _ = self.build(protected_canvas=True, storage_socket=receiver)
        self.assertEqual(runtime.start()['phase'], 'running-reported')
        item, peer = socket.socketpair()
        self.addCleanup(item.close)
        self.addCleanup(peer.close)
        peer.setblocking(False)
        locator = CanvasProtectedRefresh.item_locator(CLIENT, '42')
        ticket = 'a'*32
        approval = dict(profile='canvas-protected-lease-v1', epoch=ticket, locator=locator,
                        intent='forget-refresh', generation=0)
        owner.sendmsg([json.dumps(approval).encode('ascii')],
                      [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array('i', [item.fileno()]))])
        item.close()
        stop = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as worker:
            future = worker.submit(runtime.canvas_auth_request, 'forget-refresh', timeout=4,
                                   generation=0, user_id='42', human_confirmed=True, lease_ticket=ticket)
            request = _control_receive(peer, stop, time.monotonic() + 2)
            self.assertEqual((request['locator'], request['op']), (locator, 'read'))
            _control_send(peer, stop, dict(profile='canvas-protected-item-reply-v1',
                                          epoch=ticket, id=request['id'], status='absent', data=None))
            self.assertEqual(future.result(timeout=4)['profile'], 'canvas-protected-forgotten-v1')
        self.assertEqual(runtime.stop()['phase'], 'stopped')
        self.assertGreaterEqual(receiver.fileno(), 3)
        self.assertFalse(receiver.get_inheritable())

    def test_provisioned_gmail_uses_owned_channel_and_stop_closes_loopback(self):
        client_id = 'synthetic-client.apps.googleusercontent.com'
        release, record, _, runtime, _, _ = self.build(gmail_client_id=client_id)
        self.assertEqual(json.loads((release/'bundle/bundle.json').read_text())['gmail_publisher']['client_id'],
                         client_id)
        runtime.start()
        status = runtime.canvas_auth_request('gmail-status')
        self.assertEqual((status['phase'], status['generation']), ('disconnected', 0))
        with self.assertRaises(RuntimeFault):
            runtime.canvas_auth_request('gmail-begin', generation=0, human_confirmed=False)
        start = runtime.canvas_auth_request('gmail-begin', generation=0, human_confirmed=True)
        self.assertEqual(runtime.canvas_auth_request('gmail-status')['phase'], 'awaiting-consent')
        self.assertEqual(runtime.canvas_auth_request('status')['generation'], 0)
        query = parse_qs(urlsplit(start['authorization_url']).query)
        self.assertEqual(query['client_id'], [client_id])
        redirect = urlsplit(query['redirect_uri'][0])
        connection = HTTPConnection(redirect.hostname, redirect.port, timeout=2)
        try:
            connection.request('GET', redirect.path + '?state=invalid')
            response = connection.getresponse()
            self.assertEqual(response.status, 400)
            response.read()
        finally:
            connection.close()
        self.assertEqual(runtime.stop()['phase'], 'stopped')
        connection = HTTPConnection(redirect.hostname, redirect.port, timeout=2)
        try:
            with self.assertRaises(OSError):
                connection.request('GET', redirect.path)
        finally:
            connection.close()

    def test_gmail_only_owned_launch_requires_consent_and_refuses_professor_operations(self):
        from tools.runtime_control import canvas_context
        client_id = 'synthetic-client.apps.googleusercontent.com'
        _, record, _, runtime, state, config = self.build(None, gmail_client_id=client_id)
        self.assertNotIn('bundle/canvas-public-client.json', record['files_sha256'])
        address = urlsplit(runtime.start()['url'])
        connection = HTTPConnection(address.hostname, address.port, timeout=2)
        try:
            connection.request('GET', '/')
            page = connection.getresponse().read()
            self.assertIn(b'<meta name="imperium-setup-accounts" content="gmail">', page)
        finally:
            connection.close()
        context = runtime.canvas_auth_context()
        self.assertEqual(context['profile'], 'owned-gmail-auth-context-v1')
        self.assertIsNone(canvas_context(context))
        generation = context['owner_generation']
        self.assertEqual(runtime.canvas_auth_request('gmail-status', owner_generation=generation)['phase'],
                         'disconnected')
        with self.assertRaises(RuntimeFault):
            runtime.canvas_auth_request('gmail-begin', owner_generation=generation,
                                        generation=0, human_confirmed=False)
        for op, fields in (
            ('status', {}),
            ('gmail-review', dict(generation=0, connection_id='a'*32, user_id='42',
                                  draft=dict(recipient='teacher@example.test', subject='Course', body='Question'))),
        ):
            with self.subTest(op=op), self.assertRaisesRegex(CanvasControlFault, 'auth-control-operation-refused'):
                runtime._canvas_channel.request(op, **fields)
        self.assertFalse((state/'gmail-send.sqlite3').exists())
        begin = runtime.canvas_auth_request('gmail-begin', generation=0, human_confirmed=True,
                                            owner_generation=generation)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        self.assertEqual(query['client_id'], [client_id])
        callback = urlsplit(query['redirect_uri'][0])
        self.assertEqual(runtime.stop()['phase'], 'stopped')
        self.assertFalse((config/'connection.json').exists())
        connection = HTTPConnection(callback.hostname, callback.port, timeout=2)
        try:
            with self.assertRaises(OSError):
                connection.request('GET', callback.path)
        finally:
            connection.close()

    def test_stop_quiesces_and_acknowledges_before_reaping_without_explicit_ui_rpc(self):
        release,record,digest,runtime,state,config=self.build();runtime.start()
        runtime.canvas_auth_request('begin',generation=0,human_confirmed=True)
        stopped=runtime.stop();self.assertEqual(stopped['phase'],'stopped');self.assertFalse(stopped['child_alive'])
        self.assertTrue(runtime._auth_cleanup['operation_finished']);self.assertTrue(runtime._auth_cleanup['owned_child_cleanup_confirmed'])
    def test_unconfigured_release_preserves_legacy_launch_and_has_no_auth_channel(self):
        release,record,digest,runtime,state,config=self.build(None)
        self.assertNotIn('bundle/canvas-public-client.json',record['files_sha256']);self.assertIsNone(_release_canvas_client(release,digest))
        runtime.start();self.assertIsNone(runtime._canvas_channel)
        with self.assertRaises(RuntimeFault):runtime.canvas_auth_request('begin',generation=0,human_confirmed=True)
        self.assertEqual(runtime.stop()['phase'],'stopped')
    def test_public_descriptor_drift_refuses_before_state_and_no_dynamic_path(self):
        release,record,digest,runtime,state,config=self.build()
        path=release/'bundle/canvas-public-client.json';path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(RuntimeFault):runtime.start()
        self.assertFalse(state.exists());self.assertFalse(config.exists())
    def test_unexpected_service_death_without_ack_keeps_recovery_uncertain(self):
        release,record,digest,runtime,state,config=self.build();runtime.start()
        runtime._child.kill();runtime._child.wait(timeout=3)
        with self.assertRaises(RuntimeFault):runtime.stop()
        self.assertEqual(runtime.status()['phase'],'cleanup-uncertain');self.assertTrue(runtime._journal_active)
        with self.assertRaises(RuntimeFault):runtime.start()
    def test_closed_launcher_tail_and_publisher_type_never_request_user_setup(self):
        self.assertEqual(owned_start_arguments(['tool','state'],False),[])
        self.assertEqual(owned_start_arguments(['tool','state','--owned-readiness'],False),['--owned-readiness'])
        self.assertEqual(owned_start_arguments(['tool','state','--owned-readiness','--owned-auth-fd','3'],True),['--owned-readiness','--owned-auth-fd','3'])
        for value,enabled in [(['tool','state','--owned-readiness','--owned-auth-fd','3'],False),(['tool','state','--owned-readiness','--owned-auth-fd','03'],True),(['tool','state','--owned-readiness','--owned-auth-fd','2'],True),(['tool','state','--url','https://evil.example'],True)]:
            with self.assertRaises(ValueError):owned_start_arguments(value,enabled)
        output=self.root/'invalid'
        with self.assertRaises(RuntimeFault):build_source_release(output,self.root/'config',CLIENT.origin,canvas_client={'client_id':'user-paste'})
        self.assertFalse(output.exists())

if __name__=='__main__':unittest.main()
