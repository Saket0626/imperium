"""Peer contract probes for selected-text source answers. Disposable synthetic only.

Desired contract (primary hardening): SourceAnswers.answer(source_id, question,
cancel=None) with an exact threading.Event checked before the source read and
inference and after every completion outcome; source revoke/recovery/change
always wins; private runtime failure text is never chained or echoed; exact
FixtureCompletion/str; a bounded UTF-8 reply before JSON parsing; a strict
closed schema; a final current check after parsing; no source echo in refusals.
No model, server, Chrome, account or shared runtime.
"""
import json
import threading
import traceback
import unittest
import uuid
from unittest import mock
import tempfile

from imperium import source_answers as module
from imperium.broker import Broker, Rejected
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import UploadSession
from imperium.source_answers import SourceAnswers

CANARY = 'CANARY-7Q source text'
SOURCE = ('⭐ Synthetic notes. ' + CANARY + '. The café closes on Friday.\n').encode('utf-8')
GOOD = json.dumps({'answer': 'Friday.', 'quote': 'café closes on Friday'}, ensure_ascii=False)
NULL = json.dumps({'answer': None, 'quote': None})
REPLY_CAP = 16384
# Primary's announced selected-text-answer-v2 profile: the prior 8 keys plus 4 exact
# additions; the citation adds store_epoch. (The first run pinned the v1 sets: §38a.)
SHAPE = {'status', 'answer', 'quote', 'authority', 'elapsed_seconds', 'evidence_status', 'citation', 'history_scope',
         'profile', 'schedule_eligible', 'effects', 'coverage'}
CITATION = {'source_id', 'revision', 'sha256', 'start', 'end', 'offset_basis', 'grant_generation', 'store_epoch'}
V2 = {'profile': 'selected-text-answer-v2', 'schedule_eligible': False, 'effects': []}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-answer-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.broker = Broker(self.tmp.name)
        self.broker.grant('selected', 'source-fixture')
        self.broker.register_source('selected:notes', SOURCE, 'caller-v1', 'selected')
        self.runtime = mock.Mock()
        self.runtime.complete.return_value = FixtureCompletion(GOOD, 0.1)
        self.answers = SourceAnswers(self.broker, self.runtime)

    def ask(self, question='When does the café close?', cancel=None):
        return self.answers.answer('selected:notes', question, cancel)

    def assertOpaque(self, error, *private):
        rendered = ''.join(traceback.format_exception(type(error), error, error.__traceback__))
        self.assertIsNone(error.__cause__)
        self.assertTrue(error.__context__ is None or error.__suppress_context__)
        for text in (CANARY, 'PRIVATE') + private:
            self.assertNotIn(text, str(error))
            self.assertNotIn(text, rendered)


class CancellationTests(Base):
    def test_cancel_type_is_exact_and_a_preset_event_refuses_before_source_read_or_inference(self):
        class Subclass(threading.Event):
            pass
        always = mock.Mock(); always.is_set.return_value = True
        with mock.patch.object(self.broker, 'source_snapshot', wraps=self.broker.source_snapshot) as read:
            for bad in (Subclass(), always, True, 'cancel'):
                with self.assertRaisesRegex(RuntimeFault, 'cancel'):
                    self.ask(cancel=bad)
            preset = threading.Event(); preset.set()
            with self.assertRaisesRegex(RuntimeFault, 'cancel'):
                self.ask(cancel=preset)
            self.assertEqual(read.call_count, 0)
        self.runtime.complete.assert_not_called()
        self.assertEqual(self.ask(cancel=threading.Event())['status'], 'answered-from-source')
        self.assertEqual(self.ask(cancel=None)['status'], 'answered-from-source')

    def test_cancel_set_during_inference_wins_for_every_completion_outcome(self):
        outcomes = {
            'success': lambda: FixtureCompletion(GOOD, 0.1),
            'null quote': lambda: FixtureCompletion(NULL, 0.1),
            'invented quote': lambda: FixtureCompletion('{"answer":"x","quote":"Sunday"}', 0.1),
            'malformed': lambda: FixtureCompletion('{', 0.1),
            'oversize': lambda: FixtureCompletion(' ' * (REPLY_CAP + 1), 0.1),
            'wrong type': lambda: {'content': GOOD},
            'runtime error': lambda: (_ for _ in ()).throw(RuntimeFault('PRIVATE model detail')),
            'foreign error': lambda: (_ for _ in ()).throw(ValueError('PRIVATE value detail')),
        }
        for label, outcome in outcomes.items():
            event = threading.Event()
            def complete(*_a, outcome=outcome, event=event, **_k):
                event.set()
                return outcome()
            self.runtime.complete.side_effect = complete
            with self.assertRaisesRegex(RuntimeFault, 'cancel', msg=label) as caught:
                self.ask(cancel=event)
            self.assertOpaque(caught.exception)


