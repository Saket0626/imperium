"""Peer adversarial probes: current_instructor_evidence over CanvasAccountSources + pure join.

Synthetic disposable broker/DB and in-process fake clients only; no real API, credential,
model, browser, external network, install or settings. Configured origin/account and local
grant currency are NOT remote identity, current enrollment, complete roster, date or contact
authority. Each refusal is paired with a positive control so the varied input is the cause.
"""
import copy
import hashlib
import json
import tempfile
import threading
import unittest
import uuid
from unittest import mock

from imperium.broker import Broker, Busy, database
from imperium.canvas_account_sources import CanvasAccountSources, PROFILE as API_PROFILE
from imperium.canvas_instructor_sources import current_instructor_evidence, PROFILE
from imperium.canvas_instructors import canvas_instructor_claims
from imperium.canvas_read import CanvasReadPage, _path
from imperium.runtime import RuntimeFault

ORIGIN = 'https://school.example.edu'
OPS = (('course', 'course'), ('enrollments', 'teacher-enrollments'), ('users', 'teacher-users'))
DATA = {
    ('course', 71): {'id': 71, 'name': 'SYNTHETIC Accounting', 'course_code': 'ACC-71'},
    ('teacher-enrollments', 71): [
        {'id': 1, 'course_id': 71, 'user_id': '9', 'type': 'TeacherEnrollment', 'role': 'TA',
         'enrollment_state': 'active', 'start_at': '2026-08-20T00:00:00Z'},
        {'id': 2, 'course_id': 71, 'user_id': 9, 'type': 'TaEnrollment', 'role': 'Teacher'},
        {'id': 3, 'course_id': '71', 'user_id': 10, 'type': 'TeacherEnrollment', 'role': 'Lecturer',
         'enrollment_state': 'invited', 'course_section_id': '13'},
        {'id': 4, 'course_id': 71, 'user_id': 11, 'type': 'TeacherEnrollment', 'role': 'Lecturer'},
        {'id': 5, 'course_id': 71, 'user_id': 12, 'type': 'StudentEnrollment'},
        {'id': 6, 'course_id': 71, 'user_id': 13, 'type': 'TeacherEnrollment', 'role': 'Lecturer'}],
    ('teacher-users', 71): [
        {'id': 9, 'name': 'Synthetic TA', 'email': 'ta@example.com', 'login_id': 'guess@example.com'},
        {'id': '10', 'name': 'Synthetic Lecturer', 'email': 'Lecturer <lect@example.com>'},
        {'id': 11, 'name': 'Synthetic Null', 'email': None}],
    ('course', 72): {'id': 72, 'name': 'SYNTHETIC Other'},
    ('teacher-enrollments', 72): [{'id': 7, 'course_id': 72, 'user_id': 9, 'type': 'TeacherEnrollment'}],
    ('teacher-users', 72): [{'id': 9, 'name': 'Synthetic TA', 'email': 'ta@example.com'}],
}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-canvas-instructor-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.b = Broker(self.tmp.name)
        self.data, self.fetches = copy.deepcopy(DATA), []
        test = self

        class Fake:
            def __init__(self, origin, current, credential):
                self.origin, self.current, self.credential = origin, current, credential

            def read(self, operation, course_id, *, cancel):
                path = _path(operation, course_id)
                assert self.current(self.origin, operation, path)
                self.credential(self.origin)
                test.fetches.append((operation, course_id))
                return CanvasReadPage(self.origin, operation, path,
                                      json.dumps(test.data[(operation, int(course_id))]).encode())

            def close(self):
                pass

        self.s = CanvasAccountSources(self.b, ORIGIN, '42', lambda *a: 'SYNTHETIC_ONLY', _client=Fake)
        self.issue()
        self.ids = self.acquire()

    def issue(self, courses=(71, 72)):
        return self.s.issue([dict(operation=op, course_id=c) for c in courses for _, op in OPS],
                            expected_generation=self.s.snapshot()['generation'],
                            human_confirmed=True, allow_read=True, allow_storage=True)

    def acquire(self, course=71, labels=('course', 'enrollments', 'users')):
        return {label: self.s.read(op, course, cancel=threading.Event())['source_id']
                for label, op in OPS if label in labels}

    def evidence(self, ids=None, course=71, event=None):
        return current_instructor_evidence(self.s, course, self.ids if ids is None else ids, event or threading.Event())

    def refused(self, *args, **kwargs):
        with self.assertRaises(RuntimeFault) as caught:
            self.evidence(*args, **kwargs)
        self.assertEqual(str(caught.exception), 'canvas-instructor-sources-unavailable')
        self.assertIsNone(caught.exception.__context__)
        self.assertIsNone(caught.exception.__cause__)

    def sql(self, statement, args=()):
        with self.b.ownership(), database(self.b.task_path) as db:
            db.execute(statement, args)

    def free(self):
        got = []
        def probe():
            ok = self.s._lock.acquire(blocking=False)
            if ok:
                self.s._lock.release()
            got.append(ok)
        t = threading.Thread(target=probe)
        t.start(); t.join(2)
        try:
            with self.b.ownership():
                pass
        except Busy:
            return False
        return got == [True]


