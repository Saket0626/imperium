"""Actual closed HTTP dispatch to read-only agent; synthetic predictor only."""
import json
import unittest
from unittest import mock

from tests import test_web_chat as helpers
from imperium.local_model import FixtureCompletion


class AgentHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post

    def test_no_implicit_start_strict_route_and_session_clear(self):
        status,result=self.post({'cmd':'agent-chat','text':'Hello'})
        self.assertEqual(status,200)
        self.assertEqual(result['reason'],'agent-model-unavailable')
        self.assertEqual(self.predictor.starts,0)
        self.assertEqual(self.post({'cmd':'agent-chat','text':'Hello','grant':'x'})[0],400)
        self.assertEqual(self.post({'cmd':'agent-chat','text':'Hello'},token='wrong')[0],403)
        with mock.patch.object(self.predictor,'complete',return_value=FixtureCompletion(
                json.dumps({'tool':'capabilities','arguments':{}}),.01)):
            result=self.post({'cmd':'agent-chat','text':'Open a website'})[1]
            self.assertEqual(result['authority'],'read-only-tools')
            self.assertEqual(result['effects'],[])
            self.assertIn('cannot yet open',result['reply'])
            self.assertTrue(self.server.agent._history)
            self.post({'cmd':'chat-clear'})
            self.assertEqual(self.server.agent._history,[])
            self.post({'cmd':'agent-chat','text':'Capabilities?'})
            self.post({'cmd':'model-stop'})
            self.assertEqual(self.server.agent._history,[])
        self.assertEqual(self.server.broker.effects(),[])
        self.assertEqual(self.server.broker.inspect_state()['grants'],[])

    def test_closed_agent_refuses_an_accepted_route_without_model_or_tools(self):
        self.server.agent.close()
        with mock.patch.object(self.predictor,'complete') as complete:
            result=self.post({'cmd':'agent-chat','text':'Read my context'})[1]
        complete.assert_not_called()
        self.assertEqual(result['reason'],'agent-closed')
        self.assertEqual(self.server.broker.effects(),[])
