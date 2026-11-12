"""Peer probes for the navigation-only bridge: in-memory streams, injected clock, no I/O.

An extension acknowledgement is a claim. Nothing here observes a browser.
"""
import io
import struct
import threading
import unittest

from imperium.browser_bridge import BrowserBridge, MAX_FRAME, encode_frame, read_frame
from imperium.runtime import RuntimeFault

EXT = 'abcdefghijklmnopabcdefghijklmnop'
ORIGIN = 'chrome-extension://' + EXT + '/'


def frame(body):
    return io.BytesIO(struct.pack('=I', len(body)) + body)


def refuses(test, reason, call, *args):
    with test.assertRaises(RuntimeFault) as caught:
        call(*args)
    test.assertEqual(str(caught.exception), reason)


class FramePeerTests(unittest.TestCase):
    def test_exact_size_boundary(self):
        body = b'{"a":"' + b'x' * (MAX_FRAME - 8) + b'"}'
        self.assertEqual(len(body), MAX_FRAME)
        self.assertEqual(len(read_frame(frame(body))['a']), MAX_FRAME - 8)
        refuses(self, 'bridge-frame-bound', read_frame, frame(body[:-2] + b'x"}'))

    def test_deep_nesting_within_size_is_a_bridge_fault_not_recursion_error(self):
        for body in (b'[' * 8000 + b']' * 8000, b'{"a":' * 2700 + b'1' + b'}' * 2700):
            self.assertLessEqual(len(body), MAX_FRAME)
            try:
                read_frame(frame(body))
            except RuntimeFault:
                pass
            else:
                self.fail('deep nesting accepted')

    def test_exact_container_depth_boundary_for_read_and_encode(self):
        def nested(levels):
            # levels counts containers: the top object plus alternating list/object children.
            value = 1
            for index in range(levels - 1):
                value = [value] if index % 2 == 0 else {'k': value}
            return {'a': value}
        for levels, accepted in ((8, True), (9, False)):
            value = nested(levels)
            if accepted:
                self.assertEqual(read_frame(io.BytesIO(encode_frame(value))), value)
            else:
                refuses(self, 'bridge-frame', encode_frame, value)
                body = __import__('json').dumps(value, separators=(',', ':')).encode()
                refuses(self, 'bridge-frame-json', read_frame, frame(body))

    def test_lone_surrogate_in_key_refused_but_valid_pair_accepted(self):
        refuses(self, 'bridge-frame-json', read_frame, frame(b'{"\\udc00":1}'))
        self.assertEqual(read_frame(frame(b'{"e":"\\ud83d\\ude00"}')), {'e': '\U0001F600'})

    def test_invalid_utf8_forms_refuse(self):
        for raw in (b'{"a":"\xed\xa0\x80"}', b'{"a":"\xc0\xaf"}', b'\xef\xbb\xbf{}', b'{"a":"\xf4\x90\x80\x80"}'):
            refuses(self, 'bridge-frame-json', read_frame, frame(raw))

    def test_header_truncation_and_clean_eof(self):
        self.assertIsNone(read_frame(io.BytesIO(b'')))
        for raw in (b'\x05\x00', struct.pack('=I', 5) + b'{}'):
            refuses(self, 'bridge-frame-truncated', read_frame, io.BytesIO(raw))

    def test_every_host_reply_round_trips_through_framing(self):
        bridge = BrowserBridge(EXT, clock=lambda: 0)
        hello = bridge.connect(ORIGIN)
        op = bridge.prepare('open doordash')
        replies = [hello, op, bridge.exchange(hello['session'], {'type': 'poll'}),
                   bridge.exchange(hello['session'], {'type': 'poll'})]
        for reply in replies:
            self.assertEqual(read_frame(io.BytesIO(encode_frame(reply))), reply)


