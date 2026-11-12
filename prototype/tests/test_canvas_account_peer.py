"""Peer adversarial probes: CanvasAccountSources + broker canvas-api snapshots + model exclusion.

Synthetic disposable broker/DB and in-process fake clients only. CanvasReadClient is an
interface here (no transport/TLS/process re-review). No real API, credential, model
inference, browser, external network, install or settings. Origin/account/True flags are
CALLER assertions, never authenticated identity. PRIMARY reproduced and repaired D1;
the former expectedFailure is now an ordinary required passing regression.
"""
import json
import tempfile
import threading
import unittest
import uuid
from unittest import mock

from imperium import canvas_account_sources as cas
from imperium.broker import Broker, Busy, Rejected, database
from imperium.canvas_account_sources import CanvasAccountSources, PROFILE
from imperium.canvas_read import CanvasReadPage, _path
from imperium.runtime import RuntimeFault

ORIGIN = 'https://school.example.edu'
COURSE = b'{"id":71,"name":"SYNTHETIC Homework 11 due Friday; prof@example.com"}'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-canvas-account-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.b = Broker(self.tmp.name)
        self.log, self.content = [], COURSE
        self.hook = lambda cancel: None
        self.close_hook = lambda: None
        test = self

        class Fake:
            def __init__(self, origin, current, credential):
                self.origin, self.current, self.credential = origin, current, credential
                test.log.append(('factory', test.free()))

            def read(self, operation, course_id, *, cancel):
                path = _path(operation, course_id)
                if not self.current(self.origin, operation, path):
                    raise ValueError('not current')
                self.credential(self.origin)
                test.log.append(('read', test.free()))
                test.hook(cancel)
                return CanvasReadPage(self.origin, operation, path, test.content)

            def close(self):
                test.log.append(('close', test.free()))
                test.close_hook()

        self.Fake = Fake
        self.s = CanvasAccountSources(self.b, ORIGIN, '42', self.credential, _client=Fake)

    def credential(self, origin, account):
        self.log.append(('credential', self.free(), origin, account))
        return 'SYNTHETIC_ONLY'

    def free(self):
        """True only if no thread holds component L and broker ownership is acquirable."""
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

    def issue(self, scope=None):
        return self.s.issue(scope or [{'operation': 'course', 'course_id': 71}],
                            expected_generation=self.s.snapshot()['generation'],
                            human_confirmed=True, allow_read=True, allow_storage=True)

    def read(self, event=None):
        return self.s.read('course', 71, cancel=event or threading.Event())

    def rows(self):
        with database(self.b.task_path) as db:
            return (db.execute('SELECT count(*) FROM sources').fetchone()[0],
                    db.execute("SELECT count(*) FROM grants WHERE capability='canvas-api-source'").fetchone()[0],
                    db.execute('SELECT count(*) FROM source_acquisitions').fetchone()[0])

    def sql(self, statement, args=()):
        with database(self.b.task_path) as db:
            db.execute(statement, args)


class LockAndAdmissionTests(Base):
    def test_factory_credential_fetch_and_close_run_outside_L_and_broker(self):
        self.issue()
        r = self.read()
        kinds = [entry[0] for entry in self.log]
        self.assertEqual(kinds, ['factory', 'credential', 'read', 'close'])
        self.assertTrue(all(entry[1] for entry in self.log), self.log)
        self.assertEqual(self.log[1][2:], (ORIGIN, '42'))                       # configured, never remote-verified
        self.assertEqual((r['account_identity'], r['grant_generation'], r['bytes']), ('configured-unverified', 1, len(COURSE)))
        self.assertEqual(self.b.source_snapshot(r['source_id']).content, COURSE)
        self.assertEqual(self.rows(), (1, 1, 1))
        self.assertEqual(self.s._reads, {})

    def test_cancel_inside_final_admission_transaction_rolls_back_every_row(self):
        self.issue()
        real, event, calls = uuid.uuid4, threading.Event(), []
        def uuid4():
            calls.append(1)
            if len(calls) == 2:                     # 1: ticket (outside); 2: source identity (inside txn)
                event.set()
            return real()
        with mock.patch.object(cas.uuid, 'uuid4', side_effect=uuid4):
            with self.assertRaises(Rejected) as caught:
                self.read(event)
        self.assertEqual(len(calls), 2)
        self.assertEqual(str(caught.exception), 'canvas source read refused')
        self.assertIsNone(caught.exception.__context__)
        self.assertEqual(self.rows(), (0, 0, 0))     # child grant, source and metadata all rolled back
        self.assertEqual([e[0] for e in self.log][-1], 'close')
        self.assertEqual(self.s.snapshot()['phase'], 'active')
        self.assertEqual(self.rows(), (0, 0, 0))
        self.read()
        self.assertEqual(self.rows(), (1, 1, 1))

    def test_close_failure_after_commit_and_busy_close_are_distinct_recorded_limits(self):
        self.issue()
        def private():
            raise RuntimeError('PRIVATE_CLOSE_CANARY')
        self.close_hook = private
        with self.assertRaises(Rejected) as caught:
            self.read()
        self.assertEqual(str(caught.exception), 'canvas source read refused')
        self.assertIsNone(caught.exception.__context__)
        # RECORDED (§59 R2): commit happened before close; the receipt is lost but the source is admitted.
        self.assertEqual(self.rows(), (1, 1, 1))
        with database(self.b.task_path) as db:
            source_id = db.execute('SELECT id FROM sources').fetchone()[0]
        self.assertEqual(self.b.source_snapshot(source_id).content, COURSE)
        self.close_hook = lambda: None
        with self.b.ownership():
            with self.assertRaisesRegex(Busy, '^broker busy; no change applied$'):
                self.s.close()
        self.assertTrue(self.s._closed)
        self.assertFalse(self.s._active)
        for attempt in (self.issue, self.read):
            with self.assertRaises(Rejected):
                attempt()
        self.assertEqual(self.b.source_snapshot(source_id).content, COURSE)    # DB revoke NOT applied
        self.assertEqual(self.s.close()['phase'], 'disabled')                  # retry applies it
        with self.assertRaises(Rejected):
            self.b.source_snapshot(source_id)


