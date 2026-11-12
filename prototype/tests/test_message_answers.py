"""Whole-part message answers with a disposable broker and injected runtime.

A verified complete quote is a source-bytes guarantee only; these tests do not
measure whether a real model selects the relevant passage.
"""
import json
import threading
import unittest
from unittest.mock import Mock, patch

from imperium.broker import Rejected
from imperium.gmail_citation import validate_gmail_citation
from imperium.local_model import FixtureCompletion
from imperium.message_answers import MAX_TOKENS, PROFILE, MessageAnswers
from imperium.runtime import RuntimeFault
from tests import test_message_obligations as fixtures

CONDITIONAL = 'If you are enrolled, the optics practical is Friday 10:00 unless cancelled by the office.\n'
OTHER = '> Earlier: café hours changed.\n'
QUESTION = 'When is the practical?'
CANARY = 'CANARY-5e1d-do-not-echo'
_SUCCESS = {'status', 'profile', 'quote', 'citation', 'body_evidence', 'authority', 'schedule_eligible',
            'human_role', 'time', 'signup', 'effects', 'coverage', 'negative_scope'}


def mixed(*texts):
    return fixtures._resource({'mimeType': 'multipart/mixed', 'filename': '', 'body': {},
                               'parts': [fixtures._plain(text, str(index)) for index, text in enumerate(texts)]})


def choose(value):
    return FixtureCompletion(json.dumps({'evidence_id': value}), .1)


class MessageAnswerTests(unittest.TestCase):
    # The aliased setUp also calls _row and reply; its default reply is replaced in each test.
    setUp = fixtures.MessageObligationTests.setUp
    _admit = fixtures.MessageObligationTests._admit
    _row = fixtures.MessageObligationTests._row
    reply = fixtures.MessageObligationTests.reply

    def ask(self, source_id=None, question=QUESTION, cancel=None):
        return MessageAnswers(self.broker, self.runtime).answer(source_id or self.source_id, question, cancel)

    def two_parts(self):
        source, grant = self._admit(mixed(OTHER, CONDITIONAL))
        self.runtime.complete.reset_mock()
        self.runtime.complete.side_effect = None
        return source, grant

    def prompt(self):
        return self.runtime.complete.call_args.args[0]

    def refuses(self, reason, called, **kwargs):
        with self.assertRaises(RuntimeFault) as caught:
            self.ask(**kwargs)
        self.assertEqual(str(caught.exception), reason)
        self.assertEqual(self.runtime.complete.called, called)
        return caught.exception


