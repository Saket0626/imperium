"""Synthetic Google authorization and sender lifetime checks."""
import base64
import hashlib
from email import policy
from email.parser import BytesParser
from pathlib import Path
import tempfile
from http.client import HTTPConnection
from threading import Event, Thread
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from imperium.gmail_authorization import GmailAuthorization, GmailAuthorizationFault, GmailLoopback, GmailProtectedSender, GmailReviewedSend, SCOPES
from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute


class Response:
    status = 200

    def __init__(self, value):
        self.payload = json.dumps(value).encode()

    def getheader(self, name):
        return 'application/json' if name == 'Content-Type' else None

    def read(self, cap):
        return self.payload[:cap]


class ProtectedStore:
    def __init__(self):
        self.records = {}
        self.operations = []
        self.refuse_write = False

    def read(self, locator):
        self.operations.append('read')
        return self.records.get(locator)

    def compare_and_swap(self, locator, old, new):
        self.operations.append('cas')
        if self.refuse_write or self.records.get(locator) != old:
            return False
        if new is None:
            del self.records[locator]
        else:
            self.records[locator] = new
        return True


class GoogleAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.calls = []
        self.token = dict(access_token='test-access', refresh_token='test-refresh',
                          scope=' '.join(SCOPES), expires_in=60, token_type='Bearer')
        self.identity = dict(email='student@example.test', sub='google-subject', email_verified=True)
        self.auth = GmailAuthorization('test-client.apps.googleusercontent.com', connect=self.connect,
                                       clock=lambda: self.now)

    def connect(self, host, *, timeout):
        fixture = self

        class Connection:
            def request(self, method, path, body=None, headers=None):
                fixture.calls.append((host, method, path, body, headers))

            def getresponse(self):
                payload = {'oauth2.googleapis.com': fixture.token,
                           'openidconnect.googleapis.com': fixture.identity,
                           'gmail.googleapis.com': {'id': 'synthetic-id'}}[host]
                return Response(payload)

            def close(self):
                pass

        return Connection()

    def test_workspace_reports_only_selected_grants_for_the_expected_account(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization
        from imperium.gmail_inbox import METADATA_SCOPE
        from imperium.google_calendar import OWNED_EVENT_SCOPE

        identity_scopes = SCOPES[:2]
        for label, scopes, subject, expected in (
                ('partial', (*identity_scopes, OWNED_EVENT_SCOPE), 'google-subject', ('calendar-read',)),
                ('full', (*SCOPES, OWNED_EVENT_SCOPE), 'google-subject', ('gmail-send', 'calendar-read')),
                ('wrong-account', (*SCOPES, OWNED_EVENT_SCOPE), 'other-subject', None),
                ('identity-only', identity_scopes, 'google-subject', None),
                ('unrequested', (*SCOPES, METADATA_SCOPE), 'google-subject', None)):
            with self.subTest(label=label):
                auth = GoogleWorkspaceAuthorization('test-client.apps.googleusercontent.com',
                    purposes=('gmail-send', 'calendar-read'), expected_subject='google-subject',
                    connect=self.connect, clock=lambda: self.now)
                self.token['scope'] = ' '.join(scopes)
                self.identity['sub'] = subject
                start = auth.begin(43123, human_confirmed=True)
                query = parse_qs(urlsplit(start['authorization_url']).query)
                self.assertEqual(set(query['scope'][0].split()), {*SCOPES, OWNED_EVENT_SCOPE})
                callback = query['redirect_uri'][0] + '?' + urlencode(dict(state=query['state'][0], code='test-code'))
                if expected is None:
                    with self.assertRaises(GmailAuthorizationFault):
                        auth.complete(callback, generation=start['generation'])
                    self.assertEqual(auth.status()['granted_purposes'], ())
                    self.assertEqual(auth.status()['phase'], 'disconnected')
                else:
                    status = auth.complete(callback, generation=start['generation'])
                    self.assertEqual(status['granted_purposes'], expected)
                    self.assertNotIn(self.token['access_token'], repr(status))
                    auth.disconnect()
                    self.assertEqual(auth.status()['granted_purposes'], ())

    def test_workspace_expired_consent_can_restart_without_redeeming_old_callback(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization

        auth = GoogleWorkspaceAuthorization('test-client.apps.googleusercontent.com',
            purposes=('gmail-send',), connect=self.connect, clock=lambda: self.now)
        original = auth.begin(43123, human_confirmed=True)
        query = parse_qs(urlsplit(original['authorization_url']).query)
        callback = query['redirect_uri'][0] + '?' + urlencode(dict(state=query['state'][0], code='old'))
        self.assertEqual(auth.status()['phase'], 'awaiting-consent')
        self.now += 180
        self.assertEqual(auth.status()['phase'], 'disconnected')
        replacement = auth.begin(43124, human_confirmed=True)
        with self.assertRaises(GmailAuthorizationFault):
            auth.complete(callback, generation=original['generation'])
        self.assertEqual(self.calls, [])
        self.assertEqual(auth.status()['generation'], replacement['generation'])
        self.assertEqual(auth.status()['phase'], 'awaiting-consent')

    def test_workspace_loopback_completes_partial_consent_once(self):
        from contextlib import closing
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization, GoogleWorkspaceLoopback

        auth = GoogleWorkspaceAuthorization('test-client.apps.googleusercontent.com',
            purposes=('gmail-send', 'calendar-read'), connect=self.connect, clock=lambda: self.now)
        listener = GoogleWorkspaceLoopback(auth, human_confirmed=True)
        self.addCleanup(listener.close)
        query = parse_qs(urlsplit(listener.request['authorization_url']).query)
        redirect = urlsplit(query['redirect_uri'][0])
        self.assertEqual(redirect.path, '/workspace/oauth/callback')
        target = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='synthetic'))
        for callback, expected in ((target + '&error=access_denied', 400),
                                   (target + '&prompt=%FF', 400),
                                   (target, 200), (target, 400)):
            with closing(HTTPConnection(redirect.hostname, redirect.port, timeout=3)) as connection:
                connection.request('GET', callback)
                with closing(connection.getresponse()) as response:
                    self.assertEqual(response.status, expected)
                    body = response.read()
                    self.assertIn(b'Return to VANCE.', body)
                    self.assertNotIn(self.token['access_token'].encode(), body)
                    self.assertNotIn(b'synthetic', body)
            if callback != target:
                self.assertEqual(self.calls, [])
                self.assertEqual(auth.status()['phase'], 'awaiting-consent')
        self.assertEqual(auth.status()['granted_purposes'], ('gmail-send',))
        self.assertEqual([call[0] for call in self.calls],
                         ['oauth2.googleapis.com', 'openidconnect.googleapis.com'])
        listener.close()
        auth.disconnect()
        self.assertEqual(auth.status()['granted_purposes'], ())

    def test_workspace_valid_callback_waits_for_previous_response_cleanup(self):
        from contextlib import closing
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization, GoogleWorkspaceLoopback

        auth = GoogleWorkspaceAuthorization('test-client.apps.googleusercontent.com',
            purposes=('gmail-send', 'calendar-read'), connect=self.connect, clock=lambda: self.now)
        listener = GoogleWorkspaceLoopback(auth, human_confirmed=True)
        self.addCleanup(listener.close)
        server = listener._server
        cleanup_started = Event()
        release_cleanup = Event()
        next_request = Event()
        callback_finished = Event()
        shutdown_request = server.shutdown_request
        process_request = server.process_request

        def hold_first_cleanup(request):
            if not cleanup_started.is_set():
                cleanup_started.set()
                release_cleanup.wait(2)
            return shutdown_request(request)

        def observe_next_request(request, address):
            if cleanup_started.is_set():
                next_request.set()
            return process_request(request, address)

        def release_after_next_request():
            next_request.wait(2)
            callback_finished.wait(.05)
            release_cleanup.set()

        query = parse_qs(urlsplit(listener.request['authorization_url']).query)
        redirect = urlsplit(query['redirect_uri'][0])
        target = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='synthetic'))

        def request(path):
            with closing(HTTPConnection(redirect.hostname, redirect.port, timeout=3)) as connection:
                connection.request('GET', path)
                with closing(connection.getresponse()) as response:
                    response.read()
                    return response.status

        with patch.object(server, 'shutdown_request', side_effect=hold_first_cleanup), \
                patch.object(server, 'process_request', side_effect=observe_next_request):
            self.assertEqual(request(target + '&error=access_denied'), 400)
            self.assertTrue(cleanup_started.wait(2))
            releaser = Thread(target=release_after_next_request)
            releaser.start()
            try:
                self.assertEqual(request(target), 200)
            finally:
                callback_finished.set()
                release_cleanup.set()
                releaser.join(3)
            self.assertFalse(releaser.is_alive())

        self.assertEqual(auth.status()['granted_purposes'], ('gmail-send',))
        self.assertEqual([call[0] for call in self.calls],
                         ['oauth2.googleapis.com', 'openidconnect.googleapis.com'])

    def begin(self):
        start = self.auth.begin(43123, human_confirmed=True)
        url = urlsplit(start['authorization_url'])
        self.assertEqual((url.scheme, url.netloc), ('https', 'accounts.google.com'))
        query = {key: value[0] for key, value in parse_qs(url.query).items()}
        self.assertEqual(set(query['scope'].split()), set(SCOPES))
        self.assertEqual(query['redirect_uri'], 'http://127.0.0.1:43123/gmail/oauth/callback')
        callback = query['redirect_uri'] + '?' + urlencode(dict(state=query['state'], code='test-code'))
        return start['generation'], query, callback

    def retain_fixture(self, admission=None):
        backend = ProtectedStore()
        binding = GmailProtectedSender('test-client.apps.googleusercontent.com', 'google-subject', backend,
                                       admission or (lambda _binding, _operation: True))
        generation, _, callback = self.begin()
        self.auth.complete(callback, generation=generation)
        self.auth.retain_sender(binding, generation=generation, subject='google-subject')
        return backend, binding, generation

    def restart(self):
        return GmailAuthorization('test-client.apps.googleusercontent.com', connect=self.connect,
                                  clock=lambda: self.now)

    def test_protected_sender_requires_separate_admission_and_exact_binding(self):
        backend = ProtectedStore()
        subject = 'google-subject'
        allowed = set()
        admit = lambda _binding, operation: operation in allowed
        store = GmailProtectedSender('test-client.apps.googleusercontent.com', subject, backend, admit)
        other = GmailProtectedSender('other-client.apps.googleusercontent.com', subject, backend, admit)
        another_user = GmailProtectedSender('test-client.apps.googleusercontent.com', 'other-user', backend, admit)
        self.assertEqual(len({store.locator, other.locator, another_user.locator}), 3)
        generation, _, callback = self.begin()
        self.auth.complete(callback, generation=generation)
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.retain_sender(store, generation=generation, subject=subject)
        allowed.add('retain-sender')
        for binding, supplied in ((other, subject), (another_user, subject), (store, 'other-user')):
            with self.assertRaises(GmailAuthorizationFault):
                self.auth.retain_sender(binding, generation=generation, subject=supplied)
        self.assertEqual(backend.operations, [])
        self.auth.retain_sender(store, generation=generation, subject=subject)
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.retain_sender(store, generation=generation, subject=subject)
        restarted = self.restart()
        before = list(self.calls)
        with self.assertRaises(GmailAuthorizationFault):
            restarted.resume_sender(store, generation=0, subject=subject)
        self.assertEqual(self.calls, before)
        self.assertEqual(restarted.status()['phase'], 'disconnected')
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.forget_sender(store, generation=generation, subject=subject)
        allowed.add('forget-sender')
        self.auth.forget_sender(store, generation=generation, subject=subject)
        self.assertEqual(backend.records, {})
        self.assertEqual(self.auth.status()['phase'], 'connected')

    def test_protected_resume_uses_same_identity_and_commits_omitted_or_new_refresh(self):
        backend, store, generation = self.retain_fixture()
        subject = 'google-subject'
        self.assertNotIn(b'test-access', backend.records[store.locator])
        old = backend.records[store.locator]
        self.now += 61
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.refresh_for_review(generation=generation, subject=subject, current=lambda: True)
        self.token.pop('refresh_token')
        restarted = self.restart()
        status = restarted.resume_sender(store, generation=0, subject=subject)
        self.assertEqual((status['generation'], status['email']), (1, 'student@example.test'))
        self.assertNotIn('test-refresh', repr(status))
        self.assertNotEqual(old, backend.records[store.locator])
        self.assertEqual(json.loads(backend.records[store.locator])['refresh'], 'test-refresh')
        self.token['refresh_token'] = 'test-replacement'
        self.now += 61
        status = restarted.resume_sender(store, generation=1, subject=subject)
        self.assertEqual(status['generation'], 2)
        self.assertEqual(json.loads(backend.records[store.locator])['refresh'], 'test-replacement')
        self.assertFalse(any(call[0] == 'gmail.googleapis.com' for call in self.calls))

    def test_protected_resume_drift_consumes_record_and_never_publishes_sender(self):
        for field, value in (('sub', 'other-subject'), ('email', 'changed@example.test'),
                             ('email_verified', False), ('scope', 'openid')):
            with self.subTest(field=field):
                self.auth = self.restart()
                self.identity.update(sub='google-subject', email='student@example.test', email_verified=True)
                self.token.update(scope=' '.join(SCOPES))
                backend, store, _ = self.retain_fixture()
                target = self.token if field == 'scope' else self.identity
                target[field] = value
                restarted = self.restart()
                with self.assertRaises(GmailAuthorizationFault):
                    restarted.resume_sender(store, generation=0, subject='google-subject')
                marker = backend.records[store.locator]
                self.assertEqual(json.loads(marker)['phase'], 'in-flight')
                self.assertNotIn(b'test-refresh', marker)
                self.assertEqual(restarted.status()['phase'], 'disconnected')
                before = len(self.calls)
                with self.assertRaises(GmailAuthorizationFault):
                    restarted.resume_sender(store, generation=1, subject='google-subject')
                self.assertEqual(len(self.calls), before)

    def test_disconnect_during_protected_resume_does_not_republish_or_restore_old_record(self):
        backend, store, _ = self.retain_fixture()
        entered, release = Event(), Event()
        restarted = self.restart()
        def held(host, *, timeout):
            if host == 'oauth2.googleapis.com':
                entered.set()
                if not release.wait(2):
                    raise AssertionError('resume test transport timeout')
            return self.connect(host, timeout=timeout)
        restarted._connect = held
        failures = []
        def resume():
            try:
                restarted.resume_sender(store, generation=0, subject='google-subject')
            except GmailAuthorizationFault as exc:
                failures.append(str(exc))
        worker = Thread(target=resume)
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertEqual(json.loads(backend.records[store.locator])['phase'], 'in-flight')
            restarted.disconnect()
        finally:
            release.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(failures, ['gmail-protected-resume-unavailable'])
        self.assertEqual(restarted.status()['phase'], 'disconnected')
        self.assertEqual(json.loads(backend.records[store.locator])['phase'], 'in-flight')

    def test_retired_saved_sender_resume_stops_before_the_next_http_request(self):
        for blocked_host, expected in (('oauth2.googleapis.com', []),
                                       ('openidconnect.googleapis.com', ['oauth2.googleapis.com'])):
            with self.subTest(host=blocked_host):
                self.setUp()
                backend, store, _ = self.retain_fixture()
                restarted = self.restart()
                original = restarted._connect

                def retire(host, *, timeout):
                    connection = original(host, timeout=timeout)
                    if host == blocked_host:
                        restarted.disconnect()
                    return connection

                restarted._connect = retire
                prior = len(self.calls)
                with self.assertRaises(GmailAuthorizationFault):
                    restarted.resume_sender(store, generation=0, subject='google-subject')
                self.assertEqual([request[0] for request in self.calls[prior:]], expected)
                self.assertEqual(restarted.status()['phase'], 'disconnected')
                self.assertEqual(json.loads(backend.records[store.locator])['phase'], 'in-flight')

    def test_inconsistent_display_metadata_refuses_before_exchange_or_mutation(self):
        backend, store, _ = self.retain_fixture()
        restarted = self.restart()
        before = backend.records.copy()
        calls = self.calls[:]
        for action in (restarted.resume_sender, restarted.forget_sender):
            with self.assertRaises(GmailAuthorizationFault):
                action(store, generation=0, subject='google-subject', expected_email='another@example.test')
            self.assertEqual(backend.records, before)
            self.assertEqual(self.calls, calls)
        self.assertEqual(restarted.status()['generation'], 0)

    def test_resume_never_publishes_before_commit_or_after_admission_retires(self):
        for retire in (False, True):
            with self.subTest(retire=retire):
                self.auth = self.restart()
                allowed = {'retain-sender', 'resume-sender'}
                backend, store, _ = self.retain_fixture(lambda _binding, operation: operation in allowed)
                swap = backend.compare_and_swap
                def commit(locator, old, new):
                    if old is not None and json.loads(old)['phase'] == 'in-flight':
                        if not retire:
                            return False
                        changed = swap(locator, old, new)
                        allowed.discard('resume-sender')
                        return changed
                    return swap(locator, old, new)
                backend.compare_and_swap = commit
                restarted = self.restart()
                with self.assertRaises(GmailAuthorizationFault):
                    restarted.resume_sender(store, generation=0, subject='google-subject')
                self.assertEqual(restarted.status()['phase'], 'disconnected')
                self.assertEqual(json.loads(backend.records[store.locator])['phase'],
                                 'ready' if retire else 'in-flight')

    def test_callback_stops_after_source_changes_during_provider_read(self):
        for allowed_calls in (1, 2):
            with self.subTest(allowed_calls=allowed_calls):
                self.setUp()
                generation, _, callback = self.begin()
                with self.assertRaises(GmailAuthorizationFault):
                    self.auth.complete(callback, generation=generation,
                                       source_current=lambda: len(self.calls) < allowed_calls)
                self.assertEqual(len(self.calls), allowed_calls)
                self.assertEqual(self.auth.status()['phase'], 'disconnected')
                self.assertIsNone(self.auth.status()['email'])

    def test_callback_rechecks_source_at_both_http_boundaries(self):
        for blocked_host, expected in (('oauth2.googleapis.com', []),
                                       ('openidconnect.googleapis.com', ['oauth2.googleapis.com'])):
            with self.subTest(host=blocked_host):
                self.setUp()
                current = True
                connect = self.connect

                def retire(host, *, timeout):
                    nonlocal current
                    if host == blocked_host:
                        current = False
                    return connect(host, timeout=timeout)

                self.auth._connect = retire
                generation, _, callback = self.begin()
                with self.assertRaises(GmailAuthorizationFault):
                    self.auth.complete(callback, generation=generation, source_current=lambda: current)
                self.assertEqual([request[0] for request in self.calls], expected)
                self.assertEqual(self.auth.status()['phase'], 'disconnected')

    def test_callback_does_not_submit_identity_request_after_token_expiry(self):
        connect = self.connect

        def expire(host, *, timeout):
            if host == 'openidconnect.googleapis.com':
                self.now += self.token['expires_in']
            return connect(host, timeout=timeout)

        self.auth._connect = expire
        generation, _, callback = self.begin()
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.complete(callback, generation=generation)
        self.assertEqual([request[0] for request in self.calls], ['oauth2.googleapis.com'])
        self.assertEqual(self.auth.status()['phase'], 'disconnected')

    def test_exact_callback_pkce_and_scope_connect_without_returning_credentials(self):
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.begin(43123, human_confirmed=False)
        generation, query, callback = self.begin()
        for wrong in (callback.replace('43123', '43124'), callback + '&state=duplicate',
                      callback.replace(query['state'], 'z'*43), callback + '&error=access_denied',
                      callback + '&prompt=%FF', callback + '&prompt=%XZ'):
            with self.assertRaises(GmailAuthorizationFault):
                self.auth.complete(wrong, generation=generation)
        self.assertEqual(self.calls, [])
        status = self.auth.complete(callback, generation=generation)
        self.assertEqual(status['email'], 'student@example.test')
        self.assertEqual(status['phase'], 'connected')
        self.assertNotIn('test-access', repr(status))
        self.assertNotIn('test-refresh', repr(status))
        exchange, identity = self.calls
        self.assertEqual(exchange[:3], ('oauth2.googleapis.com', 'POST', '/token'))
        form = {key: value[0] for key, value in parse_qs(exchange[3]).items()}
        self.assertEqual(form['redirect_uri'], query['redirect_uri'])
        digest = hashlib.sha256(form['code_verifier'].encode()).digest()
        self.assertEqual(base64.urlsafe_b64encode(digest).decode().rstrip('='), query['code_challenge'])
        self.assertEqual(identity[:3], ('openidconnect.googleapis.com', 'GET', '/v1/userinfo'))
        self.assertEqual(identity[4]['Authorization'], 'Bearer test-access')
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.complete(callback, generation=generation)
        self.assertEqual(len(self.calls), 2)

    def test_wrong_scope_or_unverified_identity_fails_closed(self):
        for change in ('extra-scope', 'unverified'):
            with self.subTest(change=change):
                generation, _, callback = self.begin()
                self.token['scope'] = ' '.join(SCOPES) + (' extra-scope' if change == 'extra-scope' else '')
                self.identity['email_verified'] = change != 'unverified'
                with self.assertRaises(GmailAuthorizationFault):
                    self.auth.complete(callback, generation=generation)
                self.assertIsNone(self.auth.status()['email'])
        self.assertEqual([entry[0] for entry in self.calls],
                         ['oauth2.googleapis.com', 'oauth2.googleapis.com', 'openidconnect.googleapis.com'])

    def test_renewal_refuses_another_account_and_a_changed_scope(self):
        generation, _, callback = self.begin()
        self.auth.complete(callback, generation=generation)
        self.now += 61
        self.token['access_token'] = 'replacement'
        self.token['scope'] = ' '.join(SCOPES[:-1])
        self.identity['sub'] = 'other-subject'
        for scopes, calls in ((' '.join(SCOPES[:-1]), 3), (' '.join(SCOPES), 5)):
            self.token['scope'] = scopes
            with self.subTest(scopes=scopes), self.assertRaises(GmailAuthorizationFault):
                self.auth.refresh_for_review(generation=generation, subject='google-subject', current=lambda: True)
            self.assertEqual(len(self.calls), calls)
            self.assertEqual(self.auth.status()['phase'], 'expired')
            self.assertEqual(self.auth.status()['subject'], 'google-subject')

    def test_sender_is_current_subject_only_and_disconnect_retires_a_held_adapter(self):
        generation, _, callback = self.begin()
        self.auth.complete(callback, generation=generation)
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.sender(generation=generation, subject='different-account')
        sender = self.auth.sender(generation=generation, subject='google-subject')
        self.assertEqual(sender.sender, 'student@example.test')
        self.auth.disconnect()
        with self.assertRaises(ValueError):
            sender.submit('fingerprint', ('teacher@example.test', 'Subject', 'Body'))
        self.assertEqual(len(self.calls), 2)

    def test_only_the_current_google_denial_is_reported_and_retry_requires_a_new_review(self):
        generation, query, _ = self.begin()
        denial = query['redirect_uri'] + '?' + urlencode(dict(error='access_denied', state=query['state']))
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.complete(denial.replace(query['state'], 'z'*43), generation=generation)
        self.assertEqual(self.auth.status()['phase'], 'awaiting-consent')
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.complete(denial, generation=generation)
        self.assertEqual(self.auth.status()['phase'], 'consent-declined')
        self.assertIsNone(self.auth.status()['email'])
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.begin(43123, human_confirmed=False)
        new_generation, _, _ = self.begin()
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.complete(denial, generation=new_generation)
        self.assertEqual(self.auth.status()['phase'], 'awaiting-consent')
        self.assertEqual(self.calls, [])

    def test_expired_callback_does_not_exchange(self):
        generation, _, callback = self.begin()
        self.now += 181
        with self.assertRaises(GmailAuthorizationFault):
            self.auth.complete(callback, generation=generation)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.auth.status()['phase'], 'disconnected')


    def test_loopback_host_and_state_are_required_and_response_keeps_code_private(self):
        listener = GmailLoopback(self.auth, human_confirmed=True)
        self.addCleanup(listener.close)
        url = urlsplit(listener.request['authorization_url'])
        query = parse_qs(url.query)
        redirect = urlsplit(query['redirect_uri'][0])
        path = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='test-code'))

        def callback(host):
            connection = HTTPConnection('127.0.0.1', redirect.port, timeout=3)
            try:
                connection.request('GET', path, headers={'Host': host})
                response = connection.getresponse()
                return response.status, response.read(), response.getheader('Cache-Control')
            finally:
                connection.close()

        self.assertEqual(callback('elsewhere.example')[0], 400)
        self.assertEqual(self.calls, [])
        status, body, cache = callback(redirect.netloc)
        self.assertEqual((status, cache), (200, 'no-store'))
        self.assertNotIn(b'test-code', body)
        self.assertEqual(callback(redirect.netloc)[0], 400)
        listener.close()
        self.assertEqual(self.auth.status()['phase'], 'connected')
        self.assertEqual(len(self.calls), 2)

    def test_closing_listener_retires_pending_authorization(self):
        listener = GmailLoopback(self.auth, human_confirmed=True)
        self.addCleanup(listener.close)
        listener.close()
        self.assertEqual(self.auth.status()['phase'], 'disconnected')
        self.assertEqual(self.calls, [])

    def test_stop_during_token_exchange_cannot_publish_sender(self):
        dispatched, release, done = Event(), Event(), Event()
        base = self.auth._connect

        def connect(host, *, timeout):
            connection = base(host, timeout=timeout)
            if host == 'oauth2.googleapis.com':
                response = connection.getresponse

                def held_response():
                    dispatched.set()
                    if not release.wait(4):
                        raise TimeoutError()
                    return response()

                connection.getresponse = held_response
            return connection

        self.auth._connect = connect
        listener = GmailLoopback(self.auth, human_confirmed=True)
        self.addCleanup(listener.close)
        query = parse_qs(urlsplit(listener.request['authorization_url']).query)
        redirect = urlsplit(query['redirect_uri'][0])
        path = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='test-code'))

        def callback():
            connection = HTTPConnection('127.0.0.1', redirect.port, timeout=4)
            try:
                connection.request('GET', path)
                response = connection.getresponse()
                response.read()
            finally:
                connection.close()
                done.set()

        worker = Thread(target=callback, daemon=True)
        worker.start()
        try:
            self.assertTrue(dispatched.wait(2))
            listener.close()
            self.assertEqual(self.auth.status()['phase'], 'disconnected')
        finally:
            release.set()
            worker.join(5)
        self.assertTrue(done.is_set())
        self.assertEqual(self.auth.status()['phase'], 'disconnected')
        self.assertEqual([call[0] for call in self.calls], ['oauth2.googleapis.com'])

    def test_workspace_review_requires_send_scope_and_exact_current_approval(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization
        from imperium.google_calendar import OWNED_EVENT_SCOPE

        for allowed in (False, True):
            with self.subTest(send_granted=allowed), tempfile.TemporaryDirectory() as directory:
                auth = GoogleWorkspaceAuthorization('test-client.apps.googleusercontent.com',
                    purposes=('gmail-send', 'calendar-read'), connect=self.connect, clock=lambda: self.now)
                self.token['scope'] = ' '.join(SCOPES if allowed else (*SCOPES[:2], OWNED_EVENT_SCOPE))
                start = auth.begin(43123, human_confirmed=True)
                query = parse_qs(urlsplit(start['authorization_url']).query)
                account = auth.complete(query['redirect_uri'][0] + '?' + urlencode(
                    dict(state=query['state'][0], code='test-code')), generation=start['generation'])
                flow = GmailReviewedSend(auth, Path(directory) / 'gmail.sqlite3', clock=lambda: self.now)
                fields = dict(recipient='teacher@example.test', subject='Deadline',
                              body='Could I confirm the deadline?', source_current=lambda: True)
                if not allowed:
                    with self.assertRaises(GmailAuthorizationFault):
                        flow.prepare(**fields)
                    with self.assertRaises(GmailAuthorizationFault):
                        auth.sender(generation=account['generation'], subject=account['subject'])
                else:
                    review = flow.prepare(**fields)
                    with self.assertRaises(GmailAuthorizationFault):
                        flow.submit(dict(review, body='Substituted'), human_confirmed=True)
                    review = flow.prepare(**fields)
                    original_time = self.now
                    self.now = auth._account.expires_at
                    with self.assertRaises(GmailAuthorizationFault):
                        flow.submit(review, human_confirmed=True)
                    with self.assertRaises(GmailAuthorizationFault):
                        flow.prepare(**fields)
                    self.now = original_time
                    self.assertFalse(any(call[0] == 'gmail.googleapis.com' for call in self.calls))
                    result = flow.submit(flow.prepare(**fields), human_confirmed=True)
                    self.assertEqual(result.status, 'gmail-accepted')
                self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.calls), int(allowed))

    def test_review_binds_sender_and_exact_message_and_replay_is_journaled(self):
        generation, _, callback = self.begin()
        self.auth.complete(callback, generation=generation)
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / 'gmail.sqlite3'
            flow = GmailReviewedSend(self.auth, journal, clock=lambda: self.now)
            fields = dict(recipient='teacher@example.test', subject='Homework 6',
                          body='Could I ask about the deadline?', source_current=lambda: True)
            review = flow.prepare(**fields)
            self.assertEqual(review['sender'], 'student@example.test')
            with self.assertRaises(GmailAuthorizationFault):
                flow.submit(dict(review, body='changed'), human_confirmed=True)
            with self.assertRaises(GmailAuthorizationFault):
                flow.submit(review, human_confirmed=True)
            self.assertFalse(journal.exists())
            self.assertEqual(flow.sender_activity(), {"accepted": 0, "refused": 0, "unconfirmed": 0})
            self.assertFalse(journal.exists())
            review = flow.prepare(**fields)
            result = flow.submit(review, human_confirmed=True)
            self.assertEqual(result.status, 'gmail-accepted')
            self.assertEqual(result.receipt.message_id, 'synthetic-id')
            reconstructed = GmailReviewedSend(self.auth, journal, clock=lambda: self.now)
            previous = reconstructed.submit(reconstructed.prepare(**fields), human_confirmed=True)
            self.assertEqual(previous.status, 'gmail-already-accepted')
            self.assertEqual(previous.receipt, result.receipt)
            self.assertEqual(reconstructed.sender_activity(), {"accepted": 1, "refused": 0, "unconfirmed": 0})
            self.auth.disconnect()
            with self.assertRaisesRegex(GmailAuthorizationFault, "gmail-activity-unavailable"):
                reconstructed.sender_activity()

        requests = [entry for entry in self.calls if entry[0] == 'gmail.googleapis.com']
        self.assertEqual(len(requests), 1)
        message = BytesParser(policy=policy.default).parsebytes(
            base64.urlsafe_b64decode(json.loads(requests[0][3])['raw']))
        self.assertEqual(str(message['From']), 'student@example.test')
        self.assertEqual(str(message['To']), fields['recipient'])
        self.assertEqual(str(message['Subject']), fields['subject'])
        self.assertEqual(message.get_content().strip(), fields['body'])

    def test_recorded_outcome_is_exact_read_only_and_does_not_consume_send_review(self):
        generation, _, callback = self.begin()
        self.auth.complete(callback, generation=generation)
        fields = dict(recipient='teacher@example.test', subject='Homework', body='Question',
                      source_current=lambda: True)
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / 'gmail.sqlite3'
            flow = GmailReviewedSend(self.auth, journal)
            pending = flow.prepare(**fields)
            before = list(self.calls)
            self.assertEqual(flow.recorded_outcome(**fields).status, 'gmail-journal-missing')
            self.assertFalse(journal.exists())
            self.assertEqual(self.calls, before)
            sent = flow.submit(pending, human_confirmed=True)
            self.assertEqual(sent.status, 'gmail-accepted')
            before = list(self.calls)
            original = journal.read_bytes()
            reopened = GmailReviewedSend(self.auth, journal)
            accepted = reopened.recorded_outcome(**fields)
            self.assertEqual(accepted.status, 'gmail-already-accepted')
            self.assertEqual(accepted.receipt, sent.receipt)
            self.assertEqual(reopened.recorded_outcome(**dict(fields, body='Changed')).status,
                             'gmail-journal-missing')
            self.assertEqual(reopened.recorded_outcome(**dict(fields, recipient='other@example.test')).status,
                             'gmail-journal-missing')
            account = self.auth.status()
            with patch.object(self.auth, 'send_status', return_value=dict(account, subject='other-account')):
                self.assertEqual(reopened.recorded_outcome(**fields).status, 'gmail-journal-missing')
            with patch.object(self.auth, 'send_status', side_effect=(account, dict(account, subject='other-account'))):
                with self.assertRaises(GmailAuthorizationFault):
                    reopened.recorded_outcome(**fields)
            current = iter((True, False))
            with self.assertRaises(GmailAuthorizationFault):
                reopened.recorded_outcome(**dict(fields, source_current=lambda: next(current)))
            self.assertEqual(self.calls, before)
            self.assertEqual(journal.read_bytes(), original)

    def test_messages_grant_replacement_fences_an_already_prepared_gmail_review(self):
        generation, _, callback = self.begin()
        self.auth.complete(callback, generation=generation)
        route = MessagesRoute('assistant', 'conversation', 'participant')
        grant = 'first-grant'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            journal = root / 'gmail.sqlite3'
            worker = MessagesConversation(root / 'messages.sqlite3', route, None,
                                          verify=lambda event: event, authorized=lambda _: grant, submit=lambda _route, _grant, _event, _text, authorize: authorize())
            event = MessagesEvent(route, 'initial-request', 'Email my professor that I cannot attend.')
            self.assertEqual(worker.receive(event), 'accepted')
            origin = worker.claim_professor_review(route, event.identifier)
            flow = GmailReviewedSend(self.auth, journal)
            review = flow.prepare(recipient='teacher@example.test', subject='Class',
                                  body='I cannot attend.', source_current=origin.source_current)
            grant = 'second-grant'
            with self.assertRaisesRegex(GmailAuthorizationFault, 'gmail-review-no-longer-current'):
                flow.submit(review, human_confirmed=True)
            self.assertFalse(journal.exists())
            self.assertFalse(any(entry[0] == 'gmail.googleapis.com' for entry in self.calls))

            renewed = MessagesEvent(route, 'new-request', event.text)
            self.assertEqual(worker.receive(renewed), 'accepted')
            origin = worker.claim_professor_review(route, renewed.identifier)
            review = flow.prepare(recipient='teacher@example.test', subject='Class',
                                  body='I cannot attend.', source_current=origin.source_current)
            self.assertEqual(flow.submit(review, human_confirmed=True).status, 'gmail-accepted')
        self.assertEqual(sum(entry[0] == 'gmail.googleapis.com' for entry in self.calls), 1)

    def test_matching_cancel_retires_claimed_review_before_provider_dispatch(self):
        generation, _, callback = self.begin()
        self.auth.complete(callback, generation=generation)
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / 'gmail.sqlite3'
            flow = GmailReviewedSend(self.auth, journal)
            review = flow.prepare(recipient='teacher@example.test', subject='Homework',
                                  body='Question', source_current=lambda: True)
            sender = self.auth.sender

            def cancel_before_dispatch(**kwargs):
                flow.cancel(review_id=review['review_id'])
                return sender(**kwargs)

            with patch.object(self.auth, 'sender', side_effect=cancel_before_dispatch):
                with self.assertRaisesRegex(GmailAuthorizationFault, 'gmail-review-no-longer-current'):
                    flow.submit(review, human_confirmed=True)
            self.assertFalse(journal.exists())
        self.assertFalse(any(entry[0] == 'gmail.googleapis.com' for entry in self.calls))

    def test_revoked_source_and_disconnected_sender_invalidate_review(self):
        generation, _, callback = self.begin()
        self.auth.complete(callback, generation=generation)
        allowed = True
        fields = dict(recipient='teacher@example.test', subject='Homework',
                      body='Question', source_current=lambda: allowed)
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / 'gmail.sqlite3'
            flow = GmailReviewedSend(self.auth, journal, clock=lambda: self.now)
            review = flow.prepare(**fields)
            allowed = False
            with self.assertRaises(GmailAuthorizationFault):
                flow.submit(review, human_confirmed=True)
            allowed = True
            review = flow.prepare(**fields)
            self.auth.disconnect()
            with self.assertRaises(GmailAuthorizationFault):
                flow.submit(review, human_confirmed=True)
            self.assertFalse(journal.exists())
        self.assertEqual(len(self.calls), 2)
