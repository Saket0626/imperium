"""Selected synthetic Message snapshots: transfer, receipts, stale read and isolation."""
import base64
import json
import unittest
from unittest.mock import patch
from tests import test_upload_web as helpers
from imperium.selected_uploads import UploadSession
from imperium.runtime import RuntimeFault
from imperium.broker import Rejected
from imperium.reviewed_obligations import ReviewedObligations


def resource(text='Synthetic registration closes Friday.\nReply needed, not a confirmed signup.'):
    body=text.encode()
    return json.dumps({'id':'synthetic1','threadId':'thread1','internalDate':'1792790400000',
        'payload':{'mimeType':'text/plain','headers':[{'name':'Subject','value':'Synthetic test signup'}],
                   'body':{'size':len(body),'data':base64.urlsafe_b64encode(body).decode().rstrip('=')}}})


class MessageHTTPTests(unittest.TestCase):
    setUp=helpers.UploadHTTPTests.setUp
    tearDown=helpers.UploadHTTPTests.tearDown
    post=helpers.UploadHTTPTests.post
    raw=helpers.UploadHTTPTests.raw

    def attach(self,content=None):
        item=self.post({'cmd':'message-prepare','basename':'synthetic.json'})[1]
        content=resource() if content is None else content
        body=dict(id=item['id'],basename='synthetic.json',chunks=[content[i:i+1024] for i in range(0,len(content),1024)],human_selected=True,acknowledged=True)
        return item,body,self.raw(json.dumps(body),path='/api/selected-message')

    def test_snapshot_binding_forget_restart_and_no_other_authority(self):
        item,body,result=self.attach();saved=result[1]
        self.assertEqual(result[0],200);self.assertTrue(saved['eligible'])
        self.assertEqual(saved['kind'],'message');self.assertEqual(saved['source_id'],'message:'+item['id'])
        request=dict(cmd='message-preview',id=item['id'])
        preview=self.post(request)[1]
        self.assertEqual(preview['status'],'gmail-message');self.assertFalse(preview['schedule_eligible'])
        self.assertEqual(preview['resource_sha256'],saved['sha256'])
        self.assertIn('not a confirmed signup',preview['texts'][0]['text'])
        self.assertNotIn('batch_id',preview)
        for reader in [lambda: self.server.uploads.answers.answer(saved['source_id'],'Read'), lambda: self.server.uploads.obligations.extract(saved['source_id'])]:
            with self.assertRaisesRegex(RuntimeFault,'message-model-disabled'):reader()
        self.assertEqual(self.post({'cmd':'attachment-answer','id':item['id'],'question':'Read'})[1]['reason'],'attachment-unknown')
        self.assertEqual(ReviewedObligations(self.server.broker).inspect()['items'],[])
        self.assertEqual(UploadSession(self.server.broker,self.server.runtime).message_preview(item['id'])['resource_sha256'],saved['sha256'])
        self.assertEqual(self.post(dict(request,token='not-accepted'))[0],400)
        self.assertEqual(self.raw(json.dumps(request),path='/api',headers={'X-Imperium-Session':'wrong'})[0],403)
        self.assertEqual(self.post({'cmd':'message-list'})[1]['items'][0]['id'],item['id'])
        self.post({'cmd':'message-forget','id':item['id']})
        self.assertEqual(self.post(request)[1]['reason'],'attachment-excluded')
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])

    def test_partial_body_not_empty_inbox_and_rejected_inputs_do_not_store(self):
        html=json.loads(resource());html['payload']['mimeType']='text/html'
        item,body,response=self.attach(json.dumps(html))
        self.assertEqual(response[1]['status'],'attachment-stored')
        result=self.post({'cmd':'message-preview','id':item['id']})[1]
        self.assertEqual(result['coverage'],'partial');self.assertEqual(result['texts'],[])
        count=len(self.server.uploads.inspect('message')['items'])
        for content in ['{}','{"id":"x","id":"y","threadId":"z"}']:
            self.assertEqual(self.attach(content)[2][1]['status'],'rejected')
        self.assertEqual(len(self.server.uploads.inspect('message')['items']),count)
        fresh,body,_=self.attach()
        changed=dict(body);changed['chunks']=[resource('Different synthetic data.')]
        self.assertEqual(self.raw(json.dumps(changed),path='/api/selected-message')[1]['reason'],'attachment-replay-conflict')
        self.assertEqual(self.predictor.starts,0)

    def test_cancel_and_hash_mutation_discard_late_result(self):
        item,_,_=self.attach();session=self.server.uploads
        from imperium.gmail_message import decode_gmail_message
        def canceled(content):
            session.cancel()
            return decode_gmail_message(content)
        with patch('imperium.gmail_message.decode_gmail_message',side_effect=canceled):
            with self.assertRaisesRegex(RuntimeFault,'attachment-canceled'):session.message_preview(item['id'])
        from imperium.broker import database
        def replaced(content):
            with database(self.server.broker.task_path) as db:
                db.execute('UPDATE sources SET content=? WHERE id=?',(b'changed', 'message:'+item['id']))
            return decode_gmail_message(content)
        with patch('imperium.gmail_message.decode_gmail_message',side_effect=replaced):
            with self.assertRaisesRegex(Rejected,'source digest mismatch'):session.message_preview(item['id'])
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])

    def test_message_transfer_scope_flags_and_revision_are_checked_before_read(self):
        for name in ['../email.json','/email.json','email.txt','.json','bad\n.json']:
            self.assertEqual(self.post({'cmd':'message-prepare','basename':name})[1]['status'],'rejected')
        item,body,_=self.attach()
        for key in ['human_selected','acknowledged']:
            other=self.post({'cmd':'message-prepare','basename':'synthetic.json'})[1]
            denied=dict(body,id=other['id']);denied[key]=False
            self.assertEqual(self.raw(json.dumps(denied),path='/api/selected-message')[1]['status'],'rejected')
        from imperium.broker import database
        with database(self.server.broker.task_path) as db:
            db.execute('UPDATE sources SET revision=? WHERE id=?',('wrong-revision','message:'+item['id']))
        with patch('imperium.gmail_message.decode_gmail_message') as decoder:
            self.assertEqual(self.post({'cmd':'message-preview','id':item['id']})[1]['reason'],'attachment-excluded')
            decoder.assert_not_called()
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])
