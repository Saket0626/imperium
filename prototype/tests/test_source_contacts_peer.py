"""Peer adversarial probes for source_contacts (Phase A, display-only claims).

Synthetic snapshots only, with the actual existing byte-citation validators. No
model, network, store, HTTP, UI, binding or draft. Address claims are literal source
text; nothing here verifies an instructor, recipient, ownership or deliverability.
"""
import base64
import copy
import dataclasses
import hashlib
import json
import unittest
from unittest import mock

from imperium.gmail_citation import validate_gmail_citation
from imperium.runtime import RuntimeFault
from imperium.source_contacts import source_contacts
from tests.test_source_links import snapshot

IDENTITY = '11111111-1111-4111-8111-111111111111'


def body(text):
    raw = text.encode()
    return dict(data=base64.urlsafe_b64encode(raw).decode().rstrip('='), size=len(raw))


def message(payload, **extra):
    raw = json.dumps(dict(id='synthetic', threadId='synthetic', internalDate='1710000000000', payload=payload, **extra)).encode()
    return snapshot('x', True, content=raw, sha256=hashlib.sha256(raw).hexdigest())


def mixed(*texts):
    return message(dict(mimeType='multipart/mixed',
                        parts=[dict(partId=str(i), mimeType='text/plain', body=body(t)) for i, t in enumerate(texts)]))


class CountTests(unittest.TestCase):
    def test_attempts_are_counted_across_all_gmail_parts_and_refuse_whole_before_any_citation(self):
        ok = source_contacts(mixed(' '.join('a%d@example.com' % i for i in range(5)),
                                   ' '.join('b%d@example.com' % i for i in range(5))))
        self.assertEqual((len(ok['candidates']), ok['examined_tokens'], ok['omitted_tokens']), (10, 10, 0))
        snap = mixed('one@example.com', 'two@example.com')
        for row in source_contacts(snap)['candidates']:
            self.assertEqual(validate_gmail_citation(snap, row['citation'], row['quote'])['status'], 'gmail-citation')
        self.assertEqual([r['citation']['part_path'] for r in source_contacts(snap)['candidates']], ['payload/0', 'payload/1'])
        with mock.patch('imperium.gmail_citation.validate_gmail_citation', side_effect=AssertionError('citation before bound')):
            for parts in ((' '.join(['@'] * 6), 'z@example.com ' * 5), ('bad@ ' * 6, 'good@example.com ' * 5)):
                with self.assertRaisesRegex(RuntimeFault, '^contacts-count-bound$') as caught:
                    source_contacts(mixed(*parts))
                self.assertNotIn('example', str(caught.exception))


class CoverageTests(unittest.TestCase):
    def test_html_only_html_alternative_and_header_only_messages(self):
        html = message(dict(mimeType='text/html', body=body('<p>prof@example.com</p>')))
        alternative = message(dict(mimeType='multipart/alternative', parts=[
            dict(partId='0', mimeType='text/plain', body=body('plain prof@example.com')),
            dict(partId='1', mimeType='text/html', body=body('<b>prof@example.com</b>'))]))
        for label, snap in (('html only', html), ('plain+html alternative', alternative)):
            with self.assertRaisesRegex(RuntimeFault, '^contacts-message-coverage$', msg=label):
                source_contacts(snap)
        # RECORDED (§49): the common text+HTML alternative shape is refused, not reduced to its plain part.
        header = message(dict(mimeType='text/plain', headers=[{'name': 'From', 'value': 'Prof <prof@example.com>'},
                                                             {'name': 'Reply-To', 'value': 'prof@example.com'}],
                              body=body('No body address.')))
        out = source_contacts(header)
        self.assertEqual((out['candidates'], out['examined_tokens']), ([], 0))
        self.assertNotIn('prof@', json.dumps(out))
        for bad in (b'{', b'[]', b'{"id":"x"}', json.dumps({'id': 'x', 'threadId': 'x', 'internalDate': '1', 'payload': {
                'mimeType': 'text/plain', 'body': {'data': '!!!', 'size': 3}}}).encode()):
            snap = snapshot('x', True, content=bad, sha256=hashlib.sha256(bad).hexdigest())
            with self.assertRaisesRegex(RuntimeFault, '^contacts-message-coverage$'):
                source_contacts(snap)


class GrammarTests(unittest.TestCase):
    def test_exact_length_label_tld_and_shape_boundaries(self):
        accept = ['a' * 64 + '@example.com', 'a@' + 'b' * 63 + '.com', 'a@b.' + 'c' * 63, 'A.B+c_d-e@Sub.Example.ORG',
                  'x@host.local', 'x@corp.internal', 'a@b.cd',
                  'a' * 64 + '@' + '.'.join(['b' * 61] * 3) + '.ccc']          # exactly 254 bytes
        self.assertEqual(len(accept[-1]), 254)
        reject = ['a' * 65 + '@example.com', 'a@' + 'b' * 64 + '.com', 'a@b.' + 'c' * 64, 'a@b.c', 'a@b.c1', 'a@b.123',
                  'a@localhost', '.a@b.com', 'a.@b.com', 'a..b@c.com', 'a@-b.com', 'a@b-.com', 'a@b_c.com', 'a@b..com',
                  'a@b.com.', '@b.com', 'a@', '@', 'a@b@c.com', '@handle', 'a@[127.0.0.1]', 'a@1.2.3.4',
                  'a' * 64 + '@' + '.'.join(['b' * 61] * 3) + '.cccc']         # 255 bytes
        for token in accept:
            out = source_contacts(snapshot('see ' + token + ' now'))
            self.assertEqual([r['address_claim'] for r in out['candidates']], [token], token)
            self.assertEqual(out['omitted_tokens'], 0, token)
        for token in reject:
            out = source_contacts(snapshot('see ' + token + ' now'))
            self.assertEqual((out['candidates'], out['omitted_tokens'], out['examined_tokens']), ([], 1, 1), token)
            self.assertNotIn(token, json.dumps(out), token)


