"""Local fixture completion transport. No model process and no private inputs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.local_model import (
    MODEL_ALIAS,
    SYSTEM_INSTRUCTION,
    FixtureCompletion,
    ModelError,
    complete_fixture,
    new_session_key,
)


def _read_request(conn):
    data = b""
    while b"\r\n\r\n" not in data:
        block = conn.recv(4096)
        if not block:
            break
        data += block
    head, _, rest = data.partition(b"\r\n\r\n")
    length = 0
    for line in head.decode("iso-8859-1").split("\r\n")[1:]:
        name, _, value = line.partition(":")
        if name.lower() == "content-length":
            length = int(value.strip())
    while len(rest) < length:
        block = conn.recv(4096)
        if not block:
            break
        rest += block
    return head.decode("iso-8859-1"), rest


def _answer(content="{\"answer\":1}", finish="stop", model=MODEL_ALIAS, message_extra=None):
    message = {"role": "assistant", "content": content}
    if message_extra:
        message.update(message_extra)
    payload = {
        "model": model,
        "choices": [{"finish_reason": finish, "message": message}],
    }
    return json.dumps(payload).encode("utf-8")


def _send(conn, status, reason, body=b"", headers=()):
    if isinstance(body, str):
        body = body.encode("utf-8")
    lines = [
        "HTTP/1.1 " + str(status) + " " + reason,
        "Connection: close",
        "Content-Length: " + str(len(body)),
    ]
    lines.extend(headers)
    conn.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + body)


class _OneShot:
    def __init__(self, handler):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.sock.listen(1)
        self.thread = threading.Thread(target=self._run, args=(handler,))
        self.thread.start()

    def _run(self, handler):
        self.sock.settimeout(10)
        try:
            conn, _ = self.sock.accept()
        except OSError:
            return
        try:
            conn.settimeout(10)
            handler(conn)
        finally:
            conn.close()

    def close(self):
        self.sock.close()
        self.thread.join(timeout=10)


class LocalModelTests(unittest.TestCase):
    def test_invalid_timeout_budget_does_not_connect(self):
        with mock.patch("imperium.local_model.http.client.HTTPConnection") as connection:
            for budget in (0, 31, True, 1.5, "5", None):
                with self.subTest(budget=budget), self.assertRaises(ModelError) as caught:
                    complete_fixture(12345, "a" * 64, "synthetic", timeout_seconds=budget)
                self.assertEqual(caught.exception.reason, "timeout-budget")
            connection.assert_not_called()

    def test_success_request_uses_fixed_loopback_shape(self):
        key = new_session_key()
        self.assertEqual(len(key), 64)
        self.assertTrue(all(character in "0123456789abcdef" for character in key))
        captured = []
        witness = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        witness.bind(("127.0.0.1", 0))
        witness.listen(1)
        witness.settimeout(0.2)
        proxy = "http://127.0.0.1:" + str(witness.getsockname()[1])

        def handler(conn):
            head, body = _read_request(conn)
            captured.append((head, body))
            _send(conn, 200, "OK", _answer())

        server = _OneShot(handler)
        self.addCleanup(server.close)
        self.addCleanup(witness.close)
        prompt = "caf\u00e9"
        with mock.patch.dict(os.environ, {"HTTP_PROXY": proxy, "HTTPS_PROXY": proxy}):
            started = time.monotonic()
            result = complete_fixture(server.port, key, prompt)
            elapsed = time.monotonic() - started
        self.assertIsInstance(result, FixtureCompletion)
        self.assertEqual(result.content, "{\"answer\":1}")
        self.assertGreaterEqual(result.elapsed_seconds, 0)
        self.assertLess(result.elapsed_seconds, elapsed + 0.05)
        head, body = captured[0]
        self.assertTrue(head.startswith("POST /v1/chat/completions HTTP/1.1"))
        self.assertIn("Host: 127.0.0.1:" + str(server.port), head)
        self.assertIn("Authorization: Bearer " + key, head)
        self.assertNotIn("http://", head.split("\r\n", 1)[0])
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["model"], MODEL_ALIAS)
        self.assertIs(payload["stream"], False)
        self.assertIs(type(payload["temperature"]), int)
        self.assertEqual(payload["temperature"], 0)
        self.assertEqual(payload["max_tokens"], 128)
        self.assertEqual(
            payload["messages"],
            [
                {"role": "system", "content": SYSTEM_INSTRUCTION},
                {"role": "user", "content": prompt},
            ],
        )
        self.assertNotIn("tools", payload)
        with self.assertRaises(socket.timeout):
            witness.accept()

    def test_redirect_does_not_contact_the_second_witness(self):
        witness = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        witness.bind(("127.0.0.1", 0))
        witness.listen(1)
        witness.settimeout(0.3)
        self.addCleanup(witness.close)
        location = "http://127.0.0.1:" + str(witness.getsockname()[1]) + "/witness"

        def handler(conn):
            _read_request(conn)
            _send(conn, 302, "Found", b"", ("Location: " + location,))

        server = _OneShot(handler)
        self.addCleanup(server.close)
        with self.assertRaises(ModelError) as caught:
            complete_fixture(server.port, "ab" * 32, "hello")
        self.assertEqual(str(caught.exception), "redirect")
        self.assertNotIn("witness", str(caught.exception))
        with self.assertRaises(socket.timeout):
            witness.accept()

    def test_bad_completions_are_refused(self):
        samples = {
            "malformed": (b"{", "malformed"),
            "duplicate": (
                b'{"model":"' + MODEL_ALIAS.encode() + b'","model":"other","choices":[]}',
                "duplicate",
            ),
            "invalid-utf8": (b"\xff", "invalid-utf8"),
            "nonfinite": (b'{"value":NaN}', "nonfinite"),
            "overflow": (b'{"value":1e309}', "nonfinite"),
            "recursion": (('{"a":' * 12 + "1" + "}" * 12).encode(), "recursion"),
            "model": (_answer(model="other-model"), "model"),
            "length": (_answer(finish="length"), "finish"),
            "tool-calls": (_answer(message_extra={"tool_calls": [{"id": "call"}]}), "tool-call"),
            "function-call": (
                _answer(message_extra={"function_call": {"name": "run", "arguments": "{}"}}),
                "tool-call",
            ),
            "empty": (_answer(content=""), "empty"),
            "content": (_answer(content="a" * 8193), "content"),
            "choices": (
                json.dumps({
                    "model": MODEL_ALIAS,
                    "choices": [
                        {"finish_reason": "stop", "message": {"role": "assistant", "content": "one"}},
                        {"finish_reason": "stop", "message": {"role": "assistant", "content": "two"}},
                    ],
                }).encode(),
                "choice",
            ),
            "role": (_answer().replace(b'"assistant"', b'"user"'), "role"),
            "status": None,
        }
        for name, sample in samples.items():
            with self.subTest(name=name):
                def handler(conn, sample=sample):
                    _read_request(conn)
                    if sample is None:
                        _send(conn, 500, "Error", b"nope")
                        return
                    _send(conn, 200, "OK", sample[0])

                server = _OneShot(handler)
                self.addCleanup(server.close)
                with self.assertRaises(ModelError) as caught:
                    complete_fixture(server.port, "cd" * 32, "hello")
                expected = "status" if sample is None else sample[1]
                self.assertEqual(str(caught.exception), expected)
                self.assertNotIn("hello", str(caught.exception))
                self.assertNotIn("CANARY", str(caught.exception))

        def truncated(conn):
            _read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 40\r\nConnection: close\r\n\r\nshort")

        server = _OneShot(truncated)
        self.addCleanup(server.close)
        with self.assertRaises(ModelError) as caught:
            complete_fixture(server.port, "cd" * 32, "hello")
        self.assertEqual(caught.exception.reason, "truncated")

        def oversize(conn):
            _read_request(conn)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 65537\r\nConnection: close\r\n\r\n")

        server = _OneShot(oversize)
        self.addCleanup(server.close)
        with self.assertRaises(ModelError) as caught:
            complete_fixture(server.port, "cd" * 32, "hello")
        self.assertEqual(caught.exception.reason, "oversize")

    def test_invalid_inputs_do_not_connect(self):
        key = "a" * 64
        samples = (
            (True, key, "hi", 128, "port"),
            (0, key, "hi", 128, "port"),
            (65536, key, "hi", 128, "port"),
            (1, "A" * 64, "hi", 128, "session-key"),
            (1, "g" * 64, "hi", 128, "session-key"),
            (1, key, "", 128, "prompt"),
            (1, key, "\ud800", 128, "prompt"),
            (1, key, "a" * 8193, 128, "prompt"),
            (1, key, "hi", True, "max-tokens"),
            (1, key, "hi", 0, "max-tokens"),
            (1, key, "hi", 513, "max-tokens"),
        )
        for port, session_key, prompt, max_tokens, reason in samples:
            with self.subTest(reason=reason, port=port):
                with mock.patch(
                    "imperium.local_model.http.client.HTTPConnection",
                    side_effect=AssertionError("connected"),
                ):
                    with self.assertRaises(ModelError) as caught:
                        complete_fixture(port, session_key, prompt, max_tokens)
                self.assertEqual(caught.exception.reason, reason)

    def test_timeout_and_disconnect_are_bounded(self):
        key = "ef" * 32

        def stall(conn):
            _read_request(conn)
            time.sleep(6)

        stalled = _OneShot(stall)
        self.addCleanup(stalled.close)
        with self.assertRaises(ModelError) as caught:
            complete_fixture(stalled.port, key, "wait")
        self.assertEqual(str(caught.exception), "timeout")
        self.assertNotIn("wait", str(caught.exception))

        def drop(conn):
            _read_request(conn)

        dropped = _OneShot(drop)
        self.addCleanup(dropped.close)
        with self.assertRaises(ModelError) as caught:
            complete_fixture(dropped.port, key, "drop")
        self.assertEqual(str(caught.exception), "disconnect")

        closed = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        closed.bind(("127.0.0.1", 0))
        refused = closed.getsockname()[1]
        closed.close()
        with self.assertRaises(ModelError) as caught:
            complete_fixture(refused, key, "gone")
        self.assertEqual(caught.exception.reason, "disconnect")


if __name__ == "__main__":
    unittest.main()
