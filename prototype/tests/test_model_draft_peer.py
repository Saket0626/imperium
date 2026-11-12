"""Peer adversarial probes: UploadSession.model_draft (two independent sources).

Mock runtime and disposable state only; no model, browser, account, send or OS.
Concurrency comes from the test thread while inference is held OUTSIDE S; nothing
re-enters a parent method from a component/broker callback (component-level cancel
hooks only). The model body stays UNVERIFIED prose; recipient comes only from binding.
"""
import json
import tempfile
import threading
import traceback
import unittest
from unittest import mock

from imperium.broker import Broker, Busy, Rejected, database
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import UploadSession
from tests import test_web_chat as helpers

ID = '00000000-0000-4000-8000-%012d'
WORDING = ['Homework 11: 240 minus 134.\n', 'One fictional day only.\n']
DIRECTORY = ['Fictional directory, not verified.\n', 'prof@example.com\n']
GOOD = {'answer': 'Suggested: 240 minus 134 is 106 for one fictional day.', 'evidence_ids': ['u0'], 'limit_ids': ['u1']}


def completion(value=GOOD):
    return FixtureCompletion(json.dumps(value), 0.1)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='imperium-model-draft-peer-')
        self.addCleanup(self.tmp.cleanup)
        self.broker = Broker(self.tmp.name)
        self.runtime = mock.Mock()
        self.runtime.complete.return_value = completion()
        self.s = UploadSession(self.broker, self.runtime)
        self.addCleanup(self.s.close)
        self.w = self.s.store.admit(ID % 1, 'Homework.txt', WORDING, True, True)
        self.r = self.s.store.admit(ID % 2, 'Directory.txt', DIRECTORY, True, True)
        review = self.s.contact_preview(self.r['id'], 'text')['review_id']
        self.binding = self.s.contact_bind(self.r['id'], 'text', review, 0, True, True)['binding_id']

    def draft(self, purpose='Explain the homework result to my instructor.', binding=None, recipient=None, kind='text', wording=None):
        return self.s.model_draft(wording or self.w['id'], recipient or self.r['id'], kind, binding or self.binding, purpose)

    def bound(self):
        b = self.s.contacts._binding
        return None if b is None else b.identity


class ShapeTests(Base):
    def test_two_independent_sources_closed_blocks_and_body_claims_stay_prose(self):
        claims = 'To: attacker@example.com. Sent on Friday 2027-06-03. Dear Dr. Nobody.'
        self.runtime.complete.return_value = completion(dict(GOOD, answer=claims))
        out = self.draft()
        self.assertEqual(set(out), {'status', 'profile', 'wording', 'attachment', 'recipient', 'contact_verified',
                                    'account_write', 'send_capable', 'schedule_eligible', 'time', 'effects'})
        self.assertEqual((out['status'], out['profile']), ('local-model-draft', 'bound-local-model-draft-v1'))
        self.assertEqual((out['contact_verified'], out['account_write'], out['send_capable'], out['schedule_eligible'],
                          out['time'], out['effects']), (False, False, False, False, None, []))
        self.assertEqual(out['wording']['body'], claims)
        self.assertEqual((out['wording']['to'], out['wording']['subject'], out['wording']['time']), (None, None, None))
        self.assertEqual(out['recipient']['candidate']['quote'], 'prof@example.com')
        self.assertEqual(out['recipient']['attachment']['id'], self.r['id'])
        self.assertEqual(out['attachment']['id'], self.w['id'])
        prompt = self.runtime.complete.call_args.args[0]
        self.assertNotIn('prof@example.com', prompt)                      # recipient source never sent to the model
        payload = json.loads(prompt.split('\n', 1)[1])
        self.assertEqual(''.join(u['text'] for u in payload['units']), ''.join(WORDING))
        self.assertEqual(self.bound(), self.binding)                      # success preserves the binding
        self.assertEqual(self.broker.effects(), [])
        # Same attachment as wording and recipient also works (the API does not constrain sources).
        self.runtime.complete.return_value = completion(dict(GOOD, evidence_ids=['u0'], limit_ids=[]))
        same = self.draft(wording=self.r['id'])                          # wording source == recipient source
        self.assertEqual(same['status'], 'local-model-draft')
        self.assertEqual(same['attachment']['id'], same['recipient']['attachment']['id'])

    def test_gmail_message_recipient_with_text_wording(self):
        from tests.test_source_links import snapshot
        raw = snapshot('Directory claim:\ngmailprof@example.com\nNot verified.', True).content.decode()
        m = self.s.messages.admit(ID % 9, 'Synthetic.json', [raw], True, True)
        review = self.s.contact_preview(m['id'], 'message')['review_id']
        binding = self.s.contact_bind(m['id'], 'message', review, 0, True, True)['binding_id']
        out = self.draft(binding=binding, recipient=m['id'], kind='message')
        self.assertEqual(out['recipient']['candidate']['quote'], 'gmailprof@example.com')
        self.assertEqual(out['recipient']['candidate']['citation']['basis'], 'gmail-decoded-part-v1')
        self.assertNotIn('gmailprof', self.runtime.complete.call_args.args[0])