class WitnessTests(Base):
    def test_source_witnesses_and_typed_citations_agree_and_join_runs_outside_L_and_broker(self):
        seen = []
        def join(*args):
            seen.append(self.free())
            return canvas_instructor_claims(*args)
        before = list(self.fetches)
        with mock.patch('imperium.canvas_instructor_sources.canvas_instructor_claims', side_effect=join):
            out = self.evidence()
        self.assertEqual(seen, [True])                                          # pure join: no L, no broker
        self.assertEqual(self.fetches, before)                                  # composition never fetches
        self.assertEqual((out['status'], out['profile'], out['origin'], out['account_id'], out['account_identity']),
                         ('current-canvas-instructor-evidence', PROFILE, ORIGIN, '42', 'configured-unverified'))
        resource_of = {'course': 'course', 'enrollments': 'enrollments', 'users': 'users'}
        with database(self.b.task_path) as db:
            for label, w in out['sources'].items():
                content, sha, grant = db.execute('SELECT content,sha256,grant_id FROM sources WHERE id=?',
                                                 (w['source_id'],)).fetchone()
                meta = json.loads(db.execute('SELECT metadata FROM source_acquisitions WHERE source_id=?',
                                             (w['source_id'],)).fetchone()[0])
                self.assertEqual((w['sha256'], w['revision'], w['grant_generation']),
                                 (hashlib.sha256(content).hexdigest(), API_PROFILE, 1))
                self.assertEqual(w['acquisition'], meta)
                self.assertEqual((meta['parent_grant'], meta['request_path']), (self.s._grant, _path(dict(OPS)[label], 71)))
                self.assertEqual(w['sha256'], sha)
        claims = out['claims']
        cites = [c for c in claims['course_citations'].values()]
        for row in claims['teacher_enrollments']:
            cites += list(row['citations'].values()) + list(row['person'].get('citations', {}).values())
        for c in cites:                                                          # typed-field witness == source witness
            self.assertEqual(c['resource_sha256'], out['sources'][resource_of[c['resource']]]['sha256'])
        users = json.loads(json.dumps(self.data[('teacher-users', 71)]))
        ta = claims['teacher_enrollments'][0]
        self.assertEqual(ta['person']['citations']['id']['value_sha256'],
                         hashlib.sha256(json.dumps(users[0]['id']).encode()).hexdigest())   # int 9, not "9"
        self.assertEqual(ta['citations']['user_id']['value_sha256'], hashlib.sha256(b'"9"').hexdigest())
        for flag in ('contact_verified', 'recipient_bound', 'send_capable', 'schedule_eligible', 'account_write'):
            self.assertIs(out[flag], False)
        self.assertEqual((out['time'], out['effects']), (None, []))

    def test_role_type_section_email_and_coverage_qualifiers_retained_not_resolved(self):
        claims = self.evidence()['claims']
        rows = {r['enrollment_id']: r for r in claims['teacher_enrollments']}
        self.assertEqual(sorted(rows), ['1', '3', '4', '6'])                     # by type, never by role name
        self.assertEqual(claims['other_enrollment_count'], 2)                   # TaEnrollment(role Teacher)+Student
        self.assertEqual(rows['1']['fields']['role'], {'state': 'value', 'value': 'TA'})
        self.assertEqual(rows['1']['fields']['start_at'], {'state': 'value', 'value': '2026-08-20T00:00:00Z'})
        self.assertEqual(rows['1']['person']['email'], {'state': 'value', 'value': 'ta@example.com'})
        self.assertNotIn('guess@example.com', json.dumps(claims))
        self.assertEqual(rows['3']['fields']['course_section_id'], {'state': 'value', 'value': '13', 'kind': 'string'})
        self.assertEqual(rows['3']['fields']['enrollment_state']['value'], 'invited')
        self.assertEqual(rows['3']['person']['email'], {'state': 'unsupported', 'value': None})
        self.assertEqual(rows['4']['person']['email'], {'state': 'null', 'value': None})
        self.assertEqual(rows['4']['fields']['course_section_id'], {'state': 'missing'})
        self.assertEqual(rows['6']['person'], {'state': 'not-in-supplied-users', 'id': '13'})
        for item in ('authenticity', 'freshness', 'requester-enrollment', 'section-applicability',
                     'date-applicability', 'contact-deliverability'):
            self.assertIn(item, claims['unresolved'])
        self.assertIn('roster completeness', claims['coverage'])
        # Zero teacher rows is still only "none in these supplied pages", not "no instructor".
        self.data[('teacher-enrollments', 71)] = [{'id': 5, 'course_id': 71, 'user_id': 12, 'type': 'StudentEnrollment'}]
        self.ids['enrollments'] = self.acquire(labels=('enrollments',))['enrollments']
        empty = self.evidence()
        self.assertEqual((empty['claims']['teacher_enrollments'], empty['claims']['other_enrollment_count']), ([], 1))
        self.assertIn('roster completeness unresolved', empty['coverage'])


