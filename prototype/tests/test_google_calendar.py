"""Synthetic account, consent and window checks for the owned Calendar connector."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from threading import Event, Thread
import socket
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from imperium.google_calendar import (GoogleCalendarAuthorization, OWNED_EVENT_SCOPE,
                                      check_control_result, primary_event_candidates, reviewed_busy_intervals)
from imperium.native_web import CanvasAuthControlClient, CanvasAuthControlService, CanvasControlFault
from tests import test_gmail_authorization as google


CLIENT = 'calendar-test.apps.googleusercontent.com'
START = '2030-03-10T06:00:00Z'
END = '2030-03-11T05:00:00Z'


class GoogleCalendarTests(unittest.TestCase):
    def setUp(self):
        self.google = google.GoogleAuthorizationTests()
        self.google.setUp()
        self.calls = []
        self.provider_status = 200
        self.payload = dict(kind='calendar#events', timeZone='America/Chicago',
            nextPageToken='not-exported', items=[dict(id='fixture', summary='Office hours',
                start={'dateTime':'2030-03-10T10:00:00-05:00'},
                end={'dateTime':'2030-03-10T11:00:00-05:00'}, description='not-exported')])
        self.auth = GoogleCalendarAuthorization(CLIENT, connect=self.connect)
        self.google.token['scope'] = ' '.join(self.auth._scopes)
        left, right = socket.socketpair()
        self.server = CanvasAuthControlService(left, 'a'*32, None, calendar_client_id=CLIENT,
                                                _calendar_factory=lambda _client: self.auth)
        self.channel = CanvasAuthControlClient(right, 'a'*32, None, gmail_only=True)
        self.addCleanup(self.server.close)
        self.addCleanup(self.channel.close)

    def connect(self, host, *, timeout):
        if host != 'www.googleapis.com':
            return self.google.connect(host, timeout=timeout)
        fixture = self
        class Connection:
            def request(self, method, route, body=None, headers=None):
                fixture.calls.append((method, route, body, headers))

            def getresponse(self):
                response = google.Response(fixture.payload)
                response.status = fixture.provider_status
                return response

            def close(self):
                pass
        return Connection()

    def consent(self):
        status = self.channel.request('calendar-status')
        begin = self.channel.request('calendar-begin', generation=status['generation'], human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        self.assertEqual(query['scope'][0].split(), ['openid', google.SCOPES[1], OWNED_EVENT_SCOPE])
        self.assertNotIn('access_type', query)
        self.assertTrue(query['redirect_uri'][0].endswith('/calendar/oauth/callback'))
        self.auth.complete(query['redirect_uri'][0] + '?state=' + query['state'][0] + '&code=synthetic',
                           generation=begin['generation'])
        return begin['generation']

    def test_calendar_availability_refresh_requires_separate_admission_and_complete_coverage(self):
        from imperium.google_calendar import CalendarAvailabilityRefresh, GoogleCalendarFault

        generation = self.consent()
        subject = self.auth.status()['subject']
        clock = [10]
        refresh = CalendarAvailabilityRefresh(self.auth, clock=lambda: clock[0])
        now = datetime.fromisoformat(START.replace('Z', '+00:00'))
        grant = dict(approved=True, generation=generation, subject=subject, horizon=3600,
                     cadence=10, duration=30)
        refresh.refresh_due(now)
        self.assertEqual(self.calls, [])
        for wrong in (dict(approved=False), dict(generation=generation + 1), dict(subject='foreign')):
            with self.assertRaises(GoogleCalendarFault):
                refresh.authorize(**dict(grant, **wrong))
        refresh.authorize(**grant)
        with self.assertRaises(GoogleCalendarFault):
            refresh.refresh_due(datetime.max.replace(tzinfo=timezone.utc, microsecond=0))
        self.assertEqual(self.calls, [])
        refresh.refresh_due(now)
        self.assertIsNone(refresh.snapshot())
        self.assertEqual(refresh.view(), {'phase':'partial'})
        refresh.refresh_due(now)
        self.assertEqual(len(self.calls), 1)
        self.payload.pop('nextPageToken')
        self.payload['items'] = []
        clock[0] += 10
        refresh.refresh_due(now + timedelta(seconds=10))
        window, intervals = refresh.snapshot()
        self.assertEqual(window[0], (now + timedelta(seconds=10)).isoformat())
        self.assertEqual(intervals, frozenset())
        clock[0] += 10
        self.assertIsNone(refresh.snapshot())
        self.provider_status = 503
        refresh.refresh_due(now + timedelta(seconds=20))
        self.assertEqual(len(self.calls), 3)
        self.assertIsNone(refresh.snapshot())
        self.assertEqual(refresh.view(), {'phase':'read-unavailable'})
        clock[0] += 10
        refresh.refresh_due(now + timedelta(seconds=30))
        self.assertIsNone(refresh.snapshot())
        self.assertEqual(len(self.calls), 3)

    def test_calendar_availability_suggestion_uses_only_the_current_complete_snapshot(self):
        from imperium.google_calendar import CalendarAvailabilityRefresh

        generation = self.consent()
        subject = self.auth.status()['subject']
        now = datetime.fromisoformat(START.replace('Z', '+00:00'))
        refresh = CalendarAvailabilityRefresh(self.auth, clock=lambda: 100)
        self.assertEqual(refresh.view(suggest_at=now), {'phase':'paused'})
        refresh.authorize(approved=True, generation=generation, subject=subject, horizon=7200,
                          cadence=30, duration=60)
        self.payload.pop('nextPageToken')
        self.payload['items'] = [
            dict(id='block',status='tentative',start={'dateTime':'2030-03-10T06:05:00Z'},
                 end={'dateTime':'2030-03-10T07:06:00Z'}),
        ]
        refresh.refresh_due(now)
        found = refresh.view(suggest_at=now)
        self.assertEqual(found['suggestion'], {'start':'2030-03-10T07:10:00Z','end':'2030-03-10T07:40:00Z'})
        self.assertIsNone(refresh.view(suggest_at=now + timedelta(minutes=100))['suggestion'])
        plan = {'start':START, 'end':'2030-03-10T08:00:00Z', 'blocks':[
            {'start':'2030-03-10T07:15:00Z', 'end':'2030-03-10T07:30:00Z'}]}
        adjusted = refresh.view(suggest_at=now, plan=plan)
        self.assertEqual(adjusted['suggestion'], {'start':'2030-03-10T07:30:00Z','end':'2030-03-10T08:00:00Z'})
        self.assertEqual(len(self.calls), 1)
        refresh.pause()
        self.assertEqual(refresh.view(suggest_at=now), {'phase':'paused'})
        self.assertEqual(len(self.calls), 1)

    def test_calendar_availability_refresh_pause_retires_an_in_flight_read(self):
        from unittest.mock import patch
        from imperium.google_calendar import CalendarAvailabilityRefresh

        generation = self.consent()
        subject = self.auth.status()['subject']
        now = datetime.fromisoformat(START.replace('Z', '+00:00'))
        refresh = CalendarAvailabilityRefresh(self.auth, clock=lambda: 10)
        grant = dict(approved=True, generation=generation, subject=subject, horizon=86400,
                     cadence=10, duration=30)
        refresh.authorize(**grant)
        self.payload.pop('nextPageToken')
        entered, release = Event(), Event()

        def wait_for_pause(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(3))
            return primary_event_candidates(*args, **kwargs)

        with patch('imperium.google_calendar.primary_event_candidates', side_effect=wait_for_pause):
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(refresh.refresh_due, now)
                try:
                    self.assertTrue(entered.wait(3))
                    refresh.pause()
                    refresh.authorize(**grant)
                    refresh.refresh_due(now)
                    self.assertEqual(len(self.calls), 1)
                finally:
                    release.set()
                pending.result(timeout=4)
        self.assertIsNone(refresh.snapshot())
        refresh.refresh_due(now)
        self.assertTrue(refresh.snapshot()[1])
        self.assertEqual(len(self.calls), 2)
        self.auth.disconnect()
        self.assertIsNone(refresh.snapshot())
        refresh.refresh_due(now)
        self.assertEqual(len(self.calls), 2)

    def test_rolling_availability_includes_all_day_tentative_and_window_crossing_blocks(self):
        from imperium.google_calendar import CalendarAvailabilityRefresh

        generation = self.consent()
        subject = self.auth.status()['subject']
        now = datetime.fromisoformat(START.replace('Z', '+00:00'))
        self.payload.pop('nextPageToken')
        self.payload['items'] = [
            dict(id='all-day', start={'date':'2030-03-10'}, end={'date':'2030-03-11'}),
            dict(id='tentative', status='tentative',
                 start={'dateTime':'2030-03-10T15:00:00Z'}, end={'dateTime':'2030-03-10T16:00:00Z'}),
            dict(id='clipped', start={'dateTime':'2030-03-10T05:30:00Z'},
                 end={'dateTime':'2030-03-10T06:30:00Z'}),
            dict(id='free', transparency='transparent', start={'dateTime':'2030-03-10T17:00:00Z'},
                 end={'dateTime':'2030-03-10T18:00:00Z'}),
        ]
        refresh = CalendarAvailabilityRefresh(self.auth)
        refresh.authorize(approved=True, generation=generation, subject=subject, horizon=86400,
                          cadence=30, duration=60)
        refresh.refresh_due(now)
        window, intervals = refresh.snapshot()
        self.assertEqual(intervals, frozenset((
            ('2030-03-10T06:00:00Z','2030-03-11T05:00:00Z'),
            ('2030-03-10T15:00:00Z','2030-03-10T16:00:00Z'),
            ('2030-03-10T06:00:00Z','2030-03-10T06:30:00Z'),
        )))
        self.assertEqual(refresh.view()['count'], 3)

    def test_owned_calendar_availability_timer_is_bound_to_review_and_pause(self):
        from unittest.mock import patch
        from tools.runtime_control import canvas_request

        self.consent()
        status = self.channel.request('calendar-status')
        start = dict(generation=status['generation'], email=status['email'], human_confirmed=True)
        op = 'calendar-availability-start'
        envelope = dict(profile='owned-canvas-auth-request-v1', command='canvas-auth', op=op,
                        id=1, owner_generation=3, **start)
        canvas_request(envelope)
        with self.assertRaises(ValueError):
            canvas_request(dict(envelope, cadence=1))
        for wrong in (dict(email='replacement@example.test'), dict(generation=status['generation'] + 1),
                      dict(human_confirmed=False)):
            with self.assertRaises((ValueError, CanvasControlFault)):
                self.channel.request(op, **dict(start, **wrong))
        self.assertEqual(self.channel.request('calendar-availability-status')['phase'], 'paused')
        self.assertEqual(self.calls, [])

        entered, release, retired = Event(), Event(), Event()
        def hold(*args, **kwargs):
            entered.set()
            self.assertTrue(release.wait(3))
            return primary_event_candidates(*args, **kwargs)

        refresh = self.server._calendar_availability['calendar']
        tick = refresh._tick
        def observe(grant):
            try:
                tick(grant)
            finally:
                retired.set()

        self.payload.pop('nextPageToken')
        self.payload['items'] = []
        with patch('imperium.google_calendar.primary_event_candidates', side_effect=hold), patch.object(refresh, '_tick', observe):
            self.assertEqual(self.channel.request(op, **start)['phase'], 'waiting')
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.channel.request('calendar-availability-pause')['phase'], 'paused')
                self.assertFalse(self.channel.request('quiesce')['operation_finished'])
            finally:
                release.set()
                self.assertTrue(retired.wait(3))
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(refresh.operation_finished())
        self.assertEqual(refresh.view(), {'phase': 'paused'})

    def test_owned_calendar_availability_timer_repeats_only_at_admitted_cadence(self):
        from unittest.mock import patch

        self.consent()
        status = self.channel.request('calendar-status')
        self.payload.pop('nextPageToken')
        self.payload['items'] = []
        refresh = self.server._calendar_availability['calendar']
        now, timers = [100.0], []
        refresh._clock = lambda: now[0]

        class Timer:
            def __init__(self, delay, callback, args):
                self.delay, self.callback, self.args = delay, callback, args
                self.canceled = False

            def start(self):
                timers.append(self)

            def cancel(self):
                self.canceled = True

            def fire(self):
                if not self.canceled:
                    self.callback(*self.args)

        with patch('imperium.google_calendar.threading.Timer', Timer):
            self.channel.request('calendar-availability-start', generation=status['generation'],
                                 email=status['email'], human_confirmed=True)
            self.assertEqual([t.delay for t in timers], [0])
            self.assertEqual(self.calls, [])
            timers[0].fire()
            self.assertEqual(self.channel.request('calendar-availability-status')['phase'], 'ready')
            suggestion = self.channel.request('calendar-availability-suggest')
            self.assertEqual(suggestion['phase'], 'ready')
            self.assertEqual(set(suggestion['suggestion']), {'start', 'end'})
            from tools.runtime_control import canvas_request
            left, right = suggestion['start'], suggestion['end']
            envelope = dict(id=4, command='canvas-auth', op='calendar-availability-fit',
                            profile='owned-canvas-auth-request-v1', owner_generation=7)
            plan = dict(start=left, end=right, blocks=[])
            canvas_request(dict(envelope, calendar_plan=plan))
            with self.assertRaises(ValueError):
                canvas_request(dict(envelope, calendar_plan=dict(plan, title='reject fixture')))
            fit = self.channel.request('calendar-availability-fit', calendar_plan=plan)
            self.assertEqual(fit['suggestion'], suggestion['suggestion'])

            self.assertEqual(len(self.calls), 1)
            self.assertEqual([t.delay for t in timers], [0, 900])
            now[0] += 900
            self.assertEqual(self.channel.request('calendar-availability-status')['phase'], 'waiting')
            timers[1].fire()
            self.assertEqual(len(self.calls), 2)
            self.assertEqual([t.delay for t in timers], [0, 900, 900])
            now[0] += 2700
            timers[2].fire()
            self.assertEqual(self.channel.request('calendar-availability-status')['phase'], 'paused')
            self.assertEqual(len(timers), 3)
            self.assertEqual(len(self.calls), 2)

    def test_pending_calendar_cancel_never_disconnects_completed_account(self):
        begin = self.channel.request('calendar-begin', generation=0, human_confirmed=True)
        generation = begin['generation']
        denied = dict(generation=generation, human_confirmed=False)
        with self.assertRaises((ValueError, CanvasControlFault)):
            self.channel.request('calendar-cancel-sign-in', **denied)
        canceled = self.channel.request('calendar-cancel-sign-in', generation=generation, human_confirmed=True)
        self.assertEqual(canceled['phase'], 'disconnected')
        self.assertEqual(canceled['generation'], generation + 1)
        self.assertEqual(self.google.calls, [])

        begin = self.channel.request('calendar-begin', generation=canceled['generation'], human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        self.auth.complete(query['redirect_uri'][0] + '?' +
                           urlencode(dict(state=query['state'][0], code='synthetic')),
                           generation=begin['generation'])
        connected = self.channel.request('calendar-status')
        self.assertEqual(connected['phase'], 'connected')
        self.assertEqual(connected['generation'], begin['generation'])
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-cancel-sign-in', generation=connected['generation'], human_confirmed=True)
        self.assertEqual(self.channel.request('calendar-status'), connected)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.channel.request('calendar-disconnect', generation=connected['generation'],
                                              human_confirmed=True)['phase'], 'disconnected')

    def test_owned_workspace_consent_reports_partial_grants_and_disconnects(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization, SCOPES

        auth = GoogleWorkspaceAuthorization(CLIENT, purposes=('gmail-send', 'calendar-read'),
                                            connect=self.connect)
        self.google.token['scope'] = ' '.join((*SCOPES[:2], OWNED_EVENT_SCOPE))
        left, right = socket.socketpair()
        self.addCleanup(right.close)
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from imperium.native_web import PairedApplication

        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        app = PairedApplication(str(root / 'state'), 0, 'b'*32, str(root / 'config'),
                                auth_socket=left, auth_epoch='a'*32, workspace_authorization=auth)
        self.addCleanup(app.close)
        self.assertEqual(app.server.native_setup_accounts, ('google-workspace', 'workspace-calendar-read',
                          'workspace-consent-gmail-send'))
        from imperium.web import service_url
        url = urlsplit(service_url(app.server))
        server = app.server
        renderer = Thread(target=server.handle_request, daemon=True)
        renderer.start()
        with closing(HTTPConnection(url.hostname, url.port, timeout=3)) as connection:
            connection.request('GET', url.path + ('?' + url.query if url.query else ''))
            with closing(connection.getresponse()) as response:
                self.assertEqual(response.status, 200)
                self.assertIn(b'name="imperium-setup-accounts" content="google-workspace workspace-calendar-read '
                              b'workspace-consent-gmail-send"', response.read())
        renderer.join(3)
        self.assertFalse(renderer.is_alive())
        client = CanvasAuthControlClient(right, 'a'*32, None, gmail_only=True)
        self.addCleanup(client.close)
        self.assertEqual(client.request('workspace-status')['phase'], 'disconnected')
        begin = client.request('workspace-begin', generation=0, human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        redirect = urlsplit(query['redirect_uri'][0])
        target = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='synthetic'))
        with closing(HTTPConnection(redirect.hostname, redirect.port, timeout=3)) as connection:
            connection.request('GET', target)
            with closing(connection.getresponse()) as response:
                self.assertEqual(response.status, 200)
                response.read()
        status = client.request('workspace-status')
        self.assertEqual(status['granted_purposes'], ['calendar-read'])
        self.assertEqual(self.calls, [])
        read = dict(generation=status['generation'], start=START, end=END)
        with self.assertRaises(CanvasControlFault):
            client.request('workspace-calendar-read', human_confirmed=False, **read)
        with self.assertRaises(CanvasControlFault):
            client.request('workspace-inbox-read-headers', generation=status['generation'], human_confirmed=True)
        self.assertEqual(self.calls, [])
        self.assertEqual(client.request('workspace-status'), status)
        self.assertEqual(client.request('workspace-calendar-read', human_confirmed=True,
                                        **read)['candidates'][0]['title'], 'Office hours')
        with self.assertRaises(CanvasControlFault):
            client.request('workspace-disconnect', generation=0, human_confirmed=True)
        disconnected = client.request('workspace-disconnect', generation=status['generation'], human_confirmed=True)
        self.assertEqual(disconnected['phase'], 'disconnected')
        self.assertEqual(disconnected['granted_purposes'], [])
        with self.assertRaises(CanvasControlFault):
            client.request('workspace-calendar-read', human_confirmed=True, **read)
        self.assertEqual(len(self.calls), 1)
        self.google.identity = dict(self.google.identity, email='replacement-calendar@example.test',
                                    sub='replacement-calendar-subject')
        replacement = client.request('workspace-begin', generation=disconnected['generation'],
                                     human_confirmed=True)
        query = parse_qs(urlsplit(replacement['authorization_url']).query)
        redirect = urlsplit(query['redirect_uri'][0])
        target = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='synthetic-replacement'))
        with closing(HTTPConnection(redirect.hostname, redirect.port, timeout=3)) as connection:
            connection.request('GET', target)
            with closing(connection.getresponse()) as response:
                self.assertEqual(response.status, 200)
                response.read()
        self.assertEqual(client.request('workspace-status')['email'], 'replacement-calendar@example.test')
        with self.assertRaises(CanvasControlFault):
            client.request('workspace-calendar-read', human_confirmed=True, **read)
        self.assertEqual(len(self.calls), 1)
        current_read = dict(read, generation=replacement['generation'])
        self.assertEqual(client.request('workspace-calendar-read', human_confirmed=True,
                                        **current_read)['candidates'][0]['title'], 'Office hours')
        self.assertEqual(len(self.calls), 2)
        app.close()
        self.assertFalse((root / 'config' / 'connection.json').exists())

    def connect_workspace_calendar(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization

        self.server._calendar = None
        workspace = GoogleWorkspaceAuthorization(CLIENT, purposes=('calendar-read',), connect=self.connect)
        self.addCleanup(workspace.disconnect)
        self.server._workspace = workspace
        return self.authorize_workspace_calendar()

    def authorize_workspace_calendar(self):
        status = self.channel.request('calendar-status')
        self.assertEqual(status['phase'], 'disconnected')
        begin = self.channel.request('workspace-begin', generation=status['generation'], human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        self.server._workspace.complete(query['redirect_uri'][0] + '?' + urlencode(
            dict(state=query['state'][0], code='synthetic')), generation=begin['generation'])
        status = self.channel.request('calendar-status')
        self.assertEqual(status['phase'], 'connected')
        return status['generation']

    def test_messages_calendar_uses_current_workspace_grant(self):
        worker, _, submissions, _, _ = self.messages_calendar_fixture(connect_calendar=False)
        generation = self.connect_workspace_calendar()
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        read = dict(generation=generation, start=START, end=END, human_confirmed=True)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-read-primary', **read)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-read-primary', **read,
                                 messages_calendar_token='f' * 32, messages_calendar_zone='America/Chicago')
        self.assertEqual(self.calls, [])
        del self.payload['nextPageToken']
        result = self.channel.request('calendar-read-primary', **read,
                                      messages_calendar_token=token, messages_calendar_zone='America/Chicago')
        self.assertTrue(result['messages_reply_available'])
        draft = self.channel.request('messages-calendar-draft', token=token)
        self.channel.request('workspace-disconnect', generation=generation, human_confirmed=True)
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=draft['token'],
                                              human_confirmed=True), {'status': 'refused'})
        self.assertEqual(len(submissions), 1)
        self.assertEqual(self.channel.request('calendar-status')['phase'], 'disconnected')

    def test_workspace_calendar_recovers_after_fresh_consent(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization, SCOPES, SEND_SCOPE

        workspace = GoogleWorkspaceAuthorization(CLIENT, purposes=('gmail-send', 'calendar-read'),
                                                 connect=self.connect)
        self.addCleanup(workspace.disconnect)
        self.server._workspace = workspace

        def grant(generation, scopes):
            self.google.token['scope'] = ' '.join((*SCOPES[:2], *scopes))
            begin = self.channel.request('workspace-begin', generation=generation, human_confirmed=True)
            query = parse_qs(urlsplit(begin['authorization_url']).query)
            workspace.complete(query['redirect_uri'][0] + '?' + urlencode(
                dict(state=query['state'][0], code='synthetic')), generation=begin['generation'])
            return self.channel.request('workspace-status')

        def read(generation):
            return self.channel.request('workspace-calendar-read', generation=generation, human_confirmed=True,
                                        start=START, end=END)

        previous = grant(0, (SEND_SCOPE,))
        self.assertEqual(previous['granted_purposes'], ['gmail-send'])
        with self.assertRaises(CanvasControlFault):
            read(previous['generation'])
        disconnected = self.channel.request('workspace-disconnect', generation=previous['generation'],
                                            human_confirmed=True)
        current = grant(disconnected['generation'], (SEND_SCOPE, OWNED_EVENT_SCOPE))
        self.assertEqual(current['email'], previous['email'])
        self.assertEqual(current['granted_purposes'], ['gmail-send', 'calendar-read'])
        with self.assertRaises(CanvasControlFault):
            read(previous['generation'])
        self.assertEqual(self.calls, [])
        self.assertEqual(read(current['generation'])['candidates'][0]['title'], 'Office hours')
        self.assertEqual(len(self.calls), 1)

    def test_workspace_cancel_closes_pending_loopback_without_exchange(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization

        auth = GoogleWorkspaceAuthorization(CLIENT, purposes=('calendar-read',), connect=self.connect)
        owner, child = socket.socketpair()
        service = CanvasAuthControlService(owner, 'b' * 32, None, workspace_authorization=auth)
        self.addCleanup(service.close)
        client = CanvasAuthControlClient(child, 'b' * 32, None, gmail_only=True)
        self.addCleanup(client.close)

        pending = client.request('workspace-begin', generation=0, human_confirmed=True)
        query = parse_qs(urlsplit(pending['authorization_url']).query)
        redirect = urlsplit(query['redirect_uri'][0])
        target = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='synthetic-canceled'))
        canceled = client.request('workspace-cancel-sign-in', generation=pending['generation'], human_confirmed=True)
        self.assertEqual(canceled['phase'], 'disconnected')
        with closing(HTTPConnection(redirect.hostname, redirect.port, timeout=3)) as connection:
            with self.assertRaises(ConnectionRefusedError):
                connection.request('GET', target)
        self.assertEqual(self.google.calls, [])
        self.assertEqual(self.calls, [])
        replacement = client.request('workspace-begin', generation=canceled['generation'], human_confirmed=True)
        self.assertEqual(replacement['phase'], 'awaiting-consent')
        self.assertGreater(replacement['generation'], canceled['generation'])

    def test_workspace_cancel_during_exchange_cannot_publish_old_account(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization

        exchanging, release = Event(), Event()
        self.google.token['scope'] = ' '.join(self.auth._scopes)

        def connect(host, *, timeout):
            if host == 'oauth2.googleapis.com' and not release.is_set():
                exchanging.set()
                if not release.wait(4):
                    raise TimeoutError()
            return self.connect(host, timeout=timeout)

        workspace = GoogleWorkspaceAuthorization(CLIENT, purposes=('calendar-read',), connect=connect)
        self.server._workspace = workspace

        def callback(attempt):
            query = parse_qs(urlsplit(attempt['authorization_url']).query)
            redirect = urlsplit(query['redirect_uri'][0])
            query_string = urlencode(dict(state=query['state'][0], code='synthetic-exchange'))
            with closing(HTTPConnection(redirect.hostname, redirect.port, timeout=4)) as browser:
                browser.request('GET', redirect.path + '?' + query_string)
                response = browser.getresponse()
                response.read()
                return response.status

        first = self.channel.request('workspace-begin', generation=0, human_confirmed=True)
        with ThreadPoolExecutor(max_workers=1) as executor:
            stale = executor.submit(callback, first)
            try:
                self.assertTrue(exchanging.wait(2))
                self.assertEqual(self.channel.request('workspace-status')['phase'], 'exchanging')
                canceled = self.channel.request('workspace-disconnect', generation=first['generation'],
                                                human_confirmed=True)
                replacement = self.channel.request('workspace-begin', generation=canceled['generation'],
                                                   human_confirmed=True)
                self.assertEqual(replacement['phase'], 'awaiting-consent')
            finally:
                release.set()
            self.assertEqual(stale.result(timeout=4), 400)

        self.assertFalse(any(host == 'openidconnect.googleapis.com' for host, *_ in self.google.calls))
        self.assertEqual(self.channel.request('workspace-status')['generation'], replacement['generation'])
        self.assertEqual(self.channel.request('workspace-status')['phase'], 'awaiting-consent')
        self.google.identity.update(email='replacement@example.test', sub='replacement-account')
        self.assertEqual(callback(replacement), 200)
        current = self.channel.request('workspace-status')
        self.assertEqual((current['phase'], current['email']), ('connected', 'replacement@example.test'))
        self.assertEqual(current['granted_purposes'], ['calendar-read'])
        self.assertEqual(self.calls, [])

    def test_workspace_calendar_read_uses_only_the_granted_current_purpose(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization, SCOPES, SEND_SCOPE
        from imperium.google_calendar import GoogleCalendarFault

        for scope, allowed in ((SEND_SCOPE, False), (OWNED_EVENT_SCOPE, True)):
            with self.subTest(scope=scope):
                auth = GoogleWorkspaceAuthorization(CLIENT, purposes=('gmail-send', 'calendar-read'),
                                                    connect=self.connect)
                self.google.token['scope'] = ' '.join((*SCOPES[:2], scope))
                start = auth.begin(43123, human_confirmed=True)
                query = parse_qs(urlsplit(start['authorization_url']).query)
                status = auth.complete(query['redirect_uri'][0] + '?' + urlencode(
                    dict(state=query['state'][0], code='synthetic')), generation=start['generation'])

                def read(admitted):
                    return auth.read_calendar(START, END, generation=status['generation'],
                                              subject=status['subject'], admitted=admitted)

                before = len(self.calls)
                with self.assertRaises(GoogleCalendarFault):
                    read(lambda *_: False)
                self.assertEqual(len(self.calls), before)
                if allowed:
                    self.assertEqual(read(lambda *_: True)['candidates'][0]['title'], 'Office hours')
                else:
                    with self.assertRaises(GoogleCalendarFault):
                        read(lambda *_: True)
                auth.disconnect()
                with self.assertRaises(GoogleCalendarFault):
                    read(lambda *_: True)
                self.assertEqual(len(self.calls), before + int(allowed))

    def test_separate_consent_and_bounded_primary_read(self):
        self.assertEqual(self.channel.request('gmail-status')['phase'], 'unconfigured')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-read-primary', generation=0, human_confirmed=True, start=START, end=END)
        self.assertEqual(self.calls, [])
        generation = self.consent()
        self.assertEqual(self.channel.request('calendar-status')['phase'], 'connected')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-read-primary', generation=generation-1, human_confirmed=True,
                                 start=START, end=END)
        result = self.channel.request('calendar-read-primary', generation=generation, human_confirmed=True,
                                      start=START, end=END)
        self.assertFalse(result['usable_complete'])
        self.assertEqual(result['candidates'][0]['title'], 'Office hours')
        self.assertNotIn('not-exported', repr(result))
        method, route, body, headers = self.calls[0]
        self.assertEqual((method, urlsplit(route).path, body),
                         ('GET', '/calendar/v3/calendars/primary/events', None))
        self.assertNotIn('description', parse_qs(urlsplit(route).query)['fields'][0])
        self.assertEqual(len(self.calls), 1)
        self.assertIsNone(self.auth._account.refresh_token)
        self.assertFalse(hasattr(self.auth, 'refresh_for_review'))
        self.assertFalse(hasattr(self.auth, 'sender'))
        self.assertFalse(hasattr(self.auth, 'retain_sender'))
        self.channel.request('calendar-disconnect', generation=generation, human_confirmed=True)
        self.assertEqual(self.channel.request('calendar-status')['phase'], 'disconnected')

    def test_messages_calendar_read_requires_requested_window(self):
        generation = self.consent()
        token = 'b' * 32
        pending = dict(status='review-available', token=token, day='2030-03-10')
        self.server._messages_calendar_request = lambda: dict(pending)

        def read(start, end, **origin):
            return self.channel.request('calendar-read-primary', generation=generation,
                                        human_confirmed=True, start=start, end=end,
                                        messages_calendar_token=token, **origin)

        zone = dict(messages_calendar_zone='America/Chicago')
        with self.assertRaises(CanvasControlFault):
            read(START, '2030-03-11T06:00:00Z', **zone)
        with self.assertRaises(CanvasControlFault):
            read('2030-03-11T05:00:00Z', '2030-03-12T05:00:00Z', **zone)
        with self.assertRaises(CanvasControlFault):
            read(START, END)
        self.assertEqual(self.calls, [])
        read(START, END, **zone)
        self.assertEqual(len(self.calls), 1)

        pending['day'] = None
        start = datetime.now(timezone.utc).replace(microsecond=0)

        def rolling(first, duration, **origin):
            return read(first.isoformat(), (first + duration).isoformat(), **origin)

        with self.assertRaises(CanvasControlFault):
            rolling(start, timedelta(hours=25))
        with self.assertRaises(CanvasControlFault):
            rolling(start - timedelta(minutes=3), timedelta(days=1))
        with self.assertRaises(CanvasControlFault):
            rolling(start, timedelta(days=1), **zone)
        self.assertEqual(len(self.calls), 1)
        rolling(start, timedelta(days=1))
        self.assertEqual(len(self.calls), 2)

    def messages_calendar_fixture(self, receipts=None, authorized=None, *, connect_calendar=True):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute

        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        route = MessagesRoute('assistant', 'calendar-thread', 'person')
        events = {
            'start': MessagesEvent(route, 'request', 'Show my Google Calendar on 2030-03-10'),
            'stop': MessagesEvent(route, 'stop', 'STOP'),
            'cancel': MessagesEvent(route, 'cancel', 'Cancel my Calendar request.'),
            'correct': MessagesEvent(route, 'correct', '2030-03-11 instead.'),
            'new': MessagesEvent(route, 'new', 'Show my Google Calendar on 2030-03-10'),
            'grant-replaced': MessagesEvent(route, 'grant-replaced', 'Show my Google Calendar on 2030-03-10'),
            'carrier-only': MessagesEvent(route, 'carrier-only', 'Show my Google Calendar on 2030-03-10'),
            'uncertain': MessagesEvent(route, 'uncertain', 'Show my Google Calendar on 2030-03-10'),
        }
        submissions = []
        before_submit = [lambda: None]

        def submit(destination, grant, identifier, text, current):
            before_submit[0]()
            if not current():
                return False
            submissions.append((destination, identifier, text))
            return True

        worker = MessagesConversation(Path(scratch.name).resolve() / 'messages.sqlite', route, None,
                                      verify=events.get, authorized=authorized or (lambda _: 'grant'), submit=submit,
                                      verify_delivery=receipts.get if receipts is not None else None)
        self.addCleanup(worker.close)
        self.server._messages_calendar_request = worker.pending_calendar_request
        self.server._messages_calendar_worker = worker
        self.server._messages_route_control = (worker.route_status, worker.resume_after_opt_out, worker.pause_route)
        generation = self.consent() if connect_calendar else None

        def read(token):
            return self.channel.request('calendar-read-primary', generation=generation, human_confirmed=True,
                                        start=START, end=END, messages_calendar_token=token,
                                        messages_calendar_zone='America/Chicago')

        return worker, route, submissions, before_submit, read

    def test_reviewed_calendar_draft_sends_exact_busy_windows_once(self):
        worker, route, submissions, _, read = self.messages_calendar_fixture()
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        with self.assertRaises(CanvasControlFault):
            self.channel.request('messages-calendar-draft', token=token)
        read(token)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('messages-calendar-draft', token=token)
        del self.payload['nextPageToken']
        read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)
        self.assertEqual((draft['assistant'], draft['conversation'], draft['participant']),
                         (route.assistant, route.conversation, route.participant))
        self.assertIn('2030-03-10 15:00 to 2030-03-10 16:00', draft['text'])
        self.assertNotIn('Office hours', draft['text'])
        self.assertNotIn('not-exported', draft['text'])
        self.assertEqual(len(submissions), 1)
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=draft['token'],
                                              human_confirmed=False), {'status': 'canceled'})
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=draft['token'],
                                              human_confirmed=True), {'status': 'refused'})
        fresh = self.channel.request('messages-calendar-draft', token=token)
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=fresh['token'],
                                              human_confirmed=True), {'status': 'accepted'})
        self.assertEqual((submissions[-1][0], submissions[-1][2]), (route, fresh['text']))
        repeat = self.channel.request('messages-calendar-draft', token=token)
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=repeat['token'],
                                              human_confirmed=True), {'status': 'duplicate'})
        self.assertEqual(len(submissions), 2)

    def test_messages_calendar_reply_discloses_busy_events_outside_summary(self):
        worker, _, _, _, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.payload['items'].append({
            'id': 'all-day-fixture', 'summary': 'Private all-day event',
            'start': {'date': '2030-03-10'}, 'end': {'date': '2030-03-11'},
        })
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)
        self.assertIn('Some busy events are outside this summary. Check the local review before scheduling.',
                      draft['text'])
        self.assertNotIn('Private all-day event', draft['text'])

    def test_messages_calendar_reply_bounds_long_summary_without_hiding_omissions(self):
        worker, _, _, _, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.payload['items'] = [
            {'id': f'event-{hour}-{minute}', 'summary': 'Private title',
             'start': {'dateTime': f'2030-03-10T{hour:02d}:{minute:02d}:00Z'},
             'end': {'dateTime': f'2030-03-10T{hour:02d}:{minute + 1:02d}:00Z'}}
            for hour in range(7, 12) for minute in range(0, 60, 10)
        ]
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        self.assertTrue(read(token)['usable_complete'])
        draft = self.channel.request('messages-calendar-draft', token=token)
        self.assertLessEqual(len(draft['text'].encode('utf-8')), 1024)
        self.assertIn('Some busy events are outside this summary.', draft['text'])
        self.assertIn('2030-03-10 07:00 to 2030-03-10 07:01', draft['text'])
        self.assertNotIn('Private title', draft['text'])

    def test_calendar_reply_outcome_uses_only_its_verified_delivery_receipt(self):
        from imperium.messages_conversation import MessagesConversation, MessagesDelivery, MessagesEvent

        receipts = {}
        worker, route, submissions, _, read = self.messages_calendar_fixture(receipts)
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        self.assertEqual(self.channel.request('messages-calendar-outcome', token=token), {'status': 'unavailable'})
        read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=draft['token'],
                                              human_confirmed=True), {'status': 'accepted'})
        self.assertEqual(self.channel.request('messages-calendar-outcome', token=token),
                         {'submission': 'accepted', 'delivery': 'unconfirmed'})
        receipts['ordinary'] = MessagesDelivery(route, submissions[0][1], 'delivered', transport="iMessage")
        self.assertEqual(worker.reconcile_delivery('ordinary'), 'delivered')
        self.assertEqual(self.channel.request('messages-calendar-outcome', token=token),
                         {'submission': 'accepted', 'delivery': 'unconfirmed'})
        import sqlite3
        from contextlib import closing

        with closing(sqlite3.connect(worker._database)) as db, db:
            db.execute("UPDATE messages_delivery SET outcome = 'delivered', outcome_transport = 'iMessage', "
                       "grant_digest = ? WHERE dispatch = ?", (worker._digest('other-grant'), submissions[-1][1]))
        self.assertEqual(self.channel.request('messages-calendar-outcome', token=token),
                         {'submission': 'accepted', 'delivery': 'unconfirmed'})
        with closing(sqlite3.connect(worker._database)) as db, db:
            db.execute("UPDATE messages_delivery SET outcome = 'undelivered', outcome_transport = NULL, "
                       "grant_digest = ? WHERE dispatch = ?", (worker._digest('grant'), submissions[-1][1]))
        self.assertEqual(self.channel.request('messages-calendar-outcome', token=token),
                         {'submission': 'accepted', 'delivery': 'unconfirmed'})
        receipts['calendar'] = MessagesDelivery(route, submissions[-1][1], 'delivered', transport="iMessage")
        self.assertEqual(worker.reconcile_delivery('calendar'), 'delivered')
        calls_before_status = list(self.calls)
        self.assertEqual(self.channel.request('messages-calendar-outcome', token=token),
                         {'submission': 'accepted', 'delivery': 'delivered'})
        self.assertEqual(self.calls, calls_before_status)
        self.assertEqual(self.channel.request('messages-calendar-outcome', token=draft['token']),
                         {'status': 'unavailable'})
        def no_send(*_):
            self.fail("read-only outcome must never call submit")

        worker.close()
        restarted = MessagesConversation(worker._database, route, None, verify=lambda event: event,
                                         authorized=lambda _: 'grant', submit=no_send,
                                         verify_delivery=receipts.get)
        self.addCleanup(restarted.close)
        self.server._messages_calendar_worker = restarted
        self.server._messages_route_control = (restarted.route_status, restarted.resume_after_opt_out, restarted.pause_route)
        self.assertEqual(self.channel.request('messages-calendar-outcome', token=token),
                         {'submission': 'accepted', 'delivery': 'delivered'})
        settings = self.channel.request('messages-route-status')
        self.assertEqual(settings['latest_calendar_reply'], {'submission': 'accepted', 'delivery': 'delivered'})
        self.assertNotIn(token, repr(settings))
        self.assertNotIn(draft['text'], repr(settings))
        restarted._authorized = lambda _: 'different-grant'
        self.assertNotIn('latest_calendar_reply', self.channel.request('messages-route-status'))
        restarted._authorized = lambda _: 'grant'
        self.assertEqual(restarted.receive(MessagesEvent(route, 'stop', 'STOP')), 'opted-out')
        self.assertEqual(self.channel.request('messages-calendar-outcome', token=token), {'status': 'unavailable'})
        self.assertNotIn('latest_calendar_reply', self.channel.request('messages-route-status'))
        self.assertEqual(len(submissions), 2)

    def test_uncertain_calendar_reply_outcome_does_not_resend(self):
        worker, _, submissions, _, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)
        original = worker._submit

        def uncertain(*args):
            original(*args)
            return None

        worker._submit = uncertain
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=draft['token'],
                                              human_confirmed=True), {'status': 'outcome-unknown'})
        for _ in range(2):
            self.assertEqual(self.channel.request('messages-calendar-outcome', token=token),
                             {'submission': 'outcome-unknown', 'delivery': 'unconfirmed'})
        self.assertEqual(len(submissions), 2)

    def test_corrected_calendar_request_reads_only_the_new_window_and_old_approval_stays_retired(self):
        worker, _, _, _, read = self.messages_calendar_fixture()
        self.assertEqual(worker.receive('start'), 'accepted')
        previous = worker.pending_calendar_request()
        self.assertEqual(worker.receive('correct'), 'accepted')
        corrected = worker.pending_calendar_request()
        self.assertEqual(corrected['day'], '2030-03-11')
        with self.assertRaises(CanvasControlFault):
            read(previous['token'])
        self.assertEqual(self.calls, [])
        status = self.channel.request('calendar-status')
        start, end = '2030-03-11T05:00:00Z', '2030-03-12T05:00:00Z'
        self.payload = dict(kind='calendar#events', timeZone='America/Chicago', items=[])
        self.channel.request('calendar-read-primary', generation=status['generation'], human_confirmed=True,
                             start=start, end=end, messages_calendar_token=corrected['token'],
                             messages_calendar_zone='America/Chicago')
        _, url, _, _ = self.calls[0]
        query = parse_qs(urlsplit(url).query)
        self.assertEqual((query['timeMin'], query['timeMax']), ([start], [end]))
        self.assertEqual(worker.receive('cancel'), 'accepted')
        self.assertEqual(worker.pending_calendar_request(), {'status': 'unavailable'})
        with self.assertRaises(CanvasControlFault):
            read(previous['token'])
        self.assertEqual(len(self.calls), 1)

    def test_calendar_reply_refuses_supersession_and_stop_at_dispatch(self):
        worker, _, submissions, before_submit, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        read(token)
        old = self.channel.request('messages-calendar-draft', token=token)
        self.assertEqual(worker.receive('new'), 'accepted')
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=old['token'],
                                              human_confirmed=True), {'status': 'refused'})
        fresh = worker.pending_calendar_request()['token']
        read(fresh)
        draft = self.channel.request('messages-calendar-draft', token=fresh)
        before_submit[0] = lambda: self.assertEqual(worker.receive('stop'), 'opted-out')
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=draft['token'],
                                              human_confirmed=True), {'status': 'refused'})
        self.assertEqual(len(submissions), 2)

    def test_calendar_dispatch_refusal_retires_exact_request(self):
        grant = ['grant']
        worker, _, submissions, before_submit, read = self.messages_calendar_fixture(
            authorized=lambda _: grant[0])
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)
        def withdraw_grant():
            grant[0] = None

        before_submit[0] = withdraw_grant
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=draft['token'],
                                              human_confirmed=True), {'status': 'refused'})
        grant[0] = 'grant'
        self.assertEqual(worker.pending_calendar_request(), {'status': 'unavailable'})
        self.assertEqual(len(submissions), 1)

    def test_calendar_dispatch_refusal_preserves_newer_request(self):
        worker, _, submissions, before_submit, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)

        def replace_request():
            before_submit[0] = lambda: None
            self.assertEqual(worker.receive('correct'), 'accepted')

        before_submit[0] = replace_request
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=draft['token'],
                                              human_confirmed=True), {'status': 'refused'})
        self.assertEqual(worker.pending_calendar_request()['day'], '2030-03-11')
        self.assertEqual(len(submissions), 2)

    def test_control_rejects_contradictory_messages_calendar_receipts(self):
        from imperium.native_web import _control_result

        for submission, delivery in (('refused', 'delivered'), ('refused', 'undelivered')):
            receipt = {'submission': submission, 'delivery': delivery}
            with self.subTest(receipt=receipt):
                with self.assertRaises(ValueError):
                    _control_result(receipt, 'messages-calendar-outcome', self.channel)
                with self.assertRaises(ValueError):
                    _control_result({'phase': 'enabled', 'latest_calendar_reply': receipt},
                                    'messages-route-status', self.channel)
        for submission, delivery in (('refused', 'unconfirmed'), ('outcome-unknown', 'delivered')):
            receipt = {'submission': submission, 'delivery': delivery}
            self.assertEqual(_control_result(receipt, 'messages-calendar-outcome', self.channel), receipt)

    def test_calendar_reply_native_sheet_routes_exact_text_and_refuses_revocation(self):
        self.check_calendar_reply_native_sheet()

    def test_workspace_calendar_reply_native_sheet_refuses_replaced_account(self):
        self.check_calendar_reply_native_sheet(workspace=True)

    def check_calendar_reply_native_sheet(self, *, workspace=False):
        import json
        from pathlib import Path
        import subprocess
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace

        root = Path(__file__).resolve().parents[1]
        native_source = root / 'evidence' / 'CanvasAssignmentLifecycleNativeProbe.m'
        if not native_source.is_file():
            self.skipTest('compiled lifecycle probe is not in this checkout')
        from evidence.run_gmail_label_native_review import NativeExchange, apply_control, event, packet
        from tests.test_chat_routing_primary import RoutingBoundaryTests
        from imperium.messages_conversation import (
            MessagesDelivery, MessagesOutboundRoute, messages_outbound_submitter)
        from unittest.mock import Mock, patch

        receipts = {}
        worker, route, submissions, _, read = self.messages_calendar_fixture(
            receipts, connect_calendar=not workspace)
        if workspace:
            generation = self.connect_workspace_calendar()

            def read(token):
                return self.channel.request('calendar-read-primary', generation=generation,
                                            human_confirmed=True, start=START, end=END,
                                            messages_calendar_token=token,
                                            messages_calendar_zone='America/Chicago')

        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        with TemporaryDirectory() as directory:
            binary = Path(directory) / 'calendar-messages-reply'
            flags = ['/usr/bin/clang', '-fobjc-arc', '-fblocks', '-Wall', '-Wextra', '-Werror',
                     '-Wno-unused-parameter', '-DREVIEW_SHA="synthetic"', '-DBOOT_SHA="synthetic"',
                     '-DCOMPLETE_SHA="synthetic"', '-I', str(root / 'native_app')]
            for framework in ('Cocoa', 'WebKit', 'AuthenticationServices', 'Security', 'LocalAuthentication'):
                flags += ['-framework', framework]
            subprocess.run([*flags, str(native_source), '-o', str(binary)], timeout=25, check=True)
            modes = ('canceled', 'accepted', 'carrier-only', 'uncertain', 'grant-replaced', 'revoked')
            if workspace:
                modes += ('recovered',)
            for mode in modes:
                with self.subTest(mode=mode), subprocess.Popen(
                        [str(binary), 'exchange'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE) as child:
                    if mode in ('carrier-only', 'uncertain', 'grant-replaced', 'revoked'):
                        ingress = 'new' if mode == 'revoked' else mode
                        self.assertEqual(worker.receive(ingress), 'accepted')
                        token = worker.pending_calendar_request()['token']
                    if mode == 'recovered':
                        self.assertEqual(self.channel.request('calendar-status')['email'],
                                         'replacement-calendar@example.test')
                    result = dict(read(token), requested_day='2030-03-10', day_zone='America/Chicago')
                    call = f'googleCalendarFromChat("read-day", null, "2030-03-10", undefined, null, {json.dumps(token)})'
                    configuration = 'google-workspace workspace-calendar-read' if workspace else 'google-calendar'
                    controls = RoutingBoundaryTests().run_script(
                        f'const result={json.dumps(result)}, call={json.dumps(call)}, '
                        f'configuration={json.dumps(configuration)}; const mode={json.dumps(mode)};' + r"""
 const requests=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage(request){
   requests.push(request);
   if (request.calendar_action==="read-day") return result;
   const submission = {"carrier-only":"refused", uncertain:"outcome-unknown"}[mode] || "accepted";
   if (request.messages_route==="calendar-outcome") {
     return {submission,delivery:submission==="accepted" ? "delivered" : "unconfirmed"};
   }
   return {status:submission};
 }}}};
 const p=await boot(bridge,configuration);
 await p.run(call);
 const walk=node=>[node,...node.children.flatMap(walk)];
 const button=walk(p.get("chat-transcript")).find(node=>node.textContent==="Review reply in Apple Messages");
 if (!button || requests.length!==1) throw Error("expected one reviewed read and no automatic reply");
 await button.listeners.click();
 const outcome=walk(p.get("chat-transcript")).find(node=>node.textContent==="Check this Calendar reply");
 if (!outcome || outcome.hidden) throw Error("missing reply outcome control");
 const confirmationText=p.get("chat-transcript").textContent;
 await outcome.listeners.click();
 process.stdout.write(JSON.stringify({send:requests[1],outcome:requests[2],requests:requests.length,
                                      confirmationText,text:p.get("chat-transcript").textContent}));