class ConcurrencyTests(Base):
    def test_two_slot_cap_renewal_cancels_owned_reads_and_known_recovery_mid_fetch(self):
        self.issue()
        entered, release = threading.Semaphore(0), threading.Event()
        def hold(cancel):
            entered.release()
            self.assertTrue(release.wait(5))
        self.hook = hold
        events, out = [threading.Event(), threading.Event()], []
        def run(event):
            try:
                out.append(self.read(event))
            except Rejected as error:
                out.append(str(error))
        workers = [threading.Thread(target=run, args=(e,)) for e in events]
        started = []
        try:
            # Hold each transport before starting the next worker. The fixture's
            # free() lock probe must not compete with the other worker's admission.
            for worker in workers:
                worker.start()
                started.append(worker)
                self.assertTrue(entered.acquire(timeout=3))
            before = len(self.log)
            with self.assertRaisesRegex(Rejected, '^canvas read unavailable$'):
                self.read()                                                     # third distinct Event: capped
            self.assertEqual(len(self.log), before)                             # no factory/credential call
            self.issue()                                                        # renewal under L
            self.assertTrue(all(e.is_set() for e in events))                    # caller Events requested to stop
        finally:
            release.set()
            for w in started:
                w.join(5)
        self.assertFalse(any(w.is_alive() for w in workers))
        self.assertEqual(out, ['canvas source read refused'] * 2)
        self.assertEqual(self.rows(), (0, 0, 0))
        self.assertEqual(self.s._reads, {})
        self.hook = lambda cancel: None
        self.assertEqual(self.b.source_snapshot(self.read()['source_id']).content, COURSE)
        # Known restore marker set while a fetch is held: refused, nothing admitted, renewal blocked.
        entered, release, out = threading.Event(), threading.Event(), []
        self.hook = lambda cancel: (entered.set(), release.wait(5))
        t = threading.Thread(target=run, args=(threading.Event(),))
        t.start()
        try:
            self.assertTrue(entered.wait(3))
            self.b.quarantine_restore()
        finally:
            release.set(); t.join(5)
        self.assertEqual(out, ['canvas source read refused'])
        self.assertEqual(self.rows(), (1, 1, 1))
        self.assertEqual(self.s.snapshot()['phase'], 'disabled')
        with self.assertRaisesRegex(Rejected, 'restore-unconfirmed'):
            self.issue()


