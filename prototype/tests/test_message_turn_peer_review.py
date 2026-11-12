"""Peer review of UploadSession.message_turn with disposable stores and a scripted runtime.

No real model. A routed intent here is a scripted selector reply, not evidence
of routing accuracy.
"""
import base64
import json
import tempfile
import unittest
from unittest.mock import patch

from imperium.broker import Broker, Rejected, database
from imperium.local_model import FixtureCompletion
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import UploadSession

BODY = 'If enrolled, the optics practical is Friday 10:00. Reply to confirm.'
QUESTION = 'when is the practical?'
CANARY = 'CANARY-turn-3a9c'


def intent(name):
    return FixtureCompletion(json.dumps({'intent': name, 'args': {}}), .1)


HANDLER_REPLIES = {
    'source.preview': [], 'source.links': [],
    'source.candidates': [FixtureCompletion(json.dumps({'candidates': [
        {'title': 'Confirm practical', 'role': 'reply-needed', 'evidence_id': 'u0'}]}), .1)],
    'message.sitting': [FixtureCompletion('{"sitting_reported":true}', .1)],
    'message.answer': [FixtureCompletion('{"evidence_id":"u0"}', .1)],
}


class Script:
    """Runtime double exposing only complete(); each step is a reply, an error or a callable."""

    def __init__(self):
        self.steps, self.prompts = [], []

    def complete(self, prompt, **kwargs):
        self.prompts.append(prompt)
        if not self.steps:
            raise AssertionError('unexpected model call')
        step = self.steps.pop(0)
        if callable(step) and not isinstance(step, FixtureCompletion):
            step = step()
        if isinstance(step, BaseException):
            raise step
        return step


class MessageTurnPeerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.broker = Broker(temp.name)
        self.runtime = Script()
        self.upload = UploadSession(self.broker, self.runtime)
        self.addCleanup(self.upload.close)
        self.identity, self.receipt = self.attach(BODY)

    def attach(self, body):
        prepared = self.upload.prepare('synthetic.json', 'message')
        raw = body.encode()
        content = json.dumps(dict(id='synthetic', threadId='synthetic', internalDate='1710000000000',
            snippet='SNIPPET-' + CANARY, payload=dict(mimeType='text/plain', body=dict(
                data=base64.urlsafe_b64encode(raw).decode().rstrip('='), size=len(raw)))))
        receipt = self.upload.admit(prepared['id'], 'synthetic.json',
                                    [content[i:i + 1024] for i in range(0, len(content), 1024)], True, True, 'message')
        return prepared['id'], receipt

    def turn(self, *steps, text=QUESTION, identity=None):
        self.runtime.steps, self.runtime.prompts = list(steps), []
        return self.upload.message_turn(identity or self.identity, text)

    def assert_no_state(self):
        self.assertEqual(self.broker.effects(), [])
        self.assertEqual(ReviewedObligations(self.broker).inspect()['items'], [])


class RoutingTests(MessageTurnPeerTests):
    def test_each_routed_handler_uses_the_bound_source_and_expected_model_calls(self):
        expected = {'source.preview': 'gmail-message', 'source.links': None, 'source.candidates': 'candidates-only',
                    'message.sitting': 'sitting-evidence-judgment', 'message.answer': 'message-answer-evidence'}
        for name, status in expected.items():
            result = self.turn(intent(name), *HANDLER_REPLIES[name])
            self.assertEqual(result['turn'], {'intent': name, 'selected_by': 'local model, unverified'}, name)
            if status:
                self.assertEqual(result['status'], status, name)
            self.assertEqual(self.runtime.steps, [], name)
            self.assertEqual(result['attachment']['id'], self.identity)
        self.assert_no_state()

    def test_selector_prompt_never_contains_source_body_or_metadata(self):
        self.turn(intent('none'))
        prompt = self.runtime.prompts[0]
        for secret in (BODY, CANARY, self.receipt['source_id'], self.identity, 'synthetic.json'):
            self.assertNotIn(secret, prompt)

    def test_none_and_unrouted_intents_run_no_handler(self):
        self.assertEqual(self.turn(intent('none'))['status'], 'turn-none')
        for name in ('capabilities', 'context.reviewed', 'day.reviewed', 'profile.read', 'message.registration'):
            result = self.turn(intent(name))
            self.assertEqual((result['status'], result['intent'], result['effects']), ('turn-unrouted', name, []))
            self.assertEqual(len(self.runtime.prompts), 1, name)
        self.assert_no_state()

    def test_selector_refusals_map_to_host_runtime_faults_without_text(self):
        cases = (('selector-selection-format', FixtureCompletion('not json ' + CANARY, .1)),
                 ('selector-intent-ineligible', intent('calendar.project')),
                 ('selector-intent-unknown', intent('reply.send')),
                 ('selector-model-unavailable', RuntimeFault('model-not-ready')),
                 ('selector-model-unavailable', OSError(CANARY)))
        for reason, step in cases:
            with self.assertRaises(RuntimeFault) as caught:
                self.turn(step)
            self.assertEqual(str(caught.exception), reason)
            self.assertNotIsInstance(caught.exception, ValueError)
            self.assertNotIn(CANARY, repr(caught.exception))
        self.assert_no_state()

    def test_question_bound_refuses_before_any_model_call(self):
        for text in ('x' * 513, '', '\x00', '\ud800'):
            with self.assertRaises(RuntimeFault) as caught:
                self.turn(text=text)
            self.assertEqual(str(caught.exception), 'answer-question')
        self.assertEqual(self.runtime.prompts, [])


