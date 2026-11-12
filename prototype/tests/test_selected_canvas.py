"""Acknowledged synthetic Canvas snapshots through real local HTTP/store paths."""
import json
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch, Mock

from imperium.broker import Rejected, database
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import UploadSession
from imperium.reviewed_obligations import ReviewedObligations
from tests import test_upload_web as helpers
from tests import test_message_obligations as transfer


class CanvasHTTPTests(unittest.TestCase):
    setUp=helpers.UploadHTTPTests.setUp
    tearDown=helpers.UploadHTTPTests.tearDown
    post=helpers.UploadHTTPTests.post
    raw=helpers.UploadHTTPTests.raw

    def attach(self, content=None):
        prepared=self.post({'cmd':'canvas-prepare','basename':'synthetic.json'})[1]
        content=(Path(__file__).resolve().parents[1]/'fixtures/canvas-assignment.json').read_bytes() if content is None else content
        body=dict(id=prepared['id'],basename='synthetic.json',chunks=transfer._chunks(content),human_selected=True,acknowledged=True)
        return prepared,body,self.raw(json.dumps(body),path='/api/selected-canvas')

    def test_exact_snapshot_metadata_fields_and_restart_without_model_or_planning(self):
        prepared,body,(status,saved)=self.attach()
        self.assertEqual(status,200);self.assertTrue(saved['eligible'])
        self.assertEqual(saved['kind'],'canvas')
        self.assertEqual(saved['source_id'],'canvas:'+prepared['id'])
        self.predictor.complete=Mock(side_effect=AssertionError('no model'))
        preview=self.post({'cmd':'canvas-preview','id':prepared['id']})[1]
        self.assertEqual(preview['status'],'canvas-assignment-snapshot')
        self.assertEqual(preview['assignment']['id'],'9007199254740993')
        self.assertEqual(preview['fields']['/lock_at'],{'state':'missing'})
        self.assertEqual(preview['resource_sha256'],saved['sha256'])
        self.assertEqual(len(preview['field_citations']),11)
        self.assertEqual(preview['review_evidence']['fields'],preview['fields'])
        self.assertEqual(preview['review_evidence']['citations'],preview['field_citations'])
        self.assertIs(preview['review_evidence']['schedule_eligible'],False)
        self.assertNotIn('SYNTHETIC-PRIVATE-GRADE',json.dumps(preview))
        self.assertNotIn('batch_id',preview)
        reopened=UploadSession(self.server.broker,self.server.runtime);self.addCleanup(reopened.close)
        self.assertEqual(reopened.canvas_preview(prepared['id'])['resource_sha256'],saved['sha256'])
        self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])
        self.assertEqual(self.server.broker.effects(),[])
        self.assertEqual(self.predictor.starts,0);self.predictor.complete.assert_not_called()

    def test_closed_routes_scope_flags_replay_and_forget(self):
        prepared,body,(_,saved)=self.attach()
        self.assertTrue(self.raw(json.dumps(body),path='/api/selected-canvas')[1]['idempotent'])
        changed=dict(body,chunks=['{}'])
        self.assertEqual(self.raw(json.dumps(changed),path='/api/selected-canvas')[1]['status'],'rejected')
        query={'cmd':'canvas-preview','id':prepared['id']}
        self.assertEqual(self.post(dict(query,path='/private/not-read'))[0],400)
        self.assertEqual(self.raw(json.dumps(query),path='/api',headers={'X-Imperium-Session':'wrong'})[0],403)
        self.assertEqual(self.post({'cmd':'canvas-list'})[1]['items'][0]['id'],prepared['id'])
        self.assertEqual(self.post({'cmd':'attachment-answer','id':prepared['id'],'question':'read'})[1]['reason'],'attachment-unknown')
        self.assertEqual(self.post({'cmd':'message-preview','id':prepared['id']})[1]['reason'],'attachment-unknown')
        for reader in [lambda:self.server.uploads.answers.answer(saved['source_id'],'read'),lambda:self.server.uploads.obligations.extract(saved['source_id'])]:
            with self.assertRaisesRegex(RuntimeFault,'canvas-model-disabled'):reader()
        self.post({'cmd':'canvas-forget','id':prepared['id']})
        self.assertEqual(self.post(query)[1]['reason'],'attachment-excluded')
        self.assertFalse(self.post({'cmd':'canvas-list'})[1]['items'][0]['eligible'])
        self.assertEqual(self.raw(json.dumps(body),path='/api/selected-canvas')[1]['reason'],'attachment-canceled')

    def test_bad_names_flags_invalid_resources_and_transfer_bound_do_not_store(self):
        for name in ['../file.json','/file.json','.json','file.txt','bad\n.json']:
            self.assertEqual(self.post({'cmd':'canvas-prepare','basename':name})[1]['status'],'rejected')
        for content in [b'{}',b'{"id":1,"id":2}',b'[]']:
            self.assertEqual(self.attach(content)[2][1]['status'],'rejected')
        prepared=self.post({'cmd':'canvas-prepare','basename':'synthetic.json'})[1]
        fixture=(Path(__file__).resolve().parents[1]/'fixtures/canvas-assignment.json').read_text()
        base=dict(id=prepared['id'],basename='synthetic.json',chunks=[fixture],human_selected=True,acknowledged=True)
        for key in ['human_selected','acknowledged']:
            self.assertEqual(self.raw(json.dumps(dict(base,**{key:False})),path='/api/selected-canvas')[1]['status'],'rejected')
        self.assertEqual(self.raw(json.dumps(dict(base,chunks=['x'*1024]*17)),path='/api/selected-canvas')[1]['status'],'rejected')
        self.assertEqual(self.server.uploads.inspect('canvas')['items'],[])

    def test_cancel_forget_and_changed_hash_discard_read(self):
        prepared,_,_=self.attach();session=self.server.uploads
        from imperium.canvas_assignment import decode_canvas_assignment
        def canceled(content):
            session.cancel();return decode_canvas_assignment(content)
        with patch('imperium.canvas_assignment.decode_canvas_assignment',side_effect=canceled):
            with self.assertRaisesRegex(RuntimeFault,'attachment-canceled'):session.canvas_preview(prepared['id'])
        def replaced(content):
            with database(self.server.broker.task_path) as db:
                db.execute('UPDATE sources SET content=? WHERE id=?',(b'changed','canvas:'+prepared['id']))
            return decode_canvas_assignment(content)
        with patch('imperium.canvas_assignment.decode_canvas_assignment',side_effect=replaced):
            with self.assertRaisesRegex(Rejected,'source digest mismatch'):session.canvas_preview(prepared['id'])
        other,_,_=self.attach()
        def forgotten(content):
            session.forget(other['id'],'canvas');return decode_canvas_assignment(content)
        with patch('imperium.canvas_assignment.decode_canvas_assignment',side_effect=forgotten):
            with self.assertRaises(Rejected):session.canvas_preview(other['id'])
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])

    def test_raw_json_cannot_bypass_future_field_review_admission(self):
        prepared,_,(_,saved)=self.attach();source=self.server.broker.source_snapshot(saved['source_id'])
        quote='SYNTHETIC coastal-ecology report';raw=quote.encode();start=source.content.index(raw)
        citation=dict(source_id=source.source_id,revision=source.revision,sha256=source.sha256,
            grant_generation=source.generation,start=start,end=start+len(raw),offset_basis='utf8-bytes')
        human=dict(title='Report',role='assignment-due',qualifier=None,applicability='unknown',signup='unknown',
            time_form='unresolved',date=None,start=None,end=None,earliest=None,deadline=None,minutes=None,priority=1,state='open',work_key=None)
        store=ReviewedObligations(self.server.broker)
        with self.assertRaisesRegex(Rejected,'Canvas admission requires dedicated field context'):
            store.admit(str(uuid.uuid4()),citation,quote,human)
        self.assertEqual(store.inspect()['items'],[])

    def test_profile_or_epoch_exclusion_precedes_decode(self):
        prepared,_,_=self.attach()
        with database(self.server.broker.task_path) as db:
            db.execute('UPDATE sources SET revision=? WHERE id=?',('wrong','canvas:'+prepared['id']))
        with patch('imperium.canvas_assignment.decode_canvas_assignment') as decoder:
            self.assertEqual(self.post({'cmd':'canvas-preview','id':prepared['id']})[1]['reason'],'attachment-excluded')
            decoder.assert_not_called()
        self.assertEqual(self.predictor.starts,0)


if __name__=='__main__':unittest.main()
