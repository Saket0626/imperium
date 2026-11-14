"""Verify the private controller route with an injected, synthetic protected store."""
from contextlib import contextmanager
import json
import socket
import unittest
from threading import Event
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from imperium.canvas_connection_setup import CanvasPublicAuthorization, CanvasPublicClient
from imperium.native_web import CanvasAuthControlClient, CanvasAuthControlService, CanvasControlFault
from tests.test_canvas_protected_refresh import AtomicFixture, CALLBACK, ORIGIN, SCOPE
from tools.runtime_control import canvas_request


class CanvasProtectedChannelTests(unittest.TestCase):
    def test_completed_canvas_operations_allow_followup_while_reply_returns(self):
        reply_sent, release = Event(), Event()
        original_reply = CanvasAuthControlService._reply

        def delayed_return(service, request, result=None, reason=None):
            original_reply(service, request, result, reason)
            if request['op'] in ('callback', 'retain-refresh') and result is not None:
                reply_sent.set()
                release.wait(3)

        with patch.object(CanvasAuthControlService, '_reply', delayed_return):
            try:
                self.test_retain_and_resume_use_one_exact_account_and_no_default_store()
                self.assertTrue(reply_sent.is_set())
            finally:
                release.set()

    def test_retain_and_resume_use_one_exact_account_and_no_default_store(self):
        publisher = CanvasPublicClient(ORIGIN, '1234', CALLBACK, SCOPE)
        backend = AtomicFixture()
        calls = []
        entered, exited = [], []

        @contextmanager
        def lease(locator, intent, generation, ticket):
            binding = (locator, intent, generation, ticket)
            entered.append(binding)
            try:
                yield backend
            finally:
                exited.append(binding)

        def exchange(client, fields, **kwargs):
            calls.append(fields['grant_type'])
            count = len(calls)
            return json.dumps(dict(access_token='TEST_ACCESS', refresh_token=f'TEST_REFRESH_{count}',
                                   token_type='Bearer', expires_in=60, user={'id':42})).encode()

        def channel(store):
            left, right = socket.socketpair()
            service = CanvasAuthControlService(left, 'a'*32, publisher, protected_lease=lease if store is not None else None,
                _auth_factory=lambda client: CanvasPublicAuthorization(client, exchange))
            control = CanvasAuthControlClient(right, 'a'*32, publisher)
            self.addCleanup(service.close)
            self.addCleanup(control.close)
            return control

        client = channel(backend)
        start = client.request('begin', generation=0, human_confirmed=True)
        state = parse_qs(urlsplit(start['authorization_url']).query)['state'][0]
        connected = client.request('callback', callback_url=CALLBACK + '?state=' + state + '&code=synthetic')
        retain = dict(generation=connected['generation'], connection_id=connected['connection_id'],
                      user_id='42', human_confirmed=True, lease_ticket='a'*32)
        with self.assertRaises(CanvasControlFault):
            client.request('retain-refresh', **dict(retain, user_id='43'))
        self.assertFalse(backend.records)
        result = client.request('retain-refresh', **retain)
        self.assertEqual(result['credential_retention'], 'access in process memory; protected refresh configured')
        self.assertEqual(len(backend.records), 1)
        client.close()

        resume = dict(generation=0, user_id='42', human_confirmed=True, lease_ticket='a'*32)
        canvas_request(dict(profile='owned-canvas-auth-request-v1', command='canvas-auth',
                            id=1, owner_generation=0, op='resume-refresh', **resume))
        with self.assertRaises(CanvasControlFault):
            channel(None).request('resume-refresh', **resume)
        with self.assertRaises(CanvasControlFault):
            channel(backend).request('resume-refresh', **dict(resume, user_id='43'))
        self.assertEqual(calls, ['authorization_code'])

        resumed = channel(backend)
        result = resumed.request('resume-refresh', **resume)
        self.assertEqual((result['generation'], result['user_id'], result['phase']), (1, '42', 'connected'))
        self.assertNotEqual(result['connection_id'], connected['connection_id'])
        self.assertNotIn('TEST_', repr(result))
        self.assertEqual(calls, ['authorization_code', 'refresh_token'])

        forget = dict(resume, generation=result['generation'])
        with self.assertRaises(CanvasControlFault):
            resumed.request('forget-refresh', **dict(forget, generation=0))
        resumed.request('forget-refresh', **dict(forget, user_id='43'))
        self.assertEqual(len(backend.records), 1)
        self.assertEqual(resumed.request('forget-refresh', **forget),
                         dict(profile='canvas-protected-forgotten-v1', generation=1, user_id='42'))
        self.assertFalse(backend.records)
        status = resumed.request('status')
        self.assertEqual(status['connection_id'], result['connection_id'])
        self.assertEqual(status['credential_retention'], 'process memory only; no secure-erasure claim')
        with self.assertRaises(CanvasControlFault):
            channel(backend).request('resume-refresh', **resume)
        self.assertEqual(calls, ['authorization_code', 'refresh_token'])

        self.assertEqual(entered, exited)
        self.assertIn('retain-refresh', {intent for _, intent, _, _ in exited})
        self.assertIn('rotate-refresh', {intent for _, intent, _, _ in exited})
        self.assertIn('forget-refresh', {intent for _, intent, _, _ in exited})
        self.assertEqual(len({locator for locator, _, _, _ in exited}), 2)