class ScopeTests(Base):
    def test_mixed_generation_cross_course_and_content_course_mismatch_with_positive_controls(self):
        self.evidence()                                                         # control
        self.issue()                                                            # renew -> all old stale
        fresh = self.acquire(labels=('course', 'enrollments'))
        self.refused(dict(self.ids, **fresh))                                   # one old-generation source
        mixed = dict(fresh, **self.acquire(labels=('users',)))
        self.evidence(mixed)                                                    # control: all three current
        other = self.acquire(course=72)
        self.evidence(other, course=72)                                         # control: course 72 alone
        for label in ('course', 'enrollments', 'users'):
            self.refused(dict(mixed, **{label: other[label]}))                  # one source from course 72
        self.refused(mixed, course=72)
        self.refused(mixed, course='071')
        self.refused(mixed, course=True)
        self.evidence(mixed, course='71')                                       # canonical string == int
        # Content claims course 72 under the course-71 path: the pure join refuses, opaquely.
        self.data[('teacher-enrollments', 71)] = [{'id': 8, 'course_id': 72, 'user_id': 9, 'type': 'TeacherEnrollment'}]
        bad = dict(mixed, enrollments=self.acquire(labels=('enrollments',))['enrollments'])
        self.refused(bad)
        self.data[('teacher-users', 71)] = [{'id': 9, 'name': 'A'}, {'id': '9', 'name': 'B'}]   # duplicate by value
        self.refused(dict(mixed, users=self.acquire(labels=('users',))['users']))

    def test_fixture_shadow_of_admitted_id_and_forged_profile_cannot_enter(self):
        self.evidence()
        self.b.grant('fixture', 'source-fixture')
        users = self.ids['users']
        raw = json.dumps(self.data[('teacher-users', 71)]).encode()
        # §59 R1: fixture registration can overwrite an admitted canvas-api ID with PROFILE revision.
        self.b.register_source(users, raw, API_PROFILE, 'fixture')
        self.assertEqual(self.b.source_snapshot(users).revision, API_PROFILE)  # shadow is a live snapshot
        self.refused()                                                          # composition refuses capability
        forged = 'canvas-api:' + str(uuid.uuid4())
        self.b.register_source(forged, raw, API_PROFILE, 'fixture')
        self.refused(dict(self.ids, users=forged))
        self.ids['users'] = self.acquire(labels=('users',))['users']
        self.evidence()                                                         # control after re-acquisition


