"""Evidence/current-source contracts with synthetic bytes and injected runtime."""
import json
import threading
import unittest
from unittest.mock import patch

from imperium.broker import Rejected
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.sitting_evidence import SittingEvidence
from tests import test_message_review_store as helpers


class SittingEvidenceTests(unittest.TestCase):
    setUp=helpers.MessageReviewStoreTests.setUp

    def classify(self):return SittingEvidence(self.broker,self.runtime).classify(self.snapshot.source_id)

    def test_true_and_false_are_only_unverified_complete_quoted_judgments(self):
        for reported in (True,False):
            self.runtime.complete.return_value=FixtureCompletion(json.dumps({'sitting_reported':reported}),.1)
            result=self.classify()
            self.assertIs(result['model_sitting_reported'],reported)
            self.assertEqual(result['quote'],self.quote)
            self.assertIs(result['schedule_eligible'],False);self.assertIsNone(result['human_role'])
            self.assertIsNone(result['time']);self.assertEqual(result['signup'],'unverified')
            self.assertEqual(result['effects'],[]);self.assertEqual(self.store.inspect()['items'],[])
            prompt=self.runtime.complete.call_args.args[0]
            self.assertIn(self.quote,prompt);self.assertNotIn('SNIPPETONLY',prompt)
            self.assertEqual(self.runtime.complete.call_args.kwargs,{'max_tokens':64})

    def test_closed_bool_schema_refuses_numeric_extra_and_non_json(self):
        for response in ['{"sitting_reported":1}','{"sitting_reported":null}',
                         '{"sitting_reported":true,"signup":"confirmed"}','not JSON']:
            self.runtime.complete.return_value=FixtureCompletion(response,.1)
            with self.assertRaisesRegex(RuntimeFault,'sitting-reply-format'):self.classify()

    def test_revoke_during_success_or_runtime_failure_discards(self):
        for failure in (False,True):
            self.setUp()
            def changed(*args,**kwargs):
                self.upload.forget(self.identity,'message')
                if failure:raise RuntimeFault('synthetic-runtime-failure')
                return FixtureCompletion('{"sitting_reported":true}',.1)
            self.runtime.complete.side_effect=changed
            with self.assertRaises(Rejected):self.classify()
            self.assertEqual(self.store.inspect()['items'],[])

    def test_cancel_before_and_during_inference_prevents_publication(self):
        event=threading.Event();event.set()
        with self.assertRaisesRegex(RuntimeFault,'sitting-canceled'):
            SittingEvidence(self.broker,self.runtime).classify(self.snapshot.source_id,event)
        self.runtime.complete.assert_not_called();event.clear()
        def canceled(*args,**kwargs):event.set();return FixtureCompletion('{"sitting_reported":true}',.1)
        self.runtime.complete.side_effect=canceled
        with self.assertRaisesRegex(RuntimeFault,'sitting-canceled'):
            SittingEvidence(self.broker,self.runtime).classify(self.snapshot.source_id,event)

    def test_long_or_multiple_whole_parts_refuse_before_model(self):
        for parts in [[{'part_path':'payload','text':'x'*769}],
                      [{'part_path':'payload/0','text':'one'},{'part_path':'payload/1','text':'two'}]]:
            with patch('imperium.sitting_evidence._plain_parts',return_value=parts):
                with self.assertRaises(RuntimeFault):self.classify()
        self.runtime.complete.assert_not_called()

    def test_late_source_check_after_citation_generation(self):
        self.runtime.complete.return_value=FixtureCompletion('{"sitting_reported":true}',.1)
        from imperium.gmail_citation import validate_gmail_citation
        def revoked(*args):
            result=validate_gmail_citation(*args);self.upload.forget(self.identity,'message');return result
        with patch('imperium.sitting_evidence.validate_gmail_citation',side_effect=revoked):
            with self.assertRaises(Rejected):self.classify()
        self.assertEqual(self.broker.effects(),[])


if __name__=='__main__':unittest.main()