class FreshnessTests(Base):
    def test_revoke_recovery_or_change_during_inference_invalidates_every_outcome(self):
        changes = {
            'revoke': lambda: self.broker.revoke('selected'),
            'replace content': lambda: self.broker.register_source('selected:notes', b'Now Tuesday.', 'caller-v2', 'selected'),
            'same bytes new revision': lambda: self.broker.register_source('selected:notes', SOURCE, 'caller-v3', 'selected'),
            'restore quarantine': lambda: self.broker.quarantine_restore(),
        }
        outcomes = {'success': lambda: FixtureCompletion(GOOD, 0.1), 'null quote': lambda: FixtureCompletion(NULL, 0.1),
                    'malformed': lambda: FixtureCompletion('[]', 0.1),
                    'error': lambda: (_ for _ in ()).throw(RuntimeError('PRIVATE runtime detail'))}
        for change_label, change in changes.items():
            for outcome_label, outcome in outcomes.items():
                self.setUp()
                def complete(*_a, change=change, outcome=outcome, **_k):
                    changes_applied.append(1)
                    change()
                    return outcome()
                changes_applied = []
                self.runtime.complete.side_effect = complete
                with self.assertRaises(Rejected, msg=change_label + '/' + outcome_label) as caught:
                    self.ask(cancel=threading.Event())
                self.assertEqual(changes_applied, [1])
                self.assertOpaque(caught.exception)

    def test_final_current_check_runs_after_reply_parsing_on_answer_and_null_paths(self):
        real = module._parse_json
        for reply in (GOOD, NULL):
            for late in ('revoke', 'cancel'):
                self.setUp()
                event = threading.Event()
                def parse(text, late=late, event=event):
                    value = real(text)
                    if late == 'revoke':
                        self.broker.revoke('selected')
                    else:
                        event.set()
                    return value
                self.runtime.complete.return_value = FixtureCompletion(reply, 0.1)
                with mock.patch.object(module, '_parse_json', side_effect=parse):
                    expected = Rejected if late == 'revoke' else RuntimeFault
                    with self.assertRaises(expected, msg=reply + ' ' + late):
                        self.ask(cancel=event)


class RuntimeFailureTests(Base):
    def test_any_runtime_exception_becomes_opaque_source_model_unavailable(self):
        for error in (RuntimeFault('PRIVATE-runtime-reason'), RuntimeFault('model-unavailable'), ValueError('PRIVATE prompt echo ' + CANARY),
                      OSError('PRIVATE socket /tmp/secret'), KeyError('PRIVATE key'), TimeoutError('PRIVATE timeout')):
            self.runtime.complete.side_effect = error
            with self.assertRaises(RuntimeFault, msg=repr(error)) as caught:
                self.ask(cancel=threading.Event())
            self.assertEqual(str(caught.exception), 'source-model-unavailable', repr(error))
            self.assertOpaque(caught.exception, '/tmp/secret')


