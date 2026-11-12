"""Closed intent contract: eligibility, exact schema, immutability, no effects.

These tests check the contract only. A legal intent name is not evidence that
a model understood the request.
"""
from collections import OrderedDict
import copy
import dataclasses
import json
from pathlib import Path
import subprocess
import sys
from types import MappingProxyType
import unittest

from imperium import chat_intents
from imperium.chat_intents import (AUTHORITIES, KINDS, REGISTRY, Intent, IntentRefused,
                                   eligible_intents, validate_selection)

ROOT = Path(__file__).resolve().parents[1]
GENERAL = ('capabilities', 'context.reviewed', 'day.reviewed', 'profile.read')
EXPECTED = {
    None: GENERAL,
    'text': GENERAL + ('source.preview', 'source.candidates', 'source.links'),
    'message': GENERAL + ('source.preview', 'source.candidates', 'source.links',
                          'message.sitting', 'message.registration', 'message.answer'),
    'calendar': GENERAL + ('source.preview', 'source.candidates', 'calendar.project'),
    'canvas': GENERAL + ('source.preview', 'canvas.review'),
}
SELECTIONS = (None,) + KINDS
CANARY = 'CANARY-7f3e-do-not-echo'


class StrKey(str):
    pass


class LooseDict(dict):
    pass


def refused(test, reason, value, kind):
    with test.assertRaises(IntentRefused) as caught:
        validate_selection(value, kind)
    test.assertEqual(caught.exception.reason, reason)
    test.assertEqual(str(caught.exception), reason)
    return caught.exception


class RegistryTests(unittest.TestCase):
    def test_exact_names_and_eligibility_table_for_every_selection(self):
        self.assertEqual(tuple(REGISTRY), GENERAL + ('source.preview', 'source.candidates', 'source.links',
            'message.sitting', 'message.registration', 'message.answer', 'calendar.project', 'canvas.review'))
        for kind in SELECTIONS:
            self.assertEqual(eligible_intents(kind), EXPECTED[kind], kind)

    def test_full_cross_product_matches_validation(self):
        for kind in SELECTIONS:
            for name in REGISTRY:
                if name in EXPECTED[kind]:
                    self.assertIs(validate_selection({'intent': name, 'args': {}}, kind), REGISTRY[name])
                else:
                    refused(self, 'intent-ineligible', {'intent': name, 'args': {}}, kind)

    def test_authority_is_read_or_proposal_only(self):
        self.assertEqual(AUTHORITIES, ('read', 'proposal'))
        self.assertEqual({n for n, i in REGISTRY.items() if i.authority == 'proposal'}, {'day.reviewed'})
        for intent in REGISTRY.values():
            self.assertIn(intent.authority, AUTHORITIES)
            self.assertIs(type(intent), Intent)
            self.assertEqual(set(dataclasses.asdict(intent)),
                             {'name', 'kinds', 'any_kind', 'authority', 'model_kinds'})

    def test_model_metadata_matches_current_handlers(self):
        expected = {'source.candidates': {'text', 'message'}, 'message.sitting': {'message'},
                    'message.registration': {'message'}, 'message.answer': {'message'}}
        for name, intent in REGISTRY.items():
            self.assertEqual(intent.model_kinds, frozenset(expected.get(name, ())), name)
            self.assertTrue(intent.model_kinds <= intent.kinds, name)
            self.assertFalse(intent.needs_model(None), name)
        self.assertTrue(REGISTRY['source.candidates'].needs_model('text'))
        self.assertFalse(REGISTRY['source.candidates'].needs_model('calendar'))

    def test_no_fallback_action_or_write_names(self):
        for name in ('none', 'clarify', 'browser.open_known', 'booking.prepare', 'reply.draft',
                     'reply.send', 'profile.author', 'source.forget', 'source.answer', 'review.message'):
            self.assertNotIn(name, REGISTRY)
            for kind in SELECTIONS:
                refused(self, 'intent-unknown', {'intent': name, 'args': {}}, kind)

    def test_registry_and_records_are_immutable(self):
        self.assertIs(type(REGISTRY), MappingProxyType)
        with self.assertRaises(TypeError):
            REGISTRY['browser.open'] = REGISTRY['capabilities']
        with self.assertRaises(TypeError):
            del REGISTRY['capabilities']
        intent = REGISTRY['message.sitting']
        for field, value in (('name', 'capabilities'), ('authority', 'external'),
                             ('kinds', frozenset(KINDS)), ('any_kind', True)):
            with self.assertRaises(dataclasses.FrozenInstanceError):
                setattr(intent, field, value)
        for record in REGISTRY.values():
            self.assertIs(type(record.kinds), frozenset)
            self.assertIs(type(record.model_kinds), frozenset)
        self.assertIs(type(KINDS), tuple)
        self.assertIs(type(eligible_intents('message')), tuple)
        self.assertEqual(eligible_intents('message'), EXPECTED['message'])

    def test_validation_returns_registry_record_not_a_copy_of_input(self):
        value = {'intent': 'canvas.review', 'args': {}}
        result = validate_selection(value, 'canvas')
        self.assertIs(result, REGISTRY['canvas.review'])
        value['intent'] = 'capabilities'
        self.assertEqual(result.name, 'canvas.review')