class LifecycleTests(Base):
    def test_forget_restore_close_expiry_and_epoch_during_join_never_publish(self):
        changes = {
            'forget users': lambda: self.s.forget(self.ids['users']),
            'forget course': lambda: self.s.forget(self.ids['course']),
            'known restore': self.b.quarantine_restore,
            'expiry': lambda: self.sql('UPDATE canvas_api_permits SET expires=0'),
            'epoch': lambda: self.sql("UPDATE meta SET value=? WHERE key='epoch'", (str(uuid.uuid4()),)),
            'child revoke': lambda: self.b.revoke(self.b.source_snapshot(self.ids['enrollments']).grant_id),
            'close': self.s.close,
        }
        for label, change in changes.items():
            self.evidence()                                                     # control in fresh state
            def join(*args, change=change):
                result = canvas_instructor_claims(*args)
                change()
                return result
            with mock.patch('imperium.canvas_instructor_sources.canvas_instructor_claims', side_effect=join):
                with self.assertRaises(RuntimeFault, msg=label) as caught:
                    self.evidence()
            self.assertEqual(str(caught.exception), 'canvas-instructor-sources-unavailable', label)
            self.refused()                                                      # and stays refused afterwards
            if label == 'close':
                break
            self.sql("UPDATE meta SET value='0' WHERE key='recovery_required'")
            self.issue()
            self.ids = self.acquire()

    def test_point_in_time_result_busy_and_input_shapes_are_opaque(self):
        out = self.evidence()
        frozen = json.dumps(out, sort_keys=True)
        self.s.revoke()
        # RECORDED: a returned result is point-in-time; later revoke cannot retract it.
        self.assertEqual(json.dumps(out, sort_keys=True), frozen)
        self.refused()
        self.issue()
        self.ids = self.acquire()
        with self.b.ownership():
            # RECORDED: broker Busy is folded into the same opaque refusal (not distinguishable as Busy).
            self.refused()
        self.evidence()
        Sub = type('Sub', (threading.Event,), {})
        for ids, event, session in ((dict(self.ids, users='x' * 121), None, self.s),
                                    ({k: v.encode() if k == 'users' else v for k, v in self.ids.items()}, None, self.s),
                                    (list(self.ids.values()), None, self.s),
                                    (self.ids, Sub(), self.s),
                                    (self.ids, None, mock.Mock(spec=CanvasAccountSources))):
            with self.assertRaises(RuntimeFault) as caught:
                current_instructor_evidence(session, 71, ids, event or threading.Event())
            self.assertEqual(str(caught.exception), 'canvas-instructor-sources-unavailable')
        with mock.patch.object(self.b, '_source_snapshot', side_effect=RuntimeError('PRIVATE_CANARY')):
            with self.assertRaises(RuntimeFault) as caught:
                self.evidence()
        self.assertNotIn('PRIVATE', repr(caught.exception))
        self.assertIsNone(caught.exception.__context__)
        self.evidence()


if __name__ == '__main__':
    unittest.main()
