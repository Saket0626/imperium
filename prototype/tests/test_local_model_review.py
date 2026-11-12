"""Independent framing and completion-schema checks. No model and no broker."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.local_model import MODEL_ALIAS, ModelError, complete_fixture


KEY = "ab" * 32


def _completion(content):
    payload = {
        "model": MODEL_ALIAS,
        "choices": [{
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": content},
        }],
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def _exchange(raw):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.listen(1)

    def run():
        sock.settimeout(10)
        try:
            conn, _ = sock.accept()
        except OSError:
            return
        try:
            conn.settimeout(10)
            data = b""
            while b"\r\n\r\n" not in data:
                block = conn.recv(4096)
                if not block:
                    break
                data += block
            conn.sendall(raw)
        finally:
            conn.close()

    thread = threading.Thread(target=run)
    thread.start()
    return port, sock, thread


class LocalModelReviewTests(unittest.TestCase):
    def _finish(self, sock, thread):
        sock.close()
        thread.join(timeout=10)

    def test_split_chunked_body_is_one_completion(self):
        body = _completion('{"day":"Tuesday"}')
        half = len(body) // 2
        raw = (
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
            + f"{half:x}\r\n".encode() + body[:half] + b"\r\n"
            + f"{len(body) - half:x}\r\n".encode() + body[half:] + b"\r\n"
            + b"0\r\n\r\n"
        )
        port, sock, thread = _exchange(raw)
        self.addCleanup(self._finish, sock, thread)
        result = complete_fixture(port, KEY, "hi")
        self.assertEqual(result.content, '{"day":"Tuesday"}')

    def test_short_content_length_does_not_admit_a_chunked_prefix(self):
        prefix = _completion('{"day":"Friday"}')
        decoded = prefix + b"NOT-JSON"
        framed = f"{len(decoded):x}\r\n".encode() + decoded + b"\r\n0\r\n\r\n"
        raw = (
            b"HTTP/1.1 200 OK\r\n"
            + f"Content-Length: {len(prefix)}\r\n".encode()
            + b"Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
            + framed
        )
        port, sock, thread = _exchange(raw)
        self.addCleanup(self._finish, sock, thread)
        try:
            result = complete_fixture(port, KEY, "hi")
        except ModelError as caught:
            self.assertEqual(caught.reason, "malformed")
            self.assertNotIn("Friday", str(caught))
            self.assertNotIn("hi", str(caught))
        else:
            self.fail("admitted chunked prefix " + result.content)

    def test_duplicate_content_length_is_not_the_first_value(self):
        body = _completion('{"day":"Monday"}')
        raw = (
            b"HTTP/1.1 200 OK\r\n"
            + f"Content-Length: {len(body)}\r\n".encode()
            + b"Content-Length: 9\r\nConnection: close\r\n\r\n"
            + body
        )
        port, sock, thread = _exchange(raw)
        self.addCleanup(self._finish, sock, thread)
        with self.assertRaises(ModelError) as caught:
            complete_fixture(port, KEY, "hi")
        self.assertEqual(caught.exception.reason, "malformed")
        self.assertNotIn("Monday", str(caught.exception))

    def test_choice_level_tool_call_is_not_content(self):
        payload = {
            "model": MODEL_ALIAS,
            "choices": [{
                "finish_reason": "stop",
                "tool_calls": [{"id": "call"}],
                "message": {"role": "assistant", "content": '{"day":"Friday"}'},
            }],
        }
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        raw = (
            b"HTTP/1.1 200 OK\r\nConnection: close\r\n"
            + f"Content-Length: {len(body)}\r\n\r\n".encode()
            + body
        )
        port, sock, thread = _exchange(raw)
        self.addCleanup(self._finish, sock, thread)
        with self.assertRaises(ModelError) as caught:
            complete_fixture(port, KEY, "hi")
        self.assertEqual(caught.exception.reason, "tool-call")
        self.assertNotIn("Friday", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
