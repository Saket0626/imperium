"""Atomic selected-text payloads in disposable stores; no real files/model."""
import json
import sqlite3
import tempfile
import threading
import unittest
import uuid
from unittest import mock
from imperium.broker import Broker, Rejected, database
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import SelectedUploads, UploadSession


class SelectedUploadTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='imperium-upload-')
        self.broker=Broker(self.tmp.name)
        self.runtime=mock.Mock()
        self.session=UploadSession(self.broker,self.runtime)
        self.store=self.session.store
        self.identity=str(uuid.uuid4())
        self.text='Synthetic essay due December 3. No registration or real class is implied.'
    def tearDown(self):self.session.close();self.tmp.cleanup()
    def admit(self,identity=None,text=None):
        return self.store.admit(identity or self.identity,'note.txt',[text or self.text],True,True)
    def test_atomic_scope_persistence_and_metadata_only_replay(self):
        result=self.admit();self.assertTrue(result['eligible'])
        snapshot=self.broker.source_snapshot(result['source_id'])
        self.assertEqual(snapshot.content,self.text.encode())
        self.assertEqual(self.admit()['grant_id'],result['grant_id'])
        self.assertTrue(self.admit()['idempotent'])
        self.assertEqual(self.broker.status()['mode'],'local-prototype')
        with self.assertRaisesRegex(Rejected,'unsupported'):self.broker.grant('arbitrary','selected-text')
        self.assertNotIn(self.text,str(self.store.inspect()))
        again=SelectedUploads(Broker(self.tmp.name)).receipt(self.identity)
        self.assertEqual(again['sha256'],result['sha256'])
        self.assertEqual(self.broker.effects(),[])
        with self.assertRaisesRegex(RuntimeFault,'replay-conflict'):self.admit(text='Different synthetic source')
        self.assertEqual(self.broker.source_snapshot(result['source_id']).content,snapshot.content)
    def test_write_failure_rolls_back_grant_source_and_receipt(self):
        with database(self.broker.task_path) as db:
            db.execute("CREATE TRIGGER fail_upload BEFORE INSERT ON selected_uploads BEGIN SELECT RAISE(ABORT,'synthetic-fault'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.admit()
        with database(self.broker.task_path) as db:
            for table in ('selected_uploads','grants','sources','source_acquisitions'):
                self.assertEqual(db.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
    def test_forget_replay_and_regrant_cannot_resurrect_source(self):
        result=self.admit();self.store.forget(self.identity)
        self.assertFalse(self.admit()['eligible'])
        with self.assertRaises(Rejected):self.broker.source_snapshot(result['source_id'])
        self.broker.grant(result['grant_id'],'source-fixture')
        self.assertFalse(self.store.receipt(self.identity)['eligible'])
        with self.assertRaises(Rejected):self.broker.source_snapshot(result['source_id'])
        self.broker.quarantine_restore()
        with self.assertRaisesRegex(Rejected,'restore-unconfirmed'):self.admit(identity=str(uuid.uuid4()))
    def test_bad_consent_ids_or_chunks_never_write(self):
        for value in [False,1,'yes',None]:
            with self.assertRaises(Exception):self.store.admit(self.identity,'note.txt',['SYNTHETIC_PRIVATE_CANARY'],True,value)
        with self.assertRaisesRegex(RuntimeFault,'attachment-id'):self.store.admit({},'note.txt',['x'],True,True)
        with self.assertRaises(Exception):self.store.admit(self.identity,'note.txt',['x'*1025],True,True)
        self.assertEqual(self.store.inspect()['items'],[])
        self.assertEqual(self.broker.inspect_state()['grants'],[])
    def test_session_cancel_close_and_label_binding_prevent_commit(self):
        p=self.session.prepare('note.txt');self.session.cancel()
        with self.assertRaisesRegex(RuntimeFault,'attachment-canceled'):self.session.admit(p['id'],'note.txt',[self.text],True,True)
        p=self.session.prepare('note.txt')
        with self.assertRaisesRegex(RuntimeFault,'attachment-canceled'):self.session.admit(p['id'],'other.md',[self.text],True,True)
        self.session.close()
        with self.assertRaisesRegex(RuntimeFault,'attachment-closed'):self.session.prepare('note.txt')
        with self.assertRaisesRegex(RuntimeFault,'attachment-closed'):self.session.admit(p['id'],'note.txt',[self.text],True,True)
        self.assertEqual(self.store.inspect()['items'],[])
    def test_answer_freshness_history_and_injection_data(self):
        result=self.admit()
        self.runtime.complete.return_value=FixtureCompletion(json.dumps({'answer':'December 3.','quote':'Synthetic essay due December 3.'}),.01)
        answer=self.session.answer(self.identity,'When is the synthetic essay due?')
        self.assertEqual(answer['citation']['source_id'],result['source_id'])
        self.assertIn('No tools or actions',self.runtime.complete.call_args.args[0])
        self.assertEqual(self.broker.effects(),[])
        def revoke(*args,**kwargs):
            self.store.forget(self.identity)
            raise RuntimeFault('PRIVATE_ERROR_CANARY')
        with mock.patch.object(self.session.answers,'answer',side_effect=revoke):
            with self.assertRaisesRegex(Rejected,'source grant denied'):self.session.answer(self.identity,'Read this')
        self.runtime.reset_mock()
        with self.assertRaisesRegex(RuntimeFault,'attachment-excluded'):self.session.answer(self.identity,'Read this')
        self.runtime.complete.assert_not_called()
    def test_cancel_during_answer_discards_result(self):
        self.admit();entered,release=threading.Event(),threading.Event();failures=[]
        def complete(*args,**kwargs):
            entered.set();release.wait(2)
            return FixtureCompletion(json.dumps({'answer':'December 3.','quote':'Synthetic essay due December 3.'}),.01)
        self.runtime.complete.side_effect=complete
        def run():
            try:self.session.answer(self.identity,'Due?')
            except RuntimeFault as e:failures.append(str(e))
        t=threading.Thread(target=run);t.start();self.assertTrue(entered.wait(2))
        try:self.session.cancel()
        finally:release.set();t.join(2)
        self.assertFalse(t.is_alive());self.assertEqual(failures,['attachment-canceled'])
        self.assertTrue(self.store.receipt(self.identity)['eligible'])
