"""Synthetic verification of the owned Gmail metadata control contract."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from http.client import HTTPConnection
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from imperium.canvas_connection_setup import CanvasPublicClient
from imperium.google_calendar import OWNED_EVENT_SCOPE
from imperium.runtime import RuntimeFault
from imperium.source_release import build_source_release
from tools.owned_runtime import OwnedRuntime
from tools.runtime_control import canvas_request
from imperium.gmail_inbox import GmailInboxMetadataAuthorization, HOST, MESSAGES, METADATA_SCOPE, LABELS
from imperium.native_web import (CanvasAuthControlClient, CanvasControlFault, CanvasAuthControlService,
                                 _control_receive, _control_send)
from tests import test_gmail_authorization as google


class InboxControlTests(unittest.TestCase):
    def setUp(self):
        self.google = google.GoogleAuthorizationTests()
        self.google.setUp()
        self.calls = []
        self.queries = []
        self.label_id = 'Label_school_1'
        self.label_name = 'Course work'
        self.label_membership = True
        self.label_list_started = threading.Event()
        self.continue_label_list = None
        self.delete_label = False
        self.detail_status = 200
        self.fractional_order = False
        self.read_started = threading.Event()
        self.continue_read = None
        self.thread_shape = "current"
        self.thread_started = threading.Event()
        self.thread_release = None
        client = 'inbox-test.apps.googleusercontent.com'
        self.auth = GmailInboxMetadataAuthorization(client, connect=self.connect)
        self.google.token['scope'] = ' '.join(self.auth._scopes)
        owner, child = socket.socketpair()
        service = CanvasAuthControlService(owner, 'a'*32, None, inbox_client_id=client,
                                           _inbox_factory=lambda _: self.auth)
        self.channel = CanvasAuthControlClient(child, 'a'*32, None, gmail_only=True, inbox_client_id=client)
        self.addCleanup(service.close)
        self.addCleanup(self.channel.close)

    def connect(self, host, *, timeout):
        if host != HOST:
            return self.google.connect(host, timeout=timeout)
        fixture = self
        class Connection:
            def request(self, method, route, body=None, headers=None):
                parts = urlsplit(route)
                self.path, self.query = parts.path, parse_qs(parts.query)
                fixture.queries.append(self.query)
                fixture.calls.append((method, self.path, body))
            def getresponse(self):
                if self.path == LABELS:
                    if fixture.continue_label_list is not None:
                        fixture.label_list_started.set()
                        if not fixture.continue_label_list.wait(4):
                            raise RuntimeError('synthetic labels timeout')
                    return google.Response(dict(labels=[
                        dict(id='INBOX',name='Inbox',type='system'),
                        dict(id=fixture.label_id,name=fixture.label_name,type='user')]))
                if self.path.startswith(LABELS + '/'):
                    label = google.Response(dict(id=fixture.label_id,name=fixture.label_name,type='user'))
                    label.status = 404 if fixture.delete_label else 200
                    return label
                if self.path == MESSAGES:
                    if fixture.thread_shape == 'duplicate-headers':
                        return google.Response(dict(messages=[dict(id='header-fixture'), dict(id='duplicate')]))
                    if fixture.fractional_order:
                        return google.Response(dict(messages=[dict(id='header-fixture'), dict(id='fraction')]))
                    return google.Response(dict(messages=[dict(id='header-fixture')], nextPageToken='omit'))
                if self.path == '/gmail/v1/users/me/threads/thread-fixture':
                    if fixture.thread_release is not None:
                        fixture.thread_started.set()
                        if not fixture.thread_release.wait(4):
                            raise RuntimeError('synthetic thread timeout')
                    row = dict(id='header-fixture', threadId='thread-fixture', internalDate='1900000000000',
                               labelIds=['INBOX'], payload={'headers':[{'name':'Subject','value':'Fixture subject'}]})
                    other = dict(id='earlier', threadId='thread-fixture', internalDate='1899999999000',
                                 labelIds=['SENT'], payload={'headers':[{'name':'From','value':'sender@example.test'}]})
                    if fixture.thread_shape == 'sent-anchor':
                        row['labelIds'] = ['SENT']
                    if fixture.thread_shape == 'body':
                        other['payload']['body'] = {'data':'DO NOT RENDER'}
                    if fixture.thread_shape == 'wrong-thread':
                        other['threadId'] = 'other'
                    rows = [row, other]
                    if fixture.thread_shape == 'oversized':
                        rows.extend(dict(other, id=f'oversized-{index}') for index in range(7))
                    mailbox_labels = {
                        'draft-label': ['DRAFT'],
                        'both-labels': ['INBOX', 'SENT'],
                        'custom-label': ['Label_school_1'],
                        'conflicting-draft': ['DRAFT', 'SENT'],
                    }
                    if fixture.thread_shape in mailbox_labels:
                        other['labelIds'] = mailbox_labels[fixture.thread_shape]
                    return google.Response(dict(id='thread-fixture', messages=rows))
                if self.path == MESSAGES + '/header-fixture' and fixture.thread_shape == 'sent-anchor' and 'threadId' not in self.query.get('fields',[''])[0]:
                    return google.Response(dict(id='header-fixture', internalDate='1900000000000',
                                                labelIds=['SENT'], payload={'headers':[{'name':'Subject','value':'Fixture subject'}]}))
                if self.path == MESSAGES + '/header-fixture' and 'threadId' in self.query.get('fields',[''])[0]:
                    subject = 'Changed subject' if fixture.thread_shape == 'changed-anchor' else 'Fixture subject'
                    return google.Response(dict(id='header-fixture',threadId='thread-fixture',internalDate='1900000000000',
                                                labelIds=['SENT' if fixture.thread_shape == 'sent-anchor' else 'INBOX'],
                                                payload={'headers':[{'name':'Subject','value':subject}]}))
                if fixture.continue_read is not None:
                    fixture.read_started.set()
                    if not fixture.continue_read.wait(4):
                        raise RuntimeError('synthetic read timeout')
                identity = self.path.rsplit('/', 1)[-1]
                stamp = '1900000000001' if identity == 'fraction' else '1900000000000'
                response = google.Response(dict(id=identity, internalDate=stamp,
                    labelIds=(['INBOX',fixture.label_id] if fixture.label_membership else ['INBOX']),payload={'headers':[{'name':'Subject','value':'Fixture subject'}],
                                              'body':{'data':'OMIT'}}))
                response.status = fixture.detail_status
                return response
            def close(self):
                pass
        return Connection()

    def authorize(self):
        prior = self.channel.request('inbox-status')['generation']
        begin = self.channel.request('inbox-begin', generation=prior, human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        self.assertEqual(query['scope'][0].split()[-1], METADATA_SCOPE)
        self.assertNotIn('access_type', query)
        self.assertTrue(query['redirect_uri'][0].endswith('/gmail-metadata/oauth/callback'))
        self.auth.complete(query['redirect_uri'][0]+'?code=synthetic&state='+query['state'][0],
                           generation=begin['generation'])
        return begin['generation']

    def test_exact_thread_headers_require_current_sample_one_use_and_header_only_format(self):
        generation = self.authorize()
        subject = self.auth.status()['subject']
        context = dict(generation=generation, subject=subject, thread_review='a' * 32)
        def inbox(g, owner, purpose):
            return (g, owner, purpose) == (generation, subject, 'inbox-header-preview')
        def thread(g, owner, purpose):
            return (g, owner, purpose) == (generation, subject, 'selected-thread-headers')
        selected = dict(message_id='header-fixture', **context)
        for shape in ('wrong-thread', 'body', 'oversized', 'changed-anchor', 'current'):
            with self.subTest(shape=shape):
                self.thread_shape = shape
                self.auth.read_inbox_sample(admitted=inbox, **context)
                before = len(self.calls)
                for fields in (dict(selected,thread_review='b'*32), dict(selected,message_id='unknown')):
                    with self.assertRaisesRegex(ValueError, 'mail sample unavailable'):
                        self.auth.read_thread_headers(admitted=thread, **fields)
                with self.assertRaisesRegex(ValueError, 'mail sample unavailable'):
                    self.auth.read_thread_headers(admitted=inbox, **selected)
                self.assertEqual(len(self.calls), before)
                if shape != 'current':
                    with self.assertRaisesRegex(ValueError, 'mail sample unavailable'):
                        self.auth.read_thread_headers(admitted=thread, **selected)
                else:
                    result = self.auth.read_thread_headers(admitted=thread, **selected)
                    self.assertEqual(result['selected_message_id'],'header-fixture')
                    self.assertEqual([row['message_id'] for row in result['rows']], ['earlier','header-fixture'])
                    self.assertEqual([row['mailbox_state'] for row in result['rows']], ['sent', 'inbox'])
                    self.assertEqual([route for _,route,_ in self.calls[before:]],
                                     [MESSAGES+'/header-fixture','/gmail/v1/users/me/threads/thread-fixture'])
                    self.assertEqual(self.queries[-1]['format'],['metadata'])
                    self.assertEqual(self.queries[-1]['metadataHeaders'],['From','Subject'])
                    self.assertNotIn('body',self.queries[-1]['fields'][0])
                after = len(self.calls)
                with self.assertRaisesRegex(ValueError, 'mail sample unavailable'):
                    self.auth.read_thread_headers(admitted=thread, **selected)
                self.assertEqual(len(self.calls), after)

    def test_thread_projects_only_mailbox_labels_without_asserting_a_reply(self):
        generation = self.authorize()
        review = dict(generation=generation, human_confirmed=True, thread_review='d' * 32)
        for shape, state in (('draft-label', 'draft'), ('both-labels', 'sent-and-inbox'),
                             ('custom-label', 'other'), ('conflicting-draft', None)):
            with self.subTest(shape=shape):
                self.thread_shape = shape
                self.channel.request('inbox-read-headers', **review)
                if state is None:
                    with self.assertRaises(CanvasControlFault):
                        self.channel.request('inbox-read-thread-headers', message_id='header-fixture', **review)
                else:
                    result = self.channel.request('inbox-read-thread-headers', message_id='header-fixture', **review)
                    self.assertEqual([row['mailbox_state'] for row in result['rows']], [state, 'inbox'])
                    self.assertNotIn('Label_school_1', str(result))

    def test_sent_thread_review_uses_exact_folder_and_rechecks_anchor_label(self):
        generation = self.authorize()
        sample = dict(generation=generation, human_confirmed=True, thread_review='d' * 32)
        self.thread_shape = 'sent-anchor'
        for fields in (
            dict(generation=generation, human_confirmed=True, thread_folder='sent'),
            dict(sample, thread_folder='DRAFT'),
            dict(sample, thread_folder='Inbox'),
        ):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('inbox-read-headers', **fields)
        self.assertEqual(self.calls, [])
        result = self.channel.request('inbox-read-headers', **sample, thread_folder='sent')
        self.assertEqual(result['profile'], 'gmail-sent-header-preview-v1')
        self.assertEqual(self.queries[-2]['labelIds'], ['SENT'])
        self.assertEqual([row['message_id'] for row in result['rows']], ['header-fixture'])
        self.thread_shape = 'current'
        before = len(self.calls)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('inbox-read-thread-headers', message_id='header-fixture', **sample)
        self.assertEqual(len(self.calls), before + 1)
        self.assertFalse(any('/threads/' in route for _, route, _ in self.calls))
        self.thread_shape = 'sent-anchor'
        self.channel.request('inbox-read-headers', **sample, thread_folder='sent')
        result = self.channel.request('inbox-read-thread-headers', message_id='header-fixture', **sample)
        self.assertEqual(result['rows'][-1]['mailbox_state'], 'sent')

    def test_followup_source_check_requires_current_exact_owned_sent_review(self):
        now = [1000]
        self.google.token['expires_in'] = 300
        self.auth._clock = lambda: now[0]
        generation = self.authorize()
        source = dict(generation=generation, thread_review='f' * 32, message_id='header-fixture')
        sample = dict(generation=generation, thread_review=source['thread_review'], human_confirmed=True)
        operation = 'inbox-followup-source-check'
        receipt = '0' * 32

        def check(expected, **overrides):
            calls = list(self.calls)
            fields = dict(source, source_receipt=receipt)
            fields.update(overrides)
            self.assertEqual(self.channel.request(operation, **fields), {'current': expected})
            self.assertEqual(self.calls, calls)

        def review_sent():
            result = self.channel.request('inbox-read-thread-headers', **source, human_confirmed=True)
            return result['followup_source_receipt']

        check(False)
        self.channel.request('inbox-read-headers', **sample)
        self.channel.request('inbox-read-thread-headers', **source, human_confirmed=True)
        check(False)

        self.thread_shape = 'sent-anchor'
        self.channel.request('inbox-read-headers', **sample, thread_folder='sent')
        check(False)
        now[0] += 119
        receipt = review_sent()
        check(True)
        check(False, generation=generation + 1)
        check(False, thread_review='d' * 32)
        check(False, message_id='another-message')
        calls = list(self.calls)
        self.assertEqual(self.channel.request('workspace-inbox-followup-source-check', **source, source_receipt=receipt),
                         {'current': False})
        self.assertEqual(self.calls, calls)
        now[0] += 1
        check(False)

        previous_receipt = receipt
        self.channel.request('inbox-read-headers', **sample, thread_folder='sent')
        receipt = review_sent()
        self.assertNotEqual(receipt, previous_receipt)
        check(False, source_receipt=previous_receipt)
        check(True)
        calls = list(self.calls)
        with self.assertRaises(CanvasControlFault):
            self.channel.request('inbox-read-thread-headers', **source, human_confirmed=True)
        self.assertEqual(self.calls, calls)
        check(False)

        self.channel.request('inbox-read-headers', **sample, thread_folder='sent')
        receipt = review_sent()
        check(True)
        self.channel.request('inbox-read-headers', **dict(sample, thread_review='e' * 32), thread_folder='sent')
        check(False)

        self.channel.request('inbox-read-headers', **sample, thread_folder='sent')
        receipt = review_sent()
        check(True)
        disconnected = self.channel.request('inbox-disconnect', generation=generation, human_confirmed=True)
        check(False)
        self.google.identity.update(email='replacement@example.test', sub='replacement-subject')
        begin = self.channel.request('inbox-begin', generation=disconnected['generation'], human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        self.auth.complete(query['redirect_uri'][0] + '?' + urlencode(dict(state=query['state'][0], code='synthetic')),
                           generation=begin['generation'])
        check(False, generation=begin['generation'])

    def test_identical_thread_anchors_require_a_distinguishable_header(self):
        generation = self.authorize()
        self.thread_shape = 'duplicate-headers'
        review = dict(generation=generation, human_confirmed=True, thread_review='d' * 32)
        result = self.channel.request('inbox-read-headers', **review)
        self.assertEqual(len(result['rows']), 2)
        calls = list(self.calls)
        for identity in ('header-fixture', 'duplicate'):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('inbox-read-thread-headers', message_id=identity, **review)
        self.assertEqual(self.calls, calls)

    def test_expired_thread_review_refuses_before_provider_read(self):
        now = [1000]
        self.auth._clock = lambda: now[0]
        generation = self.authorize()
        review = dict(generation=generation, human_confirmed=True, thread_review='d' * 32)
        self.channel.request('inbox-read-headers', **review)
        calls = list(self.calls)
        now[0] += 120
        with self.assertRaises(CanvasControlFault):
            self.channel.request('inbox-read-thread-headers', message_id='header-fixture', **review)
        self.assertEqual(self.calls, calls)

    def test_owned_thread_route_requires_review_and_withholds_late_headers(self):
        generation = self.authorize()
        review = dict(generation=generation, human_confirmed=True, thread_review='c'*32)
        request = dict(review,message_id='header-fixture')
        operation = 'inbox-read-thread-headers'
        with self.assertRaises((ValueError,CanvasControlFault)):
            self.channel.request(operation, **dict(request,human_confirmed=False))
        with self.assertRaises(CanvasControlFault):
            self.channel.request(operation, **request)
        self.assertEqual(self.calls, [])
        self.channel.request('inbox-read-headers', **review)
        result = self.channel.request(operation, **request)
        self.assertEqual(result['selected_message_id'],'header-fixture')
        self.assertEqual(len(self.calls),4)
        with self.assertRaises(CanvasControlFault):
            self.channel.request(operation, **request)
        self.assertEqual(len(self.calls),4)
        self.channel.request('inbox-read-headers', **review)
        self.thread_release = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.channel.request, operation, **request)
            try:
                self.assertTrue(self.thread_started.wait(3))
                self.auth.disconnect()
            finally:
                self.thread_release.set()
            with self.assertRaises(CanvasControlFault):
                pending.result(timeout=4)

    def test_pending_inbox_cancel_never_disconnects_completed_account(self):
        begin = self.channel.request('inbox-begin', generation=0, human_confirmed=True)
        generation = begin['generation']
        denied = dict(generation=generation, human_confirmed=False)
        with self.assertRaises((ValueError, CanvasControlFault)):
            self.channel.request('inbox-cancel-sign-in', **denied)
        canceled = self.channel.request('inbox-cancel-sign-in', generation=generation, human_confirmed=True)
        self.assertEqual(canceled['phase'], 'disconnected')
        self.assertEqual(canceled['generation'], generation + 1)
        self.assertEqual(self.google.calls, [])

        begin = self.channel.request('inbox-begin', generation=canceled['generation'], human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        self.auth.complete(query['redirect_uri'][0] + '?' +
                           urlencode(dict(state=query['state'][0], code='synthetic')),
                           generation=begin['generation'])
        connected = self.channel.request('inbox-status')
        self.assertEqual(connected['phase'], 'connected')
        self.assertEqual(connected['generation'], begin['generation'])
        with self.assertRaises(CanvasControlFault):
            self.channel.request('inbox-cancel-sign-in', generation=connected['generation'], human_confirmed=True)
        self.assertEqual(self.channel.request('inbox-status'), connected)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.channel.request('inbox-disconnect', generation=connected['generation'],
                                              human_confirmed=True)['phase'], 'disconnected')

    def test_scope_and_bounded_read(self):
        for operation in ('gmail-status','calendar-status'):
            self.assertEqual(self.channel.request(operation)['phase'], 'unconfigured')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('inbox-read-headers', generation=0, human_confirmed=True)
        generation = self.authorize()
        result = self.channel.request('inbox-read-headers', generation=generation, human_confirmed=True)
        self.assertEqual(result['rows'][0]['subject_header'], 'Fixture subject')
        self.assertFalse(result['page_complete'])
        self.assertNotIn('OMIT', repr(result))
        self.assertEqual(self.calls, [('GET',MESSAGES,None),('GET',MESSAGES+'/header-fixture',None)])
        self.channel.request('inbox-disconnect', generation=generation, human_confirmed=True)
        self.assertEqual(self.channel.request('inbox-status')['phase'], 'disconnected')

    def test_workspace_named_label_control_keeps_discovery_selection_and_cancel_scoped(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization, SCOPES, SEND_SCOPE

        for mode in ('selected', 'cancel', 'wrong-ticket', 'label-drift', 'account-replaced', 'expired', 'cancel-in-flight', 'send-only'):
            with self.subTest(mode=mode):
                self.calls.clear()
                self.queries.clear()
                self.label_name = 'Course work'
                now = [100.0]
                authorization = GoogleWorkspaceAuthorization('workspace-test.apps.googleusercontent.com',
                    purposes=('gmail-send', 'gmail-inbox'), connect=self.connect, clock=lambda: now[0])
                self.google.token['scope'] = ' '.join((*SCOPES[:2], SEND_SCOPE if mode == 'send-only' else METADATA_SCOPE))
                owner, child = socket.socketpair()
                service = CanvasAuthControlService(owner, 'b' * 32, None, workspace_authorization=authorization)
                client = CanvasAuthControlClient(child, 'b' * 32, None, gmail_only=True)
                try:
                    def connect_workspace(generation):
                        begin = client.request('workspace-begin', generation=generation, human_confirmed=True)
                        query = parse_qs(urlsplit(begin['authorization_url']).query)
                        authorization.complete(query['redirect_uri'][0] + '?' + urlencode(
                            dict(state=query['state'][0], code='synthetic')), generation=begin['generation'])
                        return begin['generation']

                    generation = connect_workspace(0)
                    review = 'a' * 32
                    binding = dict(generation=generation, review=review)
                    discover = 'workspace-inbox-list-labels'
                    read = 'workspace-inbox-read-label'
                    with self.assertRaises(CanvasControlFault):
                        client.request(discover, human_confirmed=False, **binding)
                    self.assertEqual(self.calls, [])
                    if mode == 'send-only':
                        with self.assertRaises(CanvasControlFault):
                            client.request(discover, human_confirmed=True, **binding)
                        self.assertEqual(self.calls, [])
                        continue
                    if mode == 'cancel-in-flight':
                        self.continue_label_list = threading.Event()
                        with ThreadPoolExecutor(max_workers=1) as tasks:
                            pending = tasks.submit(client.request, discover, human_confirmed=True, **binding)
                            try:
                                self.assertTrue(self.label_list_started.wait(2))
                                client.request('workspace-inbox-cancel-label', **binding)
                            finally:
                                self.continue_label_list.set()
                            with self.assertRaises(CanvasControlFault):
                                pending.result(timeout=2)
                        self.assertEqual(self.calls, [('GET', LABELS, None)])
                        continue
                    choices = client.request(discover, human_confirmed=True, **binding)
                    self.assertEqual(choices['names'], ['Course work'])
                    self.assertEqual(self.calls, [('GET', LABELS, None)])
                    request = dict(binding, ticket=choices['ticket'], index=0, human_confirmed=True)
                    if mode == 'selected':
                        result = client.request(read, **request)
                        self.assertEqual(result['label_name'], 'Course work')
                        self.assertEqual(result['rows'][0]['subject_header'], 'Fixture subject')
                        self.assertEqual(self.queries[2]['labelIds'], [self.label_id])
                        self.assertNotIn('OMIT', repr(result))
                    elif mode == 'cancel':
                        client.request('workspace-inbox-cancel-label', **binding)
                    elif mode == 'wrong-ticket':
                        request['ticket'] = 'b' * 32
                    elif mode == 'label-drift':
                        self.label_name = 'Replacement'
                    elif mode == 'expired':
                        now[0] += 181
                    elif mode == 'account-replaced':
                        disconnected = client.request('workspace-disconnect', generation=generation, human_confirmed=True)
                        identity = self.google.identity.copy()
                        self.google.identity.update(email='replacement@example.test', sub='replacement-subject')
                        try:
                            connect_workspace(disconnected['generation'])
                        finally:
                            self.google.identity = identity
                    before = list(self.calls)
                    with self.assertRaises(CanvasControlFault):
                        client.request(read, **request)
                    if mode == 'label-drift':
                        self.assertEqual(self.calls, before + [('GET', LABELS + '/' + self.label_id, None)])
                    else:
                        self.assertEqual(self.calls, before)
                    self.assertEqual(sum(path == MESSAGES for _, path, _ in self.calls), int(mode == 'selected'))
                finally:
                    client.close()
                    service.close()

    def test_workspace_followup_source_is_separate_from_standalone_and_send_grants(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization

        auth = GoogleWorkspaceAuthorization('workspace-test.apps.googleusercontent.com',
                                            purposes=('gmail-inbox',), connect=self.connect)
        self.google.token['scope'] = ' '.join(auth._scopes)
        inbox_id = 'inbox-followup-test.apps.googleusercontent.com'
        inbox = GmailInboxMetadataAuthorization(inbox_id, connect=self.connect)
        left, right = socket.socketpair()
        service = CanvasAuthControlService(left, 'b' * 32, None, workspace_authorization=auth,
                                           inbox_client_id=inbox_id, _inbox_factory=lambda _: inbox)
        client = CanvasAuthControlClient(right, 'b' * 32, None, gmail_only=True, inbox_client_id=inbox_id)
        self.addCleanup(service.close)
        self.addCleanup(client.close)
        for prefix, authorization in (('workspace', auth), ('inbox', inbox)):
            begin = client.request(prefix + '-begin', generation=0, human_confirmed=True)
            query = parse_qs(urlsplit(begin['authorization_url']).query)
            authorization.complete(query['redirect_uri'][0] + '?' + urlencode(dict(state=query['state'][0], code='synthetic')),
                                   generation=begin['generation'])
        self.assertEqual(client.request('workspace-status')['granted_purposes'], ['gmail-inbox'])
        self.assertEqual(auth.status()['email'], inbox.status()['email'])
        self.assertEqual(auth.status()['generation'], inbox.status()['generation'])
        self.thread_shape = 'sent-anchor'
        fields = dict(generation=begin['generation'], thread_review='e' * 32)
        source = dict(fields, message_id='header-fixture')
        client.request('workspace-inbox-thread-sample', **fields, thread_folder='sent', human_confirmed=True)
        self.thread_release = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            read = pool.submit(client.request, 'workspace-inbox-read-thread-headers', **source, human_confirmed=True)
            try:
                self.assertTrue(self.thread_started.wait(2))
                self.assertEqual(client.request('workspace-inbox-followup-source-check', **source,
                                                source_receipt='0' * 32), {'current': False})
            finally:
                self.thread_release.set()
            result = read.result(timeout=3)
            self.assertEqual(result['selected_message_id'], 'header-fixture')
        workspace_check = dict(source, source_receipt=result['followup_source_receipt'])
        self.thread_release = None
        client.request('inbox-read-headers', **fields, thread_folder='sent', human_confirmed=True)
        result = client.request('inbox-read-thread-headers', **source, human_confirmed=True)
        inbox_check = dict(source, source_receipt=result['followup_source_receipt'])
        calls = list(self.calls)
        for prefix, valid, invalid in (('workspace-inbox', workspace_check, inbox_check),
                                       ('inbox', inbox_check, workspace_check)):
            operation = prefix + '-followup-source-check'
            self.assertEqual(client.request(operation, **valid), {'current': True})
            self.assertEqual(client.request(operation, **invalid), {'current': False})
        self.assertEqual(self.calls, calls)

    def test_exact_followup_draft_review_requires_separately_selected_sender(self):
        from imperium.gmail_authorization import GmailAuthorization, GoogleWorkspaceAuthorization

        workspace = GoogleWorkspaceAuthorization('workspace-review.apps.googleusercontent.com',
                                                  purposes=('gmail-inbox',), connect=self.connect)
        sender_id = 'gmail-review.apps.googleusercontent.com'
        standalone = GmailAuthorization(sender_id, connect=self.connect)
        left, right = socket.socketpair()
        owner = CanvasAuthControlService(left, 'b' * 32, None, workspace_authorization=workspace,
                                         gmail_client_id=sender_id, _gmail_factory=lambda _: standalone)
        client = CanvasAuthControlClient(right, 'b' * 32, None, gmail_only=True)
        self.addCleanup(owner.close)
        self.addCleanup(client.close)

        def connect(prefix, authorization, generation):
            self.google.token['scope'] = ' '.join(authorization._scopes)
            begin = client.request(prefix + '-begin', generation=generation, human_confirmed=True)
            query = parse_qs(urlsplit(begin['authorization_url']).query)
            authorization.complete(query['redirect_uri'][0] + '?' +
                                   urlencode(dict(state=query['state'][0], code='synthetic')),
                                   generation=begin['generation'])
            return authorization.status()

        reader = connect('workspace', workspace, 0)
        sender = connect('gmail', standalone, 0)
        self.assertEqual(reader['email'], sender['email'])
        self.thread_shape = 'sent-anchor'
        sample = dict(generation=reader['generation'], thread_review='a' * 32, human_confirmed=True)
        client.request('workspace-inbox-thread-sample', **sample, thread_folder='sent')
        read = client.request('workspace-inbox-read-thread-headers', **sample, message_id='header-fixture')
        source = dict(generation=reader['generation'], thread_review='a' * 32,
                      message_id='header-fixture', source_receipt=read['followup_source_receipt'])
        binding = dict(provider='standalone', generation=sender['generation'], email=sender['email'])
        draft = dict(recipient='person@example.test', subject='  Follow-up  ', body='Hi there.\nThanks.  ')
        fields = dict(reader='workspace', source=source, sender=binding, draft=draft)
        op = 'gmail-followup-draft-review'
        calls = list(self.calls), list(self.google.calls)
        review = client.request(op, **fields)
        self.assertEqual(review, dict(profile='gmail-followup-draft-review-v1', sender=binding, draft=draft))
        for changed in (
            dict(reader='standalone'),
            dict(source=dict(source, source_receipt='0' * 32)),
            dict(sender=dict(binding, provider='workspace')),
            dict(sender=dict(binding, generation=0)),
            dict(sender=dict(binding, email='other@example.test')),
            dict(human_confirmed=True),
        ):
            with self.subTest(changed=changed), self.assertRaises(CanvasControlFault):
                client.request(op, **dict(fields, **changed))
        with self.assertRaises(CanvasControlFault):
            client.request('gmail-send', review=review, human_confirmed=True)
        self.assertEqual((self.calls, self.google.calls), calls)

        disconnected = client.request('gmail-disconnect', generation=sender['generation'], human_confirmed=True)
        replacement = connect('gmail', standalone, disconnected['generation'])
        self.assertEqual(replacement['email'], sender['email'])
        calls = list(self.calls), list(self.google.calls)
        with self.assertRaises(CanvasControlFault):
            client.request(op, **fields)
        fields['sender'] = dict(binding, generation=replacement['generation'])
        self.assertEqual(client.request(op, **fields)['draft'], draft)
        workspace.retire_thread_choices()
        with self.assertRaises(CanvasControlFault):
            client.request(op, **fields)
        self.assertEqual((self.calls, self.google.calls), calls)

    def test_workspace_thread_review_cannot_borrow_gmail_send_permission(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization, SCOPES, SEND_SCOPE

        auth = GoogleWorkspaceAuthorization('workspace-test.apps.googleusercontent.com',
                purposes=('gmail-send','gmail-inbox'),connect=self.connect)
        self.google.token['scope'] = ' '.join((*SCOPES[:2], SEND_SCOPE))
        left, right = socket.socketpair()
        service = CanvasAuthControlService(left,'b'*32,None,workspace_authorization=auth)
        client = CanvasAuthControlClient(right,'b'*32,None,gmail_only=True)
        self.addCleanup(service.close)
        self.addCleanup(client.close)
        begin = client.request('workspace-begin', generation=0, human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        auth.complete(query['redirect_uri'][0] + '?' + urlencode(dict(state=query['state'][0],code='synthetic')),
                      generation=begin['generation'])
        self.assertEqual(client.request('workspace-status')['granted_purposes'], ['gmail-send'])
        request = dict(generation=begin['generation'],human_confirmed=True,thread_review='e'*32)
        for operation, fields in (('workspace-inbox-thread-sample', request),
                                  ('workspace-inbox-read-thread-headers', dict(request,message_id='header-fixture'))):
            with self.assertRaises(CanvasControlFault):
                client.request(operation, **fields)
        self.assertEqual(self.calls, [])

    def test_workspace_inbox_reads_only_with_granted_metadata_scope(self):
        from imperium.gmail_authorization import GoogleWorkspaceAuthorization, SCOPES, SEND_SCOPE

        for scope in (SEND_SCOPE, METADATA_SCOPE):
            with self.subTest(scope=scope):
                auth = GoogleWorkspaceAuthorization(
                    'workspace-test.apps.googleusercontent.com', purposes=('gmail-send', 'gmail-inbox'),
                    connect=self.connect)
                self.google.token['scope'] = ' '.join((*SCOPES[:2], scope))
                owner, child = socket.socketpair()
                service = CanvasAuthControlService(owner, 'b' * 32, None, workspace_authorization=auth)
                client = CanvasAuthControlClient(child, 'b' * 32, None, gmail_only=True)
                try:
                    begin = client.request('workspace-begin', generation=0, human_confirmed=True)
                    query = parse_qs(urlsplit(begin['authorization_url']).query)
                    auth.complete(query['redirect_uri'][0] + '?' + urlencode(
                        dict(state=query['state'][0], code='synthetic')), generation=begin['generation'])
                    generation = begin['generation']
                    before = len(self.calls)
                    operation = 'workspace-inbox-read-headers'
                    with self.assertRaises(CanvasControlFault):
                        client.request(operation, generation=generation, human_confirmed=False)
                    self.assertEqual(len(self.calls), before)
                    if scope == METADATA_SCOPE:
                        result = client.request(operation, generation=generation, human_confirmed=True)
                        self.assertEqual(result['rows'][0]['subject_header'], 'Fixture subject')
                        self.assertNotIn('OMIT', repr(result))
                        self.assertEqual(len(self.calls), before + 2)
                    else:
                        with self.assertRaises(CanvasControlFault):
                            client.request(operation, generation=generation, human_confirmed=True)
                        self.assertEqual(len(self.calls), before)
                    if scope == METADATA_SCOPE:
                        self.continue_read = threading.Event()
                        with ThreadPoolExecutor(max_workers=1) as tasks:
                            pending = tasks.submit(client.request, operation, generation=generation,
                                                   human_confirmed=True)
                            try:
                                self.assertTrue(self.read_started.wait(2))
                                client.request('workspace-disconnect', generation=generation,
                                               human_confirmed=True)
                            finally:
                                self.continue_read.set()
                            with self.assertRaises(CanvasControlFault):
                                pending.result(timeout=2)
                    else:
                        client.request('workspace-disconnect', generation=generation, human_confirmed=True)
                    self.assertEqual(client.request('workspace-status')['granted_purposes'], [])
                    after = len(self.calls)
                    with self.assertRaises(CanvasControlFault):
                        client.request(operation, generation=generation, human_confirmed=True)
                    self.assertEqual(len(self.calls), after)
                    if scope == SEND_SCOPE:
                        self.google.token["scope"] = " ".join((*SCOPES[:2], SEND_SCOPE, METADATA_SCOPE))
                    disconnected = client.request('workspace-status')
                    self.google.identity.update(email='replacement@example.test', sub='replacement-subject')
                    replacement = client.request('workspace-begin', generation=disconnected['generation'],
                                                 human_confirmed=True)
                    query = parse_qs(urlsplit(replacement['authorization_url']).query)
                    auth.complete(query['redirect_uri'][0] + '?' + urlencode(
                        dict(state=query['state'][0], code='synthetic')),
                        generation=replacement['generation'])
                    current = client.request('workspace-status')
                    self.assertEqual(current['email'], 'replacement@example.test')
                    self.assertIn('gmail-inbox', current['granted_purposes'])
                    self.assertGreater(current['generation'], generation)
                    with self.assertRaises(CanvasControlFault):
                        client.request(operation, generation=generation, human_confirmed=True)
                    self.assertEqual(len(self.calls), after)
                    self.continue_read = None
                    result = client.request(operation, generation=replacement['generation'], human_confirmed=True)
                    self.assertEqual(result['rows'][0]['subject_header'], 'Fixture subject')
                    self.assertEqual(len(self.calls), after + 2)
                finally:
                    client.close()
                    service.close()

    def test_expired_inbox_sign_in_can_be_replaced_directly(self):
        generation = self.authorize()
        self.auth._clock = lambda now=self.auth._account.expires_at: now
        self.assertEqual(self.channel.request('inbox-status')['phase'], 'expired')
        self.google.identity = dict(self.google.identity, email='other-inbox@example.test')
        replacement = self.authorize()
        self.assertEqual(replacement, generation + 1)
        self.assertEqual(self.channel.request('inbox-status')['email'], 'other-inbox@example.test')
        with self.assertRaises(CanvasControlFault):
            self.channel.request('inbox-read-headers', generation=generation, human_confirmed=True)
        self.assertEqual(self.calls, [])

    def test_unauthorized_header_retires_session_and_publishes_no_preview(self):
        generation = self.authorize()
        self.detail_status = 401
        with self.assertRaises(CanvasControlFault):
            self.channel.request('inbox-read-headers', generation=generation, human_confirmed=True)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.channel.request('inbox-status')['generation'], generation+1)
        self.assertEqual(self.channel.request('inbox-status')['phase'], 'disconnected')

    def test_fractional_receipt_dates_sort_within_the_same_second(self):
        self.fractional_order = True
        generation = self.authorize()
        result = self.channel.request('inbox-read-headers', generation=generation, human_confirmed=True)
        self.assertEqual([row['message_id'] for row in result['rows']], ['fraction', 'header-fixture'])
        self.assertTrue(result['usable_complete'])

    def test_disconnect_during_inbox_read_discards_all_headers(self):
        generation = self.authorize()
        self.continue_read = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as tasks:
            pending = tasks.submit(self.channel.request, 'inbox-read-headers',
                                   generation=generation, human_confirmed=True)
            try:
                self.assertTrue(self.read_started.wait(2))
                disconnected = self.channel.request('inbox-disconnect', generation=generation, human_confirmed=True)
                self.assertEqual(disconnected['generation'], generation+1)
            finally:
                self.continue_read.set()
            with self.assertRaises(CanvasControlFault):
                pending.result(timeout=2)
        self.assertEqual(self.channel.request('inbox-status')['phase'], 'disconnected')

    def _choose_label(self, generation, review='b'*32):
        return self.channel.request('inbox-list-labels', generation=generation, review=review,
                                    human_confirmed=True)

    def test_selected_label_no_messages_before_approval_and_no_replay_or_inbox_fallback(self):
        generation = self.authorize()
        review = 'b'*32
        with self.assertRaises((CanvasControlFault, ValueError)):
            self.channel.request('inbox-list-labels', generation=generation, review=review, human_confirmed=False)
        self.assertEqual(self.calls, [])
        options = self._choose_label(generation,review)
        self.assertEqual(options['names'], ['Course work'])
        self.assertNotIn(self.label_id, repr(options))
        self.assertEqual(self.calls, [('GET',LABELS,None)])
        request = dict(generation=generation, review=review, ticket=options['ticket'], index=0, human_confirmed=True)
        for attempt in (dict(request,review='e'*32), dict(request,ticket='f'*32)):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('inbox-read-label', **attempt)
        self.assertEqual(len(self.calls),1)
        result = self.channel.request('inbox-read-label', **request)
        self.assertEqual((result['profile'],result['label_name']), ('gmail-label-header-preview-v1','Course work'))
        self.assertEqual(result['rows'][0]['subject_header'],'Fixture subject')
        self.assertEqual(self.calls,[('GET',LABELS,None),('GET',LABELS+'/'+self.label_id,None),
                                    ('GET',MESSAGES,None),('GET',MESSAGES+'/header-fixture',None),
                                    ('GET',LABELS+'/'+self.label_id,None)])
        self.assertEqual(self.queries[2]['labelIds'],[self.label_id])
        self.assertEqual(self.queries[3]['format'],['metadata'])
        self.assertNotIn('OMIT',repr(result))
        with self.assertRaises(CanvasControlFault):
            self.channel.request('inbox-read-label', **request)
        self.assertEqual(len(self.calls),5)

    def test_changed_or_deleted_label_refuses_before_message_list(self):
        generation = self.authorize()
        for case in ('renamed','removed'):
            with self.subTest(case=case):
                review = ('c' if case=='renamed' else 'd')*32
                options = self._choose_label(generation,review)
                self.label_name = 'Changed' if case=='renamed' else 'Course work'
                self.delete_label = case=='removed'
                with self.assertRaises(CanvasControlFault):
                    self.channel.request('inbox-read-label', generation=generation, review=review,
                        ticket=options['ticket'], index=0, human_confirmed=True)
                self.assertFalse(any(path == MESSAGES for _,path,_ in self.calls))

    def test_same_label_name_in_another_account_cannot_use_old_selection(self):
        generation = self.authorize()
        options = self._choose_label(generation)
        self.channel.request('inbox-disconnect',generation=generation,human_confirmed=True)
        self.google.identity.update(email='other@example.test',sub='other-subject')
        self.label_id = 'Label_other_school'
        second = self.authorize()
        current = self._choose_label(second,'d'*32)
        self.assertEqual(current['names'], options['names'])
        with self.assertRaises(CanvasControlFault):
            self.channel.request('inbox-read-label',generation=second,review='d'*32,ticket=options['ticket'],
                                 index=0,human_confirmed=True)
        self.assertEqual(len(self.calls),2)
        self.label_membership = False
        result = self.channel.request('inbox-read-label',generation=second,review='d'*32,ticket=current['ticket'],
                                      index=0,human_confirmed=True)
        self.assertEqual(result['rows'],[])
        self.assertEqual(result['omitted_count'],1)
        self.assertEqual(self.queries[3]['labelIds'],[self.label_id])

    def test_cancel_before_or_during_label_list_prevents_message_lookup(self):
        generation = self.authorize()
        self.channel.request('inbox-cancel-label',generation=generation,review='b'*32)
        with self.assertRaises(CanvasControlFault):
            self._choose_label(generation)
        self.assertEqual(self.calls,[])
        self.continue_label_list = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self._choose_label,generation,'c'*32)
            try:
                self.assertTrue(self.label_list_started.wait(2))
                self.channel.request('inbox-cancel-label',generation=generation,review='c'*32)
            finally:
                self.continue_label_list.set()
            with self.assertRaises(CanvasControlFault):
                pending.result(timeout=3)
        self.assertEqual(self.calls,[('GET',LABELS,None)])
        self.assertEqual(self.channel.request('inbox-status')['phase'],'connected')

    def test_canceled_label_review_rechecks_authority_before_http_request(self):
        generation = self.authorize()
        review = 'b'*32
        original = self.auth._connect

        def retire(host, *, timeout):
            connection = original(host, timeout=timeout)
            if host == HOST:
                self.channel.request('inbox-cancel-label', generation=generation, review=review)
            return connection

        self.auth._connect = retire
        with self.assertRaises(CanvasControlFault):
            self._choose_label(generation, review)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.channel.request('inbox-status')['phase'], 'connected')

    def test_cancel_during_selected_header_read_discards_data_and_keeps_account(self):
        generation = self.authorize()
        review = 'b'*32
        options = self._choose_label(generation,review)
        self.continue_read = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.channel.request,'inbox-read-label',generation=generation,review=review,
                                  ticket=options['ticket'],index=0,human_confirmed=True)
            try:
                self.assertTrue(self.read_started.wait(2))
                self.channel.request('inbox-cancel-label',generation=generation,review=review)
            finally:
                self.continue_read.set()
            with self.assertRaises(CanvasControlFault):
                pending.result(timeout=3)
        self.assertEqual(self.channel.request('inbox-status')['phase'],'connected')
        self.assertEqual([path for _,path,_ in self.calls],
                         [LABELS,LABELS+'/'+self.label_id,MESSAGES,MESSAGES+'/header-fixture'])

    def test_control_refuses_authorization_url_for_different_publisher(self):
        begin = self.channel.request('inbox-begin', generation=0, human_confirmed=True)
        begin['authorization_url'] = begin['authorization_url'].replace(
            'inbox-test.apps.googleusercontent.com', 'other-inbox.apps.googleusercontent.com')
        left, right = socket.socketpair()
        self.addCleanup(left.close)
        client = CanvasAuthControlClient(right, 'b'*32, None, gmail_only=True,
                                         inbox_client_id='inbox-test.apps.googleusercontent.com')
        self.addCleanup(client.close)
        cancel = threading.Event()
        with ThreadPoolExecutor(max_workers=1) as tasks:
            response = tasks.submit(client.request, 'inbox-begin', generation=0, human_confirmed=True, timeout=3)
            request = _control_receive(left, cancel, time.monotonic()+2)
            _control_send(left, cancel, dict(profile='canvas-auth-control-result-v2', epoch='b'*32,
                id=request['id'], ok=True, result=begin, reason=None))
            with self.assertRaises(CanvasControlFault):
                response.result(timeout=3)


class InboxReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='imperium-inbox-release-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.inbox = 'inbox-test.apps.googleusercontent.com'
        self.sender = 'sender-test.apps.googleusercontent.com'
        self.calendar = 'calendar-test.apps.googleusercontent.com'
        self.canvas = CanvasPublicClient('https://canvas.example.test', '42',
            'https://publisher.example.test/oauth/canvas', ('url:GET|/api/v1/courses',))

    def test_only_explicit_separate_publisher_is_packaged(self):
        release, config = self.root/'release', self.root/'config'
        with self.assertRaises(RuntimeFault):
            build_source_release(release, config, 'https://example.test',
                                 inbox_client_id=self.sender, gmail_client_id=self.sender)
        self.assertFalse(release.exists())
        record = build_source_release(release, config, 'https://example.test', inbox_client_id=self.inbox)
        self.assertIn('imperium/gmail_inbox.py', record['payload_sha256'])
        self.assertNotIn('imperium/google_calendar.py', record['payload_sha256'])
        self.check_owned_release(release, canvas=False)

    def test_combined_owned_release_keeps_provider_choices_independent(self):
        release, config = self.root/'release', self.root/'config'
        build_source_release(release, config, 'https://example.test', inbox_client_id=self.inbox,
                             gmail_client_id=self.sender, calendar_client_id=self.calendar, canvas_client=self.canvas)
        self.check_owned_release(release, canvas=True)

    def check_owned_release(self, release, *, canvas):
        digest = hashlib.sha256((release/'release.json').read_bytes()).hexdigest()
        runtime = OwnedRuntime(release, digest, self.root/'state')
        self.addCleanup(runtime.close)
        self.assertEqual(runtime.start()['phase'], 'running-reported')
        context = runtime.canvas_auth_context()
        owner = context['owner_generation']
        if canvas:
            self.assertEqual(context['publisher']['origin'], self.canvas.origin)
        number = 0

        def send(op, **fields):
            nonlocal number
            number += 1
            canvas_request(dict(profile='owned-canvas-auth-request-v1', id=number,
                                command='canvas-auth', owner_generation=owner, op=op, **fields))
            return runtime.canvas_auth_request(op, owner_generation=owner, **fields)

        self.assertEqual(send('inbox-status')['phase'], 'disconnected')
        other_phase = 'disconnected' if canvas else 'unconfigured'
        self.assertEqual(send('calendar-status')['phase'], other_phase)
        self.assertEqual(send('gmail-status')['phase'], other_phase)
        with self.assertRaises(ValueError):
            send('inbox-read-headers', generation=0)
        with self.assertRaises(RuntimeFault):
            send('inbox-read-headers', generation=0, human_confirmed=True)
        begin = send('inbox-begin', generation=0, human_confirmed=True)
        query = parse_qs(urlsplit(begin['authorization_url']).query)
        self.assertEqual(query['client_id'], [self.inbox])
        self.assertEqual(query['scope'][0].split()[-1], METADATA_SCOPE)
        self.assertNotIn('access_type', query)
        if canvas:
            sender = send('gmail-begin', generation=0, human_confirmed=True)
            sender_query = parse_qs(urlsplit(sender['authorization_url']).query)
            self.assertEqual(sender_query['client_id'], [self.sender])
            self.assertNotEqual(sender_query['state'], query['state'])
        def decline(query):
            callback = urlsplit(query['redirect_uri'][0])
            with closing(HTTPConnection(callback.hostname, callback.port, timeout=2)) as conn:
                conn.request('GET', callback.path+'?'+urlencode(dict(error='access_denied', state=query['state'][0])))
                response = conn.getresponse()
                self.assertEqual(response.status, 400)
                response.read()

        decline(query)
        inbox_status = send('inbox-status')
        self.assertEqual(inbox_status['phase'], 'consent-declined')
        self.assertEqual(send('gmail-status')['phase'], 'awaiting-consent' if canvas else other_phase)
        if canvas:
            calendar = send('calendar-begin', generation=0, human_confirmed=True)
            calendar_query = parse_qs(urlsplit(calendar['authorization_url']).query)
            self.assertEqual(calendar_query['client_id'], [self.calendar])
            self.assertEqual(calendar_query['scope'][0].split()[-1], OWNED_EVENT_SCOPE)
            self.assertNotEqual(calendar_query['state'], query['state'])
            self.assertEqual(send('inbox-status'), inbox_status)

            retry = send('inbox-begin', generation=inbox_status['generation'], human_confirmed=True)
            retry_query = parse_qs(urlsplit(retry['authorization_url']).query)
            self.assertNotEqual(retry_query['state'], query['state'])
            decline(calendar_query)
            self.assertEqual(send('calendar-status')['phase'], 'consent-declined')
            self.assertEqual(send('inbox-status')['phase'], 'awaiting-consent')
            self.assertEqual(send('gmail-status')['phase'], 'awaiting-consent')
        runtime.stop()
        self.assertEqual(runtime.start()['phase'], 'running-reported')
        with self.assertRaises(RuntimeFault):
            send('inbox-status')
        current = runtime.canvas_auth_context()['owner_generation']
        self.assertEqual(runtime.canvas_auth_request('inbox-status', owner_generation=current)['phase'], 'disconnected')
