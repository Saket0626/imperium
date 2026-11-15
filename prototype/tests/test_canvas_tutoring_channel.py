"""Private channel tutoring dispatch with synthetic provider data."""
import json
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from imperium.broker import Broker, database
from imperium.canvas_connection_setup import CanvasPublicAuthorization, CanvasPublicClient
from imperium.canvas_read import CanvasReadClient
from imperium.local_model import FixtureCompletion
from imperium.native_web import CanvasAuthControlClient, CanvasAuthControlService, CanvasControlFault
from tools.runtime_control import canvas_request

SCOPE = 'url:GET|/api/v1/courses/:course_id/assignments/:id'


class TutoringChannelTests(unittest.TestCase):
    gmail_factory = None
    scopes = (SCOPE, 'url:GET|/api/v1/courses', 'url:GET|/api/v1/courses/:id',
              'url:GET|/api/v1/courses/:course_id/enrollments', 'url:GET|/api/v1/courses/:course_id/users',
              'url:GET|/api/v1/calendar_events')

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.broker = Broker(folder.name)
        self.publisher = CanvasPublicClient('https://school.example.test', '42',
                                           'https://publisher.example.test/canvas/oauth', self.scopes)
        raw = json.dumps(dict(access_token='TEST_ACCESS', refresh_token='TEST_REFRESH',
                              token_type='Bearer', expires_in=60, user={'id':42})).encode()
        left, right = socket.socketpair()
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        self.model_state = 'ready'
        self.model_calls = []
        test = self
        class LocalFixture:
            def status(self):
                return {'state': test.model_state}
            def complete(self, prompt, **kwargs):
                test.model_calls.append((prompt, kwargs))
                return FixtureCompletion(json.dumps(dict(answer='Show your reasoning.',
                                                         evidence_ids=['u0'], limit_ids=[])), 0.1)
        self.runtime = LocalFixture()
        self.service = CanvasAuthControlService(left, 'a'*32, self.publisher, broker=self.broker, runtime=self.runtime,
            _auth_factory=lambda p: CanvasPublicAuthorization(p, lambda *args, **kwargs: raw),
            workspace_authorization=getattr(self, 'workspace_authorization', None),
            gmail_client_id='test-client.apps.googleusercontent.com' if self.gmail_factory else None,
            _gmail_factory=self.gmail_factory, gmail_protected_lease=getattr(self, 'gmail_protected_lease', None))
        self.addCleanup(self.service.close)
        self.channel = CanvasAuthControlClient(right, 'a'*32, self.publisher)
        self.addCleanup(self.channel.close)
        started = self.channel.request('begin', generation=0, human_confirmed=True)
        state = parse_qs(urlsplit(started['authorization_url']).query)['state'][0]
        connected = self.channel.request('callback', callback_url=self.publisher.callback+'?'+
                                         urlencode(dict(state=state, code='synthetic')))
        self.fields = dict(course_id='82', assignment_id='11', generation=connected['generation'],
                           connection_id=connected['connection_id'], user_id='42', ticket='b'*32,
                           confirm_local_tutoring=True, confirm_admission_record=True)
        self.reads = []

    def transport(self, origin, path, token, timeout):
        self.reads.append((origin, path))
        body = dict(id=11, course_id=82, name='Homework', description='<p>Explain your reasoning.</p>')
        return 200, 'application/json', None, json.dumps(body).encode()

    def client(self, transport):
        return patch('imperium.canvas_read.CanvasReadClient',
                     side_effect=lambda *a, **kw: CanvasReadClient(*a, _transport=transport))

    def test_single_course_discovery_preserves_supported_date_claims(self):
        fields = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id', 'ticket')}
        fields.update(confirm_instructor_discovery=True, course_clue='ACCT')
        path = '/api/v1/courses?enrollment_type=student&per_page=100'
        rows = [
            dict(id=82, name='Accounting', course_code='ACCT 2301',
                 start_at='2030-01-14T09:00:00-06:00', end_at='2030-05-18T09:00:00-05:00',
                 workflow_state='available'),
            dict(id=83, name='Advanced Accounting', course_code='ACCT 3311',
                 start_at='2030-09-02T15:00:00Z', end_at='2030-05-18T15:00:00Z'),
        ]

        def transport(origin, actual_path, token, timeout):
            self.reads.append(actual_path)
            return 200, 'application/json', None, json.dumps(rows).encode()

        with self.client(transport):
            courses = self.channel.request('discover-courses', **fields)

        self.assertEqual(self.reads, [path])
        self.assertFalse(courses['coverage_complete'])
        self.assertEqual(courses['matches'], [
            dict(course_id='82', code='ACCT 2301', name='Accounting',
                 course_dates=dict(start='2030-01-14T15:00:00Z', end='2030-05-18T14:00:00Z')),
            dict(course_id='83', code='ACCT 3311', name='Advanced Accounting'),
        ])

    def test_course_wire_limit_keeps_duplicate_date_evidence_before_optional_unique_dates(self):
        fields = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id', 'ticket')}
        fields.update(confirm_instructor_discovery=True, course_clue='ACCT')
        rows = [dict(id=index+82, name='業'*45+str(max(1,index)), course_code='ACCT 2301',
                     start_at='2030-01-14T15:00:00Z', end_at='2030-05-18T14:00:00Z')
                for index in range(20)]

        with self.client(lambda *args: (200, 'application/json', None, json.dumps(rows).encode())):
            courses = self.channel.request('discover-courses', **fields)

        self.assertEqual([row['course_id'] for row in courses['matches']], [str(row['id']) for row in rows])
        self.assertEqual([row['course_id'] for row in courses['matches'] if 'course_dates' in row], ['82','83'])

    def test_discovery_returns_only_correlated_course_and_contact_candidates(self):
        fields = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id', 'ticket')}
        fields['confirm_instructor_discovery'] = True
        course_fields = dict(fields, course_clue='ACCT')
        canvas_request(dict(profile='owned-canvas-auth-request-v1', command='canvas-auth',
                            id=1, owner_generation=0, op='discover-courses', **course_fields))

        def transport(origin, path, token, timeout):
            self.reads.append(path)
            if path == '/api/v1/courses?enrollment_type=student&per_page=100':
                body = [dict(id=82, name='Accounting', course_code='ACCT 2301')]
            elif path == '/api/v1/courses/82':
                body = dict(id=82, name='Accounting')
            elif path == '/api/v1/courses/82/enrollments?type%5B%5D=StudentEnrollment&state%5B%5D=active&user_id=42&per_page=100':
                body = [dict(id=2, course_id=82, user_id=42, type='StudentEnrollment',
                             enrollment_state='active', course_section_id=3, grades={'ignored': 'CANARY'})]
            elif path == '/api/v1/courses/82/enrollments?type%5B%5D=TeacherEnrollment&per_page=100':
                body = [dict(id=1, course_id=82, user_id=8, type='TeacherEnrollment', course_section_id=3)]
            elif path == '/api/v1/courses/82/users?enrollment_type%5B%5D=teacher&per_page=100':
                body = [dict(id=8, name='Instructor', email='a@example.test')]
            else:
                self.assertEqual(path, '/api/v1/courses/82?include%5B%5D=syllabus_body')
                body = dict(id=82, syllabus_body='<p>Professor: a@example.test</p>',
                            time_zone='America/Chicago')
            return 200, 'application/json', None, json.dumps(body).encode()

        with self.client(transport):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('discover-courses', **dict(course_fields, confirm_instructor_discovery=False))
            with self.assertRaises(CanvasControlFault):
                self.channel.request('discover-courses', **dict(course_fields, user_id='43', ticket='e'*32))
            self.assertEqual(self.reads, [])
            courses = self.channel.request('discover-courses', **course_fields)
            syllabus = self.channel.request('discover-syllabus', **dict(fields, course_id='82', ticket='c'*32))
            self.assertEqual(len(self.reads), 2)
            reviewed = self.channel.request('discover-syllabus', **dict(
                fields, course_id='82', ticket='d'*32, confirm_teacher_records=True))

        self.assertFalse(courses['coverage_complete'])
        self.assertEqual(courses['matches'], [dict(course_id='82', code='ACCT 2301', name='Accounting')])
        self.assertEqual(syllabus['contacts'], [dict(address='a@example.test', line=1, excerpt='Professor: a@example.test')])
        self.assertEqual(syllabus['course_time_zone'], 'America/Chicago')
        self.assertNotIn('text', syllabus)
        self.assertNotIn('connection_id', syllabus)
        self.assertEqual(len(self.reads), 7)
        self.assertNotIn('teachers', syllabus)
        self.assertEqual(reviewed['student_sections'], ['3'])
        self.assertNotIn('CANARY', repr(reviewed))
        self.assertEqual(reviewed['teachers'], [dict(name='Instructor', section_id='3', address='a@example.test')])

    def test_missing_syllabus_uses_only_explicitly_approved_roster_fallback(self):
        source = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        rows = {
            '/api/v1/courses/82?include%5B%5D=syllabus_body': dict(id=82, time_zone='America/Chicago'),
            '/api/v1/courses/82': dict(id=82, name='Accounting'),
            '/api/v1/courses/82/enrollments?type%5B%5D=StudentEnrollment&state%5B%5D=active&user_id=42&per_page=100': [
                dict(id=1, course_id=82, user_id=42, type='StudentEnrollment',
                     enrollment_state='active', course_section_id=3)],
            '/api/v1/courses/82/enrollments?type%5B%5D=TeacherEnrollment&per_page=100': [
                dict(id=2, course_id=82, user_id=8, type='TeacherEnrollment', course_section_id=3)],
            '/api/v1/courses/82/users?enrollment_type%5B%5D=teacher&per_page=100': [
                dict(id=8, name='Instructor', email='a@example.test')],
        }

        def transport(origin, path, token, timeout):
            self.reads.append(path)
            return 200, 'application/json', None, json.dumps(rows[path]).encode()

        with self.client(transport):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('discover-syllabus', **source, course_id='82', ticket='b'*32,
                                     confirm_instructor_discovery=True)
            self.assertEqual(self.reads, [next(iter(rows))])
            result = self.channel.request('discover-syllabus', **source, course_id='82', ticket='c'*32,
                confirm_instructor_discovery=True, confirm_teacher_records=True)
        self.assertEqual(set(self.reads[1:]), set(rows))
        self.assertTrue(result['syllabus_unavailable'])
        self.assertEqual(result['contacts'], [])
        self.assertEqual(result['course_time_zone'], 'America/Chicago')
        self.assertEqual(result['student_sections'], ['3'])
        self.assertEqual(result['teachers'][0]['address'], 'a@example.test')

    def test_private_calendar_read_exposes_only_explicit_course_day_evidence(self):
        from imperium.canvas_read import _path

        day = '2030-03-10'
        zone = 'America/Chicago'
        fields = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id', 'ticket')}
        fields.update(course_id='82', day=day, course_time_zone=zone, section_id='3', confirm_class_date=True)
        canvas_request(dict(profile='owned-canvas-auth-request-v1', command='canvas-auth',
                            id=1, owner_generation=0, op='discover-calendar', **fields))
        path = _path('course-calendar', '82', calendar_day=day, course_time_zone=zone)
        self.assertIn('start_date=2030-03-10T06:00:00Z&end_date=2030-03-11T04:59:59Z', path)
        from imperium.canvas_read_process import _request
        self.assertEqual(_request(self.publisher.origin, path, 'TEST_ACCESS', 1)['path'], path)
        with self.assertRaises(ValueError):
            _request(self.publisher.origin, path.replace('04:59:59Z', '12:59:59Z'), 'TEST_ACCESS', 1)

        def transport(origin, request_path, token, timeout):
            self.reads.append(request_path)
            self.assertEqual(request_path, path)
            row = dict(id=1, context_code='course_82', workflow_state='active', hidden=False,
                       all_day=False, title='Course meeting', start_at='2030-03-11T04:30:00.125Z',
                       end_at='2030-03-11T05:30:00Z', description='PRIVATE_CANARY')
            body = [row, dict(row, id=2, context_code='course_section_3', effective_context_code='course_82',
                              parent_event_id=10), dict(row, id=3, context_code='course_section_4',
                              effective_context_code='course_82', parent_event_id=10),
                    dict(row, id=4, context_code='course_section_3', effective_context_code='course_83')]
            return 200, 'application/json', None, json.dumps(body).encode()

        with self.client(transport):
            with self.assertRaises(CanvasControlFault):
                self.channel.request('discover-calendar', **dict(fields, confirm_class_date=False))
            self.assertEqual(self.reads, [])
            result = self.channel.request('discover-calendar', **fields)
        self.assertEqual(self.reads, [path])
        self.assertEqual((result['course_id'], result['day'], result['coverage_complete']), ('82', day, False))
        self.assertEqual(result['course_time_zone'], zone)
        self.assertEqual(result['section_id'], '3')
        self.assertEqual([event['event_id'] for event in result['candidates']], ['1', '2'])
        self.assertEqual(result['omitted_count'], 2)
        self.assertEqual(result['candidates'][0]['title'], 'Course meeting')
        self.assertNotIn('PRIVATE_CANARY', repr(result))
        self.assertNotIn('acquisition', result)

    def test_calendar_can_follow_a_delivered_syllabus_reply_before_worker_exit(self):
        source = {key: self.fields[key] for key in ('generation', 'connection_id', 'user_id')}
        held = threading.Event()
        original_reply = self.service._reply

        def reply(request, result=None, reason=None):
            original_reply(request, result, reason)
            if request['op'] == 'discover-syllabus':
                held.wait(3)

        def transport(origin, path, token, timeout):
            body = dict(id=82, syllabus_body='<p>Professor: a@example.test</p>') if 'syllabus_body' in path else []
            return 200, 'application/json', None, json.dumps(body).encode()

        with patch.object(self.service, '_reply', side_effect=reply), self.client(transport):
            try:
                self.channel.request('discover-syllabus', **source, course_id='82', ticket='b'*32,
                                     confirm_instructor_discovery=True)
                result = self.channel.request('discover-calendar', **source, course_id='82',
                    day='2030-02-06', ticket='c'*32, confirm_class_date=True)
                self.assertEqual(result['candidates'], [])
            finally:
                held.set()

    def test_exact_private_request_returns_cited_text_only(self):
        canvas_request(dict(profile='owned-canvas-auth-request-v1', command='canvas-auth',
                            id=1, owner_generation=0, op='tutor', **self.fields))
        with self.client(self.transport):
            result = self.channel.request('tutor', **self.fields)
        self.assertEqual(result['text'], 'Explain your reasoning.')
        self.assertEqual(result['locator'], '/description')
        self.assertNotIn('planning_claims', result)
        self.assertEqual(self.reads, [(self.publisher.origin, '/api/v1/courses/82/assignments/11')])
        self.assertNotIn('TEST_', repr(result))
        self.assertNotIn('user_id', result)
        self.assertEqual(self.model_calls, [])
        with database(self.broker.task_path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM sources').fetchone()[0], 0)

    def test_planning_preview_requires_its_own_consent_and_keeps_content_ephemeral(self):
        fields = dict(self.fields, confirm_planning_preview=True)
        del fields['confirm_local_tutoring']
        with self.client(self.transport):
            for bad in (dict(fields, confirm_local_tutoring=True),
                        dict(fields, confirm_local_model=True),
                        dict(fields, confirm_admission_record=False),
                        dict(fields, confirm_planning_preview=False),
                        dict(fields, user_id='43')):
                with self.subTest(bad=bad), self.assertRaises(CanvasControlFault):
                    self.channel.request('tutor', **bad)
            self.assertEqual(self.reads, [])
        cases = [({}, 'missing', None), ({'due_at': None}, 'null', None),
                 ({'due_at': '2030-12-03T14:30:00-00:00'}, 'value', '2030-12-03T14:30:00-00:00')]
        for index, (date_field, state, due) in enumerate(cases):
            def transport(origin, path, token, timeout):
                self.reads.append((origin, path))
                body = dict(id=11, course_id=82, name='TITLE_CANARY',
                            description='<p>BODY_CANARY</p>', **date_field)
                return 200, 'application/json', None, json.dumps(body).encode()
            request = dict(fields, ticket=str(index + 1) * 32)
            with self.client(transport):
                result = self.channel.request('tutor', **request)
                with self.assertRaises(CanvasControlFault):
                    self.channel.request('tutor', **request)
            self.assertEqual(result['planning_claims'], dict(title='TITLE_CANARY', due_state=state, due_at=due))
            self.assertEqual(result['text'], 'BODY_CANARY')
        self.assertEqual(self.reads, [(self.publisher.origin, '/api/v1/courses/82/assignments/11')] * 3)
        self.assertEqual(self.model_calls, [])
        with database(self.broker.task_path) as db:
            rows = db.execute('SELECT requests FROM canvas_api_permits').fetchall()
            self.assertEqual(len(rows), 3)
            for row in rows:
                self.assertEqual(json.loads(row[0])['planning_preview'], 'this-chat')
                for value in ('TITLE_CANARY', 'BODY_CANARY', '2030-12-03'):
                    self.assertNotIn(value, row[0])
            self.assertEqual(db.execute('SELECT count(*) FROM sources').fetchone()[0], 0)

    def test_refused_confirmation_or_principal_never_dispatches(self):
        with self.client(self.transport):
            for extra in (dict(confirm_local_tutoring=False), dict(confirm_admission_record=False),
                          dict(user_id='43'), dict(connection_id='d'*32), dict(generation=0)):
                with self.subTest(extra=extra), self.assertRaises(CanvasControlFault):
                    self.channel.request('tutor', **dict(self.fields, **extra))
        self.assertEqual(self.reads, [])
        self.assertEqual(self.channel.request('status')['phase'], 'connected')

    def test_cancel_before_dispatch_or_repeat_ticket_cannot_start_read(self):
        with self.client(self.transport):
            self.channel.request('tutor-cancel', generation=1, ticket='b'*32)
            with self.assertRaises(CanvasControlFault):
                self.channel.request('tutor', **self.fields)
            allowed = dict(self.fields, ticket='d'*32)
            self.channel.request('tutor', **allowed)
            with self.assertRaises(CanvasControlFault):
                self.channel.request('tutor', **allowed)
        self.assertEqual(len(self.reads), 1)

    def test_explanation_requires_own_approval_and_returns_exact_unit_ids(self):
        with self.client(self.transport):
            result = self.channel.request('tutor', **dict(self.fields, confirm_local_model=True))
        self.assertEqual(result['explanation'], dict(answer='Show your reasoning.',
                                                     evidence_ids=['u0'], limit_ids=[]))
        self.assertEqual(result['text'], 'Explain your reasoning.')
        self.assertEqual(len(self.model_calls), 1)
        prompt, budgets = self.model_calls[0]
        self.assertIn('Explain your reasoning.', prompt)
        self.assertNotIn('TEST_ACCESS', prompt)
        self.assertEqual(budgets, {'max_tokens':384, 'timeout_seconds':22})
        with database(self.broker.task_path) as db:
            raw = db.execute('SELECT requests FROM canvas_api_permits').fetchone()[0]
            self.assertEqual(json.loads(raw)['local_model'], 'this-mac-loopback')
            self.assertNotIn('reasoning', raw)

    def test_question_prompt_and_citations_stay_within_the_approved_source(self):
        import hashlib

        def payload(description):
            return json.dumps(dict(id=11,course_id=82,name='Homework',description=description)).encode()

        selected = payload('<p>OTHER BEFORE</p><h3>Question 11: Compare the entries.</h3>'
                           '<p>Use one reason.</p><h3>Question 12: OTHER AFTER</h3>')
        raw = selected

        def transport(origin, path, token, timeout):
            self.reads.append(path)
            return 200, 'application/json', None, raw

        exact = dict(self.fields, confirm_local_model=True, question_number='11',
                     expected_resource_sha256=hashlib.sha256(selected).hexdigest())
        with self.client(transport):
            result = self.channel.request('tutor', **exact)
            self.assertEqual(result['question_number'], '11')
            self.assertEqual(result['explanation']['evidence_ids'], ['u1'])
            prompt = self.model_calls[0][0]
            self.assertIn('Use one reason.', prompt)
            self.assertNotIn('OTHER', prompt)
            with self.assertRaises(CanvasControlFault):
                self.channel.request('tutor', **dict(exact,ticket='c'*32,
                    expected_resource_sha256='a'*64))
            for ticket, description in (('d','<p>Question 11.1: Different label.</p>'),
                                        ('e','<p>Question 11: First</p><p>11) Second</p>')):
                raw = payload(description)
                with self.assertRaises(CanvasControlFault):
                    self.channel.request('tutor', **dict(exact,ticket=ticket*32,
                        expected_resource_sha256=hashlib.sha256(raw).hexdigest()))
            raw = selected
            manual = dict(exact)
            manual.pop('question_number')
            result = self.channel.request('tutor', **dict(manual,ticket='f'*32,source_lines=[3,3]))
            self.assertEqual(result['source_lines'],[3,3])
            self.assertEqual(result['explanation']['evidence_ids'],['u2'])
            self.assertIn('Use one reason.',self.model_calls[-1][0])
            self.assertNotIn('Compare',self.model_calls[-1][0])
            with self.assertRaises(CanvasControlFault):
                self.channel.request('tutor', **dict(manual,ticket='1'*32,source_lines=[4,8]))
        self.assertEqual(len(self.reads), 6)
        self.assertEqual(len(self.model_calls), 2)
        with database(self.broker.task_path) as db:
            records = [json.loads(row[0]) for row in db.execute('SELECT requests FROM canvas_api_permits')]
        self.assertEqual(len(records), 6)
        self.assertEqual(sum(row.get('question_number')=='11' for row in records),4)
        self.assertEqual(sum(row.get('source_lines')==[3,3] for row in records),1)
        self.assertTrue(all('expected_resource_sha256' not in row and 'Compare' not in repr(row) for row in records))

    def test_unready_model_stops_before_read_and_no_fallback(self):
        self.model_state = 'stopped'
        with self.client(self.transport), self.assertRaises(CanvasControlFault):
            self.channel.request('tutor', **dict(self.fields, confirm_local_model=True))
        self.assertEqual(self.reads, [])
        self.assertEqual(self.model_calls, [])

    def test_unmatched_citation_refuses_model_output(self):
        self.runtime.complete = lambda *args, **kwargs: FixtureCompletion(
            json.dumps(dict(answer='Unsupported claim.', evidence_ids=['u9'], limit_ids=[])), 0.1)
        with self.client(self.transport), self.assertRaises(CanvasControlFault):
            self.channel.request('tutor', **dict(self.fields, confirm_local_model=True))

    def test_revoked_model_result_is_discarded(self):
        original = self.runtime.complete
        def complete(*args, **kwargs):
            with database(self.broker.task_path) as db:
                grant = db.execute('SELECT grant_id FROM canvas_api_permits').fetchone()[0]
            self.broker.revoke(grant)
            return original(*args, **kwargs)
        self.runtime.complete = complete
        with self.client(self.transport), self.assertRaises(CanvasControlFault):
            self.channel.request('tutor', **dict(self.fields, confirm_local_model=True))
        self.assertEqual(len(self.model_calls), 1)
        self.assertEqual(self.channel.request('status')['phase'], 'connected')

    def test_cancel_is_bound_to_ticket_and_discards_inflight_text(self):
        entered, release = threading.Event(), threading.Event()
        outcomes = []

        def blocked(*args):
            entered.set()
            if not release.wait(3):
                raise TimeoutError()
            return self.transport(*args)

        def read():
            try:
                outcomes.append(self.channel.request('tutor', **self.fields))
            except CanvasControlFault as error:
                outcomes.append(str(error))

        with self.client(blocked):
            worker = threading.Thread(target=read)
            worker.start()
            try:
                self.assertTrue(entered.wait(2))
                self.channel.request('tutor-cancel', generation=1, ticket='c'*32)
                self.assertFalse(self.service._tutor_pending[2].is_set())
                self.channel.request('tutor-cancel', generation=1, ticket='b'*32)
                self.assertTrue(self.service._tutor_pending[2].is_set())
            finally:
                release.set()
                worker.join(4)
        self.assertEqual(outcomes, ['auth-control-operation-refused'])
        self.assertEqual(self.channel.request('status')['phase'], 'connected')

    def test_retention_uses_exact_approved_preview_and_recovers_receipt_without_provider(self):
        preview = dict(self.fields, confirm_planning_preview=True)
        del preview['confirm_local_tutoring']
        keys = ('generation','connection_id','user_id','ticket','course_id','assignment_id')
        with self.client(self.transport):
            shown = self.channel.request('tutor', **preview)
            exact = {key: preview[key] for key in keys}
            exact['resource_sha256'] = shown['resource_sha256']
            native = dict(profile='owned-canvas-auth-request-v1', id=1, command='canvas-auth',
                          owner_generation=0, op='assignment-retention-confirm', confirm_retention=True, **exact)
            canvas_request(native)
            with self.assertRaises(ValueError):
                canvas_request(dict(native, title='untrusted-renderer-value'))
            with self.assertRaises(CanvasControlFault):
                self.channel.request('assignment-retention-receipt', **exact)
            for wrong in (dict(exact, resource_sha256='1' * 64), dict(exact, ticket='f' * 32),
                          dict(exact, user_id='43'), dict(exact, assignment_id='12')):
                with self.subTest(wrong=wrong), self.assertRaises(CanvasControlFault):
                    self.channel.request('assignment-retention-confirm', confirm_retention=True, **wrong)
            with self.assertRaises(CanvasControlFault):
                self.channel.request('assignment-retention-confirm', confirm_retention=False, **exact)
            self.assertEqual(len(self.reads), 1)
            saved = self.channel.request('assignment-retention-confirm', confirm_retention=True, **exact)
            self.assertEqual(saved['profile'], 'canvas-assignment-retained-v1')
            self.assertNotIn('Homework', repr(saved))
            self.assertEqual(self.channel.request('assignment-retention-receipt', **exact), saved)
            with self.assertRaises(CanvasControlFault):
                self.channel.request('assignment-retention-confirm', confirm_retention=True, **exact)
        self.assertEqual(len(self.reads), 2)
        self.assertEqual(self.model_calls, [])

    def test_saved_assignment_list_withholds_rows_if_account_disconnects_after_read(self):
        preview = dict(self.fields, confirm_planning_preview=True)
        del preview['confirm_local_tutoring']
        scope = {key: preview[key] for key in ('generation','connection_id','user_id','course_id','assignment_id')}
        with self.client(self.transport):
            shown = self.channel.request('tutor', **preview)
            self.channel.request('assignment-retention-confirm', confirm_retention=True,
                                 ticket=preview['ticket'], resource_sha256=shown['resource_sha256'], **scope)
        fresh = self.channel.request('assignment-local-list', offset=0, **scope)
        self.assertEqual([row['title'] for row in fresh['items']], ['Homework'])
        store = self.service._assignment_store
        original = store.list_retained

        def read_then_disconnect(**fields):
            result = original(**fields)
            self.assertEqual(len(result['items']), 1)
            self.service._auth.disconnect(expected_generation=scope['generation'])
            return result

        with patch.object(store, 'list_retained', side_effect=read_then_disconnect):
            with self.assertRaisesRegex(CanvasControlFault, 'auth-control-operation-refused'):
                self.channel.request('assignment-local-list', offset=0, **scope)
        self.assertEqual(self.channel.request('status')['phase'], 'disconnected')
        self.assertEqual(len(self.reads), 2)
        self.assertEqual(self.model_calls, [])

    def test_retention_cancel_during_provider_read_retires_authority_before_store_commit(self):
        preview = dict(self.fields, confirm_planning_preview=True)
        del preview['confirm_local_tutoring']
        entered, release = threading.Event(), threading.Event()
        outcome = []

        def transport(*args):
            if self.reads:
                entered.set()
                if not release.wait(4):
                    raise TimeoutError()
            return self.transport(*args)

        def confirm(exact):
            try:
                outcome.append(self.channel.request('assignment-retention-confirm', confirm_retention=True, **exact))
            except CanvasControlFault as error:
                outcome.append(str(error))

        with self.client(transport):
            shown = self.channel.request('tutor', **preview)
            exact = {key: preview[key] for key in ('generation','connection_id','user_id','ticket','course_id','assignment_id')}
            exact['resource_sha256'] = shown['resource_sha256']
            worker = threading.Thread(target=confirm, args=(exact,))
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                self.channel.request('tutor-cancel', generation=preview['generation'], ticket=preview['ticket'])
            finally:
                release.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(outcome, ['auth-control-operation-refused'])
            with self.assertRaises(CanvasControlFault):
                self.channel.request('assignment-retention-receipt', **exact)
        with database(self.broker.task_path) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='canvas_assignment_retention'").fetchone())