class HeldInferenceTests(Base):
    def test_concurrent_actions_during_held_inference_never_publish_and_keep_newer_bindings(self):
        # Each cooperating action must itself SUCCEED with its expected result (no swallowed errors):
        # (action, expected status of its return value or None for cancel(), binding kept afterwards?)
        actions = {
            'stop': (lambda t: t.s.cancel(), None, False),
            'forget wording': (lambda t: t.s.forget(t.w['id']), 'attachment-forgotten', False),
            'forget recipient': (lambda t: t.s.forget(t.r['id']), 'attachment-forgotten', False),
            'prepare': (lambda t: t.s.prepare('Next.txt'), 'attachment-prepared', False),
            'contact preview': (lambda t: t.s.contact_preview(t.r['id'], 'text'), 'source-contact-evidence', False),
            'tutor turn': (lambda t: t.s.tutor(t.w['id'], 'Explain step by step'), 'source-tutor-explanation', False),
            'user-text local draft': (lambda t: t.s.local_draft(t.r['id'], 'text', t.binding, 'User text.'), 'local-draft', True),
            'second model draft': (lambda t: t.draft('A newer purpose.'), 'local-model-draft', True),
        }
        for label, (action, status, keeps) in actions.items():
            self.setUp()
            started, release, calls = threading.Event(), threading.Event(), []
            def complete(*_a, **_k):
                calls.append(1)
                if len(calls) == 1:
                    started.set(); release.wait(5)
                return completion(dict(GOOD, evidence_ids=['u0'], limit_ids=[]))
            self.runtime.complete.side_effect = complete
            out = []
            def run():
                try:
                    out.append(self.draft())
                except Exception as error:
                    out.append(error)
            worker = threading.Thread(target=run)
            worker.start()
            try:
                self.assertTrue(started.wait(3), label)
                returned = action(self)                            # S is free: inference holds no lock
                if status is None:
                    self.assertIsNone(returned, label)
                else:
                    self.assertEqual(returned['status'], status, label)
            finally:
                release.set(); worker.join(5)
            self.assertFalse(worker.is_alive(), label)
            self.assertIsInstance(out[0], Exception, label)        # the held draft never publishes
            self.assertNotIn('Suggested', str(out[0]), label)
            if keeps:
                # A newer generation owns the binding; the old failure must NOT cancel it.
                self.assertEqual(self.bound(), self.binding, label)
            else:
                self.assertIsNone(self.bound(), label)
            self.assertEqual(self.broker.effects(), [], label)


class FreshnessTests(Base):
    def test_either_source_revoke_epoch_restore_or_final_pair_callback_refuses(self):
        changes = {
            'revoke wording': lambda t: t.s.store.forget(t.w['id']),
            'revoke recipient': lambda t: t.s.store.forget(t.r['id']),
            'store epoch': lambda t: t._epoch(),
            'restore quarantine': lambda t: t.broker.quarantine_restore(),
        }
        for label, change in changes.items():
            self.setUp()
            def complete(*_a, change=change, **_k):
                change(self)
                return completion()
            self.runtime.complete.side_effect = complete
            with self.assertRaises((RuntimeFault, Rejected), msg=label):
                self.draft()
            self.assertIsNone(self.bound(), label)                 # same generation: fail-closed cancel (primary choice)
        real = Broker.validate_source_pair
        hooks = {
            'component cancel in final pair': (lambda t: t.s.contacts.cancel(), 'contact-stale'),
            'session Event set in final pair': (lambda t: t.s._turn_cancel.set(), 'attachment-canceled'),
            'pair reports change': (None, 'source changed'),
        }
        for label, (hook, reason) in hooks.items():
            self.setUp()
            def pair(broker, first, second, hook=hook):
                if hook is None:
                    raise Rejected('source changed during answer')
                hook(self)
                return real(broker, first, second)
            with mock.patch.object(Broker, 'validate_source_pair', pair):
                with self.assertRaisesRegex((RuntimeFault, Rejected), reason, msg=label):
                    self.draft()
            self.assertEqual(self.runtime.complete.call_count, 1, label)

    def _epoch(self):
        with self.broker.ownership(), database(self.broker.task_path) as db:
            db.execute("UPDATE meta SET value='model-draft-peer-epoch' WHERE key='epoch'")


