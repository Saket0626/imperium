"""Decoded-part citations bind current supplied bytes in a disposable store."""
import base64
import hashlib
import json
import tempfile
import unittest
import uuid
from unittest import mock
from imperium.broker import Broker,Rejected,database
from imperium.gmail_message import decode_gmail_message
from imperium.reviewed_obligations import ReviewedObligations
from imperium.selected_uploads import UploadSession

class MessageReviewStoreTests(unittest.TestCase):
 def setUp(self):
    self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
    self.broker=Broker(self.temp.name);self.runtime=mock.Mock();self.upload=UploadSession(self.broker,self.runtime);self.addCleanup(self.upload.close)
    self.quote='If enrolled, reply café by Friday.'
    body=self.quote.encode();content=json.dumps(dict(id='synthetic',threadId='synthetic-thread',internalDate='1710000000000',snippet='SNIPPETONLY',payload=dict(mimeType='text/plain',body=dict(data=base64.urlsafe_b64encode(body).decode().rstrip('='),size=len(body)))),separators=(',',':'))
    prepared=self.upload.prepare('synthetic.json','message');self.identity=prepared['id']
    receipt=self.upload.admit(self.identity,'synthetic.json',[content[i:i+1024] for i in range(0,len(content),1024)],True,True,'message');self.snapshot=self.broker.source_snapshot(receipt['source_id'])
    part=decode_gmail_message(self.snapshot.content)['texts'][0]
    self.citation=dict(basis='gmail-decoded-part-v1',source_id=self.snapshot.source_id,revision=self.snapshot.revision,grant_generation=self.snapshot.generation,store_epoch=self.snapshot.store_epoch,resource_sha256=self.snapshot.sha256,part_path=part['path'],decoded_sha256=part['decoded_sha256'],quote_start=0,quote_end=len(body),offset_basis='decoded-utf8-bytes')
    self.human=dict(title='Reply',role='reply-needed',qualifier='If enrolled',applicability='unknown',signup='unknown',time_form='unresolved',date=None,start=None,end=None,earliest=None,deadline=None,minutes=None,priority=1,state='open',work_key=None)
    self.store=ReviewedObligations(self.broker)
 def admit(self,**kwargs):return self.store.admit(kwargs.get('identifier',str(uuid.uuid4())),kwargs.get('citation',self.citation),kwargs.get('quote',self.quote),kwargs.get('human',self.human))
 def test_exact_decoded_quote_replays_and_survives_reopen_without_inferred_timing(self):
    self.assertNotIn(self.quote.encode(),self.snapshot.content)
    saved=self.admit();self.assertFalse(saved['schedule_eligible'])
    self.assertTrue(self.admit(identifier=saved['id'])['idempotent'])
    loaded=ReviewedObligations(Broker(self.temp.name)).read([saved['id']])['rows'][0]
    self.assertEqual(loaded['citation'],self.citation);self.assertEqual(loaded['quote'],self.quote)
    self.assertEqual(loaded['human']['signup'],'unknown');self.assertEqual(loaded['human']['applicability'],'unknown')
    self.assertEqual(self.store.planning_inputs([saved['id']])['work'],[])
    self.assertEqual(self.broker.effects(),[]);self.runtime.complete.assert_not_called()
 def test_wrong_decoded_offsets_paths_and_raw_json_citation_write_nothing(self):
    invalid=[dict(self.citation,quote_start=1),dict(self.citation,part_path='payload/9'),dict(self.citation,extra=True),dict(self.citation,store_epoch='changed')]
    start=self.snapshot.content.index(b'SNIPPETONLY');invalid.append(dict(source_id=self.snapshot.source_id,revision=self.snapshot.revision,sha256=self.snapshot.sha256,grant_generation=self.snapshot.generation,start=start,end=start+11,offset_basis='utf8-bytes'))
    for citation in invalid:
        with self.subTest(citation=citation),self.assertRaises(Rejected):self.admit(citation=citation,quote='SNIPPETONLY' if 'start' in citation else self.quote,human=dict(self.human,qualifier=None) if 'start' in citation else self.human)
    self.assertEqual(self.store.inspect()['items'],[])
 def test_source_forget_and_new_epoch_remove_message_from_planning(self):
    saved=self.admit();self.upload.forget(self.identity,'message')
    self.assertEqual(self.store.read([saved['id']])['rows'],[])
    with self.assertRaises(Rejected):self.admit()
 def test_changed_store_epoch_refuses_replay_even_when_source_bytes_match(self):
    saved=self.admit()
    with self.broker.ownership(),database(self.broker.task_path) as db:db.execute("UPDATE meta SET value='new-synthetic-epoch' WHERE key='epoch'")
    self.assertEqual(self.store.read([saved['id']])['rows'],[])
    with self.assertRaises(Rejected):self.admit(identifier=saved['id'])
 def test_revoke_between_human_validation_and_owned_write_does_not_admit(self):
    from imperium.reviewed_inputs import validate_human
    def validate_then_revoke(quote,human):
        result=validate_human(quote,human);self.broker.revoke(self.snapshot.grant_id);return result
    with mock.patch('imperium.reviewed_inputs.validate_human',side_effect=validate_then_revoke):
        with self.assertRaises(Rejected):self.admit()
    self.assertEqual(self.store.inspect()['items'],[])

 def test_corrupt_stored_human_json_or_fields_are_omitted(self):
    saved=self.admit()
    for damaged in ['{bad',json.dumps(dict(self.human,title=''))]:
        with self.broker.ownership(),database(self.broker.task_path) as db:
            db.execute('UPDATE reviewed_obligations SET human=? WHERE id=?',(damaged,saved['id']))
        self.assertEqual(self.store.read([saved['id']])['rows'],[])
        self.assertEqual(self.store.planning_inputs([saved['id']])['work'],[])
    self.assertEqual(self.broker.effects(),[])