class DuringSelectorTests(MessageTurnPeerTests):
    def during_selector(self, action):
        def step():
            action()
            return intent('source.preview')
        return step

    def test_session_cancel_close_and_forget_during_selector_discard_without_handler(self):
        actions = (('cancel', lambda: self.upload.cancel()),
                   ('forget', lambda: self.upload.forget(self.identity, 'message')),
                   ('forget-other', None),
                   ('close', lambda: self.upload.close()))
        for label, action in actions:
            self.setUp()
            if action is None:
                other, _ = self.attach('Unrelated synthetic note.')
                action = lambda other=other: self.upload.forget(other, 'message')
            with self.assertRaises((RuntimeFault, Rejected)) as caught:
                self.turn(self.during_selector(action))
            self.assertIn(str(caught.exception), {'attachment-canceled', 'attachment-closed',
                                                  'source grant denied or stale'}, label)
            self.assertEqual(len(self.runtime.prompts), 1, label)

    def test_broker_grant_epoch_and_quarantine_changes_during_selector_discard(self):
        def bump_epoch():
            with self.broker.ownership(), database(self.broker.task_path) as db:
                db.execute("UPDATE meta SET value='peer-epoch' WHERE key='epoch'")
        for label, action in (('revoke', lambda: self.broker.revoke(self.receipt['grant_id'])),
                              ('epoch', bump_epoch), ('quarantine', lambda: self.broker.quarantine_restore())):
            self.setUp()
            with self.assertRaises(Rejected, msg=label):
                self.turn(self.during_selector(action))
            self.assertEqual(len(self.runtime.prompts), 1, label)


class BetweenStagesTests(MessageTurnPeerTests):
    def after_first_validation(self, action):
        real = self.broker.validate_source_snapshot
        calls = []
        def wrapped(snapshot):
            real(snapshot)
            calls.append(1)
            if len(calls) == 1:
                action()
        return patch.object(self.broker, 'validate_source_snapshot', side_effect=wrapped)

    def test_cancel_or_forget_after_selection_before_handler_runs_no_handler(self):
        for label in ('cancel', 'forget'):
            for name in ('source.preview', 'message.answer', 'source.candidates'):
                self.setUp()
                action = (lambda: self.upload.cancel()) if label == 'cancel' else \
                    (lambda: self.upload.forget(self.identity, 'message'))
                with self.after_first_validation(action):
                    with self.assertRaises((RuntimeFault, Rejected)) as caught:
                        self.turn(intent(name), *HANDLER_REPLIES[name])
                self.assertIn(str(caught.exception), {'attachment-canceled', 'source grant denied or stale'},
                              (label, name))
                self.assertEqual(len(self.runtime.prompts), 1, (label, name))

    def test_cancel_during_answer_or_sitting_model_call_discards(self):
        for name, reply in (('message.answer', '{"evidence_id":"u0"}'), ('message.sitting', '{"sitting_reported":true}')):
            self.setUp()
            def handler_call(reply=reply):
                self.upload.cancel()
                return FixtureCompletion(reply, .1)
            with self.assertRaises(RuntimeFault) as caught:
                self.turn(intent(name), handler_call)
            self.assertIn(str(caught.exception), {'attachment-canceled', 'answer-canceled', 'sitting-canceled'}, name)

    def test_revoke_during_answer_model_call_discards(self):
        def handler_call():
            self.broker.revoke(self.receipt['grant_id'])
            return FixtureCompletion('{"evidence_id":"u0"}', .1)
        with self.assertRaises(Rejected):
            self.turn(intent('message.answer'), handler_call)


class OverlapAndCacheTests(MessageTurnPeerTests):
    def test_overlapping_turn_invalidates_the_earlier_turn(self):
        inner = {}
        def start_second_turn():
            self.runtime.steps.insert(0, intent('none'))
            inner['result'] = self.upload.message_turn(self.identity, 'second question')
            return intent('source.preview')
        with self.assertRaises(RuntimeFault) as caught:
            self.turn(start_second_turn)
        self.assertEqual(str(caught.exception), 'attachment-canceled')
        self.assertEqual(inner['result']['status'], 'turn-none')

    def test_candidate_batch_from_a_turn_goes_stale_after_any_later_turn(self):
        result = self.turn(intent('source.candidates'), *HANDLER_REPLIES['source.candidates'])
        row, _ = self.upload.selected_candidate(self.identity, result['batch_id'], 0)
        self.assertEqual(row['quote'], BODY)
        self.turn(intent('none'))
        with self.assertRaises(RuntimeFault) as caught:
            self.upload.selected_candidate(self.identity, result['batch_id'], 0)
        self.assertEqual(str(caught.exception), 'review-candidate-stale')

    def test_candidate_batch_is_not_admissible_after_revoke_or_failed_turn(self):
        result = self.turn(intent('source.candidates'), *HANDLER_REPLIES['source.candidates'])
        self.broker.revoke(self.receipt['grant_id'])
        with self.assertRaises((RuntimeFault, Rejected)):
            self.upload.selected_candidate(self.identity, result['batch_id'], 0)
        self.setUp()
        def revoke_late(snapshot, real=self.broker.validate_source_snapshot, calls=[]):
            calls.append(1)
            if len(calls) == 4:  # after the nested candidate read has cached its batch
                self.broker.revoke(self.receipt['grant_id'])
            real(snapshot)
        with patch.object(self.broker, 'validate_source_snapshot', side_effect=revoke_late):
            with self.assertRaises(Rejected):
                self.turn(intent('source.candidates'), *HANDLER_REPLIES['source.candidates'])
        cached = self.upload._candidate_result
        if cached is not None:
            with self.assertRaises((RuntimeFault, Rejected)):
                self.upload.selected_candidate(self.identity, cached[1], 0)
        self.assert_no_state()


if __name__ == '__main__':
    unittest.main()