class SuccessTests(MessageAnswerTests):
    def test_selected_whole_part_and_citation_are_rebuilt_by_host(self):
        source, _ = self.two_parts()
        self.runtime.complete.return_value = choose('u1')
        result = self.ask(source)
        self.assertEqual(set(result), _SUCCESS)
        self.assertEqual((result['status'], result['profile']), ('message-answer-evidence', PROFILE))
        self.assertEqual(result['quote'], CONDITIONAL)
        citation = result['citation']
        self.assertEqual((citation['part_path'], citation['quote_start'], citation['quote_end']),
                         ('payload/1', 0, len(CONDITIONAL.encode())))
        snapshot = self.broker.source_snapshot(source)
        self.assertEqual(validate_gmail_citation(snapshot, citation, CONDITIONAL)['status'], 'gmail-citation')
        self.assertEqual(result['body_evidence'], [{'part_path': 'payload/0', 'text': OTHER},
                                                   {'part_path': 'payload/1', 'text': CONDITIONAL}])
        self.assertEqual(result['authority'], 'unverified model-selected source passage')
        self.assertEqual((result['schedule_eligible'], result['human_role'], result['time'], result['signup'],
                          result['effects']), (False, None, None, 'unverified', []))
        self.assertIn('does not establish', result['negative_scope'])
        self.assertEqual(self.runtime.complete.call_args.kwargs, {'max_tokens': MAX_TOKENS})
        self.assertEqual(MAX_TOKENS, 64)

    def test_full_qualifiers_and_quote_markers_are_retained(self):
        source, _ = self.two_parts()
        for identity, text in (('u0', OTHER), ('u1', CONDITIONAL)):
            self.runtime.complete.return_value = choose(identity)
            quote = self.ask(source)['quote']
            self.assertEqual(quote, text)
        self.assertIn('unless cancelled by the office', CONDITIONAL)

    def test_null_is_insufficient_evidence_not_absence(self):
        self.runtime.complete.side_effect = None
        self.runtime.complete.return_value = choose(None)
        result = self.ask()
        self.assertEqual(result['status'], 'insufficient-evidence')
        self.assertIsNone(result['quote'])
        self.assertIsNone(result['citation'])
        self.assertIn('not proof', result['negative_scope'])
        self.assertEqual((result['schedule_eligible'], result['signup'], result['effects']), (False, 'unverified', []))

    def test_prompt_contains_only_question_ids_and_whole_unit_text(self):
        source, _ = self.two_parts()
        self.runtime.complete.return_value = choose('u0')
        result = self.ask(source, question='Q ' + CANARY)
        instruction, rendered = self.prompt().split('\n', 1)
        self.assertEqual(json.loads(rendered), {'question': 'Q ' + CANARY, 'units': [
            {'evidence_id': 'u0', 'text': OTHER}, {'evidence_id': 'u1', 'text': CONDITIONAL}]})
        snapshot = self.broker.source_snapshot(source)
        for secret in fixtures._WITHHELD + ('1710000000000', 'Mon, 1 Jan 2024', 'payload/', snapshot.sha256,
                                            snapshot.source_id, snapshot.grant_id, 'msg-1', 'thread-1', 'note.json'):
            self.assertNotIn(secret, self.prompt())
        for secret in fixtures._WITHHELD:
            self.assertNotIn(secret, json.dumps(result))
        self.assertNotIn(CANARY, json.dumps(result))

    def test_empty_parts_are_evidence_but_never_selectable(self):
        source, _ = self._admit(mixed('   \n', CONDITIONAL))
        self.runtime.complete.reset_mock()
        self.runtime.complete.side_effect = None
        self.runtime.complete.return_value = choose('u0')
        result = self.ask(source)
        self.assertEqual(result['quote'], CONDITIONAL)
        self.assertEqual(result['citation']['part_path'], 'payload/1')
        self.assertEqual(len(result['body_evidence']), 2)

    def test_no_store_history_or_lifecycle_effects(self):
        self.runtime = Mock(spec=['complete'])
        self.runtime.complete.return_value = choose('u0')
        self.ask()
        self.assertEqual([call[0] for call in self.runtime.mock_calls], ['complete'])
        self.assertEqual(self.broker.effects(), [])
        self.assertEqual(self.broker.recall(), [])
        answers = MessageAnswers(self.broker, self.runtime)
        self.assertEqual(set(vars(answers)), {'broker', 'runtime'})


