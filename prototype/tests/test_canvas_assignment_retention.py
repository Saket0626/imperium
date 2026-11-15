"""One separately confirmed retained assignment under a disposable owned store."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from imperium.broker import Broker, Rejected, database
from imperium.canvas_account_sources import (CanvasAssignmentRetention, CanvasAssignmentRetentionReview,
                                             CanvasTutoringAdmissions)
from imperium.canvas_connection_setup import CanvasAuthFault, CanvasPublicAuthorization, CanvasPublicClient
from imperium.runtime import RuntimeFault
from tools.state_canvas_history import require_canvas_assignment_retention_history
from tools.state_schema import schema_digest


class CanvasAssignmentRetentionTests(unittest.TestCase):
    SCOPE = 'url:GET|/api/v1/courses/:course_id/assignments/:id'
    ORIGIN = 'https://school.example.test'
    REVIEW = 'a' * 32

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.broker = Broker(Path(temporary.name) / 'state')
        self.auth, self.account = self.connect()
        self.store = CanvasAssignmentRetention(self.broker, self.auth)
        self.body = json.dumps(dict(id=11, course_id=82, name='Assignment',
                                    description='<p>PRIVATE_BODY_CANARY</p>',
                                    due_at='2030-12-03T14:30:00-00:00')).encode()
        self.calls = []
        result = self.preview()
        self.source_context = (result['acquisition'], result['admission'])
        self.calls.clear()

    def connect(self, origin=ORIGIN, client_id='42', user_id=37):
        publisher = CanvasPublicClient(origin, client_id, 'https://publisher.example.test/callback', (self.SCOPE,))
        token = json.dumps(dict(access_token='PRIVATE_ACCESS_CANARY', refresh_token='PRIVATE_REFRESH_CANARY',
                                token_type='Bearer', expires_in=60, user={'id': user_id})).encode()
        auth = CanvasPublicAuthorization(publisher, lambda *args, **kwargs: token)
        self.addCleanup(auth.close)
        url = auth.begin(expected_generation=0, human_confirmed=True)['authorization_url']
        state = parse_qs(urlsplit(url).query)['state'][0]
        connected = auth.complete(publisher.callback + '?' + urlencode(dict(state=state, code='synthetic')))
        return auth, dict(expected_connection=connected['connection_id'], expected_generation=connected['generation'])

    def transport(self, origin, path, token, timeout):
        self.calls.append((origin, path))
        return 200, 'application/json', None, self.body

    def save(self, store=None, account=None, **overrides):
        fields = dict(course_id=82, assignment_id=11, resource_sha256=hashlib.sha256(self.body).hexdigest(),
                      confirm_retention=True, source_context=self.source_context,
                      _transport=self.transport, **(account or self.account))
        fields.update(overrides)
        return (store or self.store)._save(self.REVIEW, **fields)

    def assert_no_storage(self):
        with database(self.broker.task_path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM grants').fetchone()[0], 1)
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='canvas_assignment_retention'").fetchone())

    def test_decline_or_stale_connection_does_not_read_or_create_storage(self):
        with self.assertRaises(Rejected):
            self.save(confirm_retention=False)
        with self.assertRaises(CanvasAuthFault):
            self.save(expected_generation=0)
        self.assert_no_storage()
        self.assertEqual(self.calls, [])

    def test_same_digest_retains_only_claims_and_exact_replay_performs_no_read(self):
        saved = self.save()
        self.assertEqual(saved['title'], 'Assignment')
        self.assertEqual((saved['due_state'], saved['due_at']), ('value', '2030-12-03T14:30:00-00:00'))
        self.assertEqual(self.save(), saved)
        with self.assertRaises(Rejected):
            self.save(resource_sha256='1' * 64)
        self.assertEqual(self.calls, [(self.ORIGIN, '/api/v1/courses/82/assignments/11')])
        with database(self.broker.task_path) as db:
            row = dict(db.execute('SELECT * FROM canvas_assignment_retention').fetchone())
            self.assertEqual(db.execute('SELECT count(*) FROM sources').fetchone()[0], 0)
            self.assertNotIn('PRIVATE_', repr(row))
            self.assertNotIn(self.account['expected_connection'], repr(row))

    def test_changed_digest_or_cancelled_read_does_not_write(self):
        with self.assertRaises(Rejected):
            self.save(resource_sha256='1' * 64)
        self.assert_no_storage()
        cancel = threading.Event()

        def cancel_read(*args):
            result = self.transport(*args)
            cancel.set()
            return result

        with self.assertRaises(CanvasAuthFault):
            self.save(cancel=cancel, _transport=cancel_read)
        self.assert_no_storage()

    def test_reopen_requires_exact_account_institution_and_client_registration(self):
        saved = self.save()
        reopened = Broker(self.broker.root)
        for options in ({'user_id':38}, {'origin':'https://other.example.test'}, {'client_id':'43'}):
            with self.subTest(options=options):
                auth, account = self.connect(**options)
                foreign = CanvasAssignmentRetention(reopened, auth)
                with self.assertRaises(Rejected):
                    foreign.read(self.REVIEW, **account)
                with self.assertRaises(Rejected):
                    self.save(foreign, account)
                with self.assertRaises(Rejected):
                    foreign.forget(self.REVIEW, **account)
        auth, account = self.connect()
        same = CanvasAssignmentRetention(reopened, auth)
        self.assertEqual(same.read(self.REVIEW, **account), saved)
        self.assertEqual(self.save(same, account), saved)
        self.assertEqual(len(self.calls), 1)

    def test_forget_clears_claims_and_retired_approval_cannot_replay(self):
        saved = self.save()
        self.broker.revoke(saved['id'])
        forgotten = self.store.forget(self.REVIEW, **self.account)
        self.assertEqual(forgotten['status'], 'forgotten')
        for action in (self.store.read, self.save):
            with self.assertRaises(Rejected):
                if action == self.save:
                    action()
                else:
                    action(self.REVIEW, **self.account)
        self.assertEqual(len(self.calls), 1)
        with database(self.broker.task_path) as db:
            self.assertEqual(tuple(db.execute('SELECT title,due_state,due_at FROM canvas_assignment_retention').fetchone()),
                             ('', 'missing', None))

    def test_restore_quarantine_refuses_reads_and_replay(self):
        self.save()
        self.broker.quarantine_restore()
        with self.assertRaises(Rejected):
            self.store.read(self.REVIEW, **self.account)
        with self.assertRaises(Rejected):
            self.save()
        self.assertEqual(len(self.calls), 1)

    def preview(self):
        tutor = CanvasTutoringAdmissions(self.broker, self.auth)
        receipt = tutor.issue(82, 11, **self.account, confirm_local_tutoring=False,
                              confirm_planning_preview=True, confirm_admission_record=True)
        return tutor.read(receipt['grant_id'], _transport=self.transport)

    def test_owner_consumes_only_exact_live_review_from_owned_preview(self):
        result = self.preview()
        coordinator = CanvasAssignmentRetentionReview(self.store)
        review = coordinator.prepare(result)
        with self.assertRaises(Rejected):
            coordinator.confirm('0' * 32, confirmed=True, _transport=self.transport)
        self.assertEqual(len(self.calls), 1)
        saved = coordinator.confirm(review, confirmed=True, _transport=self.transport)
        with self.assertRaises(Rejected):
            coordinator.confirm(review, confirmed=True, _transport=self.transport)
        self.assertEqual(self.store.read(review, **self.account), saved)
        self.assertEqual(len(self.calls), 2)

    def test_owner_decline_replacement_expiry_and_withdrawal_never_reuse_review(self):
        result = self.preview()
        ticks = [100]
        coordinator = CanvasAssignmentRetentionReview(self.store, clock=lambda: ticks[0])
        replaced = coordinator.prepare(result)
        declined = coordinator.prepare(result)
        for review, approved in ((replaced, True), (declined, False), (declined, True)):
            with self.assertRaises(Rejected):
                coordinator.confirm(review, confirmed=approved, _transport=self.transport)
        expired = coordinator.prepare(result)
        ticks[0] += 121
        with self.assertRaises(Rejected):
            coordinator.confirm(expired, confirmed=True, _transport=self.transport)
        pending = coordinator.prepare(result)
        coordinator.cancel()
        with self.assertRaises(Rejected):
            coordinator.confirm(pending, confirmed=True, _transport=self.transport)
        self.assertEqual(len(self.calls), 1)
        with database(self.broker.task_path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM grants').fetchone()[0], 2)
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='canvas_assignment_retention'").fetchone())

    def test_owner_refuses_preview_grant_withdrawn_before_or_during_separate_read(self):
        coordinator = CanvasAssignmentRetentionReview(self.store)
        result = self.preview()
        review = coordinator.prepare(result)
        self.broker.revoke(result['admission']['grant_id'])
        with self.assertRaises(Rejected):
            coordinator.confirm(review, confirmed=True, _transport=self.transport)
        self.assertEqual(len(self.calls), 1)

        result = self.preview()
        review = coordinator.prepare(result)

        def withdraw_during_read(*args):
            self.broker.revoke(result['admission']['grant_id'])
            return self.transport(*args)

        with self.assertRaises(CanvasAuthFault):
            coordinator.confirm(review, confirmed=True, _transport=withdraw_during_read)
        self.assertEqual(len(self.calls), 3)
        with database(self.broker.task_path) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='canvas_assignment_retention'").fetchone())

    def inspect_history(self, base=None):
        with closing(sqlite3.connect(self.broker.task_path)) as db:
            db.execute('PRAGMA query_only=ON').close()
            db.execute('BEGIN').close()
            if base is None:
                return schema_digest(db)
            return require_canvas_assignment_retention_history(db, base)

    def test_history_requires_trusted_base_and_exact_extension_with_matching_lineage(self):
        base = self.inspect_history()
        self.save()
        self.assertNotEqual(self.inspect_history(), base)
        report = self.inspect_history(base)
        self.assertEqual((report['retained_count'], report['active_grant_count']), (1, 1))
        self.assertFalse(report['ready_to_start'])
        self.assertFalse(report['account_verified'])
        self.store.forget(self.REVIEW, **self.account)
        self.assertEqual(self.inspect_history(base)['active_grant_count'], 0)
        with self.assertRaises(RuntimeFault):
            self.inspect_history('1' * 64)
        with database(self.broker.task_path) as db:
            db.execute("UPDATE canvas_assignment_retention SET assignment_id='12'")
        with self.assertRaises(RuntimeFault):
            self.inspect_history(base)
        with database(self.broker.task_path) as db:
            db.execute("UPDATE canvas_assignment_retention SET assignment_id='11'")
            db.execute('CREATE INDEX unexpected ON canvas_assignment_retention (title)')
        with self.assertRaises(RuntimeFault):
            self.inspect_history(base)

    def test_owned_list_can_narrow_to_an_exact_saved_course_and_assignment(self):
        saved = self.save()
        account = dict(self.account)
        before = list(self.calls)
        for course, assignment, expected in (("82", "11", 1), ("82", "12", 0), ("83", "11", 0)):
            with self.subTest(course=course, assignment=assignment):
                result = self.store.list_retained(course_id=course, assignment_id=assignment, **account)
                self.assertFalse(result["truncated"])
                self.assertEqual(len(result["items"]), expected)
                if expected:
                    self.assertEqual(result["items"][0]["id"], saved["id"])
        for invalid in ({"course_id": "82"}, {"assignment_id": "11"}, {"course_id": "*", "assignment_id": "11"}):
            with self.assertRaises(Rejected):
                self.store.list_retained(**invalid, **account)
        other_auth, other_account = self.connect(user_id=38)
        other = CanvasAssignmentRetention(self.broker, other_auth)
        self.assertEqual(other.list_retained(course_id="82", assignment_id="11", **other_account),
                         {"items": [], "truncated": False})
        self.assertEqual(self.calls, before)

    def test_assignment_reminder_requires_current_source_and_explicit_confirmation(self):
        from datetime import datetime, timezone

        self.broker.clock = lambda: datetime(2030, 12, 2, 12, tzinfo=timezone.utc).timestamp()
        body = json.loads(self.body)
        body['due_at'] = '2030-12-03T14:30:00Z'
        self.body = json.dumps(body).encode()
        result = self.preview()
        self.source_context = (result['acquisition'], result['admission'])
        base = self.inspect_history()
        source = self.save()
        context = dict(expected_revision=0, resource_sha256=source['resource_sha256'], **self.account)
        save = dict(action='save', day='2030-12-03', zone='America/Chicago', human_confirmed=True)
        with self.assertRaises(Rejected):
            self.store.assignment_reminder(self.REVIEW, **context, **dict(save, human_confirmed=False))
        with self.assertRaises(Rejected):
            self.store.assignment_reminder(self.REVIEW, **context, **dict(save, day='2030-12-04'))
        with self.assertRaises(Rejected):
            self.store.assignment_reminder(self.REVIEW, **dict(context, expected_revision=1), **save)
        with self.assertRaises(Rejected):
            self.store.assignment_reminder(self.REVIEW, **dict(context, resource_sha256='0'*64), **save)
        other_auth, other = self.connect(user_id=38)
        with self.assertRaises(CanvasAuthFault):
            self.store.assignment_reminder(self.REVIEW, **dict(context, **other), **save)
        before = list(self.calls)
        reminder = dict(day=save['day'], zone=save['zone'])
        self.assertEqual(self.store.assignment_reminder(self.REVIEW, **context, **save),
                         {'reminder': reminder, 'effects': []})
        self.assertEqual(self.inspect_history(base)['active_grant_count'], 1)
        reopened = CanvasAssignmentRetention(Broker(self.broker.root), self.auth)
        self.assertEqual(reopened.assignment_reminder(self.REVIEW, **context)['reminder'], reminder)
        self.assertEqual(self.store.due_reminders(), [])
        self.broker.clock = lambda: datetime(2030, 12, 3, 5, 59, tzinfo=timezone.utc).timestamp()
        other_store = CanvasAssignmentRetention(self.broker, other_auth)
        self.assertEqual(self.store.due_reminders(), [])
        self.assertEqual(self.store.upcoming_reminders(), [dict(title='Assignment', **reminder)])
        self.assertEqual(other_store.upcoming_reminders(), [])
        self.broker.clock = lambda: datetime(2030, 12, 3, 6, tzinfo=timezone.utc).timestamp()
        self.assertEqual(self.store.due_reminders(), [dict(title='Assignment', **reminder)])
        self.assertEqual(self.store.upcoming_reminders(), [])
        self.assertEqual(other_store.due_reminders(), [])
        self.broker.clock = lambda: datetime(2030, 12, 2, 12, tzinfo=timezone.utc).timestamp()
        with self.assertRaises(Rejected):
            self.store.assignment_reminder(self.REVIEW, **context, action='remove')
        self.assertIsNone(self.store.assignment_reminder(
            self.REVIEW, **context, action='remove', human_confirmed=True)['reminder'])
        self.store.assignment_reminder(self.REVIEW, **context, **save)
        self.store.forget(self.REVIEW, **self.account)
        with self.assertRaises(Rejected):
            reopened.assignment_reminder(self.REVIEW, **context)
        with database(self.broker.task_path) as db:
            self.assertIsNone(db.execute("SELECT value FROM meta WHERE key='canvas_assignment_reminders'").fetchone())
        self.assertEqual(self.calls, before)

    def test_assignment_reminder_refuses_deadline_with_unknown_offset(self):
        source = self.save()
        with self.assertRaisesRegex(Rejected, 'reminder date unavailable'):
            self.store.assignment_reminder(self.REVIEW, **self.account, expected_revision=0,
                                           resource_sha256=source['resource_sha256'], action='save',
                                           day='2030-12-03', zone='America/Chicago', human_confirmed=True)

    def test_human_planning_is_separate_and_uses_confirmed_time_instead_of_canvas_claim(self):
        from imperium.day_plan import propose_day
        from imperium.planning_time import parse_instant

        base = self.inspect_history()
        source = self.save()
        with self.assertRaises(Rejected):
            self.store.planning_input(self.REVIEW, **self.account)
        fields = dict(title='Work on assignment', role='assignment-due', qualifier=None,
                      applicability='applicable', signup='not-required', time_form='instant',
                      date=None, start=None, end=None, earliest='2030-12-03T12:30:00Z',
                      deadline='2030-12-03T16:30:00Z', minutes=45, priority=10, state='open',
                      work_key=None)
        context = dict(resource_sha256=source['resource_sha256'], **self.account)
        with self.assertRaises(Rejected):
            self.store.admit_planning(self.REVIEW, 'b' * 32, fields, expected_revision=0,
                                      confirm_planning=False, **context)
        first = self.store.admit_planning(self.REVIEW, 'b' * 32, fields, expected_revision=0,
                                          confirm_planning=True, **context)
        self.assertEqual(first, self.store.admit_planning(self.REVIEW, 'b' * 32, fields,
                         expected_revision=0, confirm_planning=True, **context))
        with self.assertRaises(Rejected):
            self.store.admit_planning(self.REVIEW, 'b' * 32, dict(fields, minutes=15), expected_revision=0,
                                      confirm_planning=True, **context)
        work = self.store.planning_input(self.REVIEW, **self.account)['work']
        self.assertEqual(work[0]['deadline'], parse_instant(fields['deadline'], None))
        self.assertEqual(source['due_at'], '2030-12-03T14:30:00-00:00')
        plan = propose_day(parse_instant('2030-12-03T12:00:00Z', None),
                           parse_instant('2030-12-03T17:00:00Z', None), [], work)
        self.assertEqual(plan['blocks'][0]['title'], fields['title'])
        self.assertEqual(plan['blocks'][0]['end'], '2030-12-03T13:15:00Z')
        self.assertTrue(self.inspect_history(base)['history_consistent'])
        removed = self.store.withdraw_planning(self.REVIEW, expected_revision=first['revision'], **self.account)
        self.assertEqual(self.store.read(self.REVIEW, **self.account), source)
        with self.assertRaises(Rejected):
            self.store.planning_input(self.REVIEW, **self.account)
        with self.assertRaises(Rejected):
            self.store.admit_planning(self.REVIEW, 'b' * 32, fields, expected_revision=0,
                                      confirm_planning=True, **context)
        fresh = self.store.admit_planning(self.REVIEW, 'c' * 32, dict(fields, applicability='unknown'),
                                          expected_revision=removed['revision'], confirm_planning=True, **context)
        self.assertFalse(fresh['schedule_eligible'])
        self.assertEqual(self.store.planning_input(self.REVIEW, **self.account), {'hard': [], 'work': []})
        self.store.forget(self.REVIEW, **self.account)
        self.assertEqual(self.inspect_history(base)['active_grant_count'], 0)

    def test_saved_planning_uncertainty_and_exact_revision_exclude_proposals(self):
        saved = self.save()
        fields = dict(title='Work on assignment', role='assignment-due', qualifier=None,
                      applicability='applicable', signup='unknown', time_form='instant',
                      date=None, start=None, end=None, earliest='2030-12-03T12:30:00Z',
                      deadline='2030-12-03T16:30:00Z', minutes=45, priority=10, state='open',
                      work_key=None)
        exact = dict(resource_sha256=saved['resource_sha256'], **self.account)
        review = self.store.admit_planning(self.REVIEW, 'b'*32, fields, expected_revision=0,
                                            confirm_planning=True, **exact)
        self.assertFalse(review['schedule_eligible'])
        listing = self.store.list_retained(include_planning=True, **self.account)
        summary = listing['items'][0]['planning_summary']
        self.assertEqual(summary, {k:fields[k] for k in ('earliest','deadline','minutes')} |
                         {'schedule_eligible':False})
        self.assertEqual(self.store.planning_input(self.REVIEW, expected_revision=1, **exact),
                         {'hard': [], 'work': []})
        with self.assertRaises(Rejected):
            self.store.forget(self.REVIEW, expected_revision=0, **exact)
        with self.assertRaises(Rejected):
            self.store.planning_input(self.REVIEW, expected_revision=0, **exact)
        next_review = self.store.admit_planning(self.REVIEW, 'c'*32, dict(fields, signup='not-required'),
                                                 expected_revision=1, confirm_planning=True, **exact)
        self.assertTrue(next_review['schedule_eligible'])
        self.assertEqual(self.store.planning_input(self.REVIEW, expected_revision=2, **exact)['work'][0]['minutes'], 45)
        self.assertEqual(len(self.calls), 1)

    def test_reopen_prerequisite_uses_pinned_catalog_and_refuses_unrelated_grants(self):
        from tools.state_canvas_history import require_canvas_retention_reopen_state
        from tools.state_preflight import CATALOG_FILE, CATALOG_SHA, COMPONENT_INPUTS_SHA

        self.save()
        catalog = (Path(__file__).resolve().parents[1] / CATALOG_FILE).read_bytes()

        def inspect(raw=catalog):
            with closing(sqlite3.connect(self.broker.task_path)) as tasks, closing(
                    sqlite3.connect(self.broker.provider_path)) as provider:
                for db in (tasks, provider):
                    db.execute('PRAGMA query_only=ON').close()
                    db.execute('BEGIN').close()
                return require_canvas_retention_reopen_state(tasks, provider, raw, CATALOG_SHA, COMPONENT_INPUTS_SHA)

        result = inspect()
        self.assertEqual(result['retained_count'], 1)
        self.assertFalse(result['ready_to_start'])
        self.assertFalse(result['account_verified'])
        with self.assertRaises(RuntimeFault):
            inspect(catalog + b' ')
        self.broker.grant('unrelated-grant', 'memory-fixture')
        with self.assertRaises(RuntimeFault):
            inspect()

    def test_leased_closed_retention_inspection_preserves_bytes_and_lock(self):
        from imperium.broker import Busy
        from tools.owned_state import StateLease, inspect_state
        from tools.state_preflight import CATALOG_FILE, hold_canvas_retention_pair, inspect_closed_pair

        path = self.broker.root.parent / 'retained'
        release = 'a' * 64
        lease = StateLease(path, release)
        lease.create()
        self.broker = Broker(path)
        self.store = CanvasAssignmentRetention(self.broker, self.auth)
        result = self.preview()
        self.source_context = (result['acquisition'], result['admission'])
        self.save()
        lease.close()
        ticket = inspect_state(path, release)
        catalog = (Path(__file__).resolve().parents[1] / CATALOG_FILE).read_bytes()
        before = {item.name: item.read_bytes() for item in path.iterdir()}
        with StateLease(path, release) as reopened:
            reopened.adopt(ticket)
            with self.assertRaises(RuntimeFault):
                inspect_closed_pair(reopened, catalog)
            with hold_canvas_retention_pair(reopened, catalog) as inspected:
                self.assertEqual(inspected['canvas_retention_policy']['retained_count'], 1)
                self.assertFalse(inspected['ready_to_start'])
                self.assertFalse(inspected['canvas_retention_policy']['account_verified'])
                with self.assertRaises(Busy):
                    self.store.read(self.REVIEW, **self.account)
        self.assertEqual(before, {item.name: item.read_bytes() for item in path.iterdir()})

    def test_reopened_list_only_exposes_current_account_and_keeps_forget_exclusion(self):
        self.assertEqual(self.store.list_retained(**self.account), {'items': [], 'truncated': False})
        saved = self.save()
        auth, account = self.connect()
        reopened = CanvasAssignmentRetention(Broker(self.broker.root), auth)
        self.assertEqual(reopened.list_retained(**account),
                         {'items': [dict(saved, planning_revision=0, planning_reviewed=False)], 'truncated': False})
        for scope in ({'user_id':38}, {'origin':'https://other.example.test'}, {'client_id':'43'}):
            foreign, foreign_account = self.connect(**scope)
            self.assertEqual(CanvasAssignmentRetention(self.broker, foreign).list_retained(**foreign_account),
                             {'items': [], 'truncated': False})
        with self.assertRaises(Rejected):
            reopened.list_retained(limit=True, **account)
        reopened.forget(self.REVIEW, **account)
        self.assertEqual(reopened.list_retained(**account), {'items': [], 'truncated': False})
        self.assertEqual(len(self.calls), 1)

    def test_owned_inspection_checks_release_and_leased_state_without_start_or_mutation(self):
        from imperium import native_setup, source_release
        from tools.owned_runtime import OwnedRuntime
        from tools.owned_state import StateLease

        directory = self.broker.root.parent
        release = directory / 'release'
        source_release.build_source_release(release, directory/'configuration',
                                            'https://utdallas.instructure.com', native_setup.new_public_key())
        release_sha = hashlib.sha256((release/'release.json').read_bytes()).hexdigest()
        path = directory / 'canvas-inspection'
        with StateLease(path, release_sha) as lease:
            lease.create()
            self.broker = Broker(path)
            self.store = CanvasAssignmentRetention(self.broker, self.auth)
            result = self.preview()
            self.source_context = (result['acquisition'], result['admission'])
            self.save()
        runtime = OwnedRuntime(release, release_sha, path)
        self.addCleanup(runtime.close)
        before = {item.name: item.read_bytes() for item in path.iterdir()}
        inspection = runtime.inspect_canvas_retention()
        self.assertEqual(inspection['profile'], 'owned-canvas-retention-inspection-v1')
        self.assertEqual(inspection['canvas_retention_policy']['retained_count'], 1)
        self.assertFalse(inspection['ready_to_start'])
        self.assertNotIn('Assignment', repr(inspection))
        self.assertEqual(runtime.status()['phase'], 'stopped')
        with self.assertRaises(RuntimeFault):
            runtime.inspect_existing()
        # Exercise the same closed controller framing used by a native owner.
        import select
        import socket
        from tools.runtime_control import serve

        caller, server = socket.socketpair()
        with caller, server, server.makefile('rb') as source, server.makefile('wb') as sink, caller.makefile('rb') as replies:
            worker = threading.Thread(target=serve, args=(runtime, source, sink))
            worker.start()
            try:
                self.assertTrue(select.select([caller], [], [], 5)[0])
                self.assertEqual(json.loads(replies.readline())['id'], 0)
                caller.sendall(b'{"id":1,"command":"inspect-canvas-retention"}\n')
                self.assertTrue(select.select([caller], [], [], 5)[0])
                packet = json.loads(replies.readline())
                self.assertEqual(packet['profile'], 'owned-canvas-retention-inspection-response-v1')
                self.assertEqual(packet['inspection'], inspection)
                self.assertTrue(packet['ok'])
            finally:
                caller.shutdown(socket.SHUT_WR)
                worker.join(5)
            self.assertFalse(worker.is_alive())
        self.assertEqual({item.name: item.read_bytes() for item in path.iterdir()}, before)

    def test_save_refuses_unrelated_populated_authority_before_provider_read(self):
        self.broker.grant('unrelated', 'booking-fixture')
        with self.assertRaises(Rejected):
            self.save()
        self.assertEqual(self.calls, [])
        with database(self.broker.task_path) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='canvas_assignment_retention'").fetchone())
