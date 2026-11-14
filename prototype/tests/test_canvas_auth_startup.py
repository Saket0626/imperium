"""Actual service-main inherited auth startup with synthetic config, no OAuth."""
import array
from contextlib import closing
from http.client import HTTPConnection
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from imperium.native_web import (CanvasAuthControlClient,CanvasControlFault,PairedApplication,
    _control_receive,_control_send,_read_auth_initialization,messages_auth_initialization,owned_start_arguments)
from imperium.canvas_connection_setup import (CanvasProtectedRefresh, CanvasPublicClient,
    INSTRUCTOR_DISCOVERY_SCOPES)
from imperium.runtime import RuntimeFault
from tools.owned_runtime import _prove_ready

CLIENT=CanvasPublicClient('https://school.example.test','1234','https://publisher.example.test/oauth/canvas',('url:GET|/api/v1/courses',))
INSTRUCTOR_CLIENT = CanvasPublicClient(
    CLIENT.origin, CLIENT.client_id, CLIENT.callback, tuple(sorted(INSTRUCTOR_DISCOVERY_SCOPES)),
)
EPOCH='a'*32
ROOT=Path(__file__).resolve().parents[1]
def initialization(publisher=CLIENT, **updates):
    value=dict(profile='canvas-auth-channel-init-v1',epoch=EPOCH,client=dict(origin=publisher.origin,client_id=publisher.client_id,callback=publisher.callback,scopes=list(publisher.scopes)))
    value.update(updates);return value

class StartupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.processes=[];self.sockets=[];self.clients=[]
    def tearDown(self):
        for client in self.clients:client.close()
        for p in self.processes:
            if p.poll() is None:p.kill()
            try:p.communicate(timeout=3)
            except ValueError:p.wait(timeout=3)
            for pipe in (p.stdin,p.stdout,p.stderr):
                if pipe is not None and not pipe.closed:pipe.close()
        for sock in self.sockets:sock.close()
    def pair(self):
        pair=socket.socketpair();self.sockets.extend(pair);return pair
    def spawn(self,fd,readiness=True, *, storage_fd=None, protected_enabled=False):
        state=self.root/'state';config=self.root/'config'
        script='import sys;sys.path.insert(0,'+repr(str(ROOT))+');from imperium.native_web import main;from imperium.canvas_connection_setup import CanvasPublicClient;c=CanvasPublicClient('+repr(CLIENT.origin)+',"1234",'+repr(CLIENT.callback)+','+repr(CLIENT.scopes)+');raise SystemExit(main(publisher_client=c,protected_enabled='+repr(protected_enabled)+'))'
        args=[sys.executable,'-I','-S','-B','-c',script,'--state',str(state),'--extension-id','b'*32,'--config-directory',str(config),'--source-origin',CLIENT.origin,'--owned-auth-fd',str(fd)]
        if readiness:args.append('--owned-readiness')
        if storage_fd is not None:
            args.extend(('--owned-storage-fd', str(storage_fd)))
        descriptors = tuple({fd, storage_fd} - {None})
        p=subprocess.Popen(args,pass_fds=descriptors,close_fds=True,cwd='/',env={},stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.processes.append(p);return p,state,config
    def test_initialization_is_exact_bounded_and_has_no_secret_config_fields(self):
        a,b=self.pair();_control_send(b,threading.Event(),initialization());epoch,client=_read_auth_initialization(a)
        self.assertEqual((epoch,client),(EPOCH,CLIENT));self.assertFalse(a.get_inheritable())
        for value in (initialization(profile='wrong'),initialization(epoch='A'*32),initialization(extra=True),initialization(client=dict(origin=CLIENT.origin,client_id='1234',callback=CLIENT.callback,scopes=list(CLIENT.scopes),client_secret='NO_SECRET'))):
            a,b=self.pair();_control_send(b,threading.Event(),value)
            with self.assertRaises(CanvasControlFault) as caught:_read_auth_initialization(a)
            self.assertNotIn('NO_SECRET',str(caught.exception));self.assertIsNone(caught.exception.__context__)
    def test_gmail_only_initialization_requires_exact_pinned_public_client(self):
        pinned = 'approved.apps.googleusercontent.com'
        packet = dict(profile='gmail-auth-channel-init-v1', epoch=EPOCH, gmail_client_id=pinned)
        left, right = self.pair()
        _control_send(right, threading.Event(), packet)
        self.assertEqual(_read_auth_initialization(left, gmail_only_client_id=pinned), (EPOCH, None))
        for bad in (dict(packet, gmail_client_id='other.apps.googleusercontent.com'),
                    dict(packet, client_secret='unexpected'), initialization()):
            left, right = self.pair()
            _control_send(right, threading.Event(), bad)
            with self.assertRaises(CanvasControlFault):
                _read_auth_initialization(left, gmail_only_client_id=pinned)

    def test_real_main_preserves_readiness_and_serves_owned_auth_without_provider_io(self):
        a,b=self.pair();p,state,config=self.spawn(b.fileno());b.close()
        _control_send(a,threading.Event(),initialization());p.stdin.write(b'L'*32);p.stdin.close();p.stdin=None
        self.assertTrue(select.select([p.stdout],[],[],6)[0]);url=p.stdout.readline().decode().strip()
        self.assertRegex(url,r'^http://127\.0\.0\.1:[0-9]+/$')
        port=int(url.rsplit(':',1)[1].rstrip('/'));_prove_ready(port,b'L'*32,threading.Event(),time.monotonic()+3)
        client=CanvasAuthControlClient(a,EPOCH,CLIENT);self.clients.append(client)
        self.assertEqual(client.request('status')['phase'],'disconnected')
        start=client.request('begin',generation=0,human_confirmed=True);self.assertIn(CLIENT.origin+'/login/oauth2/auth?',start['authorization_url'])
        status=client.request('status');self.assertFalse(status['account_read']);self.assertFalse(status['processing']);self.assertIsNone(status['user_id'])
        ack=client.request('quiesce');self.assertTrue(ack['auth_closed']);self.assertTrue(ack['owned_child_cleanup_confirmed']);self.assertTrue(ack['operation_finished'])
        self.assertIsNone(p.poll());p.send_signal(signal.SIGTERM);stdout,stderr=p.communicate(timeout=5)
        self.assertEqual((p.returncode,stdout,stderr),(0,b'',b''));self.assertFalse((config/'connection.json').exists())
        self.assertTrue(state.exists())
    def test_protected_launch_requires_explicit_opt_in_and_distinct_fds(self):
        argv = ['tool', 'state', '--owned-readiness', '--owned-auth-fd', '3', '--owned-storage-fd', '4']
        self.assertEqual(owned_start_arguments(argv, True, protected_enabled=True), argv[2:])
        for args, enabled in ((argv, False), (argv[:-1] + ['3'], True)):
            with self.assertRaises(ValueError):
                owned_start_arguments(args, True, protected_enabled=enabled)
        left, right = self.pair()
        p, state, config = self.spawn(right.fileno(), storage_fd=right.fileno(), protected_enabled=True)
        right.close()
        output, _ = p.communicate(input=b'L'*32, timeout=5)
        self.assertEqual((p.returncode, output), (1, b''))
        self.assertFalse(state.exists())
        self.assertFalse(config.exists())

    def test_protected_launch_adopts_inherited_receiver_for_exact_forget(self):
        left, right = self.pair()
        owner, receiver = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sockets.extend((owner, receiver))
        p, _, _ = self.spawn(right.fileno(), storage_fd=receiver.fileno(), protected_enabled=True)
        right.close()
        receiver.close()
        stop = threading.Event()
        _control_send(left, stop, initialization())
        p.stdin.write(b'L'*32)
        p.stdin.close()
        p.stdin = None
        self.assertTrue(select.select([p.stdout], [], [], 6)[0])
        self.assertRegex(p.stdout.readline().decode(), r'^http://127\.0\.0\.1:[0-9]+/')
        client = CanvasAuthControlClient(left, EPOCH, CLIENT)
        self.clients.append(client)
        item, peer = self.pair()
        peer.setblocking(False)
        ticket = 'c'*32
        locator = CanvasProtectedRefresh.item_locator(CLIENT, '42')
        approval = dict(profile='canvas-protected-lease-v1', epoch=ticket, locator=locator,
                        intent='forget-refresh', generation=0)
        owner.sendmsg([json.dumps(approval).encode('ascii')],
                      [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array('i', [item.fileno()]))])
        item.close()
        with ThreadPoolExecutor(max_workers=1) as worker:
            future = worker.submit(client.request, 'forget-refresh', timeout=4,
                                   generation=0, user_id='42', human_confirmed=True, lease_ticket=ticket)
            request = _control_receive(peer, stop, time.monotonic() + 2)
            self.assertEqual((request['locator'], request['op']), (locator, 'read'))
            _control_send(peer, stop, dict(profile='canvas-protected-item-reply-v1',
                                          epoch=ticket, id=request['id'], status='absent', data=None))
            self.assertEqual(future.result(timeout=4), dict(profile='canvas-protected-forgotten-v1',
                                                          generation=0, user_id='42'))
        peer.settimeout(1)
        self.assertEqual(peer.recv(1), b'')
        self.assertTrue(client.request('quiesce')['operation_finished'])
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.communicate(timeout=5), (b'', b''))
        self.assertEqual(p.returncode, 0)

    def test_bad_initialization_refuses_before_state_and_publication(self):
        a,b=self.pair();p,state,config=self.spawn(b.fileno());b.close()
        _control_send(a,threading.Event(),initialization(profile='wrong'))
        stdout,stderr=p.communicate(input=b'L'*32,timeout=5)
        self.assertEqual((p.returncode,stdout),(1,b''));self.assertEqual(stderr,b'Imperium paired startup unavailable.\n')
        self.assertFalse(state.exists());self.assertFalse(config.exists())
    def test_descriptor_mode_requires_owned_readiness_before_state(self):
        a,b=self.pair();p,state,config=self.spawn(b.fileno(),readiness=False);b.close()
        stdout,stderr=p.communicate(input=b'',timeout=5)
        self.assertEqual((p.returncode,stdout),(1,b''));self.assertFalse(state.exists());self.assertFalse(config.exists())
    def test_missing_initialization_is_bounded_before_state_creation(self):
        a,b=self.pair();p,state,config=self.spawn(b.fileno());b.close()
        stdout,stderr=p.communicate(input=b'L'*32,timeout=5)
        self.assertEqual((p.returncode,stdout),(1,b''));self.assertFalse(state.exists());self.assertFalse(config.exists())
    def test_late_constructor_failure_closes_adopted_channel_and_publication(self):
        a,b=self.pair();state=self.root/'state';config=self.root/'config'
        with patch('imperium.native_web.PublishedConfiguration.publish',side_effect=RuntimeError('synthetic-publish')):
            with self.assertRaises(RuntimeError):PairedApplication(str(state),0,'b'*32,str(config),auth_socket=a,auth_epoch=EPOCH,canvas_client=CLIENT)
        self.assertEqual(a.fileno(),-1);b.settimeout(1);self.assertEqual(b.recv(1),b'')
        self.assertFalse((config/'connection.json').exists())
    def test_unreviewed_initializer_cannot_replace_compiled_publisher(self):
        a,b=self.pair();p,state,config=self.spawn(b.fileno());b.close()
        value=initialization();value['client']['client_id']='9999'
        _control_send(a,threading.Event(),value);stdout,stderr=p.communicate(input=b'L'*32,timeout=5)
        self.assertEqual((p.returncode,stdout),(1,b''));self.assertFalse(state.exists());self.assertFalse(config.exists())
    def test_messages_origin_checker_requires_and_reaches_the_owned_controller(self):
        a, _ = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        token = 'f' * 32
        checker = lambda value: value == token
        with self.assertRaisesRegex(RuntimeFault, 'native-auth-configuration'):
            PairedApplication(str(state), 0, 'b'*32, str(config), messages_origin_current=checker)
        self.assertFalse(state.exists())
        self.assertFalse(config.exists())
        app = PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                                canvas_client=CLIENT, messages_origin_current=checker)
        self.addCleanup(app.close)
        self.assertNotIn('messages-professor', app.server.native_setup_accounts)
        self.assertTrue(app.auth_control._professor_origin_current({'messages_origin': token}))
        self.assertFalse(app.auth_control._professor_origin_current({'messages_origin': '0'*32}))

    def test_messages_review_capability_requires_a_configured_claim_provider(self):
        a, _ = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        with self.assertRaisesRegex(RuntimeFault, 'native-auth-configuration'):
            PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                              canvas_client=CLIENT, messages_professor_claim=lambda: None)
        app = PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                                canvas_client=CLIENT, messages_origin_current=lambda _: False,
                                messages_professor_claim=lambda: None)
        self.addCleanup(app.close)
        self.assertIn('messages-professor', app.server.native_setup_accounts)
        self.assertNotIn('messages-route', app.server.native_setup_accounts)

    def test_messages_route_management_is_advertised_only_for_owned_route_callbacks(self):
        a, b = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        callbacks = (lambda: {'phase': 'opted-out'}, lambda **_: False, lambda **_: False)
        with self.assertRaisesRegex(RuntimeFault, 'native-auth-configuration'):
            PairedApplication(str(state), 0, 'b'*32, str(config), messages_route_control=callbacks)
        app = PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                                messages_route_control=callbacks)
        self.addCleanup(app.close)
        self.assertIn('messages-route', app.server.native_setup_accounts)
        self.assertNotIn('messages-professor', app.server.native_setup_accounts)
        self.assertNotIn('canvas', app.server.native_setup_accounts)
        channel = CanvasAuthControlClient(b, EPOCH, None, gmail_only=True)
        self.addCleanup(channel.close)
        self.assertEqual(channel.request('messages-route-status'), {'phase': 'opted-out'})

    def test_owned_messages_startup_binds_route_and_workspace(self):
        from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute

        a, b = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        state.mkdir(mode=0o700)
        route = MessagesRoute('assistant', 'thread', 'participant')
        foreign = MessagesRoute('assistant', 'other-thread', 'participant')
        event = MessagesEvent(route, 'request', 'Email my professor.')
        calendar = MessagesEvent(route, 'calendar', 'Show my Google Calendar tomorrow.')
        replies = []

        def submit(_route, _grant, _identifier, value, authorize):
            if not authorize():
                return False
            replies.append(value)
            return True
        worker = MessagesConversation(
            state / 'messages.sqlite', route, None,
            verify={'verified': event, 'calendar': calendar}.get, authorized=lambda _: 'grant',
            submit=submit,
        )
        for workspace, expected, extras in (
                (state, foreign, {}), (self.root / 'other', route, {}),
                (state, route, {'messages_route_control': (lambda: None,) * 3})):
            with self.assertRaisesRegex(RuntimeFault, 'native-auth-configuration'):
                PairedApplication(str(workspace), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                                  messages_conversation=worker, messages_route=expected, **extras)
            self.assertFalse(config.exists())
            self.assertNotEqual(a.fileno(), -1)

        app = PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                                messages_conversation=worker, messages_route=route)
        self.addCleanup(app.close)
        self.assertEqual(app.server.native_setup_accounts, ('messages-route',))
        self.assertEqual(app.receive_voice('unconfigured'), 'refused')
        channel = CanvasAuthControlClient(b, EPOCH, None, gmail_only=True)
        self.addCleanup(channel.close)
        self.assertEqual(worker.receive(event), 'refused')
        self.assertEqual(worker.receive('verified'), 'accepted')
        self.assertEqual(worker.receive('calendar'), 'accepted')
        self.assertEqual(replies, [
            'Professor email review is unavailable in this VANCE setup.',
            'Google Calendar review is unavailable in this VANCE setup.',
        ])
        self.assertIsNone(worker.claim_pending_professor_review())
        self.assertEqual(worker.pending_calendar_request(), {'status': 'unavailable'})
        self.assertEqual(channel.request('messages-route-status'), {'phase': 'enabled'})
        with self.assertRaises(CanvasControlFault):
            channel.request('messages-professor-claim', human_confirmed=True)
        self.assertEqual(channel.request('messages-route-pause', human_confirmed=True), {'phase': 'opted-out'})
        self.assertEqual(worker.receive('verified'), 'refused')

    def test_owned_messages_pause_is_bound_to_its_route_across_launches(self):
        from imperium.messages_conversation import MessagesConversation, MessagesRoute

        state, config = self.root / 'shared-state', self.root / 'shared-config'
        first = MessagesRoute('assistant', 'thread-a', 'participant')
        second = MessagesRoute('assistant', 'thread-b', 'participant')
        grant = 'original-grant'

        first_ticket = None
        for route, phase in ((first, 'enabled'), (second, 'enabled'),
                             (first, 'opted-out'), (second, 'opted-out'), (first, 'opted-out')):
            if route == first and phase == 'opted-out':
                grant = 'fresh-grant'
            with self.subTest(route=route, phase=phase):
                owner, child = self.pair()

                def factory(workspace, runtime):
                    return MessagesConversation(
                        workspace / 'messages.sqlite', route, runtime, verify=lambda _: None,
                        authorized=lambda _: grant, submit=lambda *_: False,
                    )

                app = PairedApplication(
                    str(state), 0, 'b' * 32, str(config), auth_socket=child, auth_epoch=EPOCH,
                    messages_factory=factory, messages_route=route,
                )
                self.addCleanup(app.close)
                channel = CanvasAuthControlClient(owner, EPOCH, None, gmail_only=True)
                self.addCleanup(channel.close)
                status = channel.request('messages-route-status')
                self.assertEqual(status['phase'], phase)
                if phase == 'enabled':
                    self.assertEqual(channel.request('messages-route-pause', human_confirmed=True),
                                     {'phase': 'opted-out'})
                elif route == first and first_ticket is None:
                    first_ticket = status['resume_ticket']
                elif route == second:
                    second_ticket = status['resume_ticket']
                    self.assertNotEqual(first_ticket, second_ticket)
                    self.assertEqual(channel.request('messages-route-resume', human_confirmed=True,
                                                     resume_ticket=first_ticket), status)
                    self.assertEqual(channel.request('messages-route-resume', human_confirmed=True,
                                                     resume_ticket=second_ticket), {'phase': 'enabled'})
                else:
                    self.assertEqual(channel.request('messages-route-resume', human_confirmed=True,
                                                     resume_ticket=second_ticket), status)
                    self.assertEqual(channel.request('messages-route-resume', human_confirmed=True,
                                                     resume_ticket=first_ticket), {'phase': 'enabled'})
                channel.close()
                app.close()
                self.assertFalse((config / 'connection.json').exists())

    def test_owned_messages_resume_requires_a_fresh_review_after_grant_replacement(self):
        from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute

        owner, child = self.pair()
        route = MessagesRoute('assistant', 'thread', 'participant')
        grant = 'original'
        workers = []
        submissions = []
        events = {
            'stop': MessagesEvent(route, 'stop', 'STOP', 'replacement'),
            'ordinary': MessagesEvent(route, 'ordinary', 'Show my Google Calendar', 'replacement'),
        }

        def factory(workspace, runtime):
            worker = MessagesConversation(
                workspace / 'messages.sqlite', route, runtime, verify=events.get,
                authorized=lambda _: grant, submit=lambda *args: submissions.append(args),
            )
            workers.append(worker)
            return worker

        app = PairedApplication(
            str(self.root / 'state'), 0, 'b' * 32, str(self.root / 'config'),
            auth_socket=child, auth_epoch=EPOCH, messages_factory=factory, messages_route=route,
        )
        self.addCleanup(app.close)
        channel = CanvasAuthControlClient(owner, EPOCH, None, gmail_only=True)
        self.addCleanup(channel.close)
        from types import SimpleNamespace
        from evidence.run_gmail_label_native_review import NativeExchange, apply_control, event, packet

        binary = self.root / 'messages-resume-probe'
        frameworks = ('Cocoa', 'WebKit', 'AuthenticationServices', 'Security', 'LocalAuthentication')
        subprocess.run([
            '/usr/bin/clang', '-fobjc-arc', '-fblocks', '-Werror', '-DREVIEW_SHA="synthetic"',
            '-DBOOT_SHA="synthetic"', '-DCOMPLETE_SHA="synthetic"', '-I', str(ROOT / 'native_app'),
            *(item for framework in frameworks for item in ('-framework', framework)),
            str(ROOT / 'evidence' / 'CanvasAssignmentLifecycleNativeProbe.m'), '-o', str(binary),
        ], timeout=25, check=True)
        with subprocess.Popen([str(binary), 'exchange'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as child:
            exchange = NativeExchange(child)
            fixture = SimpleNamespace(channel=channel)

            def step(**fields):
                rows, failed = exchange.step(**fields)
                self.assertFalse(failed, rows)
                return rows

            def begin_route_action(action):
                rows = step(body={'messages_route': action}, syntheticRuntime=True)
                request, = event(rows, 'control')
                self.assertEqual(request['op'], 'context')
                context = packet('context', dict(profile='owned-gmail-auth-context-v1',
                                                 owner_generation=7), request['id'])
                context['owner_generation'] = None
                return step(packet=context)

            def open_review():
                review = apply_control(begin_route_action('manage'), fixture, 'messages-route-status')
                self.assertEqual(len(event(step(packet=review), 'sheet')), 1)
                return review['result']['resume_ticket']

            pause = apply_control(begin_route_action('pause'), fixture, 'messages-route-pause')
            self.assertEqual(event(step(packet=pause), 'page')[0]['result'],
                             {'phase': 'opted-out', 'can_resume': False})
            app.close()
            channel.close()
            restarted_owner, restarted_child = self.pair()
            restarted = PairedApplication(
                str(self.root / 'state'), 0, 'b' * 32, str(self.root / 'config'),
                auth_socket=restarted_child, auth_epoch=EPOCH, messages_factory=factory, messages_route=route,
            )
            self.addCleanup(restarted.close)
            fixture.channel = channel = CanvasAuthControlClient(restarted_owner, EPOCH, None, gmail_only=True)
            self.addCleanup(channel.close)
            self.assertEqual(channel.request('messages-route-status'), {'phase': 'opted-out'})
            grant = 'reviewed'
            reviewed = open_review()
            declined = step(response=1)
            self.assertEqual(event(declined, 'control'), [])
            self.assertEqual(event(declined, 'page')[0]['result'], {'phase': 'opted-out', 'can_resume': True})
            self.assertEqual(channel.request('messages-route-status')['resume_ticket'], reviewed)
            self.assertEqual(open_review(), reviewed)
            grant = 'replacement'
            response = apply_control(step(response=2), fixture, 'messages-route-resume')
            self.assertEqual(response['result']['phase'], 'opted-out')
            self.assertNotEqual(response['result']['resume_ticket'], reviewed)
            refused = step(packet=response)
            self.assertEqual(event(refused, 'control'), [])
            self.assertEqual(event(refused, 'page')[0]['result'],
                             {'phase': 'opted-out', 'can_resume': True, 'resume_refused': True})
            self.assertEqual(open_review(), response['result']['resume_ticket'])
            response = apply_control(step(response=2), fixture, 'messages-route-resume')
            self.assertEqual(event(step(packet=response), 'page')[0]['result'],
                             {'phase': 'enabled', 'can_resume': False})
            self.assertEqual(workers[-1].receive_from_transport('stop').disposition, 'opted-out')
            restarted.close()
            channel.close()
            final_owner, final_child = self.pair()
            final = PairedApplication(
                str(self.root / 'state'), 0, 'b' * 32, str(self.root / 'config'),
                auth_socket=final_child, auth_epoch=EPOCH, messages_factory=factory, messages_route=route,
            )
            self.addCleanup(final.close)
            fixture.channel = CanvasAuthControlClient(final_owner, EPOCH, None, gmail_only=True)
            self.addCleanup(fixture.channel.close)
            status = apply_control(begin_route_action('status'), fixture, 'messages-route-status')
            self.assertEqual(event(step(packet=status), 'page')[0]['result'],
                             {'phase': 'opted-out', 'can_resume': False})
            self.assertEqual(workers[-1].receive_from_transport('ordinary').disposition, 'refused')
            self.assertEqual(submissions, [])
            child.stdin.close()
            self.assertEqual(child.wait(timeout=5), 0)

    def test_owned_messages_voice_handoff_renders_only_current_scoped_task(self):
        from dataclasses import replace
        from datetime import datetime, timedelta, timezone
        from io import BytesIO
        import wave
        from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute
        from imperium.speech_session import SpeechSession
        from imperium.voice_calls import MessagesVoiceConfig, VoiceEvent, VoiceGrant, VoiceMedia, VoiceRoute

        a, native_auth = self.pair()
        reopened_auth, _ = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        source = MessagesRoute('assistant', 'thread', 'participant')
        destination = VoiceRoute('voice-account', 'caller', 'personal')
        now = datetime.now(timezone.utc)
        clock = [now]
        start = int(now.timestamp())
        messages_events = {'request': MessagesEvent(source, 'request', 'Show my Google Calendar on 2030-12-03')}
        voice_events = {
            'start': VoiceEvent(destination.account, destination.caller, 'call', 'start', 0, start),
            'turn': VoiceEvent(destination.account, destination.caller, 'call', 'turn', 1, start,
                               'Resume my Messages Calendar request'),
        }
        consent = ['handoff']
        messages = []
        submissions = []

        def factory(workspace, runtime):
            worker = MessagesConversation(
                workspace / 'messages.sqlite', source, runtime, verify=messages_events.get,
                authorized=lambda route: 'messages-grant' if route == source else None,
                submit=lambda _route, _grant, _id, _text, authorize: authorize(),
                context_scope=('personal', None))
            messages.append(worker)
            return worker

        def submit(media, clip, current):
            if media.sequence == 2:
                self.assertTrue(app.revoke_voice_handoff(human_confirmed=True))
            if not current():
                return False
            submissions.append((media, clip))
            return True

        grant = VoiceGrant(destination, 'call-grant', now + timedelta(minutes=5))
        voice = MessagesVoiceConfig(
            route=destination, verify=voice_events.get,
            authorize_call=lambda account, caller, call, started: grant
            if (account, caller, call, started) == (destination.account, destination.caller, 'call', start) else None,
            authorize_handoff=lambda route, target: consent[0]
            if consent and (route, target) == (source, destination) else None,
            fallback=lambda *_: 'No pending review.', submit=submit, stop_through=lambda _: True, clock=lambda: clock[0])
        with self.assertRaisesRegex(RuntimeFault, 'native-auth-configuration'):
            PairedApplication(str(state), 0, 'b'*32, str(config), voice_handoff=voice)
        self.assertFalse(config.exists())
        state.mkdir(mode=0o700)
        mismatched = MessagesConversation(
            state / 'wrong-profile.sqlite', source, None, verify=messages_events.get,
            authorized=lambda _: 'messages-grant', submit=lambda *_: False, context_scope=('work', 'firm'))
        self.addCleanup(mismatched.close)
        with self.assertRaisesRegex(RuntimeFault, 'native-auth-configuration'):
            PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                              messages_conversation=mismatched, messages_route=source, voice_handoff=voice)
        self.assertFalse(config.exists())
        self.assertFalse((state / 'messages-voice.sqlite').exists())
        app = PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                                messages_factory=factory, messages_route=source, voice_handoff=voice,
                                calendar_client_id='calendar-test.apps.googleusercontent.com')
        self.addCleanup(app.close)
        self.assertIn('messages-voice', app.server.native_setup_accounts)
        self.assertIsNone(app._voice_consent.authorized(source, destination))
        expires = now + timedelta(minutes=2)
        channel = CanvasAuthControlClient(native_auth, EPOCH, None, gmail_only=True)
        self.addCleanup(channel.close)
        self.assertEqual(channel.request('messages-voice-status'), {'phase': 'disabled'})
        wire = channel.request('messages-voice-review', expires=int(expires.timestamp()))
        self.assertEqual((wire['assistant'], wire['conversation'], wire['participant']),
                         (source.assistant, source.conversation, source.participant))
        with self.assertRaises(CanvasControlFault):
            channel.request('messages-voice-approve', token='0'*32, human_confirmed=True)
        self.assertEqual(channel.request('messages-voice-status'), {'phase': 'disabled'})
        self.assertEqual(channel.request('messages-voice-approve', token=wire['token'], human_confirmed=True),
                         {'phase': 'enabled', 'expires': int(expires.timestamp())})
        self.assertEqual(channel.request('messages-voice-revoke', human_confirmed=True), {'phase': 'disabled'})
        native_source = ROOT / 'evidence' / 'CanvasAssignmentLifecycleNativeProbe.m'
        if native_source.is_file():
            from types import SimpleNamespace
            from evidence.run_gmail_label_native_review import NativeExchange, apply_control, event, packet
            from tests.test_chat_routing_primary import RoutingBoundaryTests

            renderer = RoutingBoundaryTests().run_script(r"""
 const requests=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage(request){
   requests.push(request);return {phase:"disabled"};
 }}}};
 const setup=await boot(bridge,"messages-voice");
 for (const action of ["status","review","revoke"])
   await setup.get("setup-messages-voice-"+action).listeners.click();
 process.stdout.write(JSON.stringify(requests));
""")
            self.assertEqual(renderer, [{'messages_route': 'voice-' + action}
                                        for action in ('status', 'review', 'revoke')])
            status_body, review_body, revoke_body = renderer
            binary = self.root / 'messages-voice-native-review'
            flags = ['/usr/bin/clang', '-fobjc-arc', '-fblocks', '-Wall', '-Wextra', '-Werror',
                     '-Wno-unused-parameter', '-DREVIEW_SHA="synthetic"', '-DBOOT_SHA="synthetic"',
                     '-DCOMPLETE_SHA="synthetic"', '-I', str(ROOT / 'native_app')]
            for framework in ('Cocoa', 'WebKit', 'AuthenticationServices', 'Security', 'LocalAuthentication'):
                flags += ['-framework', framework]
            subprocess.run([*flags, str(native_source), '-o', str(binary)], timeout=25, check=True)
            for mode in ('canceled', 'revoked', 'provider-changed', 'approved'):
                with self.subTest(native_response=mode), subprocess.Popen(
                        [str(binary), 'exchange'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE) as child:
                    exchange = NativeExchange(child)
                    fixture = SimpleNamespace(channel=channel)

                    def step(**fields):
                        rows, failed = exchange.step(**fields)
                        self.assertFalse(failed, rows)
                        return rows

                    def open_control(body):
                        rows = step(body=body, syntheticRuntime=True)
                        requests = event(rows, 'control')
                        self.assertEqual(len(requests), 1, rows)
                        request = requests[0]
                        self.assertEqual((request['op'], request['fields']), ('context', {}))
                        context = packet('context', dict(profile='owned-gmail-auth-context-v1',
                                                          owner_generation=7), request['id'])
                        context['owner_generation'] = None
                        return step(packet=context)

                    rows = open_control(status_body)
                    reply = apply_control(rows, fixture, 'messages-voice-status')
                    self.assertEqual(event(step(packet=reply), 'page')[0]['result'], {'phase': 'disabled'})
                    rows = open_control(review_body)
                    wire = apply_control(rows, fixture, 'messages-voice-review')
                    review_expiry = wire['result']['expires']
                    self.assertAlmostEqual(review_expiry, time.time() + 86400, delta=10)
                    sheet, = event(step(packet=wire), 'sheet')
                    for identity in ('assistant', 'thread', 'participant', 'voice-account', 'caller', 'personal', 'Expires'):
                        self.assertIn(identity, sheet['details'])
                    if mode == 'canceled':
                        rows = step(response=1)
                        reply = apply_control(rows, fixture, 'messages-voice-approve')
                        self.assertEqual(event(step(packet=reply), 'page')[0]['result'], {'phase': 'canceled'})
                        with self.assertRaises(CanvasControlFault):
                            channel.request('messages-voice-approve', token=wire['result']['token'],
                                            human_confirmed=True)
                    else:
                        if mode == 'revoked':
                            self.assertEqual(channel.request('messages-voice-revoke', human_confirmed=True),
                                             {'phase': 'disabled'})
                        if mode == 'provider-changed':
                            consent[0] = 'replacement-provider-revision'
                        rows = step(response=2)
                        if mode in ('revoked', 'provider-changed'):
                            with self.assertRaises(CanvasControlFault):
                                apply_control(rows, fixture, 'messages-voice-approve')
                            request, = event(rows, 'control')
                            refused = packet(request['op'], None, request['id'])
                            refused.update(ok=False, reason='auth-unavailable')
                            self.assertEqual(event(step(packet=refused), 'page')[0]['result'],
                                             {'phase': 'unavailable'})
                            if mode == 'provider-changed':
                                consent[0] = 'handoff'
                                with self.assertRaises(CanvasControlFault):
                                    channel.request('messages-voice-approve', token=wire['result']['token'],
                                                    human_confirmed=True)
                        else:
                            reply = apply_control(rows, fixture, 'messages-voice-approve')
                            self.assertEqual(event(step(packet=reply), 'page')[0]['result'],
                                             {'phase': 'enabled', 'expires': review_expiry})
                            rows = open_control(revoke_body)
                            reply = apply_control(rows, fixture, 'messages-voice-revoke')
                            self.assertEqual(event(step(packet=reply), 'page')[0]['result'], {'phase': 'disabled'})
                    self.assertEqual(channel.request('messages-voice-status'), {'phase': 'disabled'})
                    child.stdin.close()
                    self.assertEqual(child.wait(timeout=5), 0)
        self.assertEqual(channel.request('messages-voice-revoke', human_confirmed=True), {'phase': 'disabled'})
        review = app.review_voice_handoff(expires)
        self.assertEqual((review.source, review.destination, review.expires_at), (source, destination, expires))
        self.assertFalse(app.approve_voice_handoff(review, human_confirmed=False))
        self.assertFalse(app.approve_voice_handoff(replace(review, expires_at=now), human_confirmed=True))
        self.assertTrue(app.approve_voice_handoff(review, human_confirmed=True))
        self.assertFalse(app.approve_voice_handoff(review, human_confirmed=True))
        app.close()
        app = PairedApplication(str(state), 0, 'b'*32, str(self.root / 'reopened-config'),
                                auth_socket=reopened_auth, auth_epoch=EPOCH, messages_factory=factory,
                                messages_route=source, voice_handoff=voice,
                                calendar_client_id='calendar-test.apps.googleusercontent.com')
        self.addCleanup(app.close)
        self.assertEqual(app._voice_consent.authorized(source, destination), review.token)
        self.assertIsNone(app._voice_consent.authorized(source, replace(destination, caller='other')))
        peer_speech = SpeechSession()
        peer_worker, peer_consent = voice.open(state, source, messages[-1], peer_speech)
        for component in (peer_speech, peer_worker, peer_consent):
            self.addCleanup(component.close)
        stale = peer_consent.review(expires)
        self.assertTrue(app.revoke_voice_handoff(human_confirmed=True))
        self.assertFalse(peer_consent.approve(stale, human_confirmed=True))
        self.assertIsNone(peer_consent.authorized(source, destination))
        self.assertTrue(app.approve_voice_handoff(app.review_voice_handoff(expires), human_confirmed=True))
        consent[0] = 'changed-provider-revision'
        self.assertIsNone(app._voice_consent.authorized(source, destination))
        consent[0] = 'handoff'
        clock[0] = expires
        self.assertIsNone(app._voice_consent.authorized(source, destination))
        fresh = app.review_voice_handoff(expires + timedelta(minutes=1))
        self.assertTrue(app.approve_voice_handoff(fresh, human_confirmed=True))
        self.assertEqual(messages[-1].receive('request'), 'accepted')
        self.assertEqual(app.receive_voice('start'), 'admitted')
        self.assertEqual(app.receive_voice('turn'), 'handled')
        media, clip = submissions[0]
        self.assertEqual(media, VoiceMedia(destination, 'call', start, 1))
        self.assertEqual((clip.mime_type, clip.voice), ('audio/wav', 'Samantha'))
        with wave.open(BytesIO(clip.data), 'rb') as audio:
            self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate()), (1, 2, 22050))
            self.assertGreater(audio.getnframes(), 0)
        voice_events['turn'] = replace(voice_events['turn'], sequence=2)
        self.assertEqual(app.receive_voice('turn'), 'refused')
        self.assertEqual(len(submissions), 1)
        self.assertIsNone(app._voice_consent.authorized(source, destination))
        app.close()
        self.assertEqual(app.receive_voice('turn'), 'refused')
        self.assertEqual(messages[-1].receive('request'), 'refused')

    def test_owned_messages_professor_review_uses_the_same_worker(self):
        from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute

        a, b = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        state.mkdir(mode=0o700)
        route = MessagesRoute('assistant', 'thread', 'participant')
        event = MessagesEvent(route, 'request', 'Email my professor.')
        worker = MessagesConversation(
            state / 'messages.sqlite', route, None,
            verify={'verified': event}.get, authorized=lambda _: 'grant',
            submit=lambda _route, _grant, _identifier, _text, authorize: authorize(),
        )
        app = PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                                canvas_client=INSTRUCTOR_CLIENT, gmail_client_id='synthetic-client.apps.googleusercontent.com',
                                messages_conversation=worker, messages_route=route)
        self.addCleanup(app.close)
        self.assertIn('messages-professor', app.server.native_setup_accounts)
        channel = CanvasAuthControlClient(b, EPOCH, INSTRUCTOR_CLIENT)
        self.addCleanup(channel.close)
        self.assertEqual(worker.receive('verified'), 'accepted')
        self.assertEqual(channel.request('messages-professor-claim', human_confirmed=True),
                         {'status': 'canvas-connection-required'})
        with patch.object(app.auth_control._auth, 'snapshot', return_value={'phase': 'connected'}):
            claim = channel.request('messages-professor-claim', human_confirmed=True)
        self.assertEqual(claim['text'], event.text)
        origin = claim['messages_origin']
        self.assertTrue(worker.professor_origin_current(origin))
        self.assertEqual(channel.request('messages-professor-release', messages_origin='f' * 32),
                         {'released': False})
        self.assertTrue(worker.professor_origin_current(origin))
        self.assertEqual(channel.request('messages-professor-release', messages_origin=origin),
                         {'released': True})
        self.assertFalse(worker.professor_origin_current(origin))
        with patch.object(app.auth_control._auth, 'snapshot', return_value={'phase': 'connected'}):
            reopened = channel.request('messages-professor-claim', human_confirmed=True)
        self.assertEqual(reopened['text'], event.text)
        self.assertNotEqual(reopened['messages_origin'], origin)
        self.assertTrue(worker.professor_origin_current(reopened['messages_origin']))
        app.close()
        self.assertFalse(worker.professor_origin_current(reopened['messages_origin']))
        self.assertFalse(worker.professor_origin_current(origin))
        self.assertEqual(worker.publish_professor_outcome(origin, 'gmail-accepted'), 'refused')

        other_route = MessagesRoute(route.assistant, 'replacement-thread', route.participant)
        candidate = MessagesEvent(other_route, event.identifier, event.text)
        replacement = MessagesConversation(
            state / 'messages.sqlite', other_route, None,
            verify={'verified': candidate}.get, authorized=lambda _: 'grant',
            submit=lambda _route, _grant, _identifier, _text, authorize: authorize(),
        )
        self.addCleanup(replacement.close)
        self.assertEqual(replacement.receive('verified'), 'accepted')
        fresh = replacement.claim_pending_professor_review()
        self.assertEqual(fresh.event, candidate)
        self.assertFalse(replacement.professor_origin_current(origin))
        self.assertTrue(fresh.source_current())
        self.assertFalse(worker.professor_origin_current(origin))

        self.assertEqual(worker.receive('verified'), 'refused')
        self.assertFalse(worker.bound_to(route, state))

    def test_owned_messages_pilot_launches_only_after_exact_route_initialization(self):
        from imperium.messages_conversation import MessagesRoute, messages_route_digest

        route = MessagesRoute('synthetic-assistant', 'synthetic-thread', 'synthetic-participant')
        gmail = "synthetic-gmail.apps.googleusercontent.com"
        workspace = dict(profile='workspace-desktop-publisher-v1',
                         client_id='workspace-test.apps.googleusercontent.com', purposes=['gmail-send'])
        import hashlib
        catalog_file = self.root / 'canvas-catalog.json'
        catalog_bytes = json.dumps(dict(profile='canvas-institution-catalog-v1', institutions=[
            dict(key='chosen-school', label='Chosen School', publisher=dict(
                initialization()['client'], scopes=sorted(INSTRUCTOR_DISCOVERY_SCOPES))),
            dict(key='second-school', label='Second School', publisher=dict(
                initialization()['client'], origin='https://second.example.test')),
        ])).encode()
        catalog_file.write_bytes(catalog_bytes)
        catalog_config = str(catalog_file), hashlib.sha256(catalog_bytes).hexdigest()
        script = f"""
import sys
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, {str(ROOT)!r})
from imperium.messages_conversation import (
    MessagesConversation, MessagesDelivery, MessagesEvent, MessagesRoute,
    MessagesIngressProof, MessagesOutboundRoute, messages_ingress_verifier, messages_outbound_submitter,
)
from imperium.native_web import main
from imperium.canvas_connection_setup import CanvasPublicClient
from imperium.canvas_read import CanvasReadClient
from imperium.canvas_read_process import CanvasTokenProcessTransport
route = MessagesRoute({route.assistant!r}, {route.conversation!r}, {route.participant!r})
proof = object()
inbound = MessagesEvent(route, 'professor-request', 'Email my professor.', grant='synthetic-grant')
stale_proof = object()
stale = MessagesEvent(route, 'retired-request', 'Email my professor.', grant='retired-grant')
queued_proof = object()
queued = MessagesEvent(route, 'queued-request', 'Hello', grant='synthetic-grant')
verified_events = {{
    key: MessagesIngressProof(event.route, event.identifier, 'incoming', 'iMessage', True,
                              event.grant, lambda event=event: event.text)
    for key, event in ((proof, inbound), (stale_proof, stale), (queued_proof, queued))
}}
unexpected_reads = []
def refused_body():
    unexpected_reads.append(True)
    return 'STOP'

rejected = {{}}
for identifier, candidate, direction, transport, one_to_one in (
    ('outgoing', route, 'outgoing', 'iMessage', True),
    ('sms', route, 'incoming', 'SMS', True),
    ('group', route, 'incoming', 'iMessage', False),
    ('unknown', route, 'incoming', None, True),
    ('truthy', route, 'incoming', 'iMessage', 1),
    ('wrong', MessagesRoute(route.assistant, 'other-thread', route.participant), 'incoming', 'iMessage', True),
):
    key = object()
    rejected[key] = MessagesIngressProof(candidate, identifier, direction, transport, one_to_one,
                                         'synthetic-grant', refused_body)
verified_events.update(rejected)

database = None
outbound_transport = 'iMessage'
outbound_calls = []
carrier_proof = object()
verified_events[carrier_proof] = MessagesIngressProof(
    route, 'carrier-outbound', 'incoming', 'iMessage', True,
    'synthetic-grant', lambda: 'Show my Google Calendar tomorrow')

def factory(state, runtime):
    global database
    database = state / 'messages.sqlite'
    receipts = {{}}

    def prepare(destination, grant):
        assert destination == route and grant == 'synthetic-grant'
        return MessagesOutboundRoute(destination, outbound_transport, True, False, send)

    def send(dispatch, text):
        outbound_calls.append(dispatch)
        assert 'professor email review' in text
        receipts[dispatch] = MessagesDelivery(route, dispatch, 'delivered', transport='iMessage')
        assert worker.reconcile_delivery(dispatch) == 'delivered'
        return True

    worker = MessagesConversation(database, route, runtime,
                                  verify=messages_ingress_verifier(route, verified_events.get, authorized=lambda _: 'synthetic-grant'),
                                  authorized=lambda _: 'synthetic-grant',
                                  submit=messages_outbound_submitter(route, prepare),
                                  verify_delivery=receipts.get)
    return worker

def attach(worker):
    global outbound_transport
    for key in rejected:
        assert worker.receive_from_transport(key).disposition == 'refused'
    assert not unexpected_reads
    with closing(sqlite3.connect(database)) as db:
        assert db.execute('SELECT COUNT(*) FROM messages_receipts').fetchone() == (0,)
    outbound_transport = 'SMS'
    result = worker.receive_from_transport(carrier_proof)
    assert result.disposition == 'refused' and not result.retry_later
    assert not outbound_calls
    with closing(sqlite3.connect(database)) as db:
        assert db.execute('SELECT COUNT(*) FROM messages_delivery').fetchone() == (0,)
    outbound_transport = 'iMessage'
    if options:
        assert worker.receive(inbound) == 'refused'
        refused = worker.receive_from_transport(stale_proof)
        assert refused.disposition == 'refused' and not refused.retry_later
        assert worker.claim_pending_professor_review() is None
        assert worker.receive_from_transport(proof).disposition == 'accepted'
        assert worker.receive_from_transport(proof).disposition == 'duplicate-accepted'
        claim = worker.claim_pending_professor_review()
        assert claim.event == inbound and worker.release_professor_claim(claim.token)
    pending = worker.receive_from_transport(queued_proof)
    assert pending.disposition == 'model-retry' and pending.retry_later
    def detach():
        assert worker.route_status() == {{'phase': 'unavailable'}}
        retry = worker.receive_from_transport(queued_proof)
        assert retry.disposition == 'refused' and not retry.retry_later
        with closing(sqlite3.connect(database)) as db:
            row = db.execute("SELECT disposition FROM messages_receipts WHERE event = ?",
                             (queued.identifier,)).fetchone()
            assert row == ('model-retry',)
        assert worker.receive_from_transport(proof).disposition == 'refused'
        detached.write_text('closed')
    return detach
options = {{}}
if sys.argv[1] in ("combined", "workspace", "combined-courses", "workspace-courses"):
    options = dict(publisher_client=CanvasPublicClient({CLIENT.origin!r}, {CLIENT.client_id!r},
                   {CLIENT.callback!r}, {INSTRUCTOR_CLIENT.scopes!r} if sys.argv[1] in ("combined", "workspace")
                   else {CLIENT.scopes!r}), gmail_client_id={gmail!r})
if sys.argv[1] in ("workspace", "workspace-courses"):
    del options['gmail_client_id']
    options['workspace_publisher'] = {workspace!r}
if sys.argv[1] == "catalog":
    options = dict(canvas_catalog={catalog_config!r}, workspace_publisher={workspace!r})
detached = Path(sys.argv[2])
del sys.argv[1:3]
def exchange(transport, origin, fields, *, cancel, timeout):
    assert origin == {CLIENT.origin!r} and fields['code'] == 'synthetic-code'
    assert fields['grant_type'] == 'authorization_code' and not cancel.is_set()
    return json.dumps(dict(access_token='synthetic-access', refresh_token='synthetic-refresh',
                           expires_in=60, token_type='Bearer', user=dict(id=42))).encode()

def canvas_read(origin, path, token, timeout):
    assert origin == {CLIENT.origin!r} and token == 'synthetic-access'
    rows = {{
        '/api/v1/courses?enrollment_type=student&per_page=100':
            [dict(id=82, name='Accounting', course_code='ACCT 2301')],
        '/api/v1/courses/82?include%5B%5D=syllabus_body':
            dict(id=82, syllabus_body='<p>Contact: instructor@example.test</p>'),
        '/api/v1/courses/82': dict(id=82, name='Accounting'),
        '/api/v1/courses/82/enrollments?type%5B%5D=StudentEnrollment&state%5B%5D=active&user_id=42&per_page=100':
            [dict(id=2, course_id=82, user_id=42, type='StudentEnrollment',
                  enrollment_state='active', course_section_id=3)],
        '/api/v1/courses/82/enrollments?type%5B%5D=TeacherEnrollment&per_page=100':
            [dict(id=1, course_id=82, user_id=8, type='TeacherEnrollment', course_section_id=3)],
        '/api/v1/courses/82/users?enrollment_type%5B%5D=teacher&per_page=100':
            [dict(id=8, name='Instructor', email='instructor@example.test')],
    }}
    return 200, 'application/json', None, json.dumps(rows[path]).encode()

with patch.object(CanvasTokenProcessTransport, '__call__', exchange), patch(
        'imperium.canvas_read.CanvasReadClient',
        side_effect=lambda *a, **kw: CanvasReadClient(*a, _transport=canvas_read)):
    raise SystemExit(main(messages_factory=factory, messages_route=route, messages_attach=attach, **options))
"""
        standalone = messages_auth_initialization(route, EPOCH)
        profile = standalone['profile']
        combined = messages_auth_initialization(route, EPOCH, canvas_client=INSTRUCTOR_CLIENT, gmail_client_id=gmail)
        workspace_packet = messages_auth_initialization(
            route, EPOCH, canvas_client=INSTRUCTOR_CLIENT, workspace_publisher=workspace)
        catalog_packet = messages_auth_initialization(
            route, EPOCH, workspace_publisher=workspace, institution_key='chosen-school')
        with self.assertRaises(ValueError):
            messages_auth_initialization(route, EPOCH, workspace_publisher=workspace,
                                         institution_key='invalid school')
        self.assertEqual(standalone['route_digest'], messages_route_digest(route))
        self.assertEqual(combined['provider_init'], initialization(INSTRUCTOR_CLIENT))
        self.assertNotIn(route.participant, json.dumps(combined))
        with self.assertRaises(ValueError):
            messages_auth_initialization(route, EPOCH, canvas_client=CLIENT)
        with self.assertRaisesRegex(ValueError, 'Gmail client'):
            messages_auth_initialization(route, EPOCH, canvas_client=INSTRUCTOR_CLIENT,
                                         gmail_client_id='not-a-desktop-client')
        for sender in (dict(gmail_client_id=gmail), dict(workspace_publisher=workspace)):
            with self.assertRaisesRegex(ValueError, 'instructor scopes'):
                messages_auth_initialization(route, EPOCH, canvas_client=CLIENT, **sender)
        for label, packet, providers, accepted in (
                ('missing-route', dict(profile=profile, epoch=EPOCH), False, False),
                ('wrong', dict(standalone, route_digest='0' * 64), False, False),
                ('carrier', dict(standalone, profile='sms-owned-channel-init-v1'), False, False),
                ('matching', standalone, False, True),
                ('combined', combined, True, True),
                ('workspace', workspace_packet, 'workspace', True),
                ('combined-courses-only', dict(combined, provider_init=initialization()),
                 'combined-courses', False),
                ('workspace-direct-courses-only', dict(workspace_packet, provider_init=initialization()),
                 'workspace-courses', False),
                ('workspace-catalog', catalog_packet, 'catalog', True),
                ('workspace-catalog-courses-only', messages_auth_initialization(
                    route, EPOCH, workspace_publisher=workspace, institution_key='second-school'), 'catalog', False),
                ('workspace-catalog-unknown-school', dict(catalog_packet, provider_init=dict(
                    catalog_packet['provider_init'], institution_key='unknown-school')), 'catalog', False),
                ('workspace-catalog-foreign-provider', workspace_packet, 'catalog', False),
                ('workspace-catalog-unselected', dict(catalog_packet, provider_init=dict(
                    catalog_packet['provider_init'], institution_key=None)), 'catalog', False),
                ('workspace-catalog-wrong-epoch', dict(catalog_packet, provider_init=dict(
                    catalog_packet['provider_init'], epoch='b' * 32)), 'catalog', False),
                ('workspace-wrong-publisher', dict(workspace_packet, publisher=dict(workspace,
                    client_id='other-test.apps.googleusercontent.com')), 'workspace', False),
                ('workspace-wrong-route', dict(workspace_packet, route_digest='0' * 64), 'workspace', False),
                ('workspace-wrong-canvas', dict(workspace_packet, provider_init=initialization(
                    client=dict(initialization()['client'], client_id='5678'))), 'workspace', False),
                ('combined-missing-route', {k: v for k, v in combined.items() if k != 'route_digest'}, True, False),
                ('standalone-profile', dict(combined, profile=profile), True, False),
                ('carrier-profile', dict(combined, profile='sms-owned-channel-init-v1'), True, False),
                ('missing-providers', standalone, True, False),
                ('unexpected-providers', combined, False, False),
                ('wrong-gmail', dict(combined, gmail_client_id='wrong'), True, False),
                ('wrong-canvas', dict(combined, provider_init=initialization(
                    client=dict(initialization()['client'], client_id='5678'))), True, False),
                ('wrong-epoch', dict(combined, provider_init=initialization(epoch='b' * 32)), True, False)):
            with self.subTest(label=label):
                owner, child = self.pair()
                state, config = self.root / (label + '-state'), self.root / (label + '-config')
                args = [sys.executable, '-I', '-S', '-B', '-c', script, providers if type(providers) is str else 'combined' if providers else 'standalone',
                        str(self.root / (label + '-detached')),
                        '--state', str(state), '--config-directory', str(config), '--extension-id', 'b' * 32,
                        '--owned-readiness', '--owned-auth-fd', str(child.fileno())]
                process = subprocess.Popen(args, pass_fds=(child.fileno(),), close_fds=True, cwd='/', env={},
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.processes.append(process)
                child.close()
                _control_send(owner, threading.Event(), packet)
                if not accepted:
                    output, errors = process.communicate(input=b'L' * 32, timeout=5)
                    self.assertEqual((process.returncode, output, errors),
                                     (1, b'', b'Imperium paired startup unavailable.\n'))
                    self.assertFalse((self.root / (label + '-detached')).exists())
                    self.assertFalse(state.exists())
                    self.assertFalse(config.exists())
                    continue
                process.stdin.write(b'L' * 32)
                process.stdin.close()
                process.stdin = None
                self.assertTrue(select.select([process.stdout], [], [], 6)[0])
                self.assertRegex(process.stdout.readline().decode(), r'^http://127\.0\.0\.1:[0-9]+/')
                selected_client = INSTRUCTOR_CLIENT if providers else None
                control = CanvasAuthControlClient(owner, EPOCH, selected_client, gmail_only=not providers)
                self.clients.append(control)
                status = {'phase': 'enabled'}
                if providers:
                    status['latest_reply'] = {'submission': 'accepted', 'delivery': 'delivered'}
                self.assertEqual(control.request('messages-route-status'), status)
                if providers:
                    self.assertEqual(control.request('gmail-status')['phase'], 'disconnected')
                    self.assertEqual(control.request('status')['phase'], 'disconnected')
                    self.assertEqual(control.request('messages-professor-claim', human_confirmed=True),
                                     {'status': 'canvas-connection-required'})
                    begin = control.request('begin', generation=0, human_confirmed=True)
                    state_token = parse_qs(urlsplit(begin['authorization_url']).query)['state'][0]
                    callback = CLIENT.callback + '?' + urlencode(dict(state=state_token, code='synthetic-code'))
                    connected = control.request('callback', callback_url=callback)
                    self.assertEqual((connected['phase'], connected['user_id']), ('connected', '42'))
                    self.assertFalse(connected['account_read'])
                    self.assertFalse(connected['action_authority'])
                    claim = control.request('messages-professor-claim', human_confirmed=True)
                    self.assertEqual(claim['text'], 'Email my professor.')
                    self.assertEqual(control.request('messages-professor-check',
                                                     messages_origin=claim['messages_origin']), {'current': True})
                    self.assertEqual(control.request('gmail-status')['phase'], 'disconnected')
                    if providers == 'catalog':
                        source = dict(generation=connected['generation'],
                                      connection_id=connected['connection_id'], user_id=connected['user_id'],
                                      confirm_instructor_discovery=True)
                        with self.assertRaises(CanvasControlFault):
                            control.request('discover-courses', **dict(
                                source, course_clue='ACCT', ticket='a' * 32, messages_origin='0' * 32))
                        source['messages_origin'] = claim['messages_origin']
                        matches = control.request('discover-courses', **dict(
                            source, course_clue='ACCT', ticket='b' * 32))
                        self.assertEqual(matches['origin'], CLIENT.origin)
                        self.assertEqual(matches['matches'], [
                            dict(course_id='82', code='ACCT 2301', name='Accounting')])
                        roster = control.request('discover-syllabus', **dict(
                            source, course_id='82', ticket='c' * 32, confirm_teacher_records=True))
                        self.assertEqual(roster['origin'], CLIENT.origin)
                        self.assertEqual(roster['student_sections'], ['3'])
                        self.assertEqual(roster['teachers'], [
                            dict(name='Instructor', section_id='3', address='instructor@example.test')])
                    if providers in ('workspace', 'catalog'):
                        self.assertEqual(control.request('workspace-status')['requested_purposes'], ['gmail-send'])
                        draft = dict(recipient='instructor@example.test', subject='Office hours', body='May we meet?')
                        self.assertEqual(control.request('gmail-review', generation=connected['generation'],
                            connection_id=connected['connection_id'], user_id=connected['user_id'],
                            messages_origin=claim['messages_origin'], draft=draft),
                            {'status': 'workspace-send-unavailable'})
                    else:
                        gmail_setup = control.request('gmail-begin', generation=0, human_confirmed=True,
                                                      messages_origin=claim['messages_origin'])
                        query = parse_qs(urlsplit(gmail_setup['authorization_url']).query)
                        redirect = urlsplit(query['redirect_uri'][0])
                        denial = redirect.path + '?' + urlencode(dict(state=query['state'][0], error='access_denied'))
                        with closing(HTTPConnection('127.0.0.1', redirect.port, timeout=3)) as connection:
                            connection.request('GET', denial)
                            response = connection.getresponse()
                            self.assertEqual(response.status, 400)
                            response.read()
                        self.assertEqual(control.request('gmail-status')['phase'], 'consent-declined')
                    self.assertEqual(control.request('messages-professor-check',
                                                     messages_origin=claim['messages_origin']), {'current': True})
                    self.assertEqual(control.request('messages-professor-release',
                                                     messages_origin=claim['messages_origin']), {'released': True})
                    recovered = control.request('messages-professor-claim', human_confirmed=True)
                    self.assertEqual(recovered['text'], claim['text'])
                    self.assertNotEqual(recovered['messages_origin'], claim['messages_origin'])
                self.assertEqual(control.request('messages-route-pause', human_confirmed=True),
                                 dict(status, phase='opted-out'))
                process.send_signal(signal.SIGTERM)
                output, errors = process.communicate(timeout=5)
                self.assertEqual((process.returncode, output, errors), (0, b'', b''))
                self.assertEqual((self.root / (label + '-detached')).read_text(), 'closed')
                self.assertFalse((config / 'connection.json').exists())

    def test_owned_messages_worker_closes_if_startup_fails(self):
        from imperium.messages_conversation import MessagesConversation, MessagesRoute

        route = MessagesRoute('assistant', 'thread', 'participant')
        for target in ('create_server', 'PublishedConfiguration.publish'):
            with self.subTest(target=target):
                _, child = self.pair()
                state, config = self.root / target / 'state', self.root / target / 'config'
                state.mkdir(mode=0o700, parents=True)
                worker = MessagesConversation(state / 'messages.sqlite', route, None,
                                              verify=lambda _: None, authorized=lambda _: 'grant',
                                              submit=lambda *_: False)
                with patch('imperium.native_web.' + target, side_effect=RuntimeError('synthetic')):
                    with self.assertRaisesRegex(RuntimeError, 'synthetic'):
                        PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=child, auth_epoch=EPOCH,
                                          messages_conversation=worker, messages_route=route)
                self.assertEqual(worker.route_status(), {'phase': 'unavailable'})
                self.assertEqual(child.fileno(), -1)
                self.assertFalse((config / 'connection.json').exists())

    def test_owned_messages_publication_failure_does_not_attach_transport(self):
        from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute

        _, child = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        route = MessagesRoute('assistant', 'thread', 'participant')
        event = MessagesEvent(route, 'request', 'Email my professor.')
        submissions, lifecycle = [], []

        def factory(workspace, runtime):
            return MessagesConversation(
                workspace / 'messages.sqlite', route, runtime,
                verify={'proof': event}.get, authorized=lambda _: 'grant',
                submit=lambda *args: submissions.append(args),
            )

        def attach(worker):
            lifecycle.append('attached')

            def detach():
                lifecycle.append(worker.receive_from_transport('proof').disposition)

            return detach

        with patch('imperium.native_web.PublishedConfiguration.publish',
                   side_effect=RuntimeError('synthetic publication failure')):
            with self.assertRaisesRegex(RuntimeError, 'synthetic publication failure'):
                PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=child, auth_epoch=EPOCH,
                                  messages_factory=factory, messages_route=route, messages_attach=attach)
        self.assertEqual(lifecycle, [])
        self.assertEqual(submissions, [])
        self.assertEqual(child.fileno(), -1)
        self.assertFalse((config / 'connection.json').exists())

    def test_owned_messages_detach_failure_still_closes_worker_and_publication(self):
        from imperium.messages_conversation import MessagesConversation, MessagesRoute

        _, child = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        route = MessagesRoute('assistant', 'thread', 'participant')
        detached = []

        def factory(workspace, runtime):
            return MessagesConversation(workspace / 'messages.sqlite', route, runtime,
                                        verify=lambda _: None, authorized=lambda _: 'grant',
                                        submit=lambda *_: False)

        def attach(worker):
            def detach():
                detached.append(worker.route_status())
                raise RuntimeError('synthetic detach failure')
            return detach

        app = PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=child, auth_epoch=EPOCH,
                                messages_factory=factory, messages_route=route, messages_attach=attach)
        self.addCleanup(app.close)
        self.assertTrue((config / 'connection.json').is_file())
        with self.assertRaisesRegex(RuntimeError, 'synthetic detach failure'):
            app.close()
        self.assertEqual(detached, [{'phase': 'unavailable'}])
        self.assertEqual(child.fileno(), -1)
        self.assertFalse((config / 'connection.json').exists())

    def test_owned_messages_attachment_failure_removes_publication(self):
        from imperium.messages_conversation import MessagesConversation, MessagesRoute

        _, child = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        route = MessagesRoute('assistant', 'thread', 'participant')
        workers = []

        def factory(workspace, runtime):
            worker = MessagesConversation(workspace / 'messages.sqlite', route, runtime,
                                          verify=lambda _: None, authorized=lambda _: 'grant',
                                          submit=lambda *_: False)
            workers.append(worker)
            return worker

        def attach(worker):
            self.assertTrue((config / 'connection.json').is_file())
            raise RuntimeError('synthetic attachment failure')

        with self.assertRaisesRegex(RuntimeError, 'synthetic attachment failure'):
            PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=child, auth_epoch=EPOCH,
                              messages_factory=factory, messages_route=route, messages_attach=attach)
        self.assertEqual(workers[0].route_status(), {'phase': 'unavailable'})
        self.assertEqual(child.fileno(), -1)
        self.assertFalse((config / 'connection.json').exists())

    def test_owned_messages_factory_cannot_substitute_runtime(self):
        from imperium.messages_conversation import MessagesConversation, MessagesRoute

        auth, _ = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        route = MessagesRoute('assistant', 'thread', 'participant')
        workers = []

        def factory(workspace, runtime):
            worker = MessagesConversation(workspace / 'messages.sqlite', route, None,
                                          verify=lambda _: None, authorized=lambda _: 'grant',
                                          submit=lambda *_: False)
            self.assertIsNotNone(runtime)
            workers.append(worker)
            return worker

        with self.assertRaisesRegex(RuntimeFault, 'native-auth-configuration'):
            PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=auth, auth_epoch=EPOCH,
                              messages_factory=factory, messages_route=route)
        self.assertEqual(len(workers), 1)
        self.assertFalse(workers[0].bound_to(route, state))
        self.assertFalse((config / 'connection.json').exists())

    def test_owned_messages_workspace_calendar_only_binds_route_epoch_and_purpose(self):
        from imperium.messages_conversation import MessagesRoute, messages_route_digest

        route = MessagesRoute('synthetic-assistant', 'synthetic-thread', 'synthetic-participant')
        publisher = dict(profile='workspace-desktop-publisher-v1',
                         client_id='calendar-test.apps.googleusercontent.com', purposes=['calendar-read'])
        packet = dict(profile='messages-workspace-calendar-owned-channel-init-v1',
                      epoch=EPOCH, route_digest=messages_route_digest(route), publisher=publisher)
        script = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute
from imperium.native_web import main
from imperium.gmail_authorization import GoogleWorkspaceAuthorization
from tests.test_gmail_authorization import GoogleAuthorizationTests, Response
from datetime import date
from unittest.mock import patch
route = MessagesRoute({route.assistant!r}, {route.conversation!r}, {route.participant!r})
event = MessagesEvent(route, 'calendar-request', 'Show tomorrow on my Google Calendar.')
proof = object()
professor = object()
professor_event = MessagesEvent(route, 'professor-request', 'Email my professor.')
replies = []
def submit(destination, grant, identifier, text, authorize):
    if not authorize():
        return False
    replies.append(text)
    return True
def factory(state, runtime):
    return MessagesConversation(state / 'messages.sqlite', route, runtime,
                                verify={{proof: event, professor: professor_event}}.get,
                                authorized=lambda _: 'grant', submit=submit)
def attach(worker):
    with patch('imperium.messages_conversation.date', wraps=date) as local_date:
        local_date.today.return_value = date(2030, 12, 2)
        assert worker.receive(proof) == 'accepted'
    assert '2030-12-03' in replies[-1]
    assert worker.receive(professor) == 'accepted'
    assert replies[-1] == 'Professor email review is unavailable in this VANCE setup.'
    assert worker.claim_pending_professor_review() is None
    return lambda: None
