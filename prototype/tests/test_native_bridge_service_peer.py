"""Peer probes of the paired Unix-socket service: disposable /tmp sockets only.

No Chrome, network, host registration or OS identity. The token is ephemeral
prototype transport material; nothing here claims same-user containment.
"""
import json
import os
from pathlib import Path
import socket
import struct
import threading
import time
import unittest

from imperium.browser_bridge import encode_frame
from imperium.native_bridge_service import NativeClient, NativeService
from imperium.runtime import RuntimeFault

DEADLINE = 0.3


def raw_frame(body):
    return struct.pack('=I', len(body)) + body


class ServicePeerTests(unittest.TestCase):
    def setUp(self):
        self.hook_calls = []
        previous = threading.excepthook
        threading.excepthook = lambda args: self.hook_calls.append(args.exc_type)
        self.addCleanup(setattr, threading, 'excepthook', previous)
        self.service = NativeService('a' * 32, frame_seconds=DEADLINE)
        self.addCleanup(self.service.close)
        self.config = self.service.configuration()

    def tearDown(self):
        self.assertEqual(self.hook_calls, [], 'uncaught thread exception')

    def raw(self):
        stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(stream.close)
        stream.settimeout(2)
        stream.connect(self.service.path)
        return stream

    def client(self):
        client = NativeClient(self.config, self.config['origin'])
        self.addCleanup(client.close)
        return client

    def pair_frame(self, **change):
        return encode_frame(dict({'type': 'pair', 'token': self.config['token'], 'origin': self.config['origin']}, **change))

    def assert_closed_silently(self, stream):
        self.assertEqual(stream.recv(4096), b'')

    def test_bad_pair_frames_get_zero_bytes_and_release_their_slot(self):
        token = self.config['token'].encode()
        bodies = [
            json.dumps({'type': 'pair', 'token': self.config['token'], 'origin': self.config['origin'], 'x': 1}).encode(),
            json.dumps({'type': 'PAIR', 'token': self.config['token'], 'origin': self.config['origin']}).encode(),
            json.dumps({'type': 'pair', 'token': [self.config['token']], 'origin': self.config['origin']}).encode(),
            json.dumps({'type': 'pair', 'token': 'é' * 64, 'origin': self.config['origin']}).encode(),
            b'{"type":"pair","token":"' + token + b'","token":"' + token + b'","origin":"' + self.config['origin'].encode() + b'"}',
            json.dumps({'type': 'hello', 'version': 1}).encode(),
            b'{not json',
        ]
        for body in bodies:
            stream = self.raw()
            stream.sendall(raw_frame(body))
            self.assert_closed_silently(stream)
        stream = self.raw()
        stream.sendall(struct.pack('=I', 1 << 20))
        self.assert_closed_silently(stream)
        hello = self.client().exchange({'type': 'hello', 'version': 1})
        self.assertEqual(hello['type'], 'hello')

    def test_unpaired_connections_hold_the_two_slots_only_until_the_deadline(self):
        first, second = self.raw(), self.raw()
        time.sleep(0.05)
        with self.assertRaises(RuntimeFault) as caught:
            NativeClient(self.config, self.config['origin'])
        self.assertEqual(str(caught.exception), 'native-pair')
        self.assert_closed_silently(first)
        self.assert_closed_silently(second)
        self.assertEqual(self.client().exchange({'type': 'hello', 'version': 1})['type'], 'hello')

    def test_frame_deadline_is_absolute_not_per_byte(self):
        stream = self.raw()
        frame = self.pair_frame()
        stream.sendall(frame[:4])
        for index in range(4, len(frame)):
            time.sleep(DEADLINE / 8)
            try:
                stream.sendall(frame[index:index + 1])
            except OSError:
                break
        self.assert_closed_silently(stream)

    def test_trickled_frame_inside_deadline_pairs(self):
        stream = self.raw()
        frame = self.pair_frame()
        for chunk in (frame[:3], frame[3:20], frame[20:]):
            stream.sendall(chunk)
            time.sleep(0.02)
        size = struct.unpack('=I', stream.recv(4))[0]
        self.assertEqual(json.loads(stream.recv(size)), {'type': 'paired'})

    def test_paired_connection_idle_past_deadline_is_dropped(self):
        client = self.client()
        session = client.exchange({'type': 'hello', 'version': 1})['session']
        time.sleep(DEADLINE + 0.15)
        with self.assertRaises(RuntimeFault) as caught:
            client.exchange({'type': 'poll', 'session': session})
        self.assertEqual(str(caught.exception), 'native-disconnected')

    def test_repair_or_wire_violation_after_pairing_closes_without_reply(self):
        for message in ({'type': 'pair', 'token': self.config['token'], 'origin': self.config['origin']},
                        {'type': 'poll', 'session': 'x'}, {'type': 'hello', 'version': 1, 'origin': 'x'}):
            stream = self.raw()
            stream.sendall(self.pair_frame())
            size = struct.unpack('=I', stream.recv(4))[0]
            stream.recv(size)
            stream.sendall(encode_frame(message))
            self.assert_closed_silently(stream)

    def test_takeover_then_old_failure_cannot_cancel_new_lease(self):
        old, new = self.client(), self.client()
        old_session = old.exchange({'type': 'hello', 'version': 1})['session']
        new_session = new.exchange({'type': 'hello', 'version': 1})['session']
        with self.assertRaises(RuntimeFault):
            old.exchange({'type': 'poll', 'session': old_session})
        op = self.service.bridge.prepare('open doordash')
        self.assertEqual(new.exchange({'type': 'poll', 'session': new_session})['id'], op['id'])

    def test_tokens_are_per_instance_and_not_interchangeable(self):
        other = NativeService('a' * 32, frame_seconds=DEADLINE)
        self.addCleanup(other.close)
        self.assertNotEqual(other.configuration()['token'], self.config['token'])
        self.assertRegex(self.config['token'], r'\A[0-9a-f]{64}\Z')
        with self.assertRaises(RuntimeFault):
            NativeClient(dict(other.configuration(), token=self.config['token']), self.config['origin'])

    def test_client_configuration_is_closed_before_any_connect(self):
        bad = [dict(self.config, extra='x'), dict(self.config, token=1), {'socket': self.config['socket']},
               dict(self.config, socket=b'/tmp/x')]
        for config in bad:
            with self.assertRaises(RuntimeFault) as caught:
                NativeClient(config, self.config['origin'])
            self.assertEqual(str(caught.exception), 'native-configuration')
        with self.assertRaises(RuntimeFault) as caught:
            NativeClient(self.config, self.config['origin'] + 'x')
        self.assertEqual(str(caught.exception), 'native-origin')

    def test_close_with_blocked_workers_finishes_and_removes_everything(self):
        stalled = self.raw()
        stalled.sendall(self.pair_frame()[:6])
        client = self.client()
        client.exchange({'type': 'hello', 'version': 1})
        directory = Path(self.service.path).parent
        started = time.monotonic()
        self.service.close()
        self.assertLess(time.monotonic() - started, 3)
        self.assertFalse(directory.exists())
        self.assertFalse(self.service._acceptor.is_alive())
        self.assertFalse(any(thread.is_alive() for thread in self.service._threads))
        with self.assertRaises(RuntimeFault):
            NativeClient(self.config, self.config['origin'])
        with self.assertRaises(RuntimeFault):
            self.service.bridge.prepare('open doordash')

    def test_thread_history_stays_bounded_over_many_connections(self):
        for _ in range(25):
            stream = self.raw()
            stream.sendall(raw_frame(b'[]'))
            self.assert_closed_silently(stream)
        time.sleep(0.05)
        self.client()
        self.assertLessEqual(len(self.service._threads), 3)

    def test_socket_and_directory_modes(self):
        self.assertEqual(os.stat(self.service.path).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(Path(self.service.path).parent).st_mode & 0o777, 0o700)
        self.assertTrue(self.service.path.startswith('/tmp/imperium-native-'))


if __name__ == '__main__':
    unittest.main()
