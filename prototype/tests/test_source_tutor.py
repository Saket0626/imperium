import json
import tempfile
import threading
import unittest
from unittest.mock import Mock
from imperium.broker import Broker, Rejected
from imperium.local_model import FixtureCompletion
from imperium.runtime import RuntimeFault
from imperium.source_tutor import SourceTutor, source_units


class SourceTutorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.b = Broker(self.tmp.name); self.b.grant('selected', 'source-fixture')
        self.raw = '⭐ Sales375 minus costs228.\r\nOne week only; fictional example.\n'.encode()
        self.b.register_source('selected:tutor', self.raw, 'tutor-fixture', 'selected')
        self.r = Mock(); self.t = SourceTutor(self.b, self.r)
        self.value = {'answer':'Model reasoning:375 -228 =147, for one fictional week.', 'evidence_ids':['u0'], 'limit_ids':['u1']}
        self.reply()

    def reply(self):
        self.r.complete.return_value = FixtureCompletion(json.dumps(self.value), .1)

    def answer(self, **kw):
        return self.t.answer('selected:tutor', 'Explain the result and period.', **kw)

    def test_units_reconstruct_original_utf8_and_complete_qualifier_citations(self):
        out = self.answer()
        self.assertEqual(''.join(u['text'] for u in source_units(self.raw.decode())).encode(), self.raw)
        for row in out['evidence'] + out['qualifications']:
            c = row['citation']; self.assertEqual(self.raw[c['start']:c['end']].decode(), row['quote'])
        self.assertFalse(out['schedule_eligible']); self.assertFalse(out['contact_verified'])
        self.assertFalse(out['calculation_verified']); self.assertIsNone(out['time'])
        self.assertEqual(self.b.effects(), [])
        self.assertEqual(self.r.complete.call_args.kwargs, {'max_tokens':512})
        supplied = json.loads(self.r.complete.call_args.args[0].split('\n', 1)[1])
        self.assertEqual(''.join(u['text'] for u in supplied['units']).encode(), self.raw)

    def test_unknown_duplicate_cross_group_and_nonstring_ids_refuse(self):
        for evidence, limits in [(['u9'], []), (['u0','u0'], []), (['u0'], ['u0']), ([True], []), (['u0'], ['u9'])]:
            with self.subTest(evidence=evidence, limits=limits):
                self.value.update(evidence_ids=evidence, limit_ids=limits); self.reply()
                with self.assertRaisesRegex(RuntimeFault, 'tutor-evidence'): self.answer()

    def test_null_is_model_abstention_not_source_absence(self):
        self.value.update(answer=None, evidence_ids=[], limit_ids=[]); self.reply(); out = self.answer()
        self.assertEqual(out['status'], 'insufficient-evidence'); self.assertIsNone(out['answer'])
        self.assertIn('not proof', out['negative_scope'])
        self.value['limit_ids'] = ['u1']; self.reply()
        with self.assertRaises(RuntimeFault): self.answer()

    def test_preset_cancel_and_unsupported_source_never_infer(self):
        event = threading.Event(); event.set()
        with self.assertRaisesRegex(RuntimeFault, 'source-canceled'): self.answer(cancel=event)
        self.b.register_source('selected:tutor', self.raw, 'selected-calendar-v1', 'selected')
        with self.assertRaisesRegex(RuntimeFault, 'calendar-model-disabled'): self.answer()
        self.r.complete.assert_not_called()

    def test_revoke_or_cancel_during_inference_discards_valid_output(self):
        event = threading.Event()
        def canceled(*a, **k):
            event.set(); return FixtureCompletion(json.dumps(self.value), .1)
        self.r.complete.side_effect = canceled
        with self.assertRaisesRegex(RuntimeFault, 'source-canceled'): self.answer(cancel=event)
        def revoked(*a, **k):
            self.b.revoke('selected'); return FixtureCompletion(json.dumps(self.value), .1)
        self.r.complete.side_effect = revoked
        with self.assertRaises(Rejected): self.answer()

    def test_private_runtime_errors_are_opaque_and_unchained(self):
        self.r.complete.side_effect = ValueError('PRIVATE-TUTOR-CANARY')
        try: self.answer()
        except RuntimeFault as error:
            self.assertEqual(str(error), 'source-model-unavailable'); self.assertIsNone(error.__context__)
        else: self.fail('must refuse')

    def test_unit_limit_never_silently_drops_qualification_tail(self):
        self.b.register_source('selected:tutor', ('x\n'*40+'Tail qualification').encode(), 'fixture', 'selected')
        with self.assertRaisesRegex(RuntimeFault, 'tutor-unit-bound'): self.answer()
        self.r.complete.assert_not_called()

    def test_closed_reply_and_word_byte_nul_bounds(self):
        for changed in [dict(extra=True), dict(answer='x '*151), dict(answer='x'*2049), dict(answer='bad\0value'), dict(answer='\u200b'), dict(evidence_ids=[])]:
            self.value = {'answer':'example', 'evidence_ids':['u0'], 'limit_ids':[]}
            self.value.update(changed); self.reply()
            with self.assertRaises(RuntimeFault): self.answer()

    def test_postparse_revoke_still_discards(self):
        original = self.t._result
        def parsed(snapshot, completion):
            out = original(snapshot, completion); self.b.revoke('selected'); return out
        self.t._result = parsed
        with self.assertRaises(Rejected): self.answer()

    def test_whitespace_units_refuse_without_cropping_source(self):
        source = 'Fact\n \t\r\n'
        self.b.register_source('selected:tutor', source.encode(), 'fixture', 'selected')
        for evidence, limits in [(['u1'], []), (['u0'], ['u1'])]:
            self.value.update(evidence_ids=evidence, limit_ids=limits); self.reply()
            with self.assertRaisesRegex(RuntimeFault, 'tutor-evidence'): self.answer()
        self.assertEqual(''.join(u['text'] for u in source_units(source)), source)
