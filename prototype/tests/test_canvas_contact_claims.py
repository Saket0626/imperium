"""Typed roster contacts cannot borrow addresses or authorize account actions."""
import dataclasses
import hashlib
import json
import tempfile
import unittest
from imperium.broker import Broker
from imperium.contact_drafts import ContactDraftSession
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import SelectedUploads
from imperium.source_contacts import source_contacts
from tests.test_canvas_course_uploads import resources, wrapper, chunks

ID='00000000-0000-4000-8000-000000000071'

class CanvasContactClaimsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.b=Broker(self.tmp.name);self.store=SelectedUploads(self.b,'canvas-roster')
    def admit(self,parts=None):
        r=self.store.admit(ID,'roster.json',chunks(wrapper(parts)),True,True)
        return self.b.source_snapshot(r['source_id'])
    def test_exact_email_field_provenance_and_unresolved_role_without_plain_model_context(self):
        s=self.admit();p=source_contacts(s);r=p['candidates'][0]
        self.assertEqual(r['address_claim'],'teacher@example.test');self.assertIsNone(r['complete_plain_context'])
        self.assertEqual(r['citation']['wrapper_sha256'],s.sha256)
        self.assertEqual(r['citation']['field']['resource_sha256'],hashlib.sha256(resources()[2].encode()).hexdigest())
        self.assertEqual(r['citation']['field']['pointer'],'/0/email')
        canonical=json.dumps(r['quote'],ensure_ascii=False,separators=(',',':')).encode()
        self.assertEqual(r['citation']['field']['value_sha256'],hashlib.sha256(canonical).hexdigest())
        self.assertEqual(r['citation']['store_epoch'],s.store_epoch)
        self.assertIn('date-applicability',r['unresolved']);self.assertIn('not verified',r['role'])
        for key in ['course_selected','contact_verified','recipient_bound','send_capable','schedule_eligible']:self.assertIs(p[key],False)
        self.assertEqual(p['effects'],[])
    def test_no_json_regex_login_name_or_unmatched_user_fallback(self):
        parts=resources();parts[2]=json.dumps([{'id':2,'name':'name@example.test','login_id':'login@example.test','bio':'bio@example.test'}, {'id':3,'name':'Other','email':'other@example.test'}])
        p=source_contacts(self.admit(parts));self.assertEqual(p['candidates'],[])
        self.assertNotIn('@',json.dumps(p));self.assertEqual(p['omitted_tokens'],1)
    def test_sections_remain_distinct_and_contact_count_refuses_whole_packet(self):
        for n in (2,11):
            with tempfile.TemporaryDirectory() as root:
                b=Broker(root);parts=resources();parts[1]=json.dumps([dict(id=i+1,course_id=71,user_id=2,type='TeacherEnrollment',course_section_id=i+10) for i in range(n)])
                st=SelectedUploads(b,'canvas-roster');r=st.admit(ID,'roster.json',chunks(wrapper(parts)),True,True);s=b.source_snapshot(r['source_id'])
                if n==11:
                    with self.assertRaisesRegex(RuntimeFault,'count-bound'):source_contacts(s)
                else:
                    p=source_contacts(s);self.assertEqual(len(p['candidates']),2)
                    self.assertNotEqual(p['candidates'][0]['enrollment_claim'],p['candidates'][1]['enrollment_claim'])
    def test_wrapper_profile_grant_hash_and_epoch_are_all_bound(self):
        s=self.admit()
        for edit in [dict(grant_id='upload:'+ID),dict(revision='selected-text-v1'),dict(store_epoch=''),dict(content=s.content+b' ',sha256=s.sha256)]:
            with self.assertRaises(RuntimeFault):source_contacts(dataclasses.replace(s,**edit))
    def test_explicit_bound_local_body_is_literal_and_forget_revokes_reuse(self):
        s=self.admit();c=ContactDraftSession(self.b);self.addCleanup(c.close)
        p=c.preview(s.source_id);bound=c.bind(p['review_id'],s.source_id,0,True,True)
        body='My exact words about next Wednesday; no date resolved.'
        d=c.draft(bound['binding_id'],s.source_id,body)
        self.assertEqual(d['body'],body);self.assertEqual(d['to_claim'],'teacher@example.test')
        self.assertFalse(d['account_write']);self.assertFalse(d['send_capable']);self.assertEqual(self.b.effects(),[])
        self.store.forget(ID)
        with self.assertRaises(RuntimeFault):c.draft(bound['binding_id'],s.source_id,body)
        self.assertIsNone(c._binding)

if __name__=='__main__':unittest.main()
