"""Exact-message review over the private socket, with no external network."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from threading import Event
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit
from http.client import HTTPConnection
from unittest.mock import patch

from imperium.gmail_authorization import GmailProtectedSender
from imperium.messages_conversation import MessagesConversation, MessagesEvent, MessagesRoute
from imperium.native_web import CanvasControlFault
from tools.runtime_control import canvas_request
from tests import test_canvas_tutoring_channel as canvas
from tests import test_gmail_authorization as google


class OwnedReviewTests(unittest.TestCase):
    scopes = canvas.TutoringChannelTests.scopes
    setUp = canvas.TutoringChannelTests.setUp
    client = canvas.TutoringChannelTests.client

    def gmail_factory(self, client_id):
        self.google = google.GoogleAuthorizationTests()
        self.google.setUp()
        return self.google.auth

    def connect_gmail(self, generation=0):
        state = self.channel.request('gmail-begin', generation=generation, human_confirmed=True)
        query = parse_qs(urlsplit(state['authorization_url']).query)
        self.google.auth.complete(query['redirect_uri'][0] + '?state=' + query['state'][0] + '&code=synthetic',
                                  generation=state['generation'])

    def test_messages_origin_fences_canvas_discovery_and_exact_gmail_send(self):
        route = MessagesRoute('assistant', 'thread', 'person')
        grant = 'active'
        worker = MessagesConversation(self.broker.root / 'messages.sqlite', route, None,
                                      verify=lambda event: event, authorized=lambda _: grant, submit=lambda _route, _grant, _event, _text, authorize: authorize())
        event = MessagesEvent(route, 'event-1', 'Email my ACCT professor that I cannot attend.')
        self.assertEqual(worker.receive(event), 'accepted')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('messages-professor-claim', human_confirmed=True)
        self.service._messages_professor_claim = worker.claim_pending_professor_review
        self.service._messages_origin_current = worker.professor_origin_current
        with self.assertRaises((ValueError, CanvasControlFault)):
            self.channel.request('messages-professor-claim', human_confirmed=False)
        origin = self.channel.request('messages-professor-claim', human_confirmed=True)
        self.assertEqual(origin['text'], event.text)
        token = origin['messages_origin']
        self.assertEqual(self.channel.request('messages-professor-check', messages_origin=token), {'current': True})
        self.assertEqual(self.channel.request('messages-professor-check', messages_origin='0'*32), {'current': False})
        with self.assertRaises(CanvasControlFault):
            self.channel.request('messages-professor-claim', human_confirmed=True)
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        course = dict(binding, ticket=self.fields['ticket'], course_clue='ACCT',
                      confirm_instructor_discovery=True)
        provider_paths = []

        def transport(_origin, path, _token, _timeout):
            provider_paths.append(path)
            return 200, 'application/json', None, b'[{"id":82,"name":"Accounting","course_code":"ACCT 2301"}]'

        with self.client(transport):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('discover-courses', **course, messages_origin='1'*32)
            self.service._messages_origin_current = worker.professor_origin_current
            with self.assertRaises(CanvasControlFault):
                self.channel.request('discover-courses', **dict(course, ticket='c'*32), messages_origin='0'*32)
            self.assertEqual(provider_paths, [])
            result = self.channel.request('discover-courses', **dict(course, ticket='d'*32),
                                          messages_origin=token)
            self.assertEqual(result['matches'][0]['course_id'], '82')
        self.assertEqual(len(provider_paths), 1)
        packet = dict(profile='owned-canvas-auth-request-v1', id=1, command='canvas-auth',
                      owner_generation=0, op='discover-courses', **course)
        canvas_request(dict(packet, messages_origin=token))
        with self.assertRaises(ValueError):
            canvas_request(dict(packet, messages_origin=token,
                                sms_origin=dict(inbound='other', body=event.text)))

        self.connect_gmail()
        draft = dict(recipient='teacher@example.test', subject='ACCT class', body='I cannot attend.')
        review = self.channel.request('gmail-review', **binding, draft=draft, messages_origin=token)
        self.assertEqual(worker.receive(MessagesEvent(route, 'stop-1', 'STOP')), 'opted-out')
        grant = 'replacement'
        ticket = worker.route_status()['resume_ticket']
        self.assertTrue(worker.resume_after_opt_out(human_confirmed=True, resume_ticket=ticket))
        self.assertEqual(self.channel.request('messages-professor-check', messages_origin=token), {'current': False})
        self.assertEqual(self.channel.request('gmail-send', review=review, human_confirmed=True),
                         {'status': 'gmail-not-submitted'})
        self.assertFalse(any(call[0] == 'gmail.googleapis.com' for call in self.google.calls))
        with self.client(transport), self.assertRaises(CanvasControlFault):
            self.channel.request('discover-courses', **dict(course, ticket='e'*32), messages_origin=token)
        self.assertEqual(len(provider_paths), 1)

    def test_messages_pause_during_canvas_course_read_discards_response(self):
        route = MessagesRoute('assistant', 'thread', 'person')
        worker = MessagesConversation(
            self.broker.root / 'messages.sqlite', route, None,
            verify=lambda event: event, authorized=lambda _: 'active',
            submit=lambda _route, _grant, _event, _text, authorize: authorize())
        self.addCleanup(worker.close)
        event = MessagesEvent(route, 'course-read', 'Email my ACCT professor.')
        self.assertEqual(worker.receive(event), 'accepted')
        self.service._messages_professor_claim = worker.claim_pending_professor_review
        self.service._messages_origin_current = worker.professor_origin_current
        review = self.channel.request('messages-professor-claim', human_confirmed=True)
        fields = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id', 'ticket')}
        calls = []

        def transport(_origin, path, _token, _timeout):
            calls.append(path)
            self.assertEqual(worker.receive(MessagesEvent(route, 'stop-during-read', 'STOP')), 'opted-out')
            return 200, 'application/json', None, b'[{"id":82,"name":"Accounting","course_code":"ACCT"}]'

        with self.client(transport), self.assertRaises(CanvasControlFault):
            self.channel.request('discover-courses', **fields, course_clue='ACCT',
                                 confirm_instructor_discovery=True, messages_origin=review['messages_origin'])
        self.assertEqual(calls, ['/api/v1/courses?enrollment_type=student&per_page=100'])
        self.assertEqual(self.channel.request('messages-professor-check',
                         messages_origin=review['messages_origin']), {'current': False})

    def test_messages_route_resume_requires_fresh_confirmation_for_exact_stop(self):
        route = MessagesRoute('assistant', 'thread', 'person')
        grant = 'grant-1'
        worker = MessagesConversation(self.broker.root / 'messages.sqlite', route, None,
                                      verify=lambda event: event, authorized=lambda _: grant, submit=lambda _route, _grant, _event, _text, authorize: authorize())
        with self.assertRaises(CanvasControlFault):
            self.channel.request('messages-route-status')
        self.service._messages_route_control = (worker.route_status, worker.resume_after_opt_out, worker.pause_route)
        self.assertEqual(self.channel.request('messages-route-status'), {'phase': 'enabled'})
        with self.assertRaises((ValueError, CanvasControlFault)):
            self.channel.request('messages-route-pause', human_confirmed=False)
        self.assertEqual(self.channel.request('messages-route-pause', human_confirmed=True), {'phase': 'opted-out'})
        self.assertEqual(self.channel.request('messages-route-status'), {'phase': 'opted-out'})
        grant = 'grant-2'
        previous = self.channel.request('messages-route-status')['resume_ticket']
        self.assertEqual(worker.receive(MessagesEvent(route, 'stop-2', 'STOP')), 'opted-out')
        grant = 'grant-3'
        with self.assertRaises((ValueError, CanvasControlFault)):
            self.channel.request('messages-route-resume', resume_ticket=previous, human_confirmed=False)
        current = self.channel.request('messages-route-resume', resume_ticket=previous, human_confirmed=True)
        self.assertEqual(current['phase'], 'opted-out')
        self.assertNotEqual(current['resume_ticket'], previous)
        self.assertEqual(self.channel.request('messages-route-resume', **dict(
            resume_ticket=current['resume_ticket'], human_confirmed=True)), {'phase': 'enabled'})

    def test_messages_origin_revocation_blocks_gmail_oauth_callback(self):
        route = MessagesRoute('assistant', 'thread', 'person')
        grant = 'active'
        worker = MessagesConversation(self.broker.root / 'messages.sqlite', route, None,
                                      verify=lambda event: event, authorized=lambda _: grant, submit=lambda _route, _grant, _event, _text, authorize: authorize())
        event = MessagesEvent(route, 'event-1', 'Email my professor.')
        self.assertEqual(worker.receive(event), 'accepted')
        origin = worker.claim_professor_review(route, event.identifier)
        self.service._messages_origin_current = worker.professor_origin_current
        setup = self.channel.request('gmail-begin', generation=0, human_confirmed=True,
                                     messages_origin=origin.token)
        query = parse_qs(urlsplit(setup['authorization_url']).query)
        redirect = urlsplit(query['redirect_uri'][0])
        callback = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='synthetic'))
        grant = None
        with closing(HTTPConnection('127.0.0.1', redirect.port, timeout=3)) as connection:
            connection.request('GET', callback)
            response = connection.getresponse()
            self.assertEqual(response.status, 400)
            response.read()
        self.assertEqual(self.channel.request('gmail-status')['phase'], 'disconnected')
        self.assertEqual(self.google.calls, [])

    def test_messages_cancellation_blocks_gmail_setup_callback_without_pausing_route(self):
        route = MessagesRoute('assistant', 'thread', 'person')
        events = {
            'request': MessagesEvent(route, 'request', 'Email my professor.'),
            'replacement': MessagesEvent(route, 'replacement', 'Email my professor about office hours.'),
            'cancel': MessagesEvent(route, 'cancel', 'Cancel my professor email.'),
        }
        worker = MessagesConversation(
            self.broker.root / 'messages-gmail-cancel.sqlite', route, None,
            verify=events.get, authorized=lambda _: 'grant',
            submit=lambda _route, _grant, _dispatch, _reply, authorize: authorize(),
        )
        self.service._messages_professor_claim = worker.claim_pending_professor_review
        self.service._messages_origin_current = worker.professor_origin_current
        self.assertEqual(worker.receive('request'), 'accepted')
        claim = self.channel.request('messages-professor-claim', human_confirmed=True)
        origin = claim['messages_origin']
        setup = self.channel.request('gmail-begin', generation=0, human_confirmed=True,
                                     messages_origin=origin)
        query = parse_qs(urlsplit(setup['authorization_url']).query)
        redirect = urlsplit(query['redirect_uri'][0])
        callback = redirect.path + '?' + urlencode(dict(state=query['state'][0], code='synthetic'))

        self.assertEqual(worker.receive('cancel'), 'accepted')
        self.assertEqual(self.channel.request('messages-professor-check', messages_origin=origin),
                         {'current': False})
        with closing(HTTPConnection('127.0.0.1', redirect.port, timeout=3)) as connection:
            connection.request('GET', callback)
            with closing(connection.getresponse()) as response:
                self.assertEqual(response.status, 400)
                response.read()
        status = self.channel.request('gmail-status')
        self.assertEqual(status['phase'], 'disconnected')
        self.assertEqual(worker.route_status(), {'phase': 'enabled'})
        self.assertEqual(worker.receive('replacement'), 'accepted')
        replacement = self.channel.request('messages-professor-claim', human_confirmed=True)
        self.assertNotEqual(replacement['messages_origin'], origin)
        fresh = self.channel.request('gmail-begin', generation=status['generation'], human_confirmed=True,
                                     messages_origin=replacement['messages_origin'])
        self.assertEqual(fresh['phase'], 'awaiting-consent')
        self.assertEqual(self.google.calls, [])

    def test_sms_origin_is_rechecked_before_starting_gmail_setup(self):
        from imperium.text_channel import TextChannel

        pair = dict(account="synthetic", sender="+12025550101", destination="+12025550102")
        texting = TextChannel(self.broker.root / "gmail-setup-sms.sqlite", **pair, verify=lambda event: event)
        self.service._texting_channel = texting
        texting.set_consent(True)
        origin = dict(inbound="setup-request", body="Email my professor")
        self.assertEqual(texting.receive(dict(pair, receipt=origin["inbound"], body=origin["body"])), "accepted")
        request = dict(generation=0, human_confirmed=True)
        with self.assertRaises(CanvasControlFault):
            self.channel.request("gmail-begin", **request, sms_origin=dict(origin, body="Changed"))
        texting.receive(dict(pair, receipt="stop", body="STOP"))
        with self.assertRaises(CanvasControlFault):
            self.channel.request("gmail-begin", **request, sms_origin=origin)
        self.assertIsNone(self.service._gmail_listener)
        self.assertEqual(self.channel.request("gmail-status")["phase"], "disconnected")
        self.assertEqual(self.google.calls, [])

        texting.set_consent(True)
        origin["inbound"] = "new-setup-request"
        self.assertEqual(texting.receive(dict(pair, receipt=origin["inbound"], body=origin["body"])), "accepted")
        for changed in (True, False):
            with self.subTest(changed=changed):
                generation = self.channel.request("gmail-status")["generation"]
                result = self.channel.request("gmail-begin", generation=generation,
                                              human_confirmed=True, sms_origin=origin)
                self.assertEqual(result["phase"], "awaiting-consent")
                query = parse_qs(urlsplit(result["authorization_url"]).query)
                redirect = urlsplit(query["redirect_uri"][0])
                replacement = dict(status="texting-chat-draft", inbound=origin["inbound"], body="Changed")
                if not changed:
                    texting.receive(dict(pair, receipt="stop-after-setup", body="STOP"))
                source = patch.object(texting, "request_draft", return_value=replacement) if changed else nullcontext()
                callback = redirect.path + "?" + urlencode(dict(state=query["state"][0], code="synthetic"))
                with source, closing(HTTPConnection("127.0.0.1", redirect.port, timeout=3)) as connection:
                    connection.request("GET", callback)
                    response = connection.getresponse()
                    self.assertEqual(response.status, 400)
                    response.read()
                self.assertEqual(self.channel.request("gmail-status")["phase"], "disconnected")
                self.assertEqual(self.google.calls, [])

    def test_reclaimed_messages_origin_reads_only_the_exact_saved_gmail_outcome(self):
        self.connect_gmail()
        route = MessagesRoute('assistant', 'thread', 'person')
        event = MessagesEvent(route, 'professor', 'Email my professor.')
        worker = MessagesConversation(
            self.broker.root / 'messages-outcome.sqlite', route, None,
            verify={'proof': event}.get, authorized=lambda _: 'grant',
            submit=lambda _route, _grant, _event, _text, authorize: authorize(),
        )
        self.service._messages_professor_claim = worker.claim_pending_professor_review
        self.service._messages_origin_current = worker.professor_origin_current
        self.service._messages_professor_release = worker.release_professor_claim
        self.assertEqual(worker.receive('proof'), 'accepted')
        first = self.channel.request('messages-professor-claim', human_confirmed=True)
        fields = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        fields.update(messages_origin=first['messages_origin'],
                      draft=dict(recipient='teacher@example.test', subject='Office hours', body='Can we meet?'))
        review = self.channel.request('gmail-review', **fields)
        self.assertEqual(self.channel.request('gmail-send', review=review, human_confirmed=True),
                         {'status': 'gmail-accepted', 'receipt': 'synthetic-id'})
        self.assertEqual(self.channel.request('messages-professor-release',
                                              messages_origin=first['messages_origin']), {'released': True})
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-recorded-outcome', **fields)
        second = self.channel.request('messages-professor-claim', human_confirmed=True)
        fields['messages_origin'] = second['messages_origin']
        self.assertEqual(self.channel.request('gmail-recorded-outcome', **fields),
                         {'status': 'gmail-already-accepted', 'receipt': 'synthetic-id'})
        different = dict(fields, draft=dict(fields['draft'], body='A different message'))
        self.assertEqual(self.channel.request('gmail-recorded-outcome', **different),
                         {'status': 'gmail-journal-missing'})
        self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.google.calls), 1)

    def test_canceled_messages_approval_cannot_send_or_change_replacement_receipt(self):
        self.connect_gmail()
        route = MessagesRoute('assistant', 'thread', 'person')
        events = {
            'old': MessagesEvent(route, 'old', 'Email my professor.'),
            'cancel': MessagesEvent(route, 'cancel', 'Cancel my professor email'),
            'new': MessagesEvent(route, 'new', 'Email my professor about office hours.'),
        }
        submissions = []

        def submit(destination, _grant, dispatch, text, authorize):
            if not authorize():
                return False
            submissions.append((destination, dispatch, text))
            return True

        worker = MessagesConversation(
            self.broker.root / 'messages-replacement.sqlite', route, None,
            verify=events.get, authorized=lambda _: 'grant',
            submit=submit,
        )
        self.addCleanup(worker.close)
        self.service._messages_professor_outcome = worker.publish_professor_outcome
        self.service._messages_professor_claim = worker.claim_pending_professor_review
        self.service._messages_origin_current = worker.professor_origin_current
        fields = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}

        def open_review(event, body):
            self.assertEqual(worker.receive(event), 'accepted')
            claim = self.channel.request('messages-professor-claim', human_confirmed=True)
            draft = dict(recipient='teacher@example.test', subject='Office hours', body=body)
            review_fields = dict(fields, messages_origin=claim['messages_origin'], draft=draft)
            return review_fields, self.channel.request('gmail-review', **review_fields)

        old, old_review = open_review('old', 'Can we meet Monday?')
        self.assertEqual(worker.receive('cancel'), 'accepted')
        new, new_review = open_review('new', 'Can we meet Tuesday?')
        self.assertNotEqual(old['messages_origin'], new['messages_origin'])
        self.assertEqual(self.channel.request('gmail-send', review=new_review, human_confirmed=True),
                         {'status': 'gmail-accepted', 'receipt': 'synthetic-id'})

        provider_calls = list(self.google.calls)
        self.assertEqual(self.channel.request('gmail-send', review=old_review, human_confirmed=True),
                         {'status': 'gmail-not-submitted'})
        self.assertEqual(self.google.calls, provider_calls)
        self.assertEqual(self.channel.request('gmail-recorded-outcome', **new),
                         {'status': 'gmail-already-accepted', 'receipt': 'synthetic-id'})
        self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.google.calls), 1)
        outcomes = [(destination, text) for destination, dispatch, text in submissions
                    if dispatch.startswith('professor-outcome:')]
        self.assertEqual(outcomes, [(route, 'Gmail accepted the approved email. Delivery has not been confirmed.')])

    def test_sms_origin_opt_out_consumes_gmail_review_before_dispatch(self):
        from imperium.text_channel import TextChannel

        self.connect_gmail()
        pair = dict(account="synthetic", sender="+12025550101", destination="+12025550102")
        texting = TextChannel(self.broker.root / "gmail-origin-sms.sqlite", **pair, verify=lambda event: event)
        self.service._texting_channel = texting
        texting.set_consent(True)
        origin = dict(inbound="professor-request", body="Email my professor")
        self.assertEqual(texting.receive(dict(pair, receipt=origin["inbound"], body=origin["body"])), "accepted")
        binding = {key: self.fields[key] for key in ("generation", "connection_id", "user_id")}
        draft = dict(recipient="teacher@example.test", subject="Course", body="May I ask about office hours?")
        with self.assertRaises(CanvasControlFault):
            self.channel.request("gmail-review", draft=draft, sms_origin=dict(origin, body="Changed"), **binding)
        review = self.channel.request("gmail-review", draft=draft, sms_origin=origin, **binding)
        texting.receive(dict(pair, receipt="stop", body="STOP"))
        self.assertEqual(self.channel.request("gmail-send", review=review, human_confirmed=True),
                         {"status": "gmail-not-submitted"})
        with self.assertRaises(CanvasControlFault):
            self.channel.request("gmail-send", review=review, human_confirmed=True)
        self.assertEqual(sum(call[0] == "gmail.googleapis.com" for call in self.google.calls), 0)

    def test_messages_stop_at_gmail_request_boundary_leaves_no_send_attempt(self):
        self.connect_gmail()
        route = MessagesRoute('assistant', 'thread', 'person')
        worker = MessagesConversation(
            self.broker.root / 'messages-before-request.sqlite', route, None,
            verify=lambda event: event, authorized=lambda _: 'active',
            submit=lambda _route, _grant, _event, _text, authorize: authorize(),
        )
        self.addCleanup(worker.close)
        self.service._messages_professor_claim = worker.claim_pending_professor_review
        self.service._messages_origin_current = worker.professor_origin_current
        self.service._messages_professor_outcome = worker.publish_professor_outcome
        self.assertEqual(worker.receive(MessagesEvent(route, 'professor', 'Email my professor.')), 'accepted')
        origin = self.channel.request('messages-professor-claim', human_confirmed=True)['messages_origin']
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        draft = dict(recipient='teacher@example.test', subject='Office hours', body='Can we meet?')
        review = self.channel.request('gmail-review', **binding, draft=draft, messages_origin=origin)
        original_connect = self.google.auth._connect

        def retire_while_opening(host, *, timeout):
            connection = original_connect(host, timeout=timeout)
            if host == 'gmail.googleapis.com':
                self.assertEqual(worker.receive(MessagesEvent(route, 'stop', 'STOP')), 'opted-out')
            return connection

        with patch.object(self.google.auth, '_connect', side_effect=retire_while_opening):
            self.assertEqual(self.channel.request('gmail-send', review=review, human_confirmed=True),
                             {'status': 'gmail-not-submitted'})
        self.assertFalse(any(call[0] == 'gmail.googleapis.com' for call in self.google.calls))
        self.assertEqual(self.channel.request('gmail-recorded-outcome', **binding, draft=draft),
                         {'status': 'gmail-journal-missing'})
        fresh = self.channel.request('gmail-review', **binding, draft=draft)
        self.assertEqual(self.channel.request('gmail-send', review=fresh, human_confirmed=True)['status'],
                         'gmail-accepted')

    def test_messages_reports_unknown_gmail_outcome_once_without_resending(self):
        self.check_unknown_gmail_outcome(pause_after_dispatch=False)

    def test_messages_stop_after_gmail_dispatch_suppresses_outcome_notice(self):
        self.check_unknown_gmail_outcome(pause_after_dispatch=True)

    def check_unknown_gmail_outcome(self, *, pause_after_dispatch):
        self.connect_gmail()
        route = MessagesRoute('assistant', 'thread', 'person')
        notices = []

        def submit(destination, _grant, dispatch, text, authorize):
            if not authorize():
                return False
            if dispatch.startswith('professor-outcome:'):
                notices.append((destination, text))
            return True

        worker = MessagesConversation(self.broker.root / 'messages.sqlite', route, None,
                                      verify=lambda event: event, authorized=lambda _: 'grant', submit=submit)
        self.addCleanup(worker.close)
        self.service._messages_professor_claim = worker.claim_pending_professor_review
        self.service._messages_origin_current = worker.professor_origin_current
        self.service._messages_professor_release = worker.release_professor_claim
        self.service._messages_professor_outcome = worker.publish_professor_outcome
        event = MessagesEvent(route, 'professor', 'Email my ACCT professor.')
        self.assertEqual(worker.receive(event), 'accepted')
        claim = self.channel.request('messages-professor-claim', human_confirmed=True)
        fields = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        fields.update(messages_origin=claim['messages_origin'],
                      draft=dict(recipient='teacher@example.test', subject='Office hours', body='Can we meet?'))
        connect = self.google.auth._connect

        def lose_response():
            if pause_after_dispatch:
                self.assertEqual(worker.receive(MessagesEvent(route, 'stop', 'STOP')), 'opted-out')
            raise TimeoutError('synthetic response lost after dispatch')

        def no_receipt(host, *, timeout):
            connection = connect(host, timeout=timeout)
            if host == 'gmail.googleapis.com':
                connection.getresponse = lose_response
            return connection

        with patch.object(self.google.auth, '_connect', side_effect=no_receipt):
            review = self.channel.request('gmail-review', **fields)
            self.assertEqual(self.channel.request('gmail-send', review=review, human_confirmed=True),
                             {'status': 'outcome-unknown'})
            if pause_after_dispatch:
                self.assertEqual(self.channel.request('messages-professor-check',
                                 messages_origin=claim['messages_origin']), {'current': False})
            else:
                self.assertEqual(self.channel.request('messages-professor-release',
                    messages_origin=claim['messages_origin']), {'released': True})
                with self.assertRaises(CanvasControlFault):
                    self.channel.request('gmail-recorded-outcome', **fields)
                reopened = self.channel.request('messages-professor-claim', human_confirmed=True)
                self.assertEqual(reopened['text'], claim['text'])
                self.assertNotEqual(reopened['messages_origin'], claim['messages_origin'])
                fields['messages_origin'] = reopened['messages_origin']
                self.assertEqual(self.channel.request('gmail-recorded-outcome', **fields),
                                 {'status': 'outcome-unknown'})
        self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.google.calls), 1)
        expected = [] if pause_after_dispatch else [
            (route, 'The Gmail outcome is uncertain. Check Sent before trying again.')]
        self.assertEqual(notices, expected)

    def test_sms_origin_unknown_outcome_is_read_only_after_controller_restart(self):
        import json
        import socket
        from urllib.parse import urlencode

        from imperium.broker import Broker
        from imperium.canvas_connection_setup import CanvasPublicAuthorization
        from imperium.native_web import CanvasAuthControlClient, CanvasAuthControlService
        from imperium.text_channel import TextChannel

        self.connect_gmail()
        pair = dict(account='synthetic', sender='+12025550101', destination='+12025550102')
        path = self.broker.root / 'restart-texting.sqlite'
        texting = TextChannel(path, **pair, verify=lambda event: event)
        self.service._texting_channel = texting
        texting.set_consent(True)
        origin = dict(inbound='professor-request', body='Email my professor')
        self.assertEqual(texting.receive(dict(pair, receipt=origin['inbound'], body=origin['body'])), 'accepted')
        draft = dict(recipient='teacher@example.test', subject='Office hours', body='Can we meet?')
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        connect = self.google.auth._connect

        def no_receipt(host, *, timeout):
            connection = connect(host, timeout=timeout)
            if host == 'gmail.googleapis.com':
                def lose_response():
                    raise TimeoutError('synthetic response lost after dispatch')
                connection.getresponse = lose_response
            return connection

        self.google.auth._connect = no_receipt
        review = self.channel.request('gmail-review', draft=draft, sms_origin=origin, **binding)
        self.assertEqual(self.channel.request('gmail-send', review=review, human_confirmed=True),
                         {'status': 'outcome-unknown'})
        self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.google.calls), 1)
        self.channel.close()
        self.service.close()

        reopened = TextChannel(path, **pair, verify=lambda event: event)
        raw = json.dumps(dict(access_token='TEST_ACCESS', refresh_token='TEST_REFRESH',
                              token_type='Bearer', expires_in=60, user={'id': 42})).encode()
        left, right = socket.socketpair()
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        self.service = CanvasAuthControlService(left, 'b' * 32, self.publisher, broker=Broker(self.broker.root),
            runtime=self.runtime, _auth_factory=lambda publisher: CanvasPublicAuthorization(publisher, lambda *a, **k: raw),
            gmail_client_id='test-client.apps.googleusercontent.com', _gmail_factory=self.gmail_factory,
            texting_channel=reopened)
        self.addCleanup(self.service.close)
        self.channel = CanvasAuthControlClient(right, 'b' * 32, self.publisher)
        self.addCleanup(self.channel.close)
        begin = self.channel.request('begin', generation=0, human_confirmed=True)
        state = parse_qs(urlsplit(begin['authorization_url']).query)['state'][0]
        connected = self.channel.request('callback', callback_url=self.publisher.callback + '?' +
                                         urlencode(dict(state=state, code='synthetic')))
        self.connect_gmail()
        binding = {key: connected[key] for key in ('generation', 'connection_id', 'user_id')}
        query = dict(draft=draft, sms_origin=origin, **binding)
        self.assertEqual(self.channel.request('gmail-recorded-outcome', **query), {'status': 'outcome-unknown'})
        self.assertEqual(reopened.receive(dict(pair, receipt='stop-after-restart', body='STOP')), 'opted-out')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-recorded-outcome', **query)
        self.assertFalse(any(call[0] == 'gmail.googleapis.com' for call in self.google.calls))

    def test_pending_gmail_cancel_cannot_disconnect_a_completed_sign_in(self):
        begin = self.channel.request('gmail-begin', generation=0, human_confirmed=True)
        generation = begin['generation']
        with self.assertRaises((ValueError, CanvasControlFault)):
            self.channel.request('gmail-cancel-sign-in', generation=generation, human_confirmed=False)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-cancel-sign-in', generation=0, human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        self.google.auth.complete(query['redirect_uri'][0] + '?' +
                                  urlencode(dict(state=query['state'][0], code='synthetic')),
                                  generation=generation)
        status = self.channel.request('gmail-status')
        self.assertEqual(status['phase'], 'connected')
        self.assertEqual(status['generation'], generation)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-cancel-sign-in', generation=generation, human_confirmed=True)
        self.assertEqual(self.channel.request('gmail-status'), status)
        self.assertEqual(self.channel.request('gmail-disconnect', generation=generation,
                                              human_confirmed=True)['phase'], 'disconnected')

    def test_pending_gmail_cancel_closes_listener_and_retires_callback(self):
        begin = self.channel.request('gmail-begin', generation=0, human_confirmed=True)
        generation = begin['generation']
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        callback = query['redirect_uri'][0] + '?' + urlencode(dict(state=query['state'][0], code='synthetic'))
        cancelled = self.channel.request('gmail-cancel-sign-in', generation=generation, human_confirmed=True)
        self.assertEqual(cancelled['phase'], 'disconnected')
        self.assertEqual(cancelled['generation'], generation + 1)
        self.assertIsNone(self.service._gmail_listener)
        with self.assertRaises(ValueError):
            self.google.auth.complete(callback, generation=generation)
        self.assertEqual(self.google.calls, [])

    def test_pending_gmail_cancel_during_exchange_prevents_installing_account(self):
        begin = self.channel.request('gmail-begin', generation=0, human_confirmed=True)
        generation = begin['generation']
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        callback = query['redirect_uri'][0] + '?' + urlencode(dict(state=query['state'][0], code='synthetic'))
        requested, release = Event(), Event()
        connect = self.google.connect

        def hold_token_response(host, **options):
            connection = connect(host, **options)
            if host == 'oauth2.googleapis.com':
                getresponse = connection.getresponse

                def respond():
                    requested.set()
                    if not release.wait(5):
                        raise TimeoutError()
                    return getresponse()

                connection.getresponse = respond
            return connection

        self.google.auth._connect = hold_token_response
        with ThreadPoolExecutor(max_workers=1) as workers:
            completion = workers.submit(self.google.auth.complete, callback, generation=generation)
            try:
                self.assertTrue(requested.wait(5))
                self.assertEqual(self.channel.request('gmail-status')['phase'], 'exchanging')
                canceled = self.channel.request('gmail-cancel-sign-in', generation=generation, human_confirmed=True)
                self.assertEqual(canceled['phase'], 'disconnected')
            finally:
                release.set()
            with self.assertRaises(ValueError):
                completion.result(timeout=5)
        self.assertEqual(self.channel.request('gmail-status'), canceled)
        self.assertEqual([call[0] for call in self.google.calls], ['oauth2.googleapis.com'])

    def test_switching_google_accounts_retires_approval_and_keeps_dedup_account_specific(self):
        self.connect_gmail()
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        draft = dict(recipient='teacher@example.test', subject='ACCT question', body='May I ask about office hours?')
        first = self.channel.request('gmail-review', draft=draft, **binding)
        self.assertEqual(self.channel.request('gmail-send', review=first, human_confirmed=True),
                         {'status': 'gmail-accepted', 'receipt': 'synthetic-id'})
        calls = list(self.google.calls)
        self.assertEqual(self.channel.request('gmail-activity')['accepted'], 1)
        self.assertEqual(self.google.calls, calls)
        retired = self.channel.request('gmail-review', draft=draft, **binding)
        status = self.channel.request('gmail-status')
        disconnected = self.channel.request('gmail-disconnect', generation=status['generation'], human_confirmed=True)
        self.google.identity = dict(email='another@example.test', sub='another-google-subject', email_verified=True)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-activity')
        self.connect_gmail(disconnected['generation'])
        calls = list(self.google.calls)
        activity = self.channel.request('gmail-activity')
        self.assertEqual({key: activity[key] for key in ('accepted', 'refused', 'unconfirmed')},
                         {'accepted': 0, 'refused': 0, 'unconfirmed': 0})
        self.assertEqual(self.google.calls, calls)
        self.assertEqual(self.channel.request('gmail-send', review=retired, human_confirmed=True),
                         {'status': 'gmail-not-submitted'})
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-send', review=first, human_confirmed=True)
        second = self.channel.request('gmail-review', draft=draft, **binding)
        self.assertEqual(second['sender'], 'another@example.test')
        self.assertEqual(self.channel.request('gmail-send', review=retired, human_confirmed=True),
                         {'status': 'gmail-not-submitted'})
        self.assertEqual(sum(call[0] == "gmail.googleapis.com" for call in self.google.calls), 1)
        self.assertEqual(self.channel.request('gmail-send', review=second, human_confirmed=True),
                         {'status': 'gmail-accepted', 'receipt': 'synthetic-id'})
        self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.google.calls), 2)

    def test_gmail_activity_refuses_sender_change_during_read(self):
        from unittest.mock import patch

        self.connect_gmail()
        original = self.service._gmail_review.sender_activity
        calls = list(self.google.calls)

        def interrupted():
            result = original()
            self.service._gmail.disconnect()
            return result

        with patch.object(self.service._gmail_review, 'sender_activity', side_effect=interrupted):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('gmail-activity')
        self.assertEqual(self.google.calls, calls)

    def test_renewal_precedes_a_new_review_and_never_replays_an_expired_approval(self):
        self.connect_gmail()
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        draft = dict(recipient='teacher@example.test', subject='Course', body='Question about office hours.')
        stale = self.channel.request('gmail-review', draft=draft, **binding)
        self.google.now += 61
        self.assertEqual(self.channel.request('gmail-send', review=stale, human_confirmed=True),
                         {'status':'gmail-not-submitted'})
        self.assertEqual(len(self.google.calls), 2)
        self.google.token.update(access_token='renewed-access')
        del self.google.token['refresh_token']  # A successful renewal may omit a replacement.
        review = self.channel.request('gmail-review', draft=draft, **binding)
        self.assertNotEqual(review['review_id'], stale['review_id'])
        self.assertEqual(review['sender'], 'student@example.test')
        calls = self.google.calls
        self.assertEqual([entry[0] for entry in calls],
                         ['oauth2.googleapis.com', 'openidconnect.googleapis.com'] * 2)
        self.assertEqual(parse_qs(calls[2][3]), dict(
            client_id=['test-client.apps.googleusercontent.com'], grant_type=['refresh_token'],
            refresh_token=['test-refresh']))
        self.assertEqual(self.channel.request('gmail-send', review=review, human_confirmed=True),
                         {'status': 'gmail-accepted', 'receipt': 'synthetic-id'})
        self.assertEqual(calls[-1][0], 'gmail.googleapis.com')
        self.assertEqual(calls[-1][4]['Authorization'], 'Bearer renewed-access')

    def test_disconnect_during_renewal_retires_the_preparing_review(self):
        self.connect_gmail()
        self.google.now += 61
        entered, release = Event(), Event()
        connect = self.google.auth._connect

        def block_refresh(host, *, timeout):
            connection = connect(host, timeout=timeout)
            if host == 'oauth2.googleapis.com':
                response = connection.getresponse

                def held_response():
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError()
                    return response()

                connection.getresponse = held_response
            return connection

        self.google.auth._connect = block_refresh
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        draft = dict(recipient='teacher@example.test', subject='Course', body='Question about office hours.')
        with ThreadPoolExecutor(max_workers=1) as worker:
            future = worker.submit(self.channel.request, 'gmail-review', draft=draft, **binding)
            try:
                self.assertTrue(entered.wait(3))
                status = self.channel.request('gmail-status', timeout=3)
                self.assertEqual(status['phase'], 'expired')
                disconnected = self.channel.request('gmail-disconnect', generation=status['generation'],
                                                    human_confirmed=True, timeout=3)
                self.assertEqual(disconnected['phase'], 'disconnected')
            finally:
                release.set()
            with self.assertRaises(CanvasControlFault):
                future.result(timeout=4)
        self.assertEqual(self.channel.request('gmail-status')['phase'], 'disconnected')
        self.assertEqual([entry[0] for entry in self.google.calls],
                         ['oauth2.googleapis.com', 'openidconnect.googleapis.com', 'oauth2.googleapis.com'])

    def test_review_refuses_stale_source_and_does_not_replay_dispatch(self):
        self.connect_gmail()
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        draft = dict(recipient='teacher@example.test', subject='ACCT question', body='May I ask about office hours?')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-review', draft=draft, **dict(binding, user_id='99'))
        canvas_request(dict(profile='owned-canvas-auth-request-v1', command='canvas-auth',
                            id=1, owner_generation=0, op='gmail-review', draft=draft, **binding))
        review = self.channel.request('gmail-review', draft=draft, **binding)
        with self.assertRaises(ValueError):
            canvas_request(dict(profile='owned-canvas-auth-request-v1', command='canvas-auth',
                                id=2, owner_generation=0, op='gmail-send', review=review,
                                human_confirmed=False))
        self.assertEqual(review['sender'], 'student@example.test')
        self.assertEqual(self.channel.request('gmail-cancel', review_id=review['review_id']), {'status': 'review-cleared'})
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-send', review=review, human_confirmed=True)
        review = self.channel.request('gmail-review', draft=draft, **binding)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-send', review=dict(review, body='Changed'), human_confirmed=True)
        for status in ('gmail-accepted', 'gmail-already-accepted'):
            review = self.channel.request('gmail-review', draft=draft, **binding)
            self.assertEqual(self.channel.request('gmail-send', review=review, human_confirmed=True),
                             {'status': status, 'receipt': 'synthetic-id'})
        review = self.channel.request('gmail-review', draft=draft, **binding)
        self.channel.request('disconnect', generation=binding['generation'])
        self.assertEqual(self.channel.request('gmail-send', review=review, human_confirmed=True),
                         {'status':'gmail-not-submitted'})
        self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.google.calls), 1)

    def test_replaced_approval_does_not_consume_the_current_review(self):
        self.connect_gmail()
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        draft = dict(recipient='teacher@example.test', subject='ACCT question', body='May I ask about office hours?')
        stale = self.channel.request('gmail-review', draft=draft, **binding)
        current = self.channel.request('gmail-review', draft=dict(draft, body='When are your office hours?'), **binding)
        self.assertEqual(self.channel.request('gmail-send', review=stale, human_confirmed=True),
                         {'status': 'gmail-not-submitted'})
        self.assertEqual(self.channel.request('gmail-cancel', review_id=stale['review_id']),
                         {'status': 'review-cleared'})
        self.assertFalse(any(call[0] == 'gmail.googleapis.com' for call in self.google.calls))
        self.assertEqual(self.channel.request('gmail-send', review=current, human_confirmed=True),
                         {'status': 'gmail-accepted', 'receipt': 'synthetic-id'})
        self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.google.calls), 1)

    def test_protected_operation_is_unavailable_without_native_lease_owner(self):
        self.connect_gmail()
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-retain-sender', generation=1, subject='google-subject',
                                 lease_ticket='a'*32, human_confirmed=True)
        self.assertEqual(len(self.google.calls), 2)


class ProtectedOwnedSenderTests(unittest.TestCase):
    scopes = canvas.TutoringChannelTests.scopes
    setUp = canvas.TutoringChannelTests.setUp
    gmail_factory = OwnedReviewTests.gmail_factory
    connect_gmail = OwnedReviewTests.connect_gmail

    @contextmanager
    def gmail_protected_lease(self, locator, operation, generation, ticket):
        approvals = getattr(self, 'approvals', {})
        expected = approvals.pop(ticket, None)
        if expected != (locator, operation, generation):
            raise ValueError()
        yield self.store

    def test_consumed_saved_record_reports_reconnect_without_provider_request(self):
        self.store = google.ProtectedStore()
        subject = 'google-subject'
        locator = GmailProtectedSender.item_locator('test-client.apps.googleusercontent.com', subject)
        storage = GmailProtectedSender('test-client.apps.googleusercontent.com', subject, self.store,
                                       lambda _binding, _operation: True)
        self.store.records[locator] = storage._record('in-flight')
        self.approvals = {'d'*32: (locator, 'resume-sender', 0)}
        result = self.channel.request('gmail-resume-sender', generation=0, subject=subject,
                                      lease_ticket='d'*32, human_confirmed=True)
        self.assertEqual(result, {'profile': 'gmail-saved-reconnect-v1', 'generation': 0})
        self.assertEqual(self.google.calls, [])
        self.assertEqual(self.store.operations, ['read'])
        self.assertEqual(self.channel.request('gmail-status')['phase'], 'disconnected')

    def test_exact_private_lease_for_each_operation_and_new_message_review(self):
        self.store = google.ProtectedStore()
        subject = 'google-subject'
        locator = GmailProtectedSender.item_locator('test-client.apps.googleusercontent.com', subject)
        self.approvals = {'a'*32: (locator, 'retain-sender', 1),
                          'b'*32: (locator, 'resume-sender', 2),
                          'c'*32: (locator, 'forget-sender', 3)}
        self.connect_gmail()
        draft = dict(recipient='teacher@example.test', subject='ACCT', body='A question about office hours.')
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        stale = self.channel.request('gmail-review', draft=draft, **binding)
        for fields in ({'subject': 'different-subject', 'lease_ticket': 'a'*32, 'generation': 1},
                       {'subject': subject, 'lease_ticket': 'a'*32, 'generation': 0}):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('gmail-retain-sender', human_confirmed=True, **fields)
        self.assertEqual(self.store.operations, [])
        retained = self.channel.request('gmail-retain-sender', generation=1, subject=subject,
                                        human_confirmed=True, lease_ticket='a'*32)
        self.assertEqual(retained, {'profile': 'gmail-retain-sender-v1', 'generation': 1})
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-retain-sender', generation=1, subject=subject,
                                 human_confirmed=True, lease_ticket='a'*32)
        self.channel.request('gmail-disconnect', generation=1, human_confirmed=True)
        status = self.channel.request('gmail-resume-sender', generation=2, subject=subject,
                                      human_confirmed=True, lease_ticket='b'*32)
        self.assertEqual((status['phase'], status['generation']), ('connected', 3))
        self.assertNotIn('google-subject', repr(status))
        self.assertEqual(self.channel.request('gmail-send', review=stale, human_confirmed=True),
                         {'status': 'gmail-not-submitted'})
        review = self.channel.request('gmail-review', draft=draft, **binding)
        self.assertNotEqual(stale['review_id'], review['review_id'])
        self.assertEqual(review['sender'], 'student@example.test')
        self.assertFalse(any(call[0] == 'gmail.googleapis.com' for call in self.google.calls))
        self.channel.request('gmail-forget-sender', generation=3, subject=subject,
                             human_confirmed=True, lease_ticket='c'*32)
        self.assertEqual(self.store.records, {})

class WorkspaceOwnedReviewTests(unittest.TestCase):
    scopes = canvas.TutoringChannelTests.scopes
    gmail_factory = None

    def setUp(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization

        self.google = google.GoogleAuthorizationTests()
        self.google.setUp()
        self.workspace_authorization = GoogleWorkspaceAuthorization(
            'test-client.apps.googleusercontent.com', purposes=('gmail-send', 'calendar-read'), connect=self.google.connect)
        canvas.TutoringChannelTests.setUp(self)

    def test_workspace_disconnected_sender_reports_setup_requirement(self):
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        draft = dict(recipient='teacher@example.test', subject='Homework', body='Could I ask about the deadline?')
        self.assertEqual(self.channel.request('gmail-review', **binding, draft=draft),
                         {'status': 'workspace-send-unavailable'})
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-review', **dict(binding, user_id='999'), draft=draft)
        self.assertEqual(self.google.calls, [])

    def test_workspace_calendar_only_grant_keeps_exact_gmail_review_unavailable(self):
        from imperium.gmail_authorization import SEND_SCOPE

        self.google.token['scope'] = ' '.join(
            scope for scope in self.workspace_authorization._scopes if scope != SEND_SCOPE)
        start = self.channel.request('workspace-begin', generation=0, human_confirmed=True)
        query = parse_qs(urlsplit(start['authorization_url']).query)
        self.workspace_authorization.complete(query['redirect_uri'][0] + '?' + urlencode(
            dict(state=query['state'][0], code='synthetic')), generation=start['generation'])
        status = self.channel.request('workspace-status')
        self.assertEqual(status['phase'], 'connected')
        self.assertEqual(status['granted_purposes'], ['calendar-read'])
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        draft = dict(recipient='teacher@example.test', subject='Homework', body='Could I ask about the deadline?')
        self.assertEqual(self.channel.request('gmail-review', **binding, draft=draft),
                         {'status': 'workspace-send-unavailable'})
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-activity')
        self.assertFalse(any(call[0] == 'gmail.googleapis.com' for call in self.google.calls))

    def test_workspace_sender_requires_current_canvas_recipient_and_exact_approval(self):
        route = MessagesRoute('assistant', 'thread', 'person')
        worker = MessagesConversation(
            self.broker.root / 'workspace-messages.sqlite', route, None,
            verify=lambda event: event, authorized=lambda _: 'grant',
            submit=lambda _route, _grant, _event, _text, authorize: authorize(),
        )
        self.addCleanup(worker.close)
        self.service._messages_professor_claim = worker.claim_pending_professor_review
        self.service._messages_origin_current = worker.professor_origin_current
        self.service._messages_professor_release = worker.release_professor_claim
        self.assertEqual(worker.receive(MessagesEvent(route, 'professor', 'Email my professor.')), 'accepted')
        origin = self.channel.request('messages-professor-claim', human_confirmed=True)['messages_origin']
        start = self.channel.request('workspace-begin', generation=0, human_confirmed=True)
        query = parse_qs(urlsplit(start['authorization_url']).query)
        self.workspace_authorization.complete(query['redirect_uri'][0] + '?' + urlencode(
            dict(state=query['state'][0], code='synthetic')), generation=start['generation'])
        binding = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        binding['messages_origin'] = origin
        draft = dict(recipient='teacher@example.test', subject='Homework', body='Could I ask about the deadline?')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('gmail-review', **dict(binding, user_id='999'), draft=draft)
        review = self.channel.request('gmail-review', **binding, draft=draft)
        self.assertEqual(review['sender'], 'student@example.test')
        self.assertFalse(any(call[0] == 'gmail.googleapis.com' for call in self.google.calls))
        self.assertEqual(self.channel.request('gmail-send', review=review, human_confirmed=True)['status'],
                         'gmail-accepted')
        pending = self.channel.request('gmail-review', **binding, draft=dict(draft, body='A second message.'))
        disconnected = self.channel.request('workspace-disconnect', generation=start['generation'],
                                            human_confirmed=True)
        self.google.identity.update(email='replacement@example.test', sub='replacement-subject')
        replacement = self.channel.request('workspace-begin', generation=disconnected['generation'],
                                           human_confirmed=True)
        query = parse_qs(urlsplit(replacement['authorization_url']).query)
        self.workspace_authorization.complete(query['redirect_uri'][0] + '?' + urlencode(
            dict(state=query['state'][0], code='replacement')), generation=replacement['generation'])
        self.assertEqual(self.channel.request('gmail-send', review=pending, human_confirmed=True)['status'],
                         'gmail-not-submitted')
        self.assertEqual(self.channel.request('messages-professor-release', messages_origin=origin),
                         {'released': True})
        binding['messages_origin'] = self.channel.request(
            'messages-professor-claim', human_confirmed=True)['messages_origin']
        self.assertNotEqual(binding['messages_origin'], origin)
        self.assertEqual(self.channel.request('gmail-recorded-outcome', **binding, draft=draft),
                         {'status': 'gmail-journal-missing'})
        self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.google.calls), 1)
        fresh = self.channel.request('gmail-review', **binding, draft=dict(draft, body='A second message.'))
        self.assertEqual(fresh['sender'], 'replacement@example.test')
        self.assertNotEqual(fresh['review_id'], pending['review_id'])
        self.assertEqual(self.channel.request('gmail-send', review=fresh, human_confirmed=True)['status'],
                         'gmail-accepted')
        self.assertEqual(sum(call[0] == 'gmail.googleapis.com' for call in self.google.calls), 2)

    def test_workspace_gmail_activity_refuses_account_change_during_read(self):
        from unittest.mock import patch

        start = self.channel.request('workspace-begin', generation=0, human_confirmed=True)
        query = parse_qs(urlsplit(start['authorization_url']).query)
        self.workspace_authorization.complete(query['redirect_uri'][0] + '?' + urlencode(
            dict(state=query['state'][0], code='synthetic')), generation=start['generation'])
        original = self.service._gmail_review.sender_activity
        calls = list(self.google.calls)

        def interrupted():
            result = original()
            self.workspace_authorization.disconnect()
            return result

        with patch.object(self.service._gmail_review, 'sender_activity', side_effect=interrupted):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('gmail-activity')
        self.assertEqual(self.google.calls, calls)
