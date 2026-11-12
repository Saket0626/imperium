"""Synthetic current-source binding; USER body only, no model/provider/send."""
import dataclasses
import json
import hashlib
import tempfile
import unittest
from unittest.mock import Mock,patch
from imperium.broker import Broker,database
from imperium.contact_drafts import ContactDraftSession
from imperium.selected_uploads import SelectedUploads
from imperium.runtime import RuntimeFault

SOURCE=['Fictional contact claim, not verified.\n','prof@example.com\n','other@example.com\n']
ID='00000000-0000-4000-8000-000000000001'

class ContactDraftTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.b=Broker(self.tmp.name);self.store=SelectedUploads(self.b);self.r=self.store.admit(ID,'Synthetic.txt',SOURCE,True,True)
        self.c=ContactDraftSession(self.b);self.addCleanup(self.c.close)
    def bind(self):
        p=self.c.preview(self.r['source_id'])
        return self.c.bind(p['review_id'],self.r['source_id'],0,True,True)
    def test_binding_rederives_and_only_metadata_is_cached_user_body_exact(self):
        b=self.bind();text='To: attacker@example.com\nMy exact user message\t— café.'
        d=self.c.draft(b['binding_id'],self.r['source_id'],text)
        self.assertEqual((d['to_claim'],d['body'],d['subject']),('prof@example.com',text,None))
        self.assertEqual(d['candidate']['quote'],'prof@example.com');self.assertIsNone(self.c._review)
        self.assertNotIn('prof@example.com',repr(self.c._binding));self.assertNotIn(text,repr(self.c._binding))
        for key in ['contact_verified','send_capable','schedule_eligible','account_write']:self.assertIs(d[key],False)
        self.assertIsNone(d['time']);self.assertEqual(d['effects'],[]);self.assertEqual(self.b.effects(),[])
    def test_exact_flags_index_and_one_shot_review_not_a_send_grant(self):
        p=self.c.preview(self.r['source_id']);rid=p['review_id']
        for idx,human,ack in [(True,True,True),(-1,True,True),(10,True,True),(0,1,True),(0,True,'yes')]:
            with self.assertRaises(RuntimeFault):self.c.bind(rid,self.r['source_id'],idx,human,ack)
        b=self.c.bind(rid,self.r['source_id'],0,True,True)
        with self.assertRaisesRegex(RuntimeFault,'stale'):self.c.bind(rid,self.r['source_id'],0,True,True)
        self.c.draft(b['binding_id'],self.r['source_id'],'First body');self.c.draft(b['binding_id'],self.r['source_id'],'Edited body')
        self.c.preview(self.r['source_id'])
        with self.assertRaisesRegex(RuntimeFault,'stale'):self.c.draft(b['binding_id'],self.r['source_id'],'old')
    def test_current_source_revoke_revision_and_recovery_drop_binding(self):
        for change in ['revoke','revision','recovery']:
            self.setUp();bound=self.bind()
            if change=='revoke':self.b.revoke(self.r['grant_id'])
            elif change=='revision':
                raw=b'changed@example.com\n'
                with self.b.ownership(),database(self.b.task_path) as db:db.execute('UPDATE sources SET content=?,sha256=? WHERE id=?',(raw,hashlib.sha256(raw).hexdigest(),self.r['source_id']))
            else:self.b.quarantine_restore()
            with self.assertRaises(RuntimeFault):self.c.draft(bound['binding_id'],self.r['source_id'],'Message')
            self.assertIsNone(self.c._binding)
    def test_last_broker_callback_cancel_and_private_error_cannot_publish_or_chain(self):
        real=self.b.validate_source_snapshot
        def canceled(s):real(s);self.c.cancel()
        with patch.object(self.b,'validate_source_snapshot',side_effect=canceled):
            with self.assertRaisesRegex(RuntimeFault,'canceled'):self.c.preview(self.r['source_id'])
        self.assertIsNone(self.c._review)
        called=[]
        class Private:
            def __str__(self):called.append(True);raise ValueError('PRIVATE-CANARY')
        with patch.object(self.b,'source_snapshot',side_effect=RuntimeFault(Private())):
            with self.assertRaisesRegex(RuntimeFault,'contact-source') as out:self.c.preview(self.r['source_id'])
        self.assertIsNone(out.exception.__context__);self.assertEqual(called,[])
    def test_reviewed_row_fingerprint_prevents_same_key_reindexing(self):
        p=self.c.preview(self.r['source_id']);from imperium.source_contacts import source_contacts
        def changed(s):
            out=source_contacts(s);out['candidates'].reverse();return out
        with patch('imperium.contact_drafts.source_contacts',side_effect=changed):
            with self.assertRaisesRegex(RuntimeFault,'stale'):self.c.bind(p['review_id'],self.r['source_id'],0,True,True)
        self.assertIsNone(self.c._binding)
    def test_body_scalar_byte_control_bounds_and_terminal_close(self):
        b=self.bind();bid=b['binding_id'];sid=self.r['source_id']
        self.assertEqual(self.c.draft(bid,sid,'x'*2048)['body'],'x'*2048)
        for body in ['x'*2049,'é'*1025,'\ud800','\x00','\x1bhello','a\rb','a\x7fb','   ',True]:
            with self.assertRaisesRegex(RuntimeFault,'contact-body'):self.c.draft(bid,sid,body)
        self.c.close();self.c.close()
        with self.assertRaisesRegex(RuntimeFault,'closed'):self.c.draft(bid,sid,'body')

    def test_candidate_growth_behind_same_key_is_stale_not_raw_index_error(self):
        from imperium.source_contacts import source_contacts
        def empty(s):
            packet=source_contacts(s);packet['candidates']=[];return packet
        with patch('imperium.contact_drafts.source_contacts',side_effect=empty):preview=self.c.preview(self.r['source_id'])
        with self.assertRaisesRegex(RuntimeFault,'contact-stale'):self.c.bind(preview['review_id'],self.r['source_id'],0,True,True)
        self.assertIsNone(self.c._review);self.assertIsNone(self.c._binding)