class SelectedKindTests(unittest.TestCase):
    BAD = ('Text', 'text ', ' message', 'MESSAGE', 'gmail', 'file', '', 'none', 'None',
           b'text', bytearray(b'text'), 0, 1, True, False, 0.0, [], ['text'], ('text',), {'kind': 'text'},
           StrKey('text'), 'text​', 'tеxt')

    def test_wrong_kind_types_and_unknown_kinds_refuse_everywhere(self):
        for kind in self.BAD:
            with self.assertRaises(IntentRefused) as caught:
                eligible_intents(kind)
            self.assertEqual(caught.exception.reason, 'selected-kind', repr(kind))
            refused(self, 'selected-kind', {'intent': 'capabilities', 'args': {}}, kind)

    def test_kind_is_checked_before_selection(self):
        refused(self, 'selected-kind', 'not even a dict', 'gmail')

    def test_kind_carries_no_id_or_grant(self):
        for kind in ('message:9797aa82-a8ae-4ff6-a8db-bbded2200c00', 'message-upload:x', 'source-fixture'):
            refused(self, 'selected-kind', {'intent': 'source.preview', 'args': {}}, kind)


class SelectionSchemaTests(unittest.TestCase):
    def test_non_dict_and_dict_like_values_refuse(self):
        good = {'intent': 'capabilities', 'args': {}}
        for value in (None, json.dumps(good), list(good.items()), tuple(good), ('capabilities', {}),
                      MappingProxyType(good), OrderedDict(good), LooseDict(good), 'capabilities', 1):
            refused(self, 'selection-shape', value, None)

    def test_missing_extra_and_legacy_keys_refuse(self):
        for value in ({}, {'intent': 'capabilities'}, {'args': {}},
                      {'intent': 'capabilities', 'args': {}, 'reply': 'done'},
                      {'tool': 'capabilities', 'arguments': {}},
                      {'tool': 'none', 'reply': 'hello'},
                      {'intent': 'capabilities', 'arguments': {}},
                      {'Intent': 'capabilities', 'args': {}},
                      {'intent': 'capabilities', 'args': {}, 'id': 'message:x'},
                      {'intent': 'capabilities', 'args': {}, 'authority': 'external'}):
            refused(self, 'selection-shape', value, 'message')

    def test_key_type_confusion_refuses(self):
        for value in ({StrKey('intent'): 'capabilities', 'args': {}},
                      {'intent': 'capabilities', StrKey('args'): {}},
                      {b'intent': 'capabilities', 'args': {}},
                      {'intent': 'capabilities', 1: {}}):
            refused(self, 'selection-shape', value, None)

    def test_intent_name_type_confusion_refuses(self):
        for name in (None, 1, True, b'capabilities', ['capabilities'], {'name': 'capabilities'},
                     StrKey('capabilities'), REGISTRY['capabilities']):
            refused(self, 'intent-name', {'intent': name, 'args': {}}, None)

    def test_unknown_names_are_exact_with_no_normalisation(self):
        for name in ('', 'Capabilities', ' capabilities', 'capabilities ', 'capabilities\x00',
                     'capabilities\n', 'cаpabilities', 'day_reviewed', 'day.Reviewed', 'source',
                     'source.*', 'message.sitting.', '../profile.read', 'profile.read;capabilities'):
            refused(self, 'intent-unknown', {'intent': name, 'args': {}}, 'message')

    def test_args_must_be_exact_empty_dict(self):
        for args in (None, [], (), '', '{}', 0, False, set(), MappingProxyType({}), OrderedDict(),
                     LooseDict(), {'id': 'message:x'}, {'now': '2031-09-10T10:00:00Z'},
                     {'': None}, {'args': {}}):
            refused(self, 'intent-args', {'intent': 'source.preview', 'args': args}, 'text')

    def test_ineligible_model_choices_for_selected_kind(self):
        cases = (('message.sitting', 'canvas'), ('message.sitting', None), ('message.registration', 'text'),
                 ('canvas.review', 'message'), ('calendar.project', 'text'), ('source.links', 'calendar'),
                 ('source.links', 'canvas'), ('source.candidates', 'canvas'), ('source.preview', None),
                 ('calendar.project', None), ('canvas.review', None))
        for name, kind in cases:
            refused(self, 'intent-ineligible', {'intent': name, 'args': {}}, kind)

    def test_refusals_never_echo_input(self):
        values = ({'intent': CANARY, 'args': {}}, {'intent': 'capabilities', 'args': {'q': CANARY}},
                  {'intent': 'capabilities', 'args': {}, CANARY: 1}, CANARY)
        for value in values:
            with self.assertRaises(IntentRefused) as caught:
                validate_selection(value, None)
            self.assertNotIn(CANARY, str(caught.exception))
            self.assertNotIn(CANARY, repr(caught.exception))
            self.assertEqual(caught.exception.args, (caught.exception.reason,))
        with self.assertRaises(IntentRefused) as caught:
            eligible_intents(CANARY)
        self.assertNotIn(CANARY, repr(caught.exception))

    def test_refusal_is_dedicated_value_error(self):
        self.assertTrue(issubclass(IntentRefused, ValueError))
        from imperium.runtime import RuntimeFault
        self.assertFalse(issubclass(IntentRefused, RuntimeFault))


