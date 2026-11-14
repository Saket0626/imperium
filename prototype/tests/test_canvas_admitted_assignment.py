"""Synthetic service-side admissions. No provider or native account session."""
import json
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from imperium.canvas_connection_setup import CanvasAuthFault, CanvasPublicAuthorization, CanvasPublicClient
from imperium.canvas_read_process import _request

ORIGIN = 'https://school.example.test'
CALLBACK = 'https://publisher.example.test/oauth/canvas'
SCOPE = 'url:GET|/api/v1/courses/:course_id/assignments/:id'
PATH = '/api/v1/courses/82/assignments/11'


class AdmittedAssignmentTests(unittest.TestCase):
    def setUp(self):
        token = json.dumps(dict(access_token='ACCESS_CANARY', refresh_token='REFRESH_CANARY',
                                token_type='Bearer', expires_in=60, user={'id': 42})).encode()
        self.auth = CanvasPublicAuthorization(CanvasPublicClient(ORIGIN, '1234', CALLBACK, (SCOPE,)),
                                              lambda *args, **kwargs: token)
        self.addCleanup(self.auth.close)
        start = self.auth.begin(expected_generation=0, human_confirmed=True)
        state = parse_qs(urlsplit(start['authorization_url']).query)['state'][0]
        connected = self.auth.complete(CALLBACK+'?'+urlencode(dict(state=state, code='synthetic')))
        self.binding = {key: connected[key] for key in ('connection_id', 'generation', 'user_id')}
        self.calls = []
        self.permitted = True
        self.response_id = 11

    def admitted(self, *fields):
        self.assertEqual(fields, (ORIGIN, '42', self.binding['connection_id'], 1, SCOPE, PATH, 'local-tutoring'))
        return self.permitted

    def transport(self, origin, path, token, timeout):
        self.assertEqual((origin, path, token), (ORIGIN, PATH, 'ACCESS_CANARY'))
        self.calls.append(path)
        body = json.dumps(dict(id=self.response_id, course_id=82, name='Homework',
                               description='<p>Show your work.</p>')).encode()
        return 200, 'application/json', None, body

    def read(self, transport=None, **overrides):
        return self.auth.read_assignment_instructions(82, 11, admitted=self.admitted,
                   _transport=transport or self.transport, **dict(self.binding, **overrides))

    def test_exact_route_is_validated_by_worker_and_text_contains_no_tokens(self):
        self.assertEqual(_request(ORIGIN, PATH, 'ACCESS_CANARY', 1)['path'], PATH)
        for suffix in ('/submissions', '?include[]=submission', '/', '#fragment'):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                _request(ORIGIN, PATH+suffix, 'ACCESS_CANARY', 1)
        result = self.read()
        self.assertEqual(result['text'], 'Show your work.')
        self.assertEqual(result['acquisition']['user_id'], '42')
        self.assertEqual(result['acquisition']['request_path'], PATH)
        self.assertNotIn('CANARY', repr(result))
        self.assertEqual(self.calls, [PATH])
        self.assertFalse(self.auth.snapshot()['processing'])

    def test_denial_and_mismatched_principal_or_connection_do_not_dispatch(self):
        for changed in ({'user_id':'43'}, {'connection_id':'other'}, {'generation':0}):
            with self.subTest(changed=changed), self.assertRaises(CanvasAuthFault):
                self.read(**changed)
        self.permitted = False
        with self.assertRaises(CanvasAuthFault):
            self.read()
        self.assertEqual(self.calls, [])

    def test_mismatched_assignment_refuses_response_and_releases_read_slot(self):
        self.response_id = 12
        with self.assertRaises(CanvasAuthFault):
            self.read()
        self.response_id = 11
        self.assertEqual(self.read()['assignment_id'], '11')

    def test_rate_limited_read_preserves_connection_for_separately_admitted_read(self):
        def limited(origin, path, token, timeout):
            self.assertEqual((origin, path, token), (ORIGIN, PATH, 'ACCESS_CANARY'))
            self.calls.append(path)
            return 429, 'application/json', None, b'PROVIDER_ERROR_CANARY'

        with self.assertRaisesRegex(CanvasAuthFault, '^canvas-assignment-read-unavailable$') as failure:
            self.read(limited)
        self.assertIsNone(failure.exception.__context__)
        self.assertEqual(self.calls, [PATH])
        status = self.auth.snapshot()
        self.assertEqual(status['phase'], 'connected')
        self.assertEqual(status['connection_id'], self.binding['connection_id'])
        self.assertFalse(status['processing'])
        self.assertEqual(self.read()['assignment_id'], '11')
        self.assertEqual(self.calls, [PATH, PATH])

    def test_revocation_or_disconnect_during_transport_discards_content(self):
        def revoke(*args):
            self.permitted = False
            return self.transport(*args)
        with self.assertRaises(CanvasAuthFault):
            self.read(revoke)
        self.permitted = True
        def disconnect(*args):
            self.auth.disconnect(expected_generation=1)
            return self.transport(*args)
        with self.assertRaises(CanvasAuthFault):
            self.read(disconnect)
        self.assertEqual(self.auth.snapshot()['phase'], 'disconnected')


class AdmittedInstructorDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.scopes = ('url:GET|/api/v1/courses', 'url:GET|/api/v1/courses/:id',
                       'url:GET|/api/v1/courses/:course_id/enrollments',
                       'url:GET|/api/v1/courses/:course_id/users',
                       'url:GET|/api/v1/calendar_events')
        token = json.dumps(dict(access_token='ACCESS_CANARY', refresh_token='REFRESH_CANARY',
                                token_type='Bearer', expires_in=60, user={'id': 42})).encode()
        self.auth = CanvasPublicAuthorization(CanvasPublicClient(ORIGIN, '1234', CALLBACK, self.scopes),
                                              lambda *args, **kwargs: token)
        self.addCleanup(self.auth.close)
        start = self.auth.begin(expected_generation=0, human_confirmed=True)
        state = parse_qs(urlsplit(start['authorization_url']).query)['state'][0]
        connected = self.auth.complete(CALLBACK+'?'+urlencode(dict(state=state, code='synthetic')))
        self.binding = {key: connected[key] for key in ('connection_id', 'generation', 'user_id')}
        self.courses = '/api/v1/courses?enrollment_type=student&per_page=100'
        self.syllabus = '/api/v1/courses/82?include%5B%5D=syllabus_body'
        self.paths = dict(zip((self.courses, self.syllabus), self.scopes))

    def admitted(self, origin, user, connection, generation, scope, path, purpose):
        self.assertEqual((origin, user, connection, generation, purpose),
                         (ORIGIN, '42', self.binding['connection_id'], 1, 'local-instructor-discovery'))
        return self.paths.get(path) == scope

    def test_one_page_then_exact_course_syllabus_retains_citations(self):
        def transport(origin, path, token, timeout):
            self.assertEqual((origin, token), (ORIGIN, 'ACCESS_CANARY'))
            if path == self.courses:
                payload = [dict(id=82, name='Accounting', course_code='ACCT 2301'),
                           dict(id=83, name='Accounting', course_code='ACCT2302'),
                           dict(id=84, name='Accountingish', course_code='ACCTG 2301'),
                           dict(id=85, name='Intermediate Accounting', course_code='BUS 3400')]
            else:
                self.assertEqual(path, self.syllabus)
                payload = dict(id=82, syllabus_body='<p>Professor: a@example.test</p>')
            return 200, 'application/json', None, json.dumps(payload).encode()

        args = dict(self.binding, admitted=self.admitted, _transport=transport)
        courses = self.auth.read_enrolled_courses(course_clue='acct', **args)
        self.assertEqual([row['course_id'] for row in courses['courses']], ['82', '83'])
        exact = self.auth.read_enrolled_courses(course_clue='ACCT 2301', **args)
        self.assertEqual([row['course_id'] for row in exact['courses']], ['82'])
        title = self.auth.read_enrolled_courses(course_clue='accounting', **args)
        self.assertEqual([row['course_id'] for row in title['courses']], ['82', '83', '85'])
        self.assertIn('pagination', courses['coverage'])
        self.assertFalse(courses['course_selected'])
        syllabus = self.auth.read_course_syllabus(82, **args)
        self.assertEqual(syllabus['text'], 'Professor: a@example.test')
        self.assertEqual(syllabus['locator'], '/syllabus_body')
        self.assertEqual(syllabus['contact_candidates'], [{'address': 'a@example.test', 'line': 1, 'excerpt': 'Professor: a@example.test'}])
        self.assertFalse(syllabus['contact_verified'])
        self.assertEqual(syllabus['acquisition']['request_path'], self.syllabus)
        self.assertNotIn('CANARY', repr(syllabus))
        self.assertEqual(_request(ORIGIN, self.syllabus, 'ACCESS_CANARY', 1)['path'], self.syllabus)
        with self.assertRaises(ValueError):
            _request(ORIGIN, self.syllabus+'&include%5B%5D=teachers', 'ACCESS_CANARY', 1)

    def test_course_calendar_requires_exact_day_course_and_admission(self):
        from imperium.canvas_read import _path

        day = '2030-02-06'
        path = _path('course-calendar', 82, calendar_day=day)
        self.assertEqual(_request(ORIGIN, path, 'ACCESS_CANARY', 1)['path'], path)
        for bad in (path + '&all_events=true', path.replace('course_82', 'user_82'),
                    path.replace('end_date=2030-02-06', 'end_date=2030-02-07')):
            with self.assertRaises(ValueError):
                _request(ORIGIN, bad, 'ACCESS_CANARY', 1)

        row = dict(id=1, context_code='course_82', workflow_state='active', hidden=False,
                   all_day=False, title='Lecture', start_at=day+'T10:00:00-06:00',
                   end_at=day+'T11:00:00-06:00', description='PRIVATE_CANARY')
        calls = []

        def transport(origin, request_path, token, timeout):
            calls.append(request_path)
            self.assertEqual((origin, token), (ORIGIN, 'ACCESS_CANARY'))
            return 200, 'application/json', None, json.dumps([
                row, dict(row, id=2, context_code='course_83'),
                dict(row, id=3, context_code='course_section_7', effective_context_code='course_82'),
                dict(row, id=4, hidden=True), dict(row, id=5, appointment_group_id=12),
                dict(row, id=6, start_at='2030-02-07T01:00:00Z'),
            ]).encode()

        def admitted(origin, user, connection, generation, scope, request_path, purpose):
            return (origin, user, connection, generation, scope, request_path, purpose) == (
                ORIGIN, '42', self.binding['connection_id'], 1, self.scopes[-1], path,
                'local-class-date-evidence')

        args = dict(self.binding, _transport=transport)
        with self.assertRaises(CanvasAuthFault):
            self.auth.read_course_calendar(83, day, admitted=admitted, **args)
        self.assertEqual(calls, [])
        result = self.auth.read_course_calendar(82, day, admitted=admitted, **args)
        self.assertEqual(calls, [path])
        self.assertEqual(result['candidates'], [dict(event_id='1', title='Lecture',
            start_at=row['start_at'], end_at=row['end_at'], locator='/0')])
        self.assertFalse(result['coverage_complete'])
        self.assertEqual(result['omitted_count'], 5)
        self.assertNotIn('PRIVATE_CANARY', repr(result))

    def test_wrong_course_and_revoked_admission_do_not_publish_syllabus(self):
        for course, revoke in ((83, False), (82, True)):
            with self.subTest(course=course, revoke=revoke):
                self.paths[self.syllabus] = self.scopes[1]

                def transport(*args):
                    if revoke:
                        del self.paths[self.syllabus]
                    return 200, 'application/json', None, json.dumps(
                        dict(id=course, syllabus_body='<p>Private source</p>')).encode()

                with self.assertRaises(CanvasAuthFault):
                    self.auth.read_course_syllabus(82, admitted=self.admitted,
                                                  _transport=transport, **self.binding)


    def test_instructor_join_requires_all_scopes_and_binds_each_response(self):
        from imperium.canvas_read import _path

        operations = ('course', 'teacher-enrollments', 'teacher-users')
        paths = [_path(operation, 82) for operation in operations]
        self.paths.update(zip(paths, self.scopes[1:]))
        bodies = dict(zip(paths, (
            dict(id=82, name='Accounting'),
            [dict(id=1, course_id=82, user_id=8, type='TeacherEnrollment', course_section_id=3)],
            [dict(id=8, name='Instructor', email='a@example.test')],
        )))
        seen = []

        def transport(origin, path, token, timeout):
            seen.append(path)
            return 200, 'application/json', None, json.dumps(bodies[path]).encode()

        args = dict(self.binding, admitted=self.admitted, _transport=transport)
        scope = self.paths.pop(paths[-1])
        with self.assertRaises(CanvasAuthFault):
            self.auth.read_course_instructors(82, **args)
        self.assertEqual(seen, [])
        self.paths[paths[-1]] = scope
        result = self.auth.read_course_instructors(82, **args)
        self.assertEqual(seen, paths)
        self.assertEqual(result['teacher_enrollments'][0]['person']['email']['value'], 'a@example.test')
        self.assertEqual([row['request_path'] for row in result['acquisition']], paths)
        self.assertFalse(result['recipient_bound'])

    def test_student_section_projection_refuses_rows_for_another_principal(self):
        from imperium.canvas_read import _path

        path = _path('student-enrollments', 82, user_id='42')
        self.paths[path] = self.scopes[2]
        self.assertEqual(_request(ORIGIN, path, 'ACCESS_CANARY', 1)['path'], path)
        with self.assertRaises(ValueError):
            _request(ORIGIN, path + '&include%5B%5D=current_points', 'ACCESS_CANARY', 1)

        def transport(origin, actual_path, token, timeout):
            self.assertEqual(actual_path, path)
            row = dict(id=1, course_id=82, user_id=43, type='StudentEnrollment',
                       enrollment_state='active', course_section_id=3)
            return 200, 'application/json', None, json.dumps([row]).encode()

        with self.assertRaises(CanvasAuthFault):
            self.auth.read_student_sections(82, admitted=self.admitted, _transport=transport, **self.binding)
