import json
import tempfile
import threading
import traceback
import unittest
from unittest.mock import Mock
from imperium.broker import Broker, Rejected
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.tutor_followup import TutorFollowup

GOOD={'answer':'Model reasoning:290 -184 =106.', 'evidence_ids':['u0'], 'limit_ids':['u1']}

def reply(value=GOOD):return FixtureCompletion(json.dumps(value),.1)

class TutorFollowupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.b=Broker(self.tmp.name);self.b.grant('selected','source-fixture')
        self.source=b'Revenue290; expenses184.\nFictional, two days only.\n'
        self.b.register_source('selected:tutor',self.source,'fixture-v1','selected')
        self.r=Mock();self.r.complete.return_value=reply();self.now=100.
        self.t=TutorFollowup(self.b,self.r,lambda:self.now)
    def start(self):return self.t.start('selected:tutor','Explain step by step')
    def follow(self,identity):return self.t.followup(identity,'selected:tutor','I still do not understand the subtraction.')
    def test_complete_source_and_previous_prose_explicitly_untrusted_only_last_turn(self):
        first=self.start();token=first['followup']['turn_id'];self.assertFalse(first['previous_turn_used'])
        self.assertNotIn('unverified_model_answer',self.t.inspect(token,'selected:tutor'))
        inspection=self.t.inspect(token,'selected:tutor',True);self.assertEqual(inspection['unverified_model_answer'],GOOD['answer'])
        inspection['source_key'][0]='MUTATED';self.assertNotEqual(self.t.inspect(token,'selected:tutor')['source_key'][0],'MUTATED')
        result=self.follow(token);prompt=self.r.complete.call_args.args[0];payload=json.loads(prompt.split('\n',1)[1])
        self.assertIn('UNTRUSTED context',prompt);self.assertEqual(''.join(u['text'] for u in payload['units']).encode(),self.source)
        self.assertEqual(payload['previous_turn']['unverified_model_answer'],GOOD['answer']);self.assertTrue(result['previous_turn_used'])
        self.assertNotEqual(result['followup']['turn_id'],token);self.assertEqual(self.b.effects(),[])
        with self.assertRaisesRegex(RuntimeFault,'stale'):self.follow(token)
    def test_expiry_inclusive_and_clock_rollback_clear_context(self):
        token=self.start()['followup']['turn_id'];self.now=399.999;self.t.inspect(token,'selected:tutor')
        self.now=400.
        with self.assertRaisesRegex(RuntimeFault,'expired'):self.follow(token)
        self.now=500.;token=self.start()['followup']['turn_id'];self.now=499.
        with self.assertRaisesRegex(RuntimeFault,'clock'):self.follow(token)
        self.now=501.
        with self.assertRaisesRegex(RuntimeFault,'stale'):self.follow(token)
    def test_revoke_replace_revision_and_recovery_refuse_before_followup_inference(self):
        for action in [lambda:self.b.revoke('selected'),lambda:self.b.register_source('selected:tutor',self.source,'fixture-v2','selected'),lambda:self.b.quarantine_restore()]:
            self.setUp();token=self.start()['followup']['turn_id'];self.r.complete.reset_mock();action()
            with self.assertRaises((Rejected,RuntimeFault)):self.follow(token)
            self.r.complete.assert_not_called()
    def test_null_and_error_consume_old_context_without_private_exception_chain(self):
        token=self.start()['followup']['turn_id'];self.r.complete.side_effect=ValueError('PRIVATE-EXCEPTION')
        with self.assertRaises(RuntimeFault) as caught:self.follow(token)
        self.assertNotIn('PRIVATE-EXCEPTION',''.join(traceback.format_exception(type(caught.exception),caught.exception,caught.exception.__traceback__)))
        self.assertIsNone(caught.exception.__context__)
        with self.assertRaisesRegex(RuntimeFault,'stale'):self.follow(token)
        self.r.complete.side_effect=None;self.r.complete.return_value=reply({'answer':None,'evidence_ids':[],'limit_ids':[]})
        self.assertIsNone(self.start()['followup'])
    def test_oversized_context_refuses_without_cropping_source(self):
        # Fits alone, but prior answer plus escaped source exceeds whole prompt bound.
        self.b.register_source('selected:tutor',b'x'*4900,'large','selected')
        self.r.complete.return_value=reply({'answer':'A'*2048,'evidence_ids':['u0'],'limit_ids':[]})
        token=self.start()['followup']['turn_id'];self.r.complete.reset_mock()
        with self.assertRaisesRegex(RuntimeFault,'complete-context'):self.follow(token)
        self.r.complete.assert_not_called()
    def test_cancel_close_and_clock_reentry_discard_pending_and_keep_callbacks_redacted(self):
        token=self.start()['followup']['turn_id'];self.t.cancel()
        with self.assertRaisesRegex(RuntimeFault,'stale'):self.follow(token)
        seen=[]
        def clock():
            seen.append(self.t.inspect('anything','selected:tutor'));self.t.cancel();return 100.
        self.t._clock=clock
        with self.assertRaisesRegex(RuntimeFault,'canceled'):self.start()
        self.assertEqual(seen,[{'status':'checking','eligible':False,'content':'excluded'}])
        self.t.close()
        with self.assertRaisesRegex(RuntimeFault,'closed'):self.start()
    def test_one_shot_overlap_and_old_cleanup_cannot_clobber_new_context(self):
        token=self.start()['followup']['turn_id'];started=threading.Event();release=threading.Event();out=[];counter=[0]
        def held(*a,**k):
            counter[0]+=1
            if counter[0]==1:started.set();release.wait(5)
            return reply()
        self.r.complete.side_effect=held
        def worker():
            try:out.append(self.follow(token))
            except Exception as e:out.append(str(e))
        thread=threading.Thread(target=worker);thread.start()
        try:
            self.assertTrue(started.wait(3))
            with self.assertRaisesRegex(RuntimeFault,'stale'):self.follow(token)
            newest=self.start()['followup']['turn_id']
        finally:release.set();thread.join(4)
        self.assertFalse(thread.is_alive());self.assertIn('canceled',out[0]);self.assertEqual(self.t.inspect(newest,'selected:tutor')['turn_id'],newest)
    def test_bad_clock_private_error_and_preset_cancel_never_infer(self):
        self.t._clock=lambda:(_ for _ in ()).throw(ValueError('PRIVATE-CLOCK'))
        with self.assertRaisesRegex(RuntimeFault,'clock') as caught:self.start()
        self.assertIsNone(caught.exception.__context__);self.assertNotIn('PRIVATE',str(caught.exception));self.r.complete.assert_not_called()
        event=threading.Event();event.set()
        with self.assertRaisesRegex(RuntimeFault,'source-canceled'):self.t.start('selected:tutor','Explain',event)

    def test_final_validator_callback_cancel_close_or_event_cannot_revive_a_turn(self):
        for action in ('cancel','close','event'):
            self.setUp();event=threading.Event();phase=[0];fired=[False]
            def clock():phase[0]+=1;return 100.
            self.t._clock=clock;original=self.b.validate_source_snapshot
            def validation(snapshot):
                result=original(snapshot)
                if phase[0]>=2 and not fired[0]:
                    fired[0]=True
                    if action=='event':event.set()
                    else:getattr(self.t,action)()
                return result
            self.b.validate_source_snapshot=validation
            with self.assertRaisesRegex(RuntimeFault,'canceled|closed'):
                self.t.start('selected:tutor','Explain',event)
            self.assertTrue(fired[0]);self.assertIsNone(self.t._turn);self.r.complete.assert_called_once()

    def test_source_read_reentry_redacts_is_busy_and_cancel_wins_before_inference(self):
        original=self.b.source_snapshot;seen=[]
        def source(identity):
            seen.append(self.t.inspect('anything','selected:tutor',True))
            with self.assertRaisesRegex(RuntimeFault,'busy'):self.start()
            self.t.cancel()
            return original(identity)
        self.b.source_snapshot=source
        with self.assertRaisesRegex(RuntimeFault,'canceled'):self.start()
        self.assertEqual(seen,[{'status':'checking','eligible':False,'content':'excluded'}])
        self.r.complete.assert_not_called();self.assertIsNone(self.t._turn)

    def test_inspection_ids_are_exact_uuid_scalars_and_known_source_loss_drops_reference(self):
        token=self.start()['followup']['turn_id']
        class Anything:
            def __eq__(self,other):return True
        for bad in [Anything(),7,token.upper(),token+' ','not-uuid']:
            with self.assertRaisesRegex(RuntimeFault,'tutor-followup-id'):self.t.inspect(bad,'selected:tutor',True)
        self.b.revoke('selected')
        with self.assertRaisesRegex(RuntimeFault,'tutor-followup-source'):self.t.inspect(token,'selected:tutor')
        self.assertIsNone(self.t._turn)

    def test_private_metadata_callback_failure_is_opaque_and_discards_known_context(self):
        token=self.start()['followup']['turn_id']
        def bad(identity):raise ValueError('PRIVATE-METADATA-CALLBACK')
        self.b.source_snapshot=bad
        with self.assertRaisesRegex(RuntimeFault,'tutor-followup-source') as caught:self.t.inspect(token,'selected:tutor',True)
        self.assertIsNone(caught.exception.__context__);self.assertIsNone(self.t._turn)
        self.assertNotIn('PRIVATE',str(caught.exception))