google = GoogleAuthorizationTests()
google.setUp()
original_init = GoogleWorkspaceAuthorization.__init__
def connect(host, *, timeout):
    if host != 'www.googleapis.com':
        return google.connect(host, timeout=timeout)

    class CalendarConnection:
        def request(self, method, path, body=None, headers=None):
            assert method == 'GET' and '/calendars/primary/events?' in path
            assert '2030-12-03T00' in path and '2030-12-04T00' in path

        def getresponse(self):
            return Response(dict(kind='calendar#events', timeZone='UTC', items=[
                dict(id='synthetic', summary='Local fixture event',
                     start=dict(dateTime='2030-12-03T10:00:00Z'),
                     end=dict(dateTime='2030-12-03T11:00:00Z')),
            ]))

        def close(self):
            pass

    return CalendarConnection()

def initialize(self, *args, **kwargs):
    original_init(self, *args, **kwargs, connect=connect)
    google.token['scope'] = ' '.join(self._scopes)
GoogleWorkspaceAuthorization.__init__ = initialize
raise SystemExit(main(messages_factory=factory, messages_route=route, messages_attach=attach,
                      workspace_publisher={publisher!r}))
"""
        for label, request, accepted in (
            ('matching', packet, True),
            ('foreign-route', dict(packet, route_digest='0' * 64), False),
            ('bad-epoch', dict(packet, epoch='f' * 31), False),
            ('foreign-client', dict(packet, publisher=dict(publisher, client_id='other-test.apps.googleusercontent.com')), False),
            ('foreign-purpose', dict(packet, publisher=dict(publisher, purposes=['gmail-inbox'])), False),
            ('unexpected-provider', dict(packet, provider_init=initialization()), False),
            ('wrong-profile', dict(packet, profile='workspace-owned-channel-init-v1'), False),
        ):
            with self.subTest(label=label):
                owner, child = self.pair()
                state, config = self.root / (label + '-state'), self.root / (label + '-config')
                args = [sys.executable, '-I', '-S', '-B', '-c', script,
                        '--state', str(state), '--config-directory', str(config), '--extension-id', 'b' * 32,
                        '--owned-readiness', '--owned-auth-fd', str(child.fileno())]
                process = subprocess.Popen(args, pass_fds=(child.fileno(),), close_fds=True, cwd='/', env={},
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.processes.append(process)
                child.close()
                _control_send(owner, threading.Event(), request)
                if not accepted:
                    output, errors = process.communicate(input=b'L' * 32, timeout=5)
                    self.assertEqual((process.returncode, output, errors),
                                     (1, b'', b'Imperium paired startup unavailable.\n'))
                    self.assertFalse(state.exists())
                    continue
                process.stdin.write(b'L' * 32)
                process.stdin.close()
                process.stdin = None
                self.assertTrue(select.select([process.stdout], [], [], 6)[0])
                self.assertRegex(process.stdout.readline().decode(), r'^http://127\.0\.0\.1:[0-9]+/')
                control = CanvasAuthControlClient(owner, EPOCH, None, gmail_only=True)
                self.clients.append(control)
                workspace_status = control.request('workspace-status')
                self.assertEqual(workspace_status['requested_purposes'], ['calendar-read'])
                self.assertEqual(workspace_status['granted_purposes'], [])
                pending = control.request('messages-calendar-request')
                self.assertEqual(pending['day'], '2030-12-03')
                read = dict(human_confirmed=True, messages_calendar_token=pending['token'],
                            messages_calendar_zone='UTC', start='2030-12-03T00:00:00Z',
                            end='2030-12-04T00:00:00Z')
                with self.assertRaises(CanvasControlFault):
                    control.request('calendar-read-primary', generation=workspace_status['generation'], **read)
                self.assertEqual(control.request('messages-calendar-request'), pending)
                started = control.request('workspace-begin', generation=workspace_status['generation'],
                                          human_confirmed=True)
                query = parse_qs(urlsplit(started['authorization_url']).query)
                redirect = urlsplit(query['redirect_uri'][0])
                target = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='synthetic'))
                with closing(HTTPConnection('127.0.0.1', redirect.port, timeout=3)) as connection:
                    connection.request('GET', target)
                    with closing(connection.getresponse()) as response:
                        self.assertEqual(response.status, 200)
                        response.read()
                connected = control.request('workspace-status')
                self.assertEqual(connected['granted_purposes'], ['calendar-read'])
                result = control.request('calendar-read-primary', generation=connected['generation'], **read)
                self.assertEqual(result['candidates'][0]['title'], 'Local fixture event')
                draft = control.request('messages-calendar-draft', token=pending['token'])
                self.assertIn('2030-12-03 10:00 to 2030-12-03 11:00', draft['text'])
                self.assertNotIn('Local fixture event', draft['text'])
                control.request('workspace-disconnect', generation=connected['generation'], human_confirmed=True)
                self.assertEqual(control.request('messages-calendar-confirm', token=draft['token'],
                                                 human_confirmed=True), {'status': 'refused'})
                with self.assertRaises(CanvasControlFault):
                    control.request('messages-professor-claim', human_confirmed=True)
                process.send_signal(signal.SIGTERM)
                output, errors = process.communicate(timeout=5)
                self.assertEqual((process.returncode, output, errors), (0, b'', b''))
        self.assertEqual(messages_auth_initialization(route, EPOCH, workspace_publisher=publisher), packet)
        with self.assertRaises(ValueError):
            messages_auth_initialization(route, EPOCH, workspace_publisher=dict(publisher, purposes=['gmail-send']))

    def test_workspace_startup_advertises_messages_calendar_only_for_configured_purpose(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization
        from imperium.messages_conversation import MessagesConversation, MessagesRoute

        route = MessagesRoute('assistant', 'thread', 'participant')

        def factory(workspace, runtime):
            return MessagesConversation(
                workspace / 'messages.sqlite', route, runtime,
                verify=lambda _: None, authorized=lambda _: 'grant', submit=lambda *_: False)

        for purpose in ('calendar-read', 'gmail-inbox'):
            with self.subTest(purpose=purpose):
                a, b = self.pair()
                auth = GoogleWorkspaceAuthorization('test-workspace.apps.googleusercontent.com',
                                                     purposes=(purpose,))
                app = PairedApplication(str(self.root / purpose), 0, 'b' * 32,
                                        str(self.root / (purpose + '-config')),
                                        auth_socket=a, auth_epoch=EPOCH, workspace_authorization=auth,
                                        messages_factory=factory, messages_route=route)
                self.addCleanup(app.close)
                self.assertEqual('messages-calendar' in app.server.native_setup_accounts,
                                 purpose == 'calendar-read')

    def test_owned_messages_calendar_request_exposes_only_window(self):
        from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute

        a, b = self.pair()
        state, config = self.root / 'state', self.root / 'config'
        route = MessagesRoute('assistant', 'thread', 'participant')
        event = MessagesEvent(route, 'calendar', 'Show my Google Calendar on 2030-12-03.')
        followup = MessagesEvent(route, 'second-calendar', event.text)
        replies = []

        def factory(workspace, runtime):
            def submit(_route, _grant, _event, text, authorize):
                if not authorize():
                    return False
                replies.append(text)
                return True
            return MessagesConversation(workspace / 'messages.sqlite', route, runtime,
                                        verify={'proof': event, 'followup': followup}.get, authorized=lambda _: 'grant', submit=submit)

        app = PairedApplication(str(state), 0, 'b'*32, str(config), auth_socket=a, auth_epoch=EPOCH,
                                calendar_client_id='test-calendar.apps.googleusercontent.com',
                                messages_factory=factory, messages_route=route)
        self.addCleanup(app.close)
        self.assertIn('messages-calendar', app.server.native_setup_accounts)
        channel = CanvasAuthControlClient(b, EPOCH, None, gmail_only=True)
        self.addCleanup(channel.close)
        self.assertEqual(app._messages_conversation.receive(event), 'refused')
        self.assertEqual(app._messages_conversation.receive('proof'), 'accepted')
        pending = channel.request('messages-calendar-request')
        self.assertRegex(pending['token'], r'^[a-f0-9]{32}$')
        self.assertEqual(pending, {'status': 'review-available', 'day': '2030-12-03', 'token': pending['token']})
        self.assertEqual(channel.request('calendar-status')['phase'], 'disconnected')
        setup = channel.request('calendar-begin', generation=0, human_confirmed=True)
        def callback(setup, **fields):
            query = parse_qs(urlsplit(setup['authorization_url']).query)
            redirect = urlsplit(query['redirect_uri'][0])
            target = redirect.path + '?' + urlencode(dict(state=query['state'][0], **fields))
            with closing(HTTPConnection('127.0.0.1', redirect.port, timeout=3)) as connection:
                connection.request('GET', target)
                with closing(connection.getresponse()) as response:
                    response.read()
                    return response.status

        self.assertEqual(callback(setup, error='access_denied'), 400)
        self.assertEqual(channel.request('calendar-status')['phase'], 'consent-declined')
        self.assertEqual(channel.request('messages-calendar-request'), pending)
        from tests.test_gmail_authorization import GoogleAuthorizationTests, Response
        google = GoogleAuthorizationTests()
        google.setUp()
        calendar = app.auth_control._calendar
        google.token['scope'] = ' '.join(calendar._scopes)
        reads = []

        class CalendarConnection:
            def request(self, method, path, body=None, headers=None):
                reads.append((method, path))

            def getresponse(self):
                return Response(dict(kind='calendar#events', timeZone='UTC', items=[
                    dict(id='synthetic', summary='Private synthetic title', description='Private synthetic notes',
                         start={'dateTime': '2030-12-03T10:00:00Z'},
                         end={'dateTime': '2030-12-03T11:00:00Z'}),
                ]))

            def close(self):
                pass

        def connect(host, *, timeout):
            if host == 'www.googleapis.com':
                return CalendarConnection()
            return google.connect(host, timeout=timeout)

        calendar._connect = connect
        generation = channel.request('calendar-status')['generation']
        setup = channel.request('calendar-begin', generation=generation, human_confirmed=True)
        self.assertEqual(callback(setup, code='synthetic'), 200)
        self.assertEqual(channel.request('calendar-status')['phase'], 'connected')
        self.assertEqual(channel.request('messages-calendar-request'), pending)
        self.assertEqual([call[0] for call in google.calls],
                         ['oauth2.googleapis.com', 'openidconnect.googleapis.com'])
        read = dict(generation=setup['generation'], human_confirmed=True,
                    messages_calendar_token=pending['token'], messages_calendar_zone='UTC',
                    start='2030-12-03T00:00:00Z', end='2030-12-04T00:00:00Z')
        with self.assertRaises(CanvasControlFault):
            channel.request('calendar-read-primary', **dict(read, end='2030-12-03T23:00:00Z'))
        self.assertEqual(reads, [])
        result = channel.request('calendar-read-primary', **read)
        self.assertEqual(result['candidates'][0]['title'], 'Private synthetic title')
        (method, path), = reads
        self.assertEqual(method, 'GET')
        bounds = parse_qs(urlsplit(path).query)
        self.assertEqual(bounds['timeMin'], [read['start']])
        self.assertEqual(bounds['timeMax'], [read['end']])
        self.assertEqual(replies, [
            'Open VANCE to review Google Calendar for 2030-12-03. Calendar details stay in the local review.',
        ])
        draft = channel.request('messages-calendar-draft', token=pending['token'])
        self.assertEqual(len(replies), 1)
        self.assertEqual(draft['text'],
                         'Google Calendar primary calendar, 2030-12-03 00:00:00 to 2030-12-04 00:00:00 UTC.\n'
                         'Confirmed timed busy windows (UTC):\n2030-12-03 10:00 to 2030-12-03 11:00')
        confirmation = dict(token=draft['token'], human_confirmed=True)
        self.assertEqual(channel.request('messages-calendar-confirm', **confirmation), {'status': 'accepted'})
        self.assertEqual(replies[1:], [draft['text']])
        self.assertEqual(len(reads), 1)
        self.assertEqual(app._messages_conversation.receive_from_transport('followup').disposition, 'accepted')
        second = channel.request('messages-calendar-request')
        self.assertNotEqual(second['token'], pending['token'])
        channel.request('calendar-read-primary', **dict(read, messages_calendar_token=second['token']))
        second_draft = channel.request('messages-calendar-draft', token=second['token'])
        self.assertEqual(second_draft['text'], draft['text'])
        channel.request('calendar-disconnect', generation=setup['generation'], human_confirmed=True)
        self.assertEqual(channel.request('messages-calendar-confirm', token=second_draft['token'],
                                         human_confirmed=True), {'status': 'refused'})
        self.assertEqual(len(replies), 3)
        self.assertEqual(len(reads), 2)
        channel.request('messages-route-pause', human_confirmed=True)
        self.assertEqual(channel.request('messages-calendar-request'), {'status': 'unavailable'})

    def test_partial_constructor_config_does_not_claim_fd_or_create_state(self):
        a,b=self.pair();state=self.root/'state';config=self.root/'config'
        with self.assertRaises(Exception):PairedApplication(str(state),0,'b'*32,str(config),auth_socket=a)
        self.assertNotEqual(a.fileno(),-1);self.assertFalse(state.exists());self.assertFalse(config.exists())

if __name__=='__main__':unittest.main()