class OffsetTests(unittest.TestCase):
    def test_unicode_offsets_and_per_unit_context_in_text_and_gmail(self):
        first = 'café ☕ é 👩‍🔬\r\nlee@example.com then x kim@example.com'
        second = 'Unit two has bad@ and ok@example.com'
        snap = mixed(first, second)
        out = source_contacts(snap)
        self.assertEqual([r['address_claim'] for r in out['candidates']], ['lee@example.com', 'kim@example.com', 'ok@example.com'])
        for row in out['candidates']:
            self.assertEqual(validate_gmail_citation(snap, row['citation'], row['quote'])['status'], 'gmail-citation')
        self.assertEqual([r['complete_plain_context'] for r in out['candidates']], [first, first, None])   # per unit
        self.assertEqual(out['omitted_tokens'], 1)
        text = snapshot(first)
        for row in source_contacts(text)['candidates']:
            c = row['citation']
            self.assertEqual(text.content[c['start']:c['end']].decode(), row['quote'])

    def test_context_byte_boundary_and_no_redaction_of_other_text(self):
        pad = 'é' * 375                                  # 750 bytes
        exact = pad + 'x' * (768 - 750 - len(' a@example.com')) + ' a@example.com'
        self.assertEqual(len(exact.encode()), 768)
        self.assertEqual(source_contacts(snapshot(exact))['candidates'][0]['complete_plain_context'], exact)
        over = 'x' + exact                               # 769 bytes, still one unit
        self.assertEqual(len(over.encode()), 769)
        self.assertIsNone(source_contacts(snapshot(over))['candidates'][0]['complete_plain_context'])
        # RECORDED: complete context is shown verbatim; non-@ sensitive-looking text is NOT redacted.
        secretish = 'token=abc123 password: hunter2 contact a@example.com'
        self.assertEqual(source_contacts(snapshot(secretish))['candidates'][0]['complete_plain_context'], secretish)


class ProfileTests(unittest.TestCase):
    def test_cross_profile_identity_and_size_bounds_refuse_even_with_zero_candidates(self):
        base = snapshot('no address')
        for changes in ({'revision': 'selected-gmail-message-v1'}, {'source_id': 'message:' + IDENTITY},
                        {'source_id': 'selected:ABCDEF12-1111-4111-8111-111111111111',      # non-canonical upper-case UUID
                         'grant_id': 'upload:ABCDEF12-1111-4111-8111-111111111111'},
                        {'source_id': 'selected:' + IDENTITY.replace('-', ''), 'grant_id': 'upload:' + IDENTITY.replace('-', '')},
                        {'grant_id': 'message-upload:' + IDENTITY}, {'revision': 'selected-calendar-v1'},
                        {'source_id': 'canvas:' + IDENTITY}, {'generation': 1.0}, {'store_epoch': 'e' * 81}, {'store_epoch': 'a\x00b'},
                        {'sha256': base.sha256.upper()}, {'sha256': 'f' * 64}):
            with self.assertRaises(RuntimeFault, msg=str(changes)):
                source_contacts(dataclasses.replace(base, **changes))
        msg = message(dict(mimeType='text/plain', body=body('none')))
        with self.assertRaises(RuntimeFault):
            source_contacts(dataclasses.replace(msg, grant_id='upload:' + IDENTITY))
        for size, ok in ((16384, True), (16385, False)):
            raw = b'x' * size
            snap = dataclasses.replace(base, content=raw, sha256=hashlib.sha256(raw).hexdigest())
            if ok:
                self.assertEqual(source_contacts(snap)['candidates'], [])
            else:
                with self.assertRaisesRegex(RuntimeFault, 'contacts-bounds'):
                    source_contacts(snap)
        raw = b'{' + b' ' * 65536
        with self.assertRaisesRegex(RuntimeFault, 'contacts-bounds'):
            source_contacts(dataclasses.replace(msg, content=raw, sha256=hashlib.sha256(raw).hexdigest()))


class AliasTests(unittest.TestCase):
    def test_results_are_independent_and_mutation_cannot_affect_later_calls_or_the_snapshot(self):
        snap = snapshot('a@example.com b@example.com')
        before = copy.deepcopy(source_contacts(snap))
        first = source_contacts(snap)
        first['candidates'][0]['citation']['start'] = 999
        first['source']['sha256'] = 'mutated'
        first['candidates'].append({'address_claim': 'injected@example.com'})
        self.assertIsNot(first['candidates'][0]['citation'], first['candidates'][1]['citation'])
        self.assertEqual(source_contacts(snap), before)
        self.assertEqual(snap.sha256, hashlib.sha256(snap.content).hexdigest())


if __name__ == '__main__':
    unittest.main()