class SideEffectTests(unittest.TestCase):
    def test_inputs_are_not_mutated_on_success_or_refusal(self):
        values = ({'intent': 'source.links', 'args': {}}, {'intent': 'source.links', 'args': {'x': [1]}},
                  {'intent': 'message.sitting', 'args': {}}, {'intent': 'source.links', 'args': {}, 'z': {}})
        for value in values:
            before = copy.deepcopy(value)
            try:
                validate_selection(value, 'text')
            except IntentRefused:
                pass
            self.assertEqual(value, before)

    def test_module_has_no_execution_surface(self):
        public = {name for name in vars(chat_intents) if not name.startswith('_')}
        self.assertEqual(public - {'dataclass', 'MappingProxyType'},
                         {'KINDS', 'AUTHORITIES', 'IntentRefused', 'Intent', 'REGISTRY',
                          'eligible_intents', 'validate_selection'})

    def test_import_loads_no_runtime_broker_network_or_process_modules(self):
        # -I ignores PYTHONPATH and the working directory, so the root is inserted explicitly.
        # json is imported before the snapshot so the report itself is not counted.
        script = ('import sys,json;sys.path.insert(0,sys.argv[1]);before=set(sys.modules);'
                  'import imperium.chat_intents;print(json.dumps(sorted(set(sys.modules)-before)))')
        loaded = json.loads(subprocess.run([sys.executable, '-I', '-c', script, str(ROOT)], check=True,
                                           capture_output=True, text=True, timeout=30).stdout)
        self.assertEqual({m for m in loaded if m.startswith('imperium')}, {'imperium', 'imperium.chat_intents'})
        for forbidden in ('subprocess', 'socket', 'http', 'http.client', 'urllib', 'urllib.request', 'sqlite3'):
            self.assertNotIn(forbidden, loaded)


if __name__ == '__main__':
    unittest.main()
