"""Explicit current-source planning command has no model or history side effect."""
import tempfile
import unittest
from unittest.mock import Mock
from imperium.agent_session import AgentSession,REPLY_CAP
from imperium.broker import Broker
from imperium.runtime import RuntimeFault


class DirectReviewedPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.runtime=Mock();self.broker=Broker(self.temp.name)
        self.agent=AgentSession(self.broker,self.runtime)

    def test_empty_store_missing_context_without_inference_or_grants(self):
        result=self.agent.reviewed_plan()
        self.assertEqual(result['tool'],'day.reviewed')
        self.assertEqual(result['authority'],'read-only-tools')
        self.assertIn('not invented a schedule',result['reply'])
        self.runtime.complete.assert_not_called()
        self.assertEqual(self.agent._history,[])
        self.assertEqual(self.broker.inspect_state()['grants'],[])
        self.assertEqual(self.broker.effects(),[])

    def test_clear_or_close_during_read_discards_success_and_fault(self):
        original=self.agent._reviewed
        def changed(tool):
            result=original(tool);self.agent.clear();return result
        self.agent._reviewed=changed
        with self.assertRaisesRegex(RuntimeFault,'conversation-cleared'):self.agent.reviewed_plan()
        def failed(tool):
            self.agent.close();raise ValueError('internal sentinel')
        self.agent._reviewed=failed
        with self.assertRaisesRegex(RuntimeFault,'agent-closed'):self.agent.reviewed_plan()
        self.assertEqual(self.agent._history,[]);self.runtime.complete.assert_not_called()

    def test_output_bound_revalidates_before_rejecting(self):
        validate=Mock()
        self.agent._reviewed=lambda tool:('x'*(REPLY_CAP+1),{},validate)
        with self.assertRaisesRegex(RuntimeFault,'agent-context-too-large'):self.agent.reviewed_plan()
        validate.assert_called_once();self.runtime.complete.assert_not_called()
