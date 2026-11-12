"""Synthetic calendar snapshots through owned store/review; no model/account."""
import json
import sqlite3
import tempfile
import unittest
from unittest import mock

from imperium.broker import Broker, Rejected, database
from imperium.review_conversation import ReviewConversation
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import UploadSession
from imperium.source_answers import SourceAnswers
from imperium.source_obligations import SourceObligations


def calendar(body=None):
    return ('BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:synthetic\r\n'+(body or
        'BEGIN:VEVENT\r\nUID:test\r\nSUMMARY:Synthetic class\r\n'
        'DTSTART:20300101T150000Z\r\nDTEND:20300101T160000Z\r\nEND:VEVENT\r\n')+
        'END:VCALENDAR\r\n')


class CalendarAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.broker=Broker(self.temp.name);self.runtime=mock.Mock()
        self.uploads=UploadSession(self.broker,self.runtime)
        self.addCleanup(self.uploads.close)
        self.review=ReviewConversation(self.uploads)

    def attach(self, text=None):
        prepared=self.uploads.prepare('synthetic.ics','calendar')
        text=text or calendar()
        chunks=[text[i:i+1024] for i in range(0,len(text),1024)]
        receipt=self.uploads.admit(prepared['id'],'synthetic.ics',chunks,True,True,'calendar')
        return prepared['id'],receipt

    def test_distinct_atomic_persistent_receipts_and_no_model_routes(self):
        identity,receipt=self.attach()
        self.assertEqual(receipt['source_id'],'calendar:'+identity)
        self.assertEqual(receipt['grant_id'],'calendar-upload:'+identity)
        self.assertEqual(receipt['kind'],'calendar')
        self.assertEqual(self.broker.status()['mode'],'local-prototype')
        self.assertEqual(self.broker.status()['selected_text'],'none admitted')
        self.assertIn('no calendar sync',self.broker.status()['selected_calendar'])
        self.assertEqual(self.uploads.inspect()['items'],[])
        self.assertEqual(self.uploads.inspect('calendar')['items'][0]['id'],identity)
        snapshot=self.broker.source_snapshot(receipt['source_id'])
        self.assertEqual(snapshot.content,calendar().encode())
        self.assertEqual(snapshot.revision,'selected-calendar-v1')
        with database(self.broker.task_path) as db:
            grant=db.execute('SELECT capability FROM grants WHERE id=?',(receipt['grant_id'],)).fetchone()
            self.assertEqual(grant[0],'selected-calendar')
        repeated=self.uploads.admit(identity,'synthetic.ics',[calendar()],True,True,'calendar')
        self.assertTrue(repeated['idempotent'])
        with self.assertRaisesRegex(RuntimeFault,'replay-conflict'):
            self.uploads.admit(identity,'synthetic.ics',[calendar().replace('test','changed')],True,True,'calendar')
        with self.assertRaisesRegex(RuntimeFault,'attachment-canceled'):
            self.uploads.admit(identity,'synthetic.ics',[calendar()],True,True)
        again=UploadSession(Broker(self.temp.name),self.runtime)
        try:self.assertTrue(again.calendars.receipt(identity)['eligible'])
        finally:again.close()
        for method,args in [(SourceAnswers(self.broker,self.runtime).answer,(receipt['source_id'],'What?')),
                            (SourceObligations(self.broker,self.runtime).extract,(receipt['source_id'],))]:
            with self.assertRaisesRegex(RuntimeFault,'calendar-model-disabled'):method(*args)
        self.runtime.complete.assert_not_called();self.assertEqual(self.broker.effects(),[])

    def test_review_never_infers_role_and_confirm_then_forget(self):
        identity,receipt=self.attach()
        result=self.uploads.candidates(identity,'calendar')
        self.assertEqual(result['coverage'],'complete')
        row=result['candidates'][0]
        self.assertIsNone(row['role']);self.assertFalse(row['schedule_eligible'])
        self.assertEqual(row['quote'].encode(),calendar().encode()[row['citation']['start']:row['citation']['end']])
        draft=self.review.open(identity,result['batch_id'],0)
        def say(text):
            nonlocal draft
            draft=self.review.message(draft['draft_id'],draft['version'],text)
            return draft
        with self.assertRaisesRegex(RuntimeFault,'review-text-phrase'):say('confirm review')
        say('use suggested title and role')
        self.assertEqual(draft['next_field'],'role');self.assertIsNone(draft['human']['role'])
        for text in ['class','applies','not required','exact time','2030-01-01T15:00:00Z','2030-01-01T16:00:00Z']:
            say(text)
        self.assertEqual(draft['status'],'review-preview');self.assertFalse(draft['written'])
        store=ReviewedObligations(self.broker)
        self.assertEqual(store.inspect()['items'],[])
        say('confirm review');rid=draft['receipt']['id']
        self.assertNotIn('enrollment',draft['human'])
        proposal=store.propose([rid],'2030-01-01T14:00:00Z','2030-01-01T17:00:00Z')
        self.assertEqual(len(proposal['proposal']['blocks']),1)
        self.assertEqual(proposal['effects'],[])
        self.uploads.forget(identity,'calendar')
        after=store.propose([rid],'2030-01-01T14:00:00Z','2030-01-01T17:00:00Z')
        self.assertEqual(after['proposal']['blocks'],[])
        self.assertEqual(after['omitted'][0]['reason'],'source-or-grant-stale')
        with self.assertRaisesRegex(RuntimeFault,'candidate-stale'):
            self.uploads.selected_candidate(identity,result['batch_id'],0)
        self.runtime.complete.assert_not_called()

    def test_cancel_keeps_stored_grant_but_drops_prepared_and_batch(self):
        identity,receipt=self.attach();found=self.uploads.candidates(identity,'calendar')
        prepared=self.uploads.prepare('next.ics','calendar')
        self.uploads.cancel()
        self.assertTrue(self.uploads.calendars.receipt(identity)['eligible'])
        with self.assertRaisesRegex(RuntimeFault,'attachment-canceled'):
            self.uploads.admit(prepared['id'],'next.ics',[calendar()],True,True,'calendar')
        with self.assertRaisesRegex(RuntimeFault,'candidate-stale'):
            self.uploads.selected_candidate(identity,found['batch_id'],0)
        self.broker.quarantine_restore()
        with self.assertRaisesRegex(RuntimeFault,'attachment-excluded'):
            self.uploads.candidates(identity,'calendar')

    def test_atomic_failure_rolls_back_all_calendar_records(self):
        with database(self.broker.task_path) as db:
            db.execute("CREATE TRIGGER fail_calendar BEFORE INSERT ON selected_calendar_uploads BEGIN SELECT RAISE(ABORT,'synthetic'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.attach()
        with database(self.broker.task_path) as db:
            for table in ['grants','sources','source_acquisitions','selected_calendar_uploads']:
                self.assertEqual(db.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
        self.assertEqual(self.broker.effects(),[])

    def test_one_hundred_rows_and_partial_coverage_no_six_row_truncation(self):
        supported=''.join('BEGIN:VEVENT\r\nUID:'+str(i)+'\r\nDTSTART:20300101T150000Z\r\nEND:VEVENT\r\n' for i in range(99))
        identity,_=self.attach(calendar(supported+'BEGIN:VTODO\r\nUID:todo\r\nEND:VTODO\r\n'))
        found=self.uploads.candidates(identity,'calendar')
        self.assertEqual(len(found['candidates']),99);self.assertEqual(found['coverage'],'partial')
        self.assertEqual(len(found['unparsed']),1)
        row,snapshot=self.uploads.selected_candidate(identity,found['batch_id'],98)
        self.assertIn('UID:98',row['quote']);self.assertEqual(snapshot.source_id,'calendar:'+identity)
        self.runtime.complete.assert_not_called()