class WitnessTests(Base):
    def test_parent_permit_and_grant_witnesses_each_independently_gate_old_sources(self):
        self.issue()
        sid = self.read()['source_id']
        with database(self.b.task_path) as db:
            permit = dict(db.execute('SELECT * FROM canvas_api_permits').fetchone())
        other_scope = json.dumps([{'operation': 'course', 'path': '/api/v1/courses/72'}])
        for column, value in (('origin', 'https://other.example.edu'), ('account_id', '43'), ('account_id', '042'),
                              ('requests', other_scope), ('requests', '[]'), ('requests', 'not json'),
                              ('store_epoch', str(uuid.uuid4())), ('expires', 0), ('expires', 'never')):
            self.sql('UPDATE canvas_api_permits SET %s=?' % column, (value,))
            with self.assertRaisesRegex(Rejected, '^canvas source provenance unavailable$', msg=(column, value)) as caught:
                self.b.source_snapshot(sid)
            self.assertIsNone(caught.exception.__context__)
            self.sql('UPDATE canvas_api_permits SET %s=?' % column, (permit[column],))
            self.assertEqual(self.b.source_snapshot(sid).content, COURSE)       # restoring the one field revives
        self.sql("UPDATE grants SET capability='source-fixture' WHERE id=?", (self.s._grant,))
        with self.assertRaisesRegex(Rejected, '^canvas source provenance unavailable$'):
            self.b.source_snapshot(sid)
        self.sql("UPDATE grants SET capability='canvas-api-read' WHERE id=?", (self.s._grant,))
        self.sql('DELETE FROM source_acquisitions')
        with self.assertRaisesRegex(Rejected, '^canvas source provenance unavailable$'):
            self.b.source_snapshot(sid)

    def test_fixture_paths_cannot_mint_api_grants_but_can_shadow_api_ids_recorded(self):
        self.issue()
        r = self.read()
        sid, child = r['source_id'], r['grant_id']
        for capability in ('canvas-api-read', 'canvas-api-source'):
            with self.assertRaises(Rejected):
                self.b.grant('x', capability)
        # Re-granting the child ID as a fixture bumps generation: the real source becomes stale, not revived.
        self.b.grant(child, 'source-fixture')
        with self.assertRaises(Rejected):
            self.b.source_snapshot(sid)
        # RECORDED (§59 R1): broker fixture registration does not reserve the canvas-api namespace or PROFILE;
        # it can overwrite the admitted ID with fixture bytes, dropping its acquisition witness.
        self.b.grant('fixture', 'source-fixture')
        self.b.register_source(sid, b'FORGED fixture bytes', PROFILE, 'fixture')
        shadow = self.b.source_snapshot(sid)
        self.assertEqual((shadow.revision, shadow.grant_id, shadow.content), (PROFILE, 'fixture', b'FORGED fixture bytes'))
        self.assertEqual(self.rows()[2], 0)
        with self.assertRaisesRegex(Rejected, '^canvas source unknown$'):
            self.s.forget(sid)
        from imperium.source_answers import SourceAnswers
        runtime = mock.Mock()
        with self.assertRaisesRegex(RuntimeFault, '^canvas-model-disabled$'):  # prefix still excludes the model
            SourceAnswers(self.b, runtime).answer(sid, 'explain', threading.Event())
        runtime.complete.assert_not_called()
        # RECORDED: inspect_state never reports a canvas-api source as eligible; tampered metadata in
        # forget() surfaces a non-Rejected AttributeError (SQL tamper only; no private bytes in it).
        self.read()
        with database(self.b.task_path) as db:
            api = db.execute("SELECT id FROM sources WHERE grant_id LIKE 'canvas-api-source:%'").fetchone()[0]
        rows = {row['id']: row for row in self.b.inspect_state()['sources']}
        self.assertIs(rows[api]['eligible'], False)
        self.sql('UPDATE source_acquisitions SET metadata=? WHERE source_id=?', ('[]', api))
        with self.assertRaises(AttributeError):
            self.s.forget(api)


class AuthorityTests(Base):
    def admitted(self):
        self.issue()
        return self.read()['source_id']

    def test_api_bytes_are_not_contact_link_quote_date_or_answer_authority(self):
        sid = self.admitted()
        snap = self.b.source_snapshot(sid)
        from imperium.source_contacts import source_contacts
        from imperium.source_links import source_links
        from imperium.source_quote_request import SourceQuoteRequest
        from imperium.source_answers import SourceAnswers
        from imperium.source_tutor import SourceTutor
        from imperium.source_day import SourceDayPlanner, DaySourceFault
        with self.assertRaisesRegex(RuntimeFault, '^contacts-profile$'):
            source_contacts(snap)                                               # address in bytes != recipient
        with self.assertRaises(RuntimeFault):
            source_links(snap)
        with self.assertRaisesRegex(RuntimeFault, '^quote-source-profile$'):
            SourceQuoteRequest(self.b).draft(sid, 'Explain.', threading.Event())
        with self.assertRaises(DaySourceFault):
            SourceDayPlanner(self.b).propose(sid)                               # "due Friday" is not a date
        runtime = mock.Mock()
        for reader in (SourceAnswers(self.b, runtime), SourceTutor(self.b, runtime)):
            with self.assertRaisesRegex(RuntimeFault, '^canvas-model-disabled$'):
                reader.answer(sid, 'explain', threading.Event())
        runtime.complete.assert_not_called()

    def test_api_citation_cannot_enter_generic_reviewed_planning(self):
        from imperium.reviewed_obligations import validate_citation
        snap = self.b.source_snapshot(self.admitted())
        raw = b'due Friday'; start = snap.content.find(raw)
        citation = dict(source_id=snap.source_id, revision=snap.revision, sha256=snap.sha256,
                        grant_generation=snap.generation, start=start, end=start+len(raw), offset_basis='utf8-bytes')
        with self.assertRaisesRegex(Rejected, 'dedicated field context'):
            validate_citation(snap, citation, raw.decode())

    def test_obligation_extraction_must_not_send_api_bytes_to_model_D1(self):
        # SUSPECTED DEFECT (§59 D1): SourceObligations' canvas exclusion covers only the old
        # selected-canvas profile, so read/storage-only API bytes reach runtime.complete.
        from imperium.source_obligations import SourceObligations
        sid = self.admitted()
        runtime = mock.Mock()
        runtime.complete.side_effect = RuntimeFault('synthetic-stop')
        try:
            SourceObligations(self.b, runtime).extract(sid)
        except RuntimeFault as error:
            reason = str(error)
        self.assertEqual((reason, runtime.complete.call_count), ('canvas-model-disabled', 0))


if __name__ == '__main__':
    unittest.main()