class ReplyTests(Base):
    def test_exact_completion_and_content_types_bounded_utf8_and_strict_schema(self):
        class CompletionChild(FixtureCompletion):
            pass
        class Text(str):
            pass
        for bad in ({'content': GOOD}, CompletionChild(GOOD, 0.1), FixtureCompletion(GOOD.encode(), 0.1),
                    FixtureCompletion(Text(GOOD), 0.1), FixtureCompletion(None, 0.1), None):
            self.runtime.complete.return_value = bad
            with self.assertRaisesRegex(RuntimeFault, '^source-reply', msg=repr(type(bad))):
                self.ask()
        # Bounded before parse: exactly 16384 UTF-8 bytes parses; one more never reaches the parser.
        padded = GOOD + ' ' * (REPLY_CAP - len(GOOD.encode('utf-8')))
        self.assertEqual(len(padded.encode('utf-8')), REPLY_CAP)
        self.runtime.complete.return_value = FixtureCompletion(padded, 0.1)
        self.assertEqual(self.ask()['status'], 'answered-from-source')
        for over in (padded + ' ', GOOD + '⭐' * ((REPLY_CAP - len(GOOD.encode('utf-8'))) // 3 + 1), '\ud800' + GOOD):
            self.runtime.complete.return_value = FixtureCompletion(over, 0.1)
            with mock.patch.object(module, '_parse_json', wraps=module._parse_json) as parser:
                with self.assertRaisesRegex(RuntimeFault, '^source-reply') as caught:
                    self.ask()
                self.assertEqual(parser.call_count, 0)
            self.assertOpaque(caught.exception)
        for reply in ('[]', '"Friday"', '{"answer":"Friday."}', '{"answer":"F","quote":"Friday","extra":1}',
                      '{"answer":"F","answer":"G","quote":"Friday"}', '{"answer":"F","quote":"Friday","n":NaN}',
                      '{"answer":true,"quote":"Friday"}', '{"answer":1,"quote":null}', '{"answer":"' + CANARY + '","quote":7}'):
            self.runtime.complete.return_value = FixtureCompletion(reply, 0.1)
            with self.assertRaisesRegex(RuntimeFault, '^source-(reply|quote)', msg=reply) as caught:
                self.ask()
            self.assertOpaque(caught.exception)


class ShapeTests(Base):
    def test_answer_shape_bounds_and_refusals_echo_no_source_or_question(self):
        answer = self.ask(cancel=threading.Event())
        self.assertEqual(set(answer), SHAPE)
        self.assertEqual(set(answer['citation']), CITATION)
        self.assertEqual((answer['authority'], answer['status']), ('text-only', 'answered-from-source'))
        self.assertEqual({k: answer[k] for k in V2}, V2)
        self.assertNotIn(CANARY, answer['coverage'])
        self.assertEqual(answer['citation']['store_epoch'], self.broker.source_snapshot('selected:notes').store_epoch)
        self.assertEqual(SOURCE[answer['citation']['start']:answer['citation']['end']].decode(), answer['quote'])
        self.assertEqual([k for k in answer if 'history' in k], ['history_scope'])
        self.assertEqual(answer['history_scope'], 'single source; not added to conversation history')
        self.assertEqual(self.broker.effects(), [])
        self.runtime.complete.return_value = FixtureCompletion(json.dumps({'answer': 'Invented ' + CANARY, 'quote': None}), 0.1)
        insufficient = self.ask()
        self.assertEqual(insufficient['status'], 'insufficient-evidence')
        self.assertEqual({k: insufficient[k] for k in V2}, V2)
        self.assertIsNone(insufficient['citation'])
        self.assertNotIn(CANARY, json.dumps(insufficient))
        self.assertNotIn('Invented', json.dumps(insufficient))
        self.runtime.complete.return_value = FixtureCompletion(json.dumps({'answer': 'x', 'quote': CANARY + ' invented tail'}), 0.1)
        question = 'QUESTION-CANARY ' + 'q' * 100
        with self.assertRaisesRegex(RuntimeFault, 'quote-not-present') as caught:
            self.ask(question)
        self.assertOpaque(caught.exception, 'QUESTION-CANARY', 'invented tail')
        # Existing bounds are unchanged: 512-byte question, 5000-byte complete source.
        self.runtime.complete.return_value = FixtureCompletion(GOOD, 0.1)
        self.assertEqual(self.ask('é' * 256)['status'], 'answered-from-source')
        calls = self.runtime.complete.call_count
        for question in ('é' * 256 + 'x', '', '   ', None):
            with self.assertRaisesRegex(RuntimeFault, 'source-question'):
                self.ask(question)
        self.assertEqual(self.runtime.complete.call_count, calls)


class UploadSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-answer-upload-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.broker = Broker(self.tmp.name)
        self.runtime = mock.Mock()
        self.session = UploadSession(self.broker, self.runtime)
        self.addCleanup(self.session.close)
        self.identity = str(uuid.uuid4())
        self.session.store.admit(self.identity, 'note.txt', [SOURCE.decode()], True, True)

    def test_session_cancel_or_forget_during_inference_never_returns_an_answer_or_private_text(self):
        self.runtime.complete.return_value = FixtureCompletion(GOOD, 0.1)
        self.assertEqual(self.session.answer(self.identity, 'When?')['status'], 'answered-from-source')
        for action in ('cancel', 'forget'):
            for failing in (False, True):
                def complete(*_a, action=action, failing=failing, **_k):
                    if action == 'cancel':
                        self.session.cancel()
                    else:
                        self.session.forget(self.identity)
                    if failing:
                        raise RuntimeError('PRIVATE runtime detail ' + CANARY)
                    return FixtureCompletion(GOOD, 0.1)
                self.runtime.complete.side_effect = complete
                with self.assertRaises((RuntimeFault, Rejected), msg=action + str(failing)) as caught:
                    self.session.answer(self.identity, 'When?')
                rendered = ''.join(traceback.format_exception(type(caught.exception), caught.exception, caught.exception.__traceback__))
                self.assertNotIn('PRIVATE', rendered)
                self.assertNotIn(CANARY, rendered)
                if action == 'forget':
                    self.setUp()


if __name__ == '__main__':
    unittest.main()