class InputBoundTests(MessageAnswerTests):
    def test_question_bounds_refuse_before_snapshot_or_model(self):
        class S(str):
            pass
        for question in (None, b'q', 1, S('when?'), '', '  \n', 'a\x00b', '\ud800', 'x' * 513, 'é' * 257):
            with patch.object(self.broker, 'source_snapshot', side_effect=AssertionError('read')):
                self.refuses('answer-question', False, question=question)
        for question in ('x' * 512, 'é' * 256):
            self.runtime.complete.side_effect = None
            self.runtime.complete.return_value = choose(None)
            self.assertEqual(self.ask(question=question)['status'], 'insufficient-evidence')

    def test_bad_cancel_types_refuse(self):
        class E(threading.Event):
            pass
        for cancel in (True, object(), E(), Mock()):
            self.refuses('answer-cancel', False, cancel=cancel)

    def test_part_count_size_and_coverage_refuse_before_model(self):
        cases = (
            ('answer-too-many-parts', mixed(*['part %d\n' % i for i in range(7)])),
            ('answer-part-too-large', fixtures._resource(fixtures._plain('x' * 769))),
            ('answer-source-too-large', mixed(*['y' * 768] * 6 + [' ' * 400])),  # 5008 bytes, six selectable units
            ('answer-body-absent', fixtures._resource(fixtures._plain('   '))),
            ('answer-coverage', fixtures._resource({'mimeType': 'multipart/mixed', 'filename': '', 'body': {},
                'parts': [fixtures._plain(CONDITIONAL), {'mimeType': 'text/html', 'filename': '',
                    'body': {'data': fixtures._b64(b'<p>SECRET-HTML</p>'), 'size': 18}}]})),
        )
        for reason, content in cases:
            source, _ = self._admit(content)
            self.runtime.complete.reset_mock()
            self.refuses(reason, False, source_id=source)

    def test_exact_six_units_and_768_byte_part_are_accepted(self):
        source, _ = self._admit(mixed(*['part %d\n' % i for i in range(6)]))
        self.runtime.complete.reset_mock()
        self.runtime.complete.side_effect = None
        self.runtime.complete.return_value = choose('u5')
        self.assertEqual(self.ask(source)['quote'], 'part 5\n')
        source, _ = self._admit(fixtures._resource(fixtures._plain('é' * 384)))
        self.runtime.complete.return_value = choose('u0')
        self.assertEqual(len(self.ask(source)['quote'].encode()), 768)

    def test_prompt_bound_refuses_before_model(self):
        with patch('imperium.message_answers.PROMPT_CAP', 100):
            self.refuses('answer-prompt-bound', False)

    def test_non_message_or_unknown_sources_refuse(self):
        import uuid
        from imperium.selected_uploads import SelectedUploads
        text = SelectedUploads(self.broker, 'text').admit(str(uuid.uuid4()), 'note.txt', ['plain selected text'], True, True)
        self.refuses('answer-source-profile', False, source_id=text['source_id'])
        with self.assertRaises(Rejected):
            self.ask(source_id='message:00000000-0000-4000-8000-000000000000')
        with patch('imperium.message_answers._require_selected_message',
                   side_effect=RuntimeFault('message-revision')):
            self.refuses('answer-source-profile', False)
        self.runtime.complete.assert_not_called()


class ReplySchemaTests(MessageAnswerTests):
    def test_strict_reply_schema(self):
        for content in ('', 'u0', '"u0"', 'null', '[]', '{}', '{"evidence_id":"u0","why":"x"}',
                        '{"evidence_id":0}', '{"evidence_id":["u0"]}', '{"evidence_id":true}',
                        '{"evidence_id":"u0","evidence_id":null}', '{"evidence_id":NaN}',
                        '{"evidence_id":"u0"} trailing', '```json\n{"evidence_id":"u0"}\n```',
                        '{"answer":"Friday 10:00"}', '{"evidence_id":{"id":"u0"}}'):
            self.runtime.complete.side_effect = None
            self.runtime.complete.return_value = FixtureCompletion(content, .1)
            self.refuses('answer-reply-format', True)

    def test_unknown_and_lookalike_ids_refuse(self):
        for identity in ('u1', 'U0', ' u0', 'u0 ', 'u00', '0', 'payload', 'payload/0', CANARY):
            self.runtime.complete.side_effect = None
            self.runtime.complete.return_value = choose(identity)
            error = self.refuses('answer-unknown-evidence', True)
            self.assertNotIn(CANARY, repr(error))

    def test_reply_type_and_bounds(self):
        for completion in (None, '{"evidence_id":"u0"}', FixtureCompletion(None, .1), FixtureCompletion(b'{}', .1)):
            self.runtime.complete.side_effect = None
            self.runtime.complete.return_value = completion
            self.refuses('answer-reply-format', True)
        exact = '{"evidence_id":"u0"}'
        self.runtime.complete.return_value = FixtureCompletion(exact + ' ' * (1024 - len(exact)), .1)
        self.assertEqual(self.ask()['status'], 'message-answer-evidence')
        self.runtime.complete.return_value = FixtureCompletion(exact + ' ' * (1025 - len(exact)), .1)
        self.refuses('answer-reply-bound', True)
        self.runtime.complete.return_value = FixtureCompletion('{"evidence_id":"\ud800"}', .1)
        self.refuses('answer-reply-format', True)

    def test_runtime_error_is_reason_only(self):
        for error in (RuntimeFault(CANARY), OSError(CANARY), ValueError(CANARY)):
            self.runtime.complete.side_effect = error
            caught = self.refuses('answer-model-unavailable', True)
            self.assertNotIn(CANARY, repr(caught))
            self.assertIsNone(caught.__cause__)

    def test_citation_failure_refuses(self):
        self.runtime.complete.side_effect = None
        self.runtime.complete.return_value = choose('u0')
        with patch('imperium.message_answers.validate_gmail_citation', return_value={'status': 'refused', 'reason': 'x'}):
            self.refuses('answer-citation', True)


