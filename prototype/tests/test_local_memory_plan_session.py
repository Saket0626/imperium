"""Real HTTP cancellation races, synthetic note/plan only, no model start."""
import json
import threading
import unittest
from unittest.mock import patch
from tests import test_web_chat as helpers


class LocalMemoryPlanSessionTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def race(self, command):
        saved = self.post(dict(cmd='local-memory-save', kind='goal', text='SYNTHETIC_SELECTION_CANARY'))[1]
        row = saved['records'][0]
        fields = dict(cmd='local-memory-plan', selection_proof=row['selection_proof'], id=row['id'], store_epoch=saved['store_epoch'],
                      kind=row['kind'], text=row['text'])
        plan = self.server.agent.reviewed_plan()
        entered, release = threading.Event(), threading.Event()
        results, failures = [], []
        def delayed():
            entered.set()
            if not release.wait(2):
                raise RuntimeError('synthetic test deadline')
            return plan
        def request():
            try:
                results.append(self.post(fields))
            except BaseException as error:
                failures.append(error)
        with patch.object(self.server.agent, 'reviewed_plan', side_effect=delayed) as planner:
            worker = threading.Thread(target=request)
            worker.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.post(dict(cmd=command))[0], 200)
            finally:
                release.set()
                worker.join(3)
            self.assertFalse(worker.is_alive())
            self.assertEqual(failures, [])
            planner.assert_called_once_with()
        self.assertEqual(len(results), 1)
        status, response = results[0]
        self.assertEqual(status, 200)
        self.assertEqual(response['status'], 'rejected')
        self.assertNotIn('SYNTHETIC_SELECTION_CANARY', json.dumps(response))
        # A fresh explicit request after cancellation is still allowed.
        self.assertEqual(self.post(fields)[1]['status'], 'local-memory-plan')
        self.assertEqual(self.predictor.starts, 0)
        self.assertEqual(self.predictor.requests, [])
        self.assertEqual(self.server.agent._history, [])

    def test_chat_clear_during_plan_refuses_selected_statement_response(self):
        self.race('chat-clear')

    def test_model_stop_during_plan_refuses_selected_statement_response(self):
        self.race('model-stop')