""")
                    route_request = controls['send']
                    self.assertEqual(controls['requests'], 3)
                    if mode == 'carrier-only':
                        for content in (controls['confirmationText'], controls['text']):
                            self.assertIn('Calendar reply was not submitted', content)
                            self.assertIn('request a new Calendar review in Apple Messages', content)
                    elif mode == 'uncertain':
                        for content in (controls['confirmationText'], controls['text']):
                            self.assertIn('Check the Messages conversation before retrying', content)
                            self.assertNotIn('request a new Calendar review', content)
                    else:
                        self.assertIn('Delivery was confirmed', controls['text'])
                    self.assertEqual(route_request, {'messages_route': 'calendar-reply',
                                                     'messages_calendar_token': token})
                    exchange = NativeExchange(child)

                    def step(**fields):
                        rows, failed = exchange.step(**fields)
                        self.assertFalse(failed, rows)
                        return rows

                    request, = event(step(body=route_request, syntheticRuntime=True), 'control')
                    self.assertEqual(request['op'], 'context')
                    context = packet('context', dict(profile='owned-gmail-auth-context-v1',
                                                     owner_generation=7), request['id'])
                    context['owner_generation'] = None
                    fixture = SimpleNamespace(channel=self.channel)
                    draft = apply_control(step(packet=context), fixture, 'messages-calendar-draft')
                    sheet, = event(step(packet=draft), 'sheet')
                    for value in (route.assistant, route.conversation, route.participant, draft['result']['text']):
                        self.assertIn(value, sheet['details'])
                    self.assertNotIn(draft['result']['token'], sheet['details'])
                    before = len(submissions)
                    if mode == 'revoked':
                        if workspace:
                            self.channel.request('workspace-disconnect', generation=generation,
                                                 human_confirmed=True)
                            self.google.identity.update(sub='replacement-calendar',
                                                        email='replacement-calendar@example.test')
                            replacement = self.authorize_workspace_calendar()
                            self.assertGreater(replacement, generation)
                            generation = replacement
                        else:
                            self.assertEqual(worker.receive('stop'), 'opted-out')
                    if mode == 'grant-replaced':
                        original_authorizer = worker._authorized
                        worker._authorized = lambda _: 'replacement-messages-grant'
                    rows = step(response=1 if mode == 'canceled' else 2)
                    if mode == 'carrier-only':
                        send = Mock(return_value=True)
                        endpoint = MessagesOutboundRoute(route, 'SMS', True, False, send)
                        submit = messages_outbound_submitter(route, lambda _route, _grant: endpoint)
                        with patch.object(worker, '_submit', submit):
                            reply = apply_control(rows, fixture, 'messages-calendar-confirm')
                        send.assert_not_called()
                    elif mode == 'uncertain':
                        submit = Mock(return_value=None)
                        with patch.object(worker, '_submit', submit):
                            reply = apply_control(rows, fixture, 'messages-calendar-confirm')
                        submit.assert_called_once()
                    else:
                        reply = apply_control(rows, fixture, 'messages-calendar-confirm')
                    view, = event(step(packet=reply), 'page')
                    expected = {'revoked': 'refused', 'grant-replaced': 'refused',
                                'carrier-only': 'refused', 'uncertain': 'outcome-unknown', 'recovered': 'accepted'}.get(mode, mode)
                    if mode == 'grant-replaced':
                        worker._authorized = original_authorizer
                        self.assertEqual(worker.pending_calendar_request(), {'status': 'unavailable'})
                    self.assertEqual(view['result'], {'status': expected})
                    self.assertEqual(len(submissions), before + (expected == 'accepted'))
                    if mode in ('carrier-only', 'uncertain'):
                        request, = event(step(body=controls['outcome'], syntheticRuntime=True), 'control')
                        context['id'] = request['id']
                        outcome = apply_control(step(packet=context), fixture, 'messages-calendar-outcome')
                        outcome_rows = step(packet=outcome)
                        self.assertFalse(event(outcome_rows, 'sheet'))
                        self.assertEqual(event(outcome_rows, 'page')[0]['result'],
                                         {'submission': expected, 'delivery': 'unconfirmed'})
                        self.assertEqual(len(submissions), before)
                    if expected == 'accepted':
                        self.assertEqual((submissions[-1][0], submissions[-1][2]),
                                         (route, draft['result']['text']))
                        receipts['verified'] = MessagesDelivery(route, submissions[-1][1], 'delivered', transport="iMessage")
                        self.assertEqual(worker.reconcile_delivery('verified'), 'delivered')
                        request, = event(step(body=controls['outcome'], syntheticRuntime=True), 'control')
                        context['id'] = request['id']
                        outcome = apply_control(step(packet=context), fixture, 'messages-calendar-outcome')
                        result_rows = step(packet=outcome)
                        self.assertFalse(event(result_rows, 'sheet'))
                        self.assertEqual(event(result_rows, 'page')[0]['result'],
                                         {'submission': 'accepted', 'delivery': 'delivered'})
                        request, = event(step(body={'messages_route': 'status'}, syntheticRuntime=True), 'control')
                        context['id'] = request['id']
                        settings = apply_control(step(packet=context), fixture, 'messages-route-status')
                        status_rows = step(packet=settings)
                        self.assertFalse(event(status_rows, 'sheet'))
                        self.assertEqual(event(status_rows, 'page')[0]['result']['latest_calendar_reply'],
                                         {'submission': 'accepted', 'delivery': 'delivered'})
                        self.assertEqual(len(submissions), before + 1)
                        lookup = worker._calendar_reply_receipt

                        def replace_grant(db, grant, token=None):
                            receipt = lookup(db, grant, token)
                            worker._authorized = lambda _: 'replacement-messages-grant'
                            return receipt

                        request, = event(step(body=controls['outcome'], syntheticRuntime=True), 'control')
                        context['id'] = request['id']
                        with patch.object(worker, '_calendar_reply_receipt', side_effect=replace_grant):
                            outcome = apply_control(step(packet=context), fixture, 'messages-calendar-outcome')
                        result_rows = step(packet=outcome)
                        self.assertFalse(event(result_rows, 'sheet'))
                        self.assertEqual(event(result_rows, 'page')[0]['result'], {'status': 'unavailable'})
                        self.assertEqual(len(submissions), before + 1)
                        worker._authorized = lambda _: 'grant'
                        request, = event(step(body={'messages_route': 'status'}, syntheticRuntime=True), 'control')
                        context['id'] = request['id']
                        status, = event(step(packet=context), 'control')
                        self.assertEqual(status['op'], 'messages-route-status')
                        contradictory = packet(status['op'], {'phase': 'enabled',
                            'latest_calendar_reply': {'submission': 'refused', 'delivery': 'undelivered'}}, status['id'])
                        bad_rows, failed = exchange.step(packet=contradictory)
                        self.assertTrue(failed, (bad_rows, contradictory))
                        self.assertFalse(event(bad_rows, 'sheet'))
                        self.assertFalse(any(row.get('result') == contradictory['result'] for row in bad_rows))
                    if mode == 'carrier-only':
                        request, = event(step(body=controls['outcome'], syntheticRuntime=True), 'control')
                        context['id'] = request['id']
                        lookup, = event(step(packet=context), 'control')
                        self.assertEqual(lookup['op'], 'messages-calendar-outcome')
                        contradictory = packet(lookup['op'],
                                               {'submission': 'refused', 'delivery': 'delivered'}, lookup['id'])
                        bad_rows, failed = exchange.step(packet=contradictory)
                        self.assertTrue(failed, (bad_rows, contradictory))
                        self.assertFalse(event(bad_rows, 'sheet'))
                        self.assertFalse(any(row.get('result') == contradictory['result'] for row in bad_rows))
                    child.stdin.close()
                    self.assertEqual(child.wait(timeout=5), 0)

    def check_calendar_reply_control_during_preparation(self, operation):
        worker, _, submissions, before_submit, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        result = read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)
        entered, release = Event(), Event()

        def preparing():
            entered.set()
            if not release.wait(5):
                raise TimeoutError("synthetic transport did not resume")

        before_submit[0] = preparing
        with ThreadPoolExecutor(max_workers=1) as pool:
            send = pool.submit(self.channel.request, 'messages-calendar-confirm',
                               token=draft['token'], human_confirmed=True)
            try:
                self.assertTrue(entered.wait(3))
                with self.assertRaises(CanvasControlFault):
                    self.channel.request('messages-calendar-draft', token=token, timeout=2)
                if operation == 'messages-route-pause':
                    reply = self.channel.request(operation, human_confirmed=True, timeout=2)
                    self.assertEqual(reply, {'phase': 'opted-out'})
                else:
                    reply = self.channel.request(operation, generation=result['generation'],
                                                 human_confirmed=True, timeout=2)
                    self.assertEqual(reply['phase'], 'disconnected')
                self.assertFalse(send.done())
            finally:
                release.set()
            self.assertEqual(send.result(timeout=3), {'status': 'refused'})
        self.assertEqual(len(submissions), 1)

    def test_owner_pause_stays_available_during_calendar_reply_preparation(self):
        self.check_calendar_reply_control_during_preparation('messages-route-pause')

    def test_calendar_disconnect_stays_available_during_reply_preparation(self):
        self.check_calendar_reply_control_during_preparation('calendar-disconnect')

    def test_disconnect_after_calendar_reply_dispatch_preserves_transport_outcome(self):
        worker, route, submissions, _, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        result = read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)
        dispatched, release = Event(), Event()

        def submit(destination, grant, identifier, text, current):
            if not current():
                return False
            submissions.append((destination, identifier, text))
            dispatched.set()
            if not release.wait(5):
                raise TimeoutError("synthetic provider outcome was delayed")
            return True

        worker._submit = submit
        with ThreadPoolExecutor(max_workers=1) as pool:
            send = pool.submit(self.channel.request, 'messages-calendar-confirm',
                               token=draft['token'], human_confirmed=True)
            try:
                self.assertTrue(dispatched.wait(3))
                disconnected = self.channel.request('calendar-disconnect', generation=result['generation'],
                                                    human_confirmed=True, timeout=2)
                self.assertEqual(disconnected['phase'], 'disconnected')
                self.assertFalse(send.done())
            finally:
                release.set()
            self.assertEqual(send.result(timeout=3), {'status': 'accepted'})
        self.assertEqual(len(submissions), 2)
        self.assertEqual((submissions[-1][0], submissions[-1][2]), (route, draft['text']))

    def check_messages_change_during_calendar_reply_preparation(self, incoming):
        worker, _, submissions, _, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)
        entered, release = Event(), Event()
        original = worker._submit

        def submit(route, grant, identifier, text, current):
            if identifier.startswith('calendar-reply:'):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("synthetic reply preparation did not resume")
            return original(route, grant, identifier, text, current)

        worker._submit = submit
        with ThreadPoolExecutor(max_workers=2) as pool:
            send = pool.submit(self.channel.request, 'messages-calendar-confirm',
                               token=draft['token'], human_confirmed=True)
            try:
                self.assertTrue(entered.wait(3))
                change = pool.submit(worker.receive, incoming)
                self.assertEqual(change.result(timeout=2), 'accepted')
                self.assertFalse(send.done())
            finally:
                release.set()
            self.assertEqual(send.result(timeout=3), {'status': 'refused'})
        self.assertEqual(len(submissions), 2)
        self.assertTrue(all(not entry[1].startswith('calendar-reply:') for entry in submissions))

    def test_correction_can_retire_calendar_reply_during_preparation(self):
        self.check_messages_change_during_calendar_reply_preparation('correct')

    def test_cancellation_can_retire_calendar_reply_during_preparation(self):
        self.check_messages_change_during_calendar_reply_preparation('cancel')

    def test_calendar_reply_rechecks_calendar_account_at_dispatch(self):
        worker, _, submissions, before_submit, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        read(token)
        draft = self.channel.request('messages-calendar-draft', token=token)
        before_submit[0] = self.auth.disconnect
        self.assertEqual(self.channel.request('messages-calendar-confirm', token=draft['token'],
                                              human_confirmed=True), {'status': 'refused'})
        self.assertEqual(len(submissions), 1)

    def test_messages_calendar_discards_provider_result_after_revocation(self):
        generation = self.consent()
        token = 'c' * 32
        pending = dict(status='review-available', token=token, day='2030-03-10')
        self.server._messages_calendar_request = lambda: dict(pending)
        original_connect = self.auth._connect

        def connect(host, *, timeout):
            connection = original_connect(host, timeout=timeout)
            original_response = connection.getresponse

            def response():
                pending['status'] = 'unavailable'
                return original_response()

            connection.getresponse = response
            return connection

        self.auth._connect = connect
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-read-primary', generation=generation,
                                 human_confirmed=True, start=START, end=END,
                                 messages_calendar_token=token, messages_calendar_zone='America/Chicago')
        self.assertEqual(len(self.calls), 1)
        self.assertIsNone(self.server._calendar_plan_review)

    def test_expired_calendar_sign_in_can_be_replaced_directly(self):
        generation = self.consent()
        self.auth._clock = lambda now=self.auth._account.expires_at: now
        self.assertEqual(self.channel.request('calendar-status')['phase'], 'expired')
        self.google.identity = dict(self.google.identity, email='other-calendar@example.test')
        replacement = self.consent()
        self.assertEqual(replacement, generation + 1)
        self.assertEqual(self.channel.request('calendar-status')['email'], 'other-calendar@example.test')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-read-primary', generation=generation, human_confirmed=True,
                                 start=START, end=END)
        self.assertEqual(self.calls, [])

    def test_calendar_connects_and_reads_after_inbox_consent_is_declined(self):
        from imperium.gmail_inbox import GmailInboxMetadataAuthorization

        inbox_client = 'inbox-test.apps.googleusercontent.com'
        inbox = GmailInboxMetadataAuthorization(inbox_client, connect=self.connect)
        left, right = socket.socketpair()
        service = CanvasAuthControlService(
            left, 'b'*32, None, calendar_client_id=CLIENT, inbox_client_id=inbox_client,
            _calendar_factory=lambda _: self.auth, _inbox_factory=lambda _: inbox)
        channel = CanvasAuthControlClient(right, 'b'*32, None, gmail_only=True, inbox_client_id=inbox_client)
        self.addCleanup(service.close)
        self.addCleanup(channel.close)

        def callback(start, **response_fields):
            query = parse_qs(urlsplit(start['authorization_url']).query)
            redirect = urlsplit(query['redirect_uri'][0])
            target = redirect.path + '?' + urlencode(dict(state=query['state'][0], **response_fields))
            with closing(HTTPConnection(redirect.hostname, redirect.port, timeout=3)) as connection:
                connection.request('GET', target)
                response = connection.getresponse()
                response.read()
                return response.status

        inbox_start = channel.request('inbox-begin', generation=0, human_confirmed=True)
        self.assertEqual(callback(inbox_start, error='access_denied'), 400)
        declined = channel.request('inbox-status')
        self.assertEqual(declined['phase'], 'consent-declined')
        self.assertEqual(self.google.calls, [])

        calendar = channel.request('calendar-begin', generation=0, human_confirmed=True)
        self.assertEqual(callback(calendar, code='synthetic'), 200)
        status = channel.request('calendar-status')
        self.assertEqual(status['phase'], 'connected')
        self.assertEqual(status['email'], self.google.identity['email'])
        self.assertEqual(channel.request('inbox-status'), declined)
        with self.assertRaises(CanvasControlFault):
            channel.request('inbox-read-headers', generation=declined['generation'], human_confirmed=True)
        self.assertEqual(self.calls, [])
        result = channel.request('calendar-read-primary', generation=status['generation'],
                                 human_confirmed=True, start=START, end=END)
        self.assertEqual(result['candidates'][0]['title'], 'Office hours')
        self.assertEqual(channel.request('inbox-status'), declined)
        self.assertEqual([request[0] for request in self.google.calls],
                         ['oauth2.googleapis.com', 'openidconnect.googleapis.com'])

    def test_civil_day_and_ambiguous_provider_rows_preserve_coverage_limits(self):
        generation = self.consent()
        all_day = dict(id='all-day', start={'date':'2030-03-10'}, end={'date':'2030-03-11'})
        ambiguous = dict(id='duplicate', start={'dateTime':'2030-03-10T10:00:00-05:00'},
                         end={'dateTime':'2030-03-10T11:00:00-05:00'})
        outside = dict(ambiguous, id='outside', start={'dateTime':END},
                       end={'dateTime':'2030-03-11T06:00:00Z'})
        named = dict(id='local', start={'dateTime':'2030-03-10T12:00:00','timeZone':'America/Chicago'},
                     end={'dateTime':'2030-03-10T13:00:00-05:00'}, transparency='transparent')
        unknown_end = dict(named, id='unknown', endTimeUnspecified=True)
        self.payload = dict(kind='calendar#events', timeZone='America/Chicago',
                            items=[all_day, ambiguous, ambiguous, outside, named, unknown_end])
        result = self.channel.request('calendar-read-primary', generation=generation, human_confirmed=True,
                                      start=START, end=END)
        self.assertEqual([item['event_id'] for item in result['candidates']], ['all-day', 'local'])
        timing = result['candidates'][0]['timing']
        self.assertEqual((timing['start_instant'], timing['end_instant']),
                         ('2030-03-10T06:00:00+00:00', '2030-03-11T05:00:00+00:00'))
        self.assertFalse(result['candidates'][1]['blocks_time'])
        self.assertEqual(result['omitted_count'], 4)
        self.assertTrue(result['page_complete'])
        self.assertFalse(result['usable_complete'])

    def test_primary_refresh_orders_repeated_occurrences_by_absolute_start(self):
        generation = self.consent()
        start, end = '2030-11-03T05:00:00Z', '2030-11-03T10:00:00Z'
        def occurrence(identity, timestamp, finish, **extra):
            return dict(id=identity, start={'dateTime':timestamp}, end={'dateTime':finish}, **extra)

        first = occurrence('series_first', '2030-11-03T01:15:00-05:00', '2030-11-03T01:45:00-05:00')
        second = occurrence('series_second', '2030-11-03T01:15:00-06:00', '2030-11-03T01:45:00-06:00')
        early = occurrence('same_minute', '2030-11-03T06:15:00.000001Z', '2030-11-03T06:45:00Z')
        tie = occurrence('exact_tie', '2030-11-03T06:15:00Z', '2030-11-03T06:45:00Z')
        whole_day = dict(id='all_day', start={'date':'2030-11-03'}, end={'date':'2030-11-04'})
        self.payload = dict(kind='calendar#events', timeZone='America/Chicago',
                            items=[second, early, whole_day, first, tie])
        def read():
            return self.channel.request('calendar-read-primary', generation=generation,
                                        human_confirmed=True, start=start, end=end)

        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-read-primary', generation=generation,
                                 human_confirmed=False, start=start, end=end)
        self.assertEqual(self.calls, [])
        before = read()
        self.assertTrue(before['usable_complete'])
        self.assertEqual([row['event_id'] for row in before['candidates']],
                         ['all_day', 'exact_tie', 'series_first', 'same_minute', 'series_second'])
        with self.assertRaises(ValueError):
            check_control_result(dict(before, candidates=before['candidates'][::-1]))

        duplicate = dict(first)
        canceled = dict(second, status='cancelled')
        self.payload.update(items=[early, duplicate, first, canceled])
        after = read()
        self.assertEqual([row['event_id'] for row in after['candidates']], ['same_minute'])
        self.assertEqual(after['omitted_count'], 3)
        self.assertFalse(after['usable_complete'])
        self.assertEqual(len(self.calls), 2)

        self.channel.request('calendar-disconnect', generation=generation, human_confirmed=True)
        with self.assertRaises(CanvasControlFault):
            read()
        self.assertEqual(len(self.calls), 2)

    def test_calendar_change_review_requires_exact_explicit_current_complete_window(self):
        from imperium.google_calendar import CalendarChangeReview, GoogleCalendarFault

        clock = [100.0]
        review = CalendarChangeReview(self.auth, clock=lambda: clock[0])
        self.addCleanup(review.clear)
        generation = self.consent()
        first = self.payload['items'][0]
        late = dict(first, id='repeat_late', summary='Later occurrence',
                    start={'dateTime':'2030-03-10T12:00:00-05:00'},
                    end={'dateTime':'2030-03-10T13:00:00-05:00'})
        for action in (lambda: review.begin(START, END, confirmed=False),
                       lambda: review.refresh(confirmed=True)):
            with self.assertRaises(GoogleCalendarFault):
                action()
        self.assertEqual(self.calls, [])
        self.assertEqual(review.begin(START, END, confirmed=True), {'status':'incomplete'})
        with self.assertRaises(GoogleCalendarFault):
            review.refresh(confirmed=True)
        del self.payload['nextPageToken']
        self.payload.update(items=[first, late])
        self.assertEqual(review.begin(START, END, confirmed=True), {'status':'reviewed','count':2})

        self.payload.update(items=[dict(first, summary='Updated occurrence')], nextPageToken='partial')
        self.assertEqual(review.refresh(confirmed=True), {'status':'incomplete'})
        del self.payload['nextPageToken']
        self.payload['items'].append(dict(late, id='replacement'))
        self.assertEqual(review.refresh(confirmed=True), {'status':'compared','added':1,'removed':1,'changed':1})
        reread = dict(self.payload['items'][0], start={'dateTime':'2030-03-10T15:00:00Z'},
                      end={'dateTime':'2030-03-10T16:00:00Z'})
        self.payload.update(items=[self.payload['items'][1], reread])
        self.assertEqual(review.refresh(confirmed=True), {'status':'compared','added':0,'removed':0,'changed':0})

        review.pause()
        count = len(self.calls)
        with self.assertRaises(GoogleCalendarFault):
            review.refresh(confirmed=True)
        with self.assertRaises(GoogleCalendarFault):
            review.resume(confirmed=False)
        self.assertEqual(len(self.calls), count)
        review.resume(confirmed=True)
        self.assertEqual(review.refresh(confirmed=True)['status'], 'compared')
        review.pause()
        clock[0] = 400
        count = len(self.calls)
        with self.assertRaises(GoogleCalendarFault):
            review.refresh(confirmed=True)
        self.assertEqual(len(self.calls), count)

        self.assertEqual(review.begin(START, END, confirmed=True)['status'], 'reviewed')
        self.channel.request('calendar-disconnect', generation=generation, human_confirmed=True)
        count = len(self.calls)
        with self.assertRaises(GoogleCalendarFault):
            review.refresh(confirmed=True)
        self.assertEqual(len(self.calls), count)

    def test_calendar_change_review_clear_during_provider_return_retires_result(self):
        from unittest.mock import patch
        from imperium.google_calendar import CalendarChangeReview, GoogleCalendarFault, primary_event_candidates

        self.consent()
        del self.payload['nextPageToken']
        review = CalendarChangeReview(self.auth)
        self.addCleanup(review.clear)
        review.begin(START, END, confirmed=True)
        def project(*args, **kwargs):
            result = primary_event_candidates(*args, **kwargs)
            review.clear()
            with self.assertRaises(GoogleCalendarFault):
                review.begin(START, END, confirmed=True)
            return result

        with patch('imperium.google_calendar.primary_event_candidates', side_effect=project):
            with self.assertRaises(GoogleCalendarFault):
                review.refresh(confirmed=True)
        with self.assertRaises(GoogleCalendarFault):
            review.refresh(confirmed=True)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(review.begin(START, END, confirmed=True), {'status':'reviewed','count':1})

    def test_owned_calendar_change_control_is_counts_only_and_generation_scoped(self):
        from imperium.native_web import _control_result

        generation = self.consent()
        del self.payload['nextPageToken']
        baseline = self.payload['items'][0]
        def run(action, **fields):
            return self.channel.request('calendar-change-' + action,
                                        **dict({'generation':generation, 'human_confirmed':True}, **fields))

        for fields in ({'human_confirmed':False}, {'generation':generation+1}):
            with self.assertRaises(CanvasControlFault):
                run('begin', start=START, end=END, **fields)
        self.assertEqual(self.calls, [])
        from tools.runtime_control import canvas_request
        packet = dict(profile='owned-canvas-auth-request-v1', id=1, owner_generation=7,
                      command='canvas-auth', op='calendar-change-begin',
                      generation=generation, human_confirmed=True, start=START, end=END)
        canvas_request(packet)
        with self.assertRaises(ValueError):
            canvas_request(dict(packet, account='other@example.test'))
        approved = run('begin', start=START, end=END)
        self.assertEqual(approved, dict(profile='calendar-change-review-v1', generation=generation,
                                        status='reviewed', count=1))
        with self.assertRaises(ValueError):
            _control_result(dict(approved, candidates=[baseline]), 'calendar-change-begin', None)
        self.payload['items'] = []
        self.assertEqual(run('refresh'), dict(profile='calendar-change-review-v1', generation=generation,
                                             status='compared', added=0, removed=1, changed=0))
        self.assertEqual(run('pause')['status'], 'paused')
        with self.assertRaises(CanvasControlFault):
            run('refresh')
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(run('resume')['status'], 'resumed')
        self.assertEqual(run('clear')['status'], 'cleared')
        with self.assertRaises(CanvasControlFault):
            run('refresh')
        self.assertEqual(len(self.calls), 2)

    def test_owned_calendar_clear_overtakes_inflight_refresh(self):
        import threading
        from unittest.mock import patch
        from imperium.google_calendar import primary_event_candidates

        generation = self.consent()
        del self.payload['nextPageToken']
        args = dict(generation=generation, human_confirmed=True)
        self.channel.request('calendar-change-begin', start=START, end=END, **args)
        entered, release = threading.Event(), threading.Event()
        outcome = []
        def wait_for_clear(*args, **kwargs):
            entered.set()
            if not release.wait(2):
                raise AssertionError('clear was not observed')
            return primary_event_candidates(*args, **kwargs)
        def refresh():
            try:
                outcome.append(self.channel.request('calendar-change-refresh', **args))
            except CanvasControlFault as exc:
                outcome.append(str(exc))

        with patch('imperium.google_calendar.primary_event_candidates', side_effect=wait_for_clear):
            pending = threading.Thread(target=refresh)
            pending.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.channel.request('calendar-change-clear', **args)['status'], 'cleared')
                with self.assertRaises(CanvasControlFault):
                    self.channel.request('calendar-change-begin', start=START, end=END, **args)
            finally:
                release.set()
                pending.join(3)
        self.assertFalse(pending.is_alive())
        self.assertEqual(outcome, ['auth-control-operation-refused'])
        self.assertEqual(len(self.calls), 2)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-change-refresh', **args)
        self.assertEqual(len(self.calls), 2)

    def test_workspace_calendar_change_requires_calendar_grant_and_separate_baseline(self):
        from tempfile import TemporaryDirectory
        from imperium.broker import Broker
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization, SCOPES
        from imperium.gmail_inbox import METADATA_SCOPE

        self.channel.close()
        self.server.close()
        workspace = GoogleWorkspaceAuthorization(CLIENT, purposes=('gmail-inbox','calendar-read'),
                                                 connect=self.connect)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        broker = Broker(directory.name)
        left, right = socket.socketpair()
        self.server = CanvasAuthControlService(left, 'b'*32, None, broker=broker, calendar_client_id=CLIENT,
                    _calendar_factory=lambda _client: self.auth, workspace_authorization=workspace)
        self.channel = CanvasAuthControlClient(right, 'b'*32, None, gmail_only=True)
        self.addCleanup(self.server.close)
        self.addCleanup(self.channel.close)
        generation = self.consent()
        del self.payload['nextPageToken']

        def sign_in(scopes):
            self.google.token['scope'] = ' '.join((*SCOPES[:2], *scopes))
            status = self.channel.request('workspace-status')
            begin = self.channel.request('workspace-begin', generation=status['generation'], human_confirmed=True)
            query = parse_qs(urlsplit(begin['authorization_url']).query)
            workspace.complete(query['redirect_uri'][0] + '?' + urlencode(
                dict(state=query['state'][0],code='synthetic')),generation=begin['generation'])
            return self.channel.request('workspace-status')

        standalone = dict(generation=generation,human_confirmed=True)
        self.channel.request('calendar-change-begin', start=START,end=END,**standalone)
        self.assertEqual(self.channel.request('calendar-change-retain', **standalone)['status'],'retained')
        inbox = sign_in((METADATA_SCOPE,))
        self.assertEqual(inbox['granted_purposes'], ['gmail-inbox'])
        denied = dict(generation=inbox['generation'],human_confirmed=True)
        for op, fields in [('begin',dict(start=START,end=END)),('pause',{}),('refresh',{})]:
            with self.assertRaises(CanvasControlFault):
                self.channel.request('workspace-calendar-change-'+op,**denied,**fields)
        self.assertEqual(len(self.calls),1)
        self.channel.request('workspace-disconnect',**denied)
        current = sign_in((OWNED_EVENT_SCOPE,))
        approved = dict(generation=current['generation'],human_confirmed=True)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('workspace-calendar-change-refresh',**approved)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.channel.request('workspace-calendar-change-begin',start=START,end=END,**approved)['count'],1)
        self.assertEqual(self.channel.request('workspace-calendar-change-retain', **approved)['status'],'retained')
        disconnected = self.channel.request('workspace-disconnect',**approved)
        delete = {'generation':disconnected['generation'],'human_confirmed':True}
        for extra in ({'human_confirmed':False},{'start':START,'end':END}):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('workspace-calendar-change-delete-saved',**dict(delete,**extra))
        removed = self.channel.request('workspace-calendar-change-delete-saved',**delete)
        self.assertEqual(removed, dict(profile='calendar-change-review-v1',generation=delete['generation'],
                                      status='deleted-retained',existed=True))
        self.assertFalse(self.channel.request('workspace-calendar-change-delete-saved',**delete)['existed'])
        self.assertEqual(self.channel.request('calendar-change-retained-status',generation=generation)['status'],
                         'retained-status')
        self.assertEqual(len(self.calls),2)
        self.payload['items']=[]
        self.assertEqual(self.channel.request('calendar-change-refresh',**standalone)['removed'],1)
        self.assertEqual(len(self.calls),3)

    def test_owned_calendar_delete_saved_overtakes_inflight_refresh(self):
        import threading
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from imperium.broker import Broker

        self.channel.close()
        self.server.close()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        left, right = socket.socketpair()
        self.server = CanvasAuthControlService(left, 'd' * 32, None, broker=Broker(directory.name),
                                               calendar_client_id=CLIENT, _calendar_factory=lambda _: self.auth)
        self.channel = CanvasAuthControlClient(right, 'd' * 32, None, gmail_only=True)
        self.addCleanup(self.server.close)
        self.addCleanup(self.channel.close)
        generation = self.consent()
        args = dict(generation=generation, human_confirmed=True)
        del self.payload['nextPageToken']
        self.channel.request('calendar-change-begin', start=START, end=END, **args)
        self.channel.request('calendar-change-retain', **args)
        entered, release = threading.Event(), threading.Event()
        outcome = []

        def wait_for_deletion(*args, **kwargs):
            entered.set()
            if not release.wait(3):
                raise AssertionError('saved review deletion was not observed')
            return primary_event_candidates(*args, **kwargs)

        def refresh():
            try:
                outcome.append(self.channel.request('calendar-change-refresh', **args))
            except CanvasControlFault as exc:
                outcome.append(str(exc))

        with patch('imperium.google_calendar.primary_event_candidates', side_effect=wait_for_deletion):
            pending = threading.Thread(target=refresh)
            pending.start()
            try:
                self.assertTrue(entered.wait(2))
                gone = self.channel.request('calendar-change-delete-saved', **args)
                self.assertEqual(gone, dict(profile='calendar-change-review-v1', generation=generation,
                                            status='deleted-retained', existed=True))
            finally:
                release.set()
                pending.join(3)
        self.assertFalse(pending.is_alive())
        self.assertEqual(outcome, ['auth-control-operation-refused'])
        self.assertEqual(self.channel.request('calendar-change-retained-status', generation=generation)['status'],
                         'not-retained')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-change-refresh', **args)
        self.assertEqual(len(self.calls), 2)

    def test_calendar_retained_review_requires_separate_save_and_resume(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from imperium.broker import Broker, database
        from imperium.google_calendar import CalendarChangeReview, CalendarRetentionStore, GoogleCalendarFault

        self.addCleanup(self.server.close)
        generation = self.consent()
        del self.payload['nextPageToken']
        clock = [20000]
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        broker = Broker(Path(directory.name), clock=lambda: clock[0])
        def instance():
            return CalendarChangeReview(self.auth, retention=CalendarRetentionStore(
                Broker(broker.root, clock=lambda: clock[0])))
        review = instance()
        self.addCleanup(review.clear)
        baseline = review.begin(START, END, confirmed=True)
        self.assertEqual(baseline, {'status':'reviewed','count':1})
        with self.assertRaises(GoogleCalendarFault):
            review.retained_operation('retain', confirmed=False, expected_generation=generation)
        with database(broker.task_path) as db:
            self.assertIsNone(db.execute("SELECT value FROM meta WHERE key='calendar_retained_review'").fetchone())
        self.assertEqual(review.retained_operation('retain', confirmed=True, expected_generation=generation),
                         {'status':'retained','expires':106400})
        self.assertEqual(len(self.calls),1)
        with database(broker.task_path) as db:
            raw = db.execute("SELECT value FROM meta WHERE key='calendar_retained_review'").fetchone()[0]
        for secret in ('Office hours', 'Bearer', self.google.identity['email'], self.google.identity['sub'], '"fixture"'):
            self.assertNotIn(secret,raw)
        from contextlib import closing
        import sqlite3
        from tools.state_rows import require_row_shape
        from tools.state_schema import schema_digest
        with closing(sqlite3.connect(broker.task_path)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            schema = schema_digest(db)
            self.assertEqual(require_row_shape(db,schema,'tasks')['counts']['meta'],3)

        review.clear()
        restarted = instance()
        self.addCleanup(restarted.clear)
        with self.assertRaises(GoogleCalendarFault):
            restarted.refresh(confirmed=True)
        with self.assertRaises(GoogleCalendarFault):
            restarted.retained_operation('restore', confirmed=True, expected_generation=generation+1, window=(START,END))
        self.assertEqual(restarted.retained_operation('restore',confirmed=True,expected_generation=generation,window=(START,END)),
                         {'status':'restored','start':START,'end':END,'expires':106400})
        self.assertEqual(len(self.calls),1)
        self.payload['items']=[]
        self.assertEqual(restarted.refresh(confirmed=True),{'status':'compared','added':0,'removed':1,'changed':0})
        self.assertEqual(restarted.retained_operation('delete-retained',confirmed=True,expected_generation=generation,window=(START,END)),
                         {'status':'deleted-retained','existed':True})
        with self.assertRaises(GoogleCalendarFault):
            restarted.retained_operation('restore',confirmed=True,expected_generation=generation,window=(START,END))
        self.assertEqual(len(self.calls),2)

    def test_calendar_retained_comparison_can_retry_after_store_contention(self):
        from tempfile import TemporaryDirectory

        from imperium.broker import Broker
        from imperium.google_calendar import CalendarChangeReview, CalendarRetentionStore

        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        broker = Broker(directory.name)
        review = CalendarChangeReview(self.auth, retention=CalendarRetentionStore(broker))
        self.addCleanup(review.clear)
        generation = self.consent()
        del self.payload['nextPageToken']
        review.begin(START, END, confirmed=True, expected_generation=generation)
        approval = dict(confirmed=True, expected_generation=generation)
        review.retained_operation('retain', **approval)
        review.retained_operation('restore', window=(START, END), **approval)
        self.assertEqual(len(self.calls), 1)
        with broker.ownership():
            self.assertEqual(review.refresh(**approval), {'status':'busy'})
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(review.refresh(**approval), {'status':'compared', 'added':0, 'removed':0, 'changed':0})
        self.assertEqual(len(self.calls), 2)

    def test_calendar_retention_expiry_and_known_restore_never_admit_saved_rows(self):
        from tempfile import TemporaryDirectory
        from imperium.broker import Broker, database
        from imperium.google_calendar import CalendarChangeReview, CalendarRetentionStore, GoogleCalendarFault

        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        clock=[20000]
        broker=Broker(directory.name, clock=lambda: clock[0])
        review=CalendarChangeReview(self.auth,retention=CalendarRetentionStore(broker))
        self.addCleanup(review.clear)
        generation=self.consent()
        args=dict(confirmed=True,expected_generation=generation)
        del self.payload['nextPageToken']
        review.begin(START,END,confirmed=True)
        review.retained_operation('retain',**args)
        clock[0]+=86400
        self.assertEqual(review.retained_operation('retained-status',confirmed=None,expected_generation=generation),
                         {'status':'not-retained'})
        with database(broker.task_path) as db:
            self.assertIsNotNone(db.execute("SELECT value FROM meta WHERE key='calendar_retained_review'").fetchone())
        with self.assertRaises(GoogleCalendarFault):
            review.retained_operation('restore',window=(START,END),**args)
        with database(broker.task_path) as db:
            self.assertIsNone(db.execute("SELECT value FROM meta WHERE key='calendar_retained_review'").fetchone())
        review.retained_operation('retain',**args)
        broker.quarantine_restore()
        with self.assertRaises(GoogleCalendarFault):
            review.retained_operation('restore',window=(START,END),**args)
        with self.assertRaises(GoogleCalendarFault):
            review.retained_operation('retain',**args)
        self.assertEqual(len(self.calls),1)

    def test_owned_calendar_retention_delete_works_after_disconnect_on_exact_date(self):
        from tempfile import TemporaryDirectory
        from imperium.broker import Broker, database

        self.channel.close()
        self.server.close()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        broker = Broker(directory.name)
        left,right=socket.socketpair()
        self.server=CanvasAuthControlService(left,'d'*32,None,broker=broker,calendar_client_id=CLIENT,
                                          _calendar_factory=lambda _client:self.auth)
        self.channel=CanvasAuthControlClient(right,'d'*32,None,gmail_only=True)
        self.addCleanup(self.server.close)
        self.addCleanup(self.channel.close)
        generation=self.consent()
        del self.payload['nextPageToken']
        args=dict(generation=generation,human_confirmed=True)
        window=dict(start=START,end=END)
        self.channel.request('calendar-change-begin',**args,**window)
        retain=self.channel.request('calendar-change-retain',**args)
        self.assertEqual(set(retain),{'profile','generation','status','expires'})
        self.assertEqual(retain['status'],'retained')
        status_args = {'generation': generation}
        saved = self.channel.request('calendar-change-retained-status', **status_args)
        self.assertRegex(saved['retained_version'], '^[a-f0-9]{64}$')
        self.assertEqual(saved, dict(profile='calendar-change-review-v1', generation=generation,
                                     status='retained-status', start=START, end=END, expires=retain['expires'],
                                     retained_version=saved['retained_version']))
        self.assertEqual(len(self.calls),1)
        self.channel.request('calendar-change-clear',**args)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-change-refresh',**args)
        restored=self.channel.request('calendar-change-restore',**args,**window)
        self.assertEqual((restored['status'],restored['start'],restored['end']),('restored',START,END))
        self.assertEqual(len(self.calls),1)
        self.payload['items'] = []
        self.assertEqual(self.channel.request('calendar-change-refresh', **args)['removed'], 1)
        self.channel.request('calendar-change-retain', **args)
        replacement_status = self.channel.request('calendar-change-retained-status', **status_args)
        self.assertNotEqual(replacement_status['retained_version'], saved['retained_version'])
        for proof in (saved['retained_version'], '', 'z' * 64):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('calendar-change-restore', **args, **window, retained_version=proof)
        restored = self.channel.request('calendar-change-restore', **args, **window,
                                       retained_version=replacement_status['retained_version'])
        self.assertEqual(restored['status'], 'restored')
        status=self.channel.request('calendar-disconnect',**args)
        current=dict(args,generation=status['generation'])
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-change-restore',**current,**window)
        self.google.identity['sub'] = 'another-verified-subject'
        replacement = dict(args, generation=self.consent())
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-change-restore',**replacement,**window)
        other = self.channel.request('calendar-change-retained-status', generation=replacement['generation'])
        self.assertEqual(other, dict(profile='calendar-change-review-v1', generation=replacement['generation'],
                                     status='not-retained'))
        status = self.channel.request('calendar-disconnect',**replacement)
        current = dict(args,generation=status['generation'])
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-change-delete-retained',**current,
                                 start='2030-03-11T06:00:00Z',end='2030-03-12T06:00:00Z')
        self.assertTrue(self.channel.request('calendar-change-delete-retained',**current,**window)['existed'])
        self.assertEqual(len(self.calls),2)
        with database(broker.task_path) as db:
            self.assertIsNone(db.execute("SELECT value FROM meta WHERE key='calendar_retained_review'").fetchone())

    def test_resumed_calendar_baseline_rechecks_retention_before_and_during_refresh(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from imperium.broker import Broker
        from imperium.google_calendar import CalendarChangeReview, CalendarRetentionStore, GoogleCalendarFault

        generation=self.consent()
        args=dict(confirmed=True,expected_generation=generation)
        del self.payload['nextPageToken']
        for timing in ('before','during','deleted','expired'):
            with self.subTest(timing=timing), TemporaryDirectory() as directory:
                clock=[20000]
                broker=Broker(directory,clock=lambda: clock[0])
                review=CalendarChangeReview(self.auth,retention=CalendarRetentionStore(broker))
                try:
                    review.begin(START,END,confirmed=True)
                    review.retained_operation('retain',**args)
                    review.clear()
                    review.retained_operation('restore',window=(START,END),**args)
                    count=len(self.calls)
                    if timing=='deleted':
                        other=CalendarChangeReview(self.auth,retention=CalendarRetentionStore(broker))
                        self.assertTrue(other.retained_operation('delete-retained',window=(START,END),**args)['existed'])
                    elif timing=='expired':
                        clock[0]+=86400
                    elif timing=='before':
                        broker.quarantine_restore()
                    if timing!='during':
                        with self.assertRaises(GoogleCalendarFault):
                            review.refresh(confirmed=True)
                    else:
                        def projected(*fields,**options):
                            result=primary_event_candidates(*fields,**options)
                            broker.quarantine_restore()
                            return result
                        with patch('imperium.google_calendar.primary_event_candidates',side_effect=projected):
                            with self.assertRaises(GoogleCalendarFault):
                                review.refresh(confirmed=True)
                    self.assertEqual(len(self.calls),count+(timing=='during'))
                finally:
                    review.clear()

    def test_busy_review_keeps_exact_eligible_intervals_and_checks_receipt(self):
        def event(id, start, end, **fields):
            return dict(id=id, start={'dateTime':start}, end={'dateTime':end}, **fields)

        early, late = '2030-03-10T10:00:00-05:00', '2030-03-10T11:00:00-05:00'
        rows = [event('eligible', early, late),
                event('same-time', '2030-03-10T15:00:00.0Z', '2030-03-10T16:00:00Z'),
                event('tentative', early, late, status='tentative'),
                event('transparent', early, late, transparency='transparent'),
                event('crosses-start', '2030-03-10T05:50:00Z', '2030-03-10T06:10:00Z'),
                event('fraction', '2030-03-10T17:00:00.5Z', '2030-03-10T18:00:00Z'),
                dict(id='all-day', start={'date':'2030-03-10'}, end={'date':'2030-03-11'})]
        payload = dict(kind='calendar#events', timeZone='America/Chicago', items=rows)
        result = dict(profile='calendar-primary-window-v1', generation=1, start=START, end=END,
                      **primary_event_candidates(payload, START, END))
        self.assertTrue(result['usable_complete'])
        self.assertEqual(reviewed_busy_intervals(result),
                         frozenset({('2030-03-10T15:00:00Z', '2030-03-10T16:00:00Z')}))
        self.assertIs(check_control_result(result), result)
        with_receipt = dict(result, calendar_receipt='a'*32)
        self.assertIs(check_control_result(with_receipt), with_receipt)
        with self.assertRaises(ValueError):
            check_control_result(dict(with_receipt, calendar_receipt='A'*32))
        with self.assertRaises(ValueError):
            check_control_result(dict(with_receipt, page_complete=False, usable_complete=False))
        with self.assertRaises(ValueError):
            check_control_result(dict(with_receipt, candidates=[]))

    def test_provider_unauthorized_retires_only_the_current_calendar_session(self):
        generation = self.consent()
        self.provider_status = 401
        for expected in (generation, generation+1):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('calendar-read-primary', generation=expected, human_confirmed=True,
                                     start=START, end=END)
        self.assertEqual(len(self.calls), 1)
        status = self.channel.request('calendar-status')
        self.assertEqual((status['phase'], status['generation'], status['email']),
                         ('disconnected', generation+1, None))
        self.assertEqual(self.channel.request('gmail-status')['phase'], 'unconfigured')

    def test_calendar_read_refuses_if_messages_request_changes_during_projection(self):
        worker, _, _, _, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        from unittest.mock import patch
        from imperium.google_calendar import reviewed_busy_intervals

        corrections = []

        def change_request(result):
            if not corrections:
                corrections.append(worker.receive('correct'))
            return reviewed_busy_intervals(result)

        with patch('imperium.google_calendar.reviewed_busy_intervals', side_effect=change_request):
            with self.assertRaises(CanvasControlFault):
                read(token)
        self.assertEqual(corrections, ['accepted'])
        self.assertEqual(worker.pending_calendar_request()['day'], '2030-03-11')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('messages-calendar-draft', token=token)

    def test_busy_calendar_read_does_not_retire_admitted_messages_read(self):
        self.check_busy_calendar_read_does_not_retire_admitted_messages_read(during_projection=False)

    def test_busy_calendar_read_during_projection_leaves_first_review_current(self):
        self.check_busy_calendar_read_does_not_retire_admitted_messages_read(during_projection=True)

    def check_busy_calendar_read_does_not_retire_admitted_messages_read(self, *, during_projection):
        from unittest.mock import patch
        worker, _, _, _, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        entered, release = Event(), Event()
        original = self.auth._connect

        def hold(host, *, timeout):
            if host == 'www.googleapis.com':
                entered.set()
                if not release.wait(5):
                    raise TimeoutError()
            return original(host, timeout=timeout)

        def project(result):
            if not entered.is_set():
                entered.set()
                if not release.wait(5):
                    raise TimeoutError()
            return reviewed_busy_intervals(result)

        hook = (patch('imperium.google_calendar.reviewed_busy_intervals', side_effect=project)
                if during_projection else patch.object(self.auth, '_connect', side_effect=hold))
        with hook, ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(read, token)
            try:
                self.assertTrue(entered.wait(3))
                with self.assertRaisesRegex(CanvasControlFault, 'auth-control-operation-refused'):
                    read(token)
                self.assertFalse(pending.done())
            finally:
                release.set()
            result = pending.result(timeout=5)

        self.assertEqual(len(self.calls), 1)
        self.assertTrue(result['messages_reply_available'])
        draft = self.channel.request('messages-calendar-draft', token=token)
        self.assertIn('Confirmed timed busy windows', draft['text'])

    def test_refused_calendar_connection_change_leaves_review_candidate_available(self):
        worker, _, _, _, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        result = read(token)
        self.assertTrue(result['messages_reply_available'])
        for operation in ('calendar-begin', 'calendar-disconnect'):
            with self.subTest(operation=operation):
                with self.assertRaises(CanvasControlFault):
                    self.channel.request(operation, generation=result['generation'] + 1, human_confirmed=True)
                draft = self.channel.request('messages-calendar-draft', token=token)
                self.assertIn('Confirmed timed busy windows', draft['text'])

    def test_calendar_disconnect_serialized_after_projection_retires_candidate(self):
        worker, _, _, _, read = self.messages_calendar_fixture()
        del self.payload['nextPageToken']
        self.assertEqual(worker.receive('start'), 'accepted')
        token = worker.pending_calendar_request()['token']
        result = read(token)
        self.assertTrue(result['messages_reply_available'])
        status = self.channel.request('calendar-disconnect', generation=result['generation'],
                                      human_confirmed=True)
        self.assertEqual(status['phase'], 'disconnected')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('messages-calendar-draft', token=token)

    def test_calendar_read_rechecks_authority_before_http_request(self):
        generation = self.consent()
        original = self.auth._connect

        def retired(host, *, timeout):
            connection = original(host, timeout=timeout)
            if host == 'www.googleapis.com':
                self.auth.disconnect()
            return connection

        self.auth._connect = retired
        with self.assertRaises(CanvasControlFault):
            self.channel.request('calendar-read-primary', generation=generation, human_confirmed=True,
                                 start=START, end=END)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.channel.request('calendar-status')['phase'], 'disconnected')

    def test_disconnect_during_provider_read_refuses_to_publish(self):
        generation = self.consent()
        entered, release = Event(), Event()
        connect = self.auth._connect
        def held(host, *, timeout):
            if host == 'www.googleapis.com':
                entered.set()
                if not release.wait(5):
                    raise TimeoutError()
            return connect(host, timeout=timeout)
        self.auth._connect = held
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.channel.request, 'calendar-read-primary', generation=generation,
                                  human_confirmed=True, start=START, end=END)
            try:
                self.assertTrue(entered.wait(3))
                self.channel.request('calendar-disconnect', generation=generation, human_confirmed=True)
            finally:
                release.set()
            with self.assertRaises(CanvasControlFault):
                pending.result(timeout=5)