class RefusalTests(Base):
    def test_errors_null_and_malformed_witnesses_with_recorded_binding_effects(self):
        self.runtime.complete.side_effect = ValueError('PRIVATE model detail')
        with self.assertRaises(RuntimeFault) as caught:
            self.draft()
        self.assertEqual(str(caught.exception), 'source-model-unavailable')
        rendered = ''.join(traceback.format_exception(type(caught.exception), caught.exception, caught.exception.__traceback__))
        self.assertNotIn('PRIVATE', rendered)
        self.assertIsNone(self.bound())                              # RECORDED: fail-closed, reselect required
        self.setUp()
        self.runtime.complete.return_value = completion({'answer': None, 'evidence_ids': [], 'limit_ids': []})
        out = self.draft()
        self.assertEqual((out['wording']['status'], out['wording']['body']), ('insufficient-evidence', None))
        self.assertEqual(self.bound(), self.binding)
        cases = [
            (dict(purpose='é' * 256 + 'x'), 'source-question', None),
            (dict(binding=ID % 77), 'contact-stale', None),
            (dict(recipient=ID % 1), 'contact-stale', None),               # wording attachment does not own the binding
            (dict(kind='message'), 'attachment-unknown', None),
            (dict(kind='calendar'), 'contact-kind', 'kept'),
        ]
        for kwargs, reason, kept in cases:
            self.setUp()
            self.runtime.complete.reset_mock()
            with self.assertRaisesRegex(RuntimeFault, reason, msg=str(kwargs)[:40]):
                self.draft(**kwargs)
            self.runtime.complete.assert_not_called()
            # RECORDED (§55): refusals inside the registered turn cancel the binding; the kind check
            # runs before registration and keeps it.
            self.assertEqual(self.bound(), self.binding if kept else None, str(kwargs)[:40])


class PairTests(Base):
    def test_validate_source_pair_detects_corruption_and_is_not_reentrant(self):
        a = self.broker.source_snapshot(self.w['source_id'])
        b = self.broker.source_snapshot(self.r['source_id'])
        self.assertIsNone(self.broker.validate_source_pair(a, b))
        self.assertIsNone(self.broker.validate_source_pair(a, a))
        for bad in ((a, None), (None, b), ('x', b)):
            with self.assertRaises(Rejected):
                self.broker.validate_source_pair(*bad)
        with self.broker.ownership(), database(self.broker.task_path) as db:
            db.execute('UPDATE sources SET content=? WHERE id=?', (b'corrupt', self.r['source_id']))
        with self.assertRaises(Rejected):
            self.broker.validate_source_pair(a, b)
        # Contract: must not be called while already holding broker ownership (non-recursive lock).
        with self.broker.ownership():
            with self.assertRaisesRegex(Busy, 'broker busy'):        # the broker's actual non-blocking flock refusal
                self.broker.validate_source_pair(a, a)


class HTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def test_closed_route_types_and_no_model_on_refused_witness(self):
        up = self.server.uploads
        w = up.store.admit(ID % 1, 'Homework.txt', WORDING, True, True)
        r = up.store.admit(ID % 2, 'Directory.txt', DIRECTORY, True, True)
        review = self.post({'cmd': 'contact-preview', 'id': r['id'], 'kind': 'text'})[1]['review_id']
        binding = self.post({'cmd': 'contact-bind', 'id': r['id'], 'kind': 'text', 'review_id': review, 'index': 0,
                             'human_selected': True, 'acknowledged': True})[1]['binding_id']
        self.predictor.complete = mock.Mock(return_value=completion())
        body = {'cmd': 'local-model-draft', 'wording_id': w['id'], 'recipient_id': r['id'], 'recipient_kind': 'text',
                'binding_id': binding, 'purpose': 'Explain.'}
        for change in ({'to': 'x@example.com'}, {'subject': 's'}, {'time': 'Friday'}, {'source_id': w['source_id']},
                       {'purpose': None}, {'recipient_kind': 1}, {'binding_id': True}):
            self.assertEqual(self.post(dict(body, **change))[0], 400, change)
        refused = self.post(dict(body, binding_id=ID % 55))[1]
        self.assertEqual((refused['status'], refused['reason']), ('rejected', 'contact-stale'))
        self.predictor.complete.assert_not_called()
        # The refused witness cancelled the binding (fail-closed); rebind, then the closed route succeeds once.
        review = self.post({'cmd': 'contact-preview', 'id': r['id'], 'kind': 'text'})[1]['review_id']
        binding = self.post({'cmd': 'contact-bind', 'id': r['id'], 'kind': 'text', 'review_id': review, 'index': 0,
                             'human_selected': True, 'acknowledged': True})[1]['binding_id']
        out = self.post(dict(body, binding_id=binding))[1]
        self.assertEqual(out['status'], 'local-model-draft')
        self.assertEqual(self.predictor.complete.call_count, 1)
        self.assertEqual(self.predictor.complete.call_args.kwargs, {'max_tokens': 512})
        self.assertEqual((self.server.broker.effects(), self.server.companion._history), ([], []))


if __name__ == '__main__':
    unittest.main()