class CurrentSourceTests(MessageAnswerTests):
    def revoke(self):
        self.broker.revoke(self.grant_id)

    def test_revoke_before_inference_never_calls_model(self):
        self.revoke()
        with self.assertRaises(Rejected):
            self.ask()
        self.runtime.complete.assert_not_called()

    def test_revoke_during_success_null_and_error_discards(self):
        for outcome in (choose('u0'), choose(None), RuntimeFault('model-busy')):
            self.setUp()
            def changed(*args, outcome=outcome, **kwargs):
                self.revoke()
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
            self.runtime.complete.side_effect = changed
            with self.assertRaises(Rejected):
                self.ask()

    def test_revoke_after_citation_validation_discards(self):
        self.runtime.complete.side_effect = None
        self.runtime.complete.return_value = choose('u0')
        def late(*args):
            result = validate_gmail_citation(*args)
            self.revoke()
            return result
        with patch('imperium.message_answers.validate_gmail_citation', side_effect=late):
            with self.assertRaises(Rejected):
                self.ask()

    def test_revoke_during_null_parse_discards(self):
        from imperium.local_model import _parse_json
        self.runtime.complete.side_effect = None
        self.runtime.complete.return_value = choose(None)
        def late(*args):
            result = _parse_json(*args)
            self.revoke()
            return result
        with patch('imperium.message_answers._parse_json', side_effect=late):
            with self.assertRaises(Rejected):
                self.ask()

    def test_changed_store_epoch_discards(self):
        from imperium.broker import database
        def changed(*args, **kwargs):
            with self.broker.ownership(), database(self.broker.task_path) as db:
                db.execute("UPDATE meta SET value='new-synthetic-epoch' WHERE key='epoch'")
            return choose('u0')
        self.runtime.complete.side_effect = changed
        with self.assertRaises(Rejected):
            self.ask()


class CancelTests(MessageAnswerTests):
    def test_cancel_before_model(self):
        event = threading.Event()
        event.set()
        self.refuses('answer-canceled', False, cancel=event)

    def test_cancel_during_success_null_and_error(self):
        for outcome in (choose('u0'), choose(None), RuntimeFault('model-busy'), FixtureCompletion('bad', .1)):
            event = threading.Event()
            def canceled(*args, outcome=outcome, event=event, **kwargs):
                event.set()
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
            self.runtime.complete.reset_mock()
            self.runtime.complete.side_effect = canceled
            self.refuses('answer-canceled', True, cancel=event)

    def test_cancel_during_parse_or_citation_discards_both_paths(self):
        from imperium.local_model import _parse_json
        for target, real, value in (('_parse_json', _parse_json, 'u0'), ('_parse_json', _parse_json, None),
                                    ('validate_gmail_citation', validate_gmail_citation, 'u0')):
            event = threading.Event()
            def late(*args, real=real, event=event):
                result = real(*args)
                event.set()
                return result
            self.runtime.complete.reset_mock()
            self.runtime.complete.side_effect = None
            self.runtime.complete.return_value = choose(value)
            with patch('imperium.message_answers.' + target, side_effect=late):
                self.refuses('answer-canceled', True, cancel=event)

    def test_unset_event_publishes(self):
        event = threading.Event()
        self.runtime.complete.side_effect = None
        self.runtime.complete.return_value = choose('u0')
        self.assertEqual(self.ask(cancel=event)['status'], 'message-answer-evidence')


if __name__ == '__main__':
    unittest.main()