class BridgePeerTests(unittest.TestCase):
    def setUp(self):
        self.now = [100]
        self.bridge = BrowserBridge(EXT, clock=lambda: self.now[0])
        self.session = self.bridge.connect(ORIGIN)['session']

    def result(self, identity, status='opened', tab=7):
        return {'type': 'result', 'id': identity, 'status': status, 'tab_id': tab}

    def dispatch(self):
        op = self.bridge.prepare('take me to doordash')
        self.assertEqual(self.bridge.exchange(self.session, {'type': 'poll'})['id'], op['id'])
        return op

    def test_extension_id_and_origin_are_exact(self):
        class S(str):
            pass
        for bad in ('A' * 32, 'q' * 32, 'a' * 31, 'a' * 33, S('a' * 32), None):
            refuses(self, 'bridge-extension-id', BrowserBridge, bad)
        for origin in (ORIGIN[:-1], ORIGIN.upper(), ORIGIN + ' ', S(ORIGIN)):
            refuses(self, 'bridge-origin', self.bridge.connect, origin)

    def test_session_type_confusion_refused(self):
        class S(str):
            pass
        for session in (S(self.session), self.session.encode(), None, self.session + ' '):
            refuses(self, 'bridge-session', self.bridge.exchange, session, {'type': 'poll'})

    def test_poll_and_result_schema_are_closed(self):
        op = self.dispatch()
        for message in ({'type': 'POLL'}, {'type': 'poll', 'x': None}, {'type': 'result'},
                        dict(self.result(op['id']), extra=1), {'type': 'navigate', 'id': op['id'],
                        'status': 'opened', 'tab_id': 1}):
            refuses(self, 'bridge-message', self.bridge.exchange, self.session, message)
        for tab in (-1, 2147483648, 7.0, '7', [7], None):
            refuses(self, 'bridge-result', self.bridge.exchange, self.session, self.result(op['id'], 'opened', tab))
        for status in ('OPENED', 'loaded', None, ['opened']):
            refuses(self, 'bridge-result', self.bridge.exchange, self.session, self.result(op['id'], status, 7))
        self.assertEqual(self.bridge.status(op['id'])['status'], 'dispatched')

    def test_ack_before_dispatch_is_ignored_and_dispatch_still_happens_once(self):
        op = self.bridge.prepare('open doordash')
        self.assertEqual(self.bridge.exchange(self.session, self.result(op['id']))['status'], 'queued')
        self.assertEqual(self.bridge.exchange(self.session, {'type': 'poll'})['id'], op['id'])
        self.assertEqual(self.bridge.exchange(self.session, {'type': 'poll'}), {'type': 'idle'})

    def test_late_ack_from_new_session_cannot_resolve_unknown_outcome(self):
        op = self.dispatch()
        session = self.bridge.connect(ORIGIN)['session']
        late = self.bridge.exchange(session, self.result(op['id']))
        self.assertEqual((late['status'], late['tab_id']), ('outcome-unknown', None))
        self.assertEqual(self.bridge.exchange(session, {'type': 'poll'}), {'type': 'idle'})

    def test_claims_never_become_page_or_account_observations(self):
        hello = BrowserBridge(EXT, clock=lambda: 0).connect(ORIGIN)
        self.assertEqual((hello['reads'], hello['screen'], hello['accounts']), (False, False, False))
        self.assertEqual(hello['capabilities'], ['navigate.doordash-home'])
        op = self.dispatch()
        reported = self.bridge.exchange(self.session, self.result(op['id']))
        self.assertEqual((reported['status'], reported['page'], reported['authority'], reported['url']),
                         ('extension-reported-opened', 'not-observed', 'public-navigation-only',
                          'https://www.doordash.com/'))

    def test_expiry_boundary_is_inclusive(self):
        self.now[0] = 100 + 299
        self.bridge.exchange(self.session, {'type': 'poll'})
        self.now[0] = 100 + 300
        refuses(self, 'bridge-expired', self.bridge.exchange, self.session, {'type': 'poll'})
        refuses(self, 'bridge-session', self.bridge.exchange, self.session, {'type': 'poll'})

    def test_concurrent_polls_dispatch_one_operation_once(self):
        op = self.bridge.prepare('open doordash')
        barrier, results = threading.Barrier(8), []
        def poll():
            barrier.wait()
            results.append(self.bridge.exchange(self.session, {'type': 'poll'}))
        threads = [threading.Thread(target=poll) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        self.assertEqual([r.get('id') for r in results if r['type'] == 'navigate'], [op['id']])
        self.assertEqual(sum(r == {'type': 'idle'} for r in results), 7)

    def test_operation_cap_is_per_instance_lifetime_and_survives_reconnect(self):
        # Primary contract: 64 operations per bridge object, terminal history kept;
        # a fresh instance is required afterwards.
        for _ in range(64):
            self.bridge.prepare('open doordash')
        self.session = self.bridge.connect(ORIGIN)['session']
        refuses(self, 'bridge-session-limit', self.bridge.prepare, 'open doordash')
        self.assertEqual(self.bridge.exchange(self.session, {'type': 'poll'}), {'type': 'idle'})
        fresh = BrowserBridge(EXT, clock=lambda: self.now[0])
        session = fresh.connect(ORIGIN)['session']
        self.assertEqual(fresh.prepare('open doordash')['status'], 'queued')
        self.assertEqual(fresh.exchange(session, {'type': 'poll'})['type'], 'navigate')


if __name__ == '__main__':
    unittest.main()
