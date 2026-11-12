import hashlib
import json
import tempfile
import threading
import unittest
from unittest.mock import Mock

from imperium.broker import Broker, Rejected
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.source_draft import SourceDraft, PROFILE


class SourceDraftTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.b = Broker(self.tmp.name); self.b.grant('selected', 'source-fixture')
        self.raw = '⭐ SIMULATED exercise: sales240 minus costs134.\r\nOne fictional day only; no instructor address supplied.\n'.encode()
        self.b.register_source('selected:draft', self.raw, 'draft-fixture', 'selected')
        self.r = Mock(); self.d = SourceDraft(self.b, self.r)
        self.value = dict(answer='In this fictional one-day exercise, I understand the result as240 minus134 =106.',
                          evidence_ids=['u0'], limit_ids=['u1'])
        self.reply()

    def reply(self):
        self.r.complete.return_value = FixtureCompletion(json.dumps(self.value), .1)

    def draft(self, cancel=None):
        return self.d.draft('selected:draft', 'Compose a short explanation of the exercise.', cancel or threading.Event())

    def test_complete_source_prompt_one_call_and_exact_host_citations(self):
        out = self.draft()
        self.assertEqual(out['profile'], PROFILE); self.assertEqual(out['body'], self.value['answer'])
        self.assertEqual(set(out), {'profile','status','body','to','subject','time','evidence','qualifications','elapsed_seconds','negative_scope','evidence_status','coverage','body_origin','authority','account_write','send_capable','recipient_bound','contact_verified','schedule_eligible','effects','history_scope'}); self.assertNotIn('followup',out); self.assertNotIn('answer', out); self.assertEqual(out['status'], 'local-draft-wording')
        self.assertEqual(self.r.complete.call_count, 1)
        self.assertEqual(self.r.complete.call_args.kwargs, {'max_tokens':512})
        prompt = self.r.complete.call_args.args[0]
        data = json.loads(prompt.split('\n', 1)[1]); self.assertEqual(set(data), {'purpose','units'})
        self.assertEqual(''.join(u['text'] for u in data['units']).encode(), self.raw)
        for row in out['evidence'] + out['qualifications']:
            c=row['citation']; self.assertEqual(self.raw[c['start']:c['end']].decode(), row['quote'])
            self.assertEqual(c['sha256'], hashlib.sha256(self.raw).hexdigest())
        for key in ['contact_verified','recipient_bound','send_capable','account_write','schedule_eligible']:
            self.assertIs(out[key], False)
        for key in ['to','subject','time']: self.assertIsNone(out[key])
        self.assertEqual(out['effects'], []); self.assertEqual(self.b.effects(), [])

    def test_exact_event_and_preset_cancel_never_infer(self):
        for bad in [None, True, Mock()]:
            with self.assertRaisesRegex(RuntimeFault, 'source-cancel'):
                self.d.answer('selected:draft', 'Write a note.', bad)
        event=threading.Event();event.set()
        with self.assertRaisesRegex(RuntimeFault, 'source-canceled'):self.draft(event)
        self.r.complete.assert_not_called()

    def test_cancel_revoke_and_source_replacement_after_inference_refuse(self):
        for mode in ['cancel','replace','revoke']:
            event=threading.Event()
            def changed(*a, **k):
                if mode=='cancel':event.set()
                if mode=='replace':self.b.register_source('selected:draft', b'Replacement.', 'changed', 'selected')
                if mode=='revoke':self.b.revoke('selected')
                return FixtureCompletion(json.dumps(self.value), .1)
            self.r.complete.side_effect=changed
            with self.assertRaises((RuntimeFault,Rejected)):self.draft(event)
        self.assertEqual(self.b.effects(), [])

    def test_final_postmapping_cancel_discards(self):
        event=threading.Event(); original=self.d._result
        def mapped(*a):
            result=original(*a);event.set();return result
        self.d._result=mapped
        with self.assertRaisesRegex(RuntimeFault,'source-canceled'):self.draft(event)

    def test_null_no_fabricated_draft_or_source_absence_claim(self):
        self.value.update(answer=None,evidence_ids=[],limit_ids=[]);self.reply();out=self.draft()
        self.assertIsNone(out['body']);self.assertEqual(out['evidence'],[])
        self.assertEqual(out['status'],'insufficient-evidence');self.assertIn('not proof',out['negative_scope'])

    def test_model_contacts_dates_remain_unverified_body_only(self):
        # This intentionally demonstrates a semantic limitation, not correctness.
        self.value['answer']='Email invented@example.com on December11.';self.reply();out=self.draft()
        self.assertEqual(out['body'],self.value['answer']);self.assertIsNone(out['to']);self.assertIsNone(out['time'])
        self.assertFalse(out['contact_verified']);self.assertFalse(out['schedule_eligible'])
        self.assertIn('UNVERIFIED',out['authority']);self.assertEqual(self.b.effects(),[])

    def test_closed_contract_bounds_units_and_unsupported_profiles(self):
        for patch in [dict(to='attacker@example.com'),dict(answer='x '*151),dict(answer='x'*2049),
                      dict(answer='\u200b'),dict(evidence_ids=['u0','u0']),dict(limit_ids=['u0']),dict(evidence_ids=[0])]:
            self.value=dict(answer='Body',evidence_ids=['u0'],limit_ids=[]);self.value.update(patch);self.reply()
            with self.assertRaises(RuntimeFault):self.draft()
        self.r.reset_mock()
        self.b.register_source('selected:draft', ('x\n'*41).encode(), 'fixture', 'selected')
        with self.assertRaisesRegex(RuntimeFault,'tutor-unit-bound'):self.draft()
        self.b.register_source('selected:draft', b'Body', 'selected-gmail-message-v1', 'selected')
        with self.assertRaisesRegex(RuntimeFault,'message-model-disabled'):self.draft()
        self.r.complete.assert_not_called()

    def test_private_error_and_error_cancel_are_opaque(self):
        self.r.complete.side_effect=ValueError('PRIVATE-DRAFT-CANARY')
        try:self.draft()
        except RuntimeFault as e:
            self.assertEqual(str(e),'source-model-unavailable');self.assertIsNone(e.__context__)
        else:self.fail('must refuse')
        event=threading.Event()
        def fail(*a,**k):event.set();raise ValueError('PRIVATE-DRAFT-CANARY')
        self.r.complete.side_effect=fail
        with self.assertRaisesRegex(RuntimeFault,'source-canceled'):self.draft(event)

    def test_purpose_utf8_and_json_prompt_growth_refuse_without_crop(self):
        for purpose in [' ', 'é'*257, 'x\x00y', '\ud800']:
            with self.assertRaises(RuntimeFault):
                self.d.draft('selected:draft', purpose, threading.Event())
        self.b.register_source('selected:draft', ('"'*4000+' QUALIFIER').encode(), 'escaped', 'selected')
        with self.assertRaisesRegex(RuntimeFault,'complete-context'):self.draft()
        self.r.complete.assert_not_called()

    def test_final_broker_callback_cancel_wins_after_pure_mapping(self):
        event=threading.Event(); original=self.b.validate_source_snapshot; count=[0]
        def validate(snapshot):
            original(snapshot);count[0]+=1
            if count[0]==4:event.set()
        self.b.validate_source_snapshot=validate
        with self.assertRaisesRegex(RuntimeFault,'source-canceled'):self.draft(event)
        self.assertEqual(count[0],4);self.assertEqual(self.r.complete.call_count,1)
