"""Peer adversarial probes: PlanningPreferences (saved absolute UTC work exclusions), component only.

Disposable brokers/SQLite (every owned connection closed; run with -W error::ResourceWarning),
a REAL admitted reviewed obligation, a REAL AgentSession with a FIXED clock. No HTTP/app
integration, model, browser, account, network, install or settings. A saved preference is an
absolute window for explicit reuse in one proposal, not a routine, calendar fact or availability.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import sqlite3
import tempfile
import unittest
import uuid
from unittest import mock

from imperium import planning_preferences as pp_module
from imperium.agent_session import AgentSession
from imperium.broker import Broker, database
from imperium.local_user_memory import LocalUserMemory
from imperium.planning_preferences import PlanningPreferences
from imperium.runtime import RuntimeFault
from tests import test_web_chat as helpers
from tests.test_local_work_exclusion_peer import FIXED, admit

START, END = '2030-12-03T14:00:00Z', '2030-12-03T17:30:00Z'
PLAN_REASON = 'planning-preference-plan-unavailable-or-changed'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-preferences-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.b = Broker(self.tmp.name)
        admit(self.b)
        self.m = LocalUserMemory(self.b)
        self.note = self.m.save('goal', ' Synthetic afternoon focus note ')
        self.row = self.note['records'][0]
        self.clock = [FIXED]
        self.agent = AgentSession(self.b, helpers.Predictor(), clock=lambda: self.clock[0])
        self.p = PlanningPreferences(self.b)

    def fields(self, row=None, epoch=None, start=START, end=END):
        row = row or self.row
        return dict(note_id=row['id'], store_epoch=epoch or self.note['store_epoch'], kind=row['kind'], text=row['text'],
                    start=start, end=end)

    def save(self, **change):
        f = dict(self.fields(), **change)
        return self.p.save(**f, now=lambda: self.clock[0], current=self.agent.planning_guard())

    def reason(self, fn):
        try:
            fn()
        except RuntimeFault as error:
            self.assertIsNone(error.__context__)
            return str(error)
        return 'ok'

    def count(self):
        with closing(sqlite3.connect(str(self.b.task_path))) as db:
            return db.execute('SELECT COUNT(*) FROM local_planning_preferences').fetchone()[0]

    def tables(self):
        with closing(sqlite3.connect(str(self.b.task_path))) as db:
            return sorted(r[0] for r in db.execute("SELECT name FROM sqlite_master"))

    def use(self, selected, planner=None):
        return self.p.plan(selected, planner or self.agent.reviewed_plan, self.agent.planning_guard())


class SaveTests(Base):
    def test_duplicate_revoke_resave_and_lifetime_cap_counting_revoked_and_old_epoch(self):
        first = self.save()['records'][0]
        again = self.save()
        self.assertEqual((again['status'], again['records'], self.count()), ('planning-preference-already-saved', [first], 1))
        self.assertEqual(self.p.revoke(first)['status'], 'planning-preference-revoked')
        second = self.save()['records'][0]
        self.assertNotEqual(second['id'], first['id'])                         # revoked -> new id
        self.assertEqual(self.reason(lambda: self.p.revoke(first)), 'planning-preference-revoke-not-applied')
        # Fill to 64 TOTAL: distinct windows (minute offsets), then an epoch change hides all but they still count.
        for i in range(62):
            self.save(start='2030-12-03T%02d:%02d:00Z' % (12 + (i // 60), i % 60), end='2030-12-04T11:%02d:00Z' % (i % 60))
        self.assertEqual(self.count(), 64)
        self.assertEqual(self.reason(lambda: self.save(start='2030-12-03T20:00:00Z', end='2030-12-03T21:00:00Z')),
                         'planning-preference-save-not-applied')
        self.assertEqual(self.save()['status'], 'planning-preference-already-saved')   # duplicate still answered at cap
        with closing(sqlite3.connect(str(self.b.task_path))) as db, db:
            db.execute("UPDATE meta SET value=? WHERE key='epoch'", (str(uuid.uuid4()),))
        self.assertEqual(self.p.read()['records'], [])                          # old-epoch rows hidden, still counted
        self.assertEqual(self.count(), 64)

    def test_blocked_writer_host_clock_generation_and_lost_receipt_semantics(self):
        self.p.read()                                                           # schema exists
        with closing(sqlite3.connect(str(self.b.task_path), timeout=0, isolation_level=None)) as writer:
            writer.execute('BEGIN IMMEDIATE')
            try:
                self.assertEqual(self.reason(self.save), 'planning-preference-save-not-applied')
            finally:
                writer.execute('ROLLBACK')
        self.assertEqual(self.count(), 0)
        for now in (lambda: datetime(2030, 12, 3, 14, 0, 30, tzinfo=timezone.utc), lambda: datetime(2030, 12, 3, 12, 0)):
            self.assertEqual(self.reason(lambda: self.p.save(**self.fields(), now=now, current=self.agent.planning_guard())),
                             'planning-preference-save-not-applied')            # past start at host now / naive clock
        guard = self.agent.planning_guard(); self.agent.clear()
        self.assertEqual(self.reason(lambda: self.p.save(**self.fields(), now=lambda: FIXED, current=guard)),
                         'planning-preference-save-not-applied')                # stale generation discards before commit
        self.assertEqual(self.count(), 0)
        real = pp_module.database
        @contextmanager
        def lost(path):
            with real(path) as db:
                yield db
            raise OSError('PRIVATE_LOST_RECEIPT')                               # after commit/close
        with mock.patch.object(pp_module, 'database', lost):
            self.assertEqual(self.reason(self.save), 'planning-preference-unavailable-or-outcome-unknown')
        self.assertEqual(self.count(), 1)
        resend = self.save()                                                    # manual resend is idempotent
        self.assertEqual((resend['status'], self.count()), ('planning-preference-already-saved', 1))


class ProofTests(Base):
    def test_every_proof_field_mismatch_refuses_revoke_and_use(self):
        saved = self.save()['records'][0]
        bad = {'id': str(uuid.uuid4()), 'note_id': str(uuid.uuid4()), 'store_epoch': str(uuid.uuid4()), 'kind': 'preference',
               'text': saved['text'] + 'x', 'start': '2030-12-03T14:01:00Z', 'end': '2030-12-03T17:31:00Z'}
        for key, value in bad.items():
            changed = dict(saved, **{key: value})
            self.assertEqual(self.reason(lambda: self.use(changed)), PLAN_REASON, key)
            self.assertEqual(self.reason(lambda: self.p.revoke(changed)), 'planning-preference-revoke-not-applied', key)
        for broken in ({k: v for k, v in saved.items() if k != 'text'}, dict(saved, extra=1), [saved]):
            self.assertEqual(self.reason(lambda: self.use(broken)), PLAN_REASON)
        self.assertEqual(self.p.read()['records'], [saved])                      # nothing was revoked by bad proofs

    def test_note_forget_replace_and_epoch_make_preference_unusable_hidden_and_unrevocable(self):
        cases = ('forget', 'replace', 'epoch')
        for case in cases:
            with self.subTest(case=case):
                self.setUp()
                saved = self.save()['records'][0]
                if case == 'forget':
                    self.m.forget(self.row['id'], self.note['store_epoch'], self.row['kind'], self.row['text'])
                elif case == 'replace':
                    self.m.replace(self.row['id'], self.note['store_epoch'], self.row['kind'], self.row['text'], 'Replacement')
                else:
                    with closing(sqlite3.connect(str(self.b.task_path))) as db, db:
                        db.execute("UPDATE meta SET value=? WHERE key='epoch'", (str(uuid.uuid4()),))
                self.assertEqual(self.p.read()['records'], [])
                self.assertEqual(self.reason(lambda: self.use(saved)), PLAN_REASON)
                # RECORDED: once the note proof is gone the row can no longer be revoked; it stays retained/counted.
                self.assertEqual(self.reason(lambda: self.p.revoke(saved)), 'planning-preference-revoke-not-applied')
                self.assertEqual(self.count(), 1)


class UseTests(Base):
    def test_real_reviewed_allocation_and_changes_during_planner_refuse(self):
        saved = self.save()['records'][0]
        out = self.use(saved)
        proposal = out['proposal']['plan']['data']['proposal']
        self.assertEqual([(b['start'], b['end']) for b in proposal['blocks'] if b['kind'] == 'work'],
                         [('2030-12-03T17:30:00Z', '2030-12-03T18:00:00Z')])
        self.assertEqual([u['remaining_minutes'] for u in proposal['unmet']], [30])
        self.assertEqual((out['status'], out['preference']['records'], out['effects']), ('saved-work-exclusion-plan', [saved], []))
        # Late-bound lambdas: setUp() below replaces self.agent/self.p/self.m for every subtest.
        changes = {
            'revoke preference': lambda: self.p.revoke(saved),
            'agent clear': lambda: self.agent.clear(),
            'unrelated commit': lambda: self.m.save('preference', 'Unrelated synthetic'),
            'note forget': lambda: self.m.forget(self.row['id'], self.note['store_epoch'], self.row['kind'], self.row['text']),
        }
        for label, change in changes.items():
            with self.subTest(label=label):
                self.setUp()
                saved = self.save()['records'][0]
                done = []
                def planner(window, change=change):
                    result = self.agent.reviewed_plan(window); change(); done.append(label); return result
                self.assertEqual(self.reason(lambda: self.use(saved, planner)), PLAN_REASON)
                self.assertEqual(done, [label])                                  # the change itself succeeded

    def test_guard_is_readonly_missing_table_refuses_and_caller_mutation_is_ignored(self):
        before = self.tables()
        phantom = dict(id=str(uuid.uuid4()), **self.fields())
        self.assertEqual(self.reason(lambda: self.use(phantom)), PLAN_REASON)  # no preferences table yet
        self.assertEqual(self.tables(), before)                                # the reuse path created no schema
        saved = self.save()['records'][0]
        schema, count = self.tables(), self.count()
        caller = dict(saved)
        def mutating(window):
            caller['start'] = '2030-12-03T15:00:00Z'; caller['text'] = 'mutated'   # caller's dict changes mid-call
            return self.agent.reviewed_plan(window)
        out = self.use(caller, mutating)
        self.assertEqual(out['preference']['records'], [saved])                # frozen copy used and echoed
        self.assertEqual(out['proposal']['work_exclusion'], {'start': START, 'end': END})
        self.assertEqual((self.tables(), self.count()), (schema, count))       # reuse wrote nothing
        with closing(sqlite3.connect(str(self.b.task_path))) as db:
            self.assertEqual(db.execute('SELECT revoked FROM local_planning_preferences').fetchall(), [(0,)])

    def test_expired_at_reuse_is_refused_without_clamping(self):
        saved = self.save()['records'][0]
        self.clock[0] = datetime(2030, 12, 3, 15, 0, tzinfo=timezone.utc)     # later "today": start has passed
        self.assertEqual(self.reason(lambda: self.use(saved)), PLAN_REASON)
        self.assertEqual(self.p.read()['records'], [saved])                    # still listed (RECORDED: list is not expiry-aware)
        self.clock[0] = FIXED - timedelta(hours=1)                             # 11:00: end 17:30 still within +24h
        self.assertEqual(self.use(saved)['status'], 'saved-work-exclusion-plan')


if __name__ == '__main__':
    unittest.main()
