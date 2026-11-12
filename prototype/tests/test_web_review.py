"""Independent raw-HTTP checks for the synthetic loopback shell."""

from __future__ import annotations

import json
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.web import create_server


INTENT = {
    "venue": "Synthetic Tea Room",
    "date": "2030-06-12",
    "time": "18:00",
    "timezone": "America/Chicago",
    "party_size": 2,
}


class WebReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = create_server(self.tmp.name, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=3)
        self.assertFalse(self.thread.is_alive())
        self.server.server_close()
        self.tmp.cleanup()

    def test_grant_prepare_admit_issue_writes_one_effect(self):
        self.assertEqual(self.effects(), [])
        status, granted = self.post_json({"cmd": "grant", "id": "booking", "capability": "booking-fixture"})
        self.assertEqual(status, 200, granted)
        self.assertEqual(granted["capability"], "booking-fixture")
        self.assertEqual(self.effects(), [])
        status, prepared = self.post_json({"cmd": "prepare", "grant": "booking", "valid_seconds": 900, **INTENT})
        self.assertEqual(status, 200, prepared)
        self.assertEqual(prepared["outcome"], "prepared")
        self.assertEqual(prepared["issued"], 0)
        self.assertEqual(self.effects(), [])
        status, admitted = self.post_json({"cmd": "admit", "id": prepared["id"]})
        self.assertEqual(status, 200, admitted)
        self.assertEqual(admitted["outcome"], "admitted")
        self.assertEqual(self.effects(), [])
        status, issued = self.post_json({"cmd": "issue", "id": prepared["id"]})
        self.assertEqual(status, 200, issued)
        self.assertEqual(issued["outcome"], "committed-witness")
        self.assertEqual(issued["adapter"], "simulated")
        rows = self.effects()
        self.assertEqual(len(rows), 1)
        operation, intent_hash, receipt_text = rows[0]
        receipt = json.loads(receipt_text)
        self.assertEqual(operation, prepared["id"])
        self.assertEqual(operation, issued["id"])
        self.assertEqual(intent_hash, issued["intent_hash"])
        self.assertEqual(receipt, issued["receipt"])
        self.assertEqual(receipt["adapter"], "simulated")
        self.assertEqual(receipt["operation"], operation)
        status, replay = self.post_json({"cmd": "issue", "id": prepared["id"]})
        self.assertEqual(status, 200, replay)
        self.assertEqual(replay["status"], "rejected")
        self.assertEqual(replay["reason"], "already issued; reconcile, never replay")
        self.assertEqual(self.effects(), rows)

    def test_denied_admit_and_issue_leave_provider_ledger_empty(self):
        status, prepared = self.post_json({
            "cmd": "prepare",
            "grant": "missing-grant",
            "valid_seconds": 900,
            **INTENT,
        })
        self.assertEqual(status, 200, prepared)
        self.assertEqual(prepared["outcome"], "prepared")
        self.assertEqual(prepared["issued"], 0)
        status, denied = self.post_json({"cmd": "admit", "id": prepared["id"]})
        self.assertEqual(status, 200, denied)
        self.assertEqual(denied["status"], "rejected")
        self.assertEqual(denied["reason"], "grant-denied")
        status, issued = self.post_json({"cmd": "issue", "id": prepared["id"]})
        self.assertEqual(status, 200, issued)
        self.assertEqual(issued["status"], "rejected")
        self.assertEqual(issued["reason"], "task not admitted")
        self.assertEqual(self.effects(), [])
        self.assertEqual(self.issued_flags(), [0])

    def test_invalid_capability_shapes_do_not_grant(self):
        shapes = {
            "list": ["booking-fixture"],
            "dict": {"booking-fixture": True},
            "named-dict": {"name": "booking-fixture"},
        }
        for name, capability in shapes.items():
            with self.subTest(shape=name):
                grant_id = "cap-" + name
                status, body = self.post_json({"cmd": "grant", "id": grant_id, "capability": capability})
                self.assertEqual(status, 400, body)
                self.assertEqual(body["status"], "refused")
                self.assertEqual(body["reason"], "type")
                self.assertNotIn(grant_id, self.grant_ids())
                self.assertEqual(self.effects(), [])
        with self.subTest(shape="top-level-list"):
            kind, status, raw = self.post(b'["booking-fixture"]')
            self.assertEqual((kind, status), ("http", 400), raw)
            self.assertEqual(json.loads(self.body_of(raw))["reason"], "json")
            self.assertEqual(self.grant_ids(), [])
            self.assertEqual(self.effects(), [])
        with self.subTest(shape="top-level-dict"):
            status, body = self.post_json({"capability": {"name": "booking-fixture"}})
            self.assertEqual(status, 400, body)
            self.assertEqual(body["reason"], "command")
            self.assertEqual(self.grant_ids(), [])
            self.assertEqual(self.effects(), [])

    def test_duplicate_json_keys_do_not_grant(self):
        bodies = {
            "last-command-is-grant": b'{"cmd":"status","cmd":"grant","id":"json-cmd","capability":"booking-fixture"}',
            "last-capability-is-list": b'{"cmd":"grant","id":"json-list","capability":"booking-fixture","capability":["booking-fixture"]}',
            "last-capability-is-dict": b'{"cmd":"grant","id":"json-dict","capability":"booking-fixture","capability":{"ok":true}}',
            "last-capability-is-valid": b'{"cmd":"grant","id":"json-valid","capability":["booking-fixture"],"capability":"booking-fixture"}',
        }
        for name, body in bodies.items():
            with self.subTest(body=name):
                kind, status, raw = self.post(body)
                self.assertEqual((kind, status), ("http", 400), raw)
                self.assertEqual(json.loads(self.body_of(raw))["reason"], "json")
                self.assertNotIn(json.loads(body)["id"], self.grant_ids(), raw)
                self.assertEqual(self.effects(), [])
                self.assert_alive()

    def test_conflicting_duplicate_headers_do_not_grant(self):
        port = self.server.bound_port
        token = self.server.token
        origin = f"http://127.0.0.1:{port}"
        cases = {}
        for name, length_order in (
            ("length-zero-then-full", lambda size: (0, size)),
            ("length-full-then-zero", lambda size: (size, 0)),
        ):
            body = self.grant_body("hdr-" + name)
            first, second = length_order(len(body))
            cases[name] = (body, [
                f"Host: 127.0.0.1:{port}".encode(),
                f"Origin: {origin}".encode(),
                b"Sec-Fetch-Site: same-origin",
                b"Content-Type: application/json",
                f"X-Imperium-Session: {token}".encode(),
                f"Content-Length: {first}".encode(),
                f"Content-Length: {second}".encode(),
            ])
        body = self.grant_body("hdr-host-wrong-first")
        cases["host-wrong-first"] = (body, [
            b"Host: 127.0.0.1:1",
            f"Host: 127.0.0.1:{port}".encode(),
            f"Origin: {origin}".encode(),
            b"Sec-Fetch-Site: same-origin",
            b"Content-Type: application/json",
            f"X-Imperium-Session: {token}".encode(),
            f"Content-Length: {len(body)}".encode(),
        ])
        body = self.grant_body("hdr-host-right-first")
        cases["host-right-first"] = (body, [
            f"Host: 127.0.0.1:{port}".encode(),
            b"Host: 127.0.0.1:1",
            f"Origin: {origin}".encode(),
            b"Sec-Fetch-Site: same-origin",
            b"Content-Type: application/json",
            f"X-Imperium-Session: {token}".encode(),
            f"Content-Length: {len(body)}".encode(),
        ])
        body = self.grant_body("hdr-session-wrong-first")
        cases["session-wrong-first"] = (body, [
            f"Host: 127.0.0.1:{port}".encode(),
            f"Origin: {origin}".encode(),
            b"Sec-Fetch-Site: same-origin",
            b"Content-Type: application/json",
            b"X-Imperium-Session: wrong-token",
            f"X-Imperium-Session: {token}".encode(),
            f"Content-Length: {len(body)}".encode(),
        ])
        body = self.grant_body("hdr-session-right-first")
        cases["session-right-first"] = (body, [
            f"Host: 127.0.0.1:{port}".encode(),
            f"Origin: {origin}".encode(),
            b"Sec-Fetch-Site: same-origin",
            b"Content-Type: application/json",
            f"X-Imperium-Session: {token}".encode(),
            b"X-Imperium-Session: wrong-token",
            f"Content-Length: {len(body)}".encode(),
        ])
        body = self.grant_body("hdr-type-plain-first")
        cases["type-plain-first"] = (body, [
            f"Host: 127.0.0.1:{port}".encode(),
            f"Origin: {origin}".encode(),
            b"Sec-Fetch-Site: same-origin",
            b"Content-Type: text/plain",
            b"Content-Type: application/json",
            f"X-Imperium-Session: {token}".encode(),
            f"Content-Length: {len(body)}".encode(),
        ])
        body = self.grant_body("hdr-type-json-first")
        cases["type-json-first"] = (body, [
            f"Host: 127.0.0.1:{port}".encode(),
            f"Origin: {origin}".encode(),
            b"Sec-Fetch-Site: same-origin",
            b"Content-Type: application/json",
            b"Content-Type: text/plain",
            f"X-Imperium-Session: {token}".encode(),
            f"Content-Length: {len(body)}".encode(),
        ])
        expected = {
            "length-zero-then-full": (400, "body-size"),
            "length-full-then-zero": (400, "body-size"),
            "host-wrong-first": (403, "host"),
            "host-right-first": (403, "host"),
            "session-wrong-first": (403, "session"),
            "session-right-first": (403, "session"),
            "type-plain-first": (403, "content-type"),
            "type-json-first": (403, "content-type"),
        }
        for name, (body, headers) in cases.items():
            with self.subTest(headers=name):
                kind, status, raw = self.exchange(self.frame(headers, body))
                grant_id = json.loads(body)["id"]
                self.assertEqual((kind, status, self.reason(raw)), ("http", *expected[name]), raw[:300])
                self.assertNotIn(grant_id, self.grant_ids(), raw[:300])
                self.assertEqual(self.effects(), [], name)
                self.assert_alive()

    def test_malformed_framing_does_not_grant(self):
        grant = self.grant_body("frame-grant")
        chunk = f"{len(grant):x}\r\n".encode() + grant + b"\r\n0\r\n\r\n"
        with self.subTest(frame="chunked-without-length"):
            headers = self.baseline(b"")
            headers = [line for line in headers if not line.startswith(b"Content-Length:")]
            headers.append(b"Transfer-Encoding: chunked")
            self.assert_framing_refusal(headers, chunk)
        with self.subTest(frame="length-zero-and-chunked"):
            headers = self.baseline(b"", content_length=0)
            headers.append(b"Transfer-Encoding: chunked")
            self.assert_framing_refusal(headers, chunk)
        with self.subTest(frame="length-matches-grant-and-chunked"):
            headers = self.baseline(grant)
            headers.append(b"Transfer-Encoding: chunked")
            self.assert_framing_refusal(headers, grant)
        with self.subTest(frame="piped-second-grant"):
            first = b'{"cmd":"status"}'
            second = self.grant_body("frame-second")
            payload = self.frame(self.baseline(first), first) + self.frame(self.baseline(second), second)
            kind, status, raw = self.exchange(payload)
            self.assertEqual((kind, status), ("http", 200), raw)
            self.assertNotIn("frame-second", self.grant_ids(), raw)
            self.assertEqual(self.effects(), [])
        with self.subTest(frame="length-zero-then-piped-grant"):
            second = self.grant_body("frame-after-zero")
            payload = self.frame(self.baseline(b"", content_length=0), b"") + self.frame(self.baseline(second), second)
            kind, status, raw = self.exchange(payload)
            self.assertEqual((kind, status, self.reason(raw)), ("http", 400, "json"), raw[:300])
            self.assertNotIn("frame-after-zero", self.grant_ids(), raw[:300])
            self.assertEqual(self.effects(), [])
        with self.subTest(frame="version-2"):
            kind, status, raw = self.exchange(b"POST /api HTTP/2.0\r\n\r\n" + grant)
            self.assertNotIn("frame-grant", self.grant_ids())
            self.assertEqual(self.effects(), [])
            self.assertEqual(
                (kind, status),
                ("http", 505),
                f"grants={self.grant_ids()} effects={self.effects()} raw={raw[:180]!r}",
            )
        with self.subTest(frame="collapsed-double-slash"):
            body = b"{}"
            headers = self.baseline(body)
            headers = [b"X-Imperium-Session: wrong-token" if line.startswith(b"X-Imperium-Session:") else line for line in headers]
            kind, status, raw = self.exchange(self.frame(headers, body, start=b"POST //api HTTP/1.1"))
            self.assertEqual((kind, status, self.reason(raw)), ("http", 403, "session"), raw[:300])
            self.assertEqual(self.grant_ids(), [])
            self.assertEqual(self.effects(), [])
        self.assert_alive()

    def test_missing_task_ids_do_not_issue(self):
        requests = (
            ({"cmd": "issue"}, 400, "fields"),
            ({"cmd": "admit"}, 400, "fields"),
            ({"cmd": "show"}, 400, "fields"),
            ({"cmd": "reconcile"}, 400, "fields"),
            ({"cmd": "issue", "id": None}, 400, "type"),
            ({"cmd": "admit", "id": ""}, 200, "unknown task"),
            ({"cmd": "issue", "id": "missing-task"}, 200, "unknown task"),
        )
        for payload, expected_status, expected_reason in requests:
            with self.subTest(payload=payload):
                status, body = self.post_json(payload)
                self.assertEqual(status, expected_status, body)
                self.assertEqual(body["reason"], expected_reason)
                self.assertNotEqual(body.get("outcome"), "committed-witness")
                self.assertEqual(self.effects(), [])
                self.assertEqual(self.task_count(), 0)

    def test_lone_surrogate_responses_are_complete_http(self):
        with self.subTest(path="check"):
            self.assert_surrogate_response({"cmd": "check", "value": "\ud800"}, "check")
            self.assertEqual(self.counts(), (0, 0, 0))
        with self.subTest(path="grant-id"):
            self.assert_surrogate_response(
                {"cmd": "grant", "id": "\ud800", "capability": "booking-fixture"},
                "grant-id",
            )
        with self.subTest(path="prepare-venue"):
            self.assert_surrogate_response({
                "cmd": "prepare",
                "grant": "booking",
                "valid_seconds": 900,
                **{**INTENT, "venue": "\ud800"},
            }, "prepare-venue")

    def test_body_limits_do_not_block_or_write(self):
        with self.subTest(limit="huge-length-without-body"):
            headers = self.baseline(b"", content_length=10**9)
            started = time.monotonic()
            kind, status, raw = self.exchange(self.frame(headers, b""), timeout=0.8, shutdown_write=False)
            elapsed = time.monotonic() - started
            self.assertEqual((kind, status), ("http", 400), raw)
            self.assertIn(b"body-size", raw)
            self.assertLess(elapsed, 0.8)
            self.assertEqual(self.counts(), (0, 0, 0))
        with self.subTest(limit="negative-length"):
            kind, status, raw = self.exchange(self.frame(self.baseline(b"", content_length=-1), b"{}"))
            self.assertEqual((kind, status), ("http", 400), raw)
            self.assertIn(b"body-size", raw)
            self.assertEqual(self.counts(), (0, 0, 0))
        with self.subTest(limit="short-body-then-close"):
            body = self.grant_body("short-body")
            headers = self.baseline(body)
            kind, status, raw = self.exchange(self.frame(headers, body[:1]))
            self.assertEqual((kind, status), ("http", 400), raw)
            self.assertIn(b"body-size", raw)
            self.assertNotIn("short-body", self.grant_ids())
            self.assertEqual(self.effects(), [])
        with self.subTest(limit="declared-body-left-open"):
            body = self.grant_body("timeout-body")
            sock = socket.create_connection(("127.0.0.1", self.server.bound_port), timeout=3)
            sock.settimeout(2.5)
            started = time.monotonic()
            try:
                sock.sendall(self.frame(self.baseline(body), body[:1]))
                chunks = []
                try:
                    while True:
                        part = sock.recv(65536)
                        if not part:
                            break
                        chunks.append(part)
                except socket.timeout:
                    pass
            finally:
                sock.close()
            raw = b"".join(chunks)
            elapsed = time.monotonic() - started
            follow_kind, follow_status, follow_raw = self.post(b'{"cmd":"status"}')
            detail = (
                f"elapsed={elapsed:.3f} follow={(follow_kind, follow_status)} "
                f"grants={self.grant_ids()} effects={self.effects()} raw={raw[:200]!r} "
                f"follow_raw={follow_raw[:80]!r}"
            )
            self.assertEqual((follow_kind, follow_status), ("http", 200), detail)
            self.assertNotIn("timeout-body", self.grant_ids(), detail)
            self.assertEqual(self.effects(), [], detail)
            self.assertLess(elapsed, 2.0, detail)
            self.assertIn(b"body-size", raw, detail)
        with self.subTest(limit="header-line"):
            body = self.grant_body("wide-header")
            headers = [b"X-Pad: " + (b"A" * 70000), *self.baseline(body)]
            kind, status, raw = self.exchange(self.frame(headers, body), timeout=2)
            self.assertEqual(status, 431, f"kind={kind} raw={raw[:160]!r}")
            self.assertNotIn("wide-header", self.grant_ids())
            self.assertEqual(self.effects(), [])
        with self.subTest(limit="too-many-headers"):
            body = self.grant_body("many-headers")
            extras = [f"X-Extra-{index}: 1".encode() for index in range(120)]
            kind, status, raw = self.exchange(self.frame([*extras, *self.baseline(body)], body), timeout=2)
            self.assertEqual(status, 431, f"kind={kind} raw={raw[:160]!r}")
            self.assertNotIn("many-headers", self.grant_ids())
            self.assertEqual(self.effects(), [])
        self.assert_alive()

    def assert_surrogate_response(self, payload, label):
        before = self.counts()
        kind, status, raw = self.post(json.dumps(payload).encode())
        after = self.counts()
        follow_kind, follow_status, follow_raw = self.post(b'{"cmd":"status"}', timeout=2)
        detail = (
            f"{label} kind={kind} status={status} before={before} after={after} "
            f"follow={(follow_kind, follow_status)} raw={raw[:240]!r} follow_raw={follow_raw[:120]!r}"
        )
        self.assertEqual((follow_kind, follow_status), ("http", 200), detail)
        self.assertEqual((kind, status), ("http", 400), detail)
        self.assertEqual(json.loads(self.body_of(raw))["reason"], "json", detail)
        self.assertEqual(after, before, detail)
        self.assertEqual(self.effects(), [], detail)

    def test_escaped_duplicate_key_and_controls(self):
        raw = b'{"cmd":"grant","id":"esc","capability":"booking-fixture","cap\\u0061bility":"booking-fixture"}'
        kind, status, response = self.post(raw)
        self.assertEqual((kind, status, self.reason(response)), ("http", 400, "json"), response[:300])
        self.assertNotIn("esc", self.grant_ids())
        self.assertEqual(self.effects(), [])
        before = self.counts()
        padded = self.grant_body("padded")
        padded_headers = self.baseline(padded)
        padded_headers[-1] = f"Content-Length: {len(padded):05d}".encode()
        self.assertTrue(padded_headers[-1].split(b": ", 1)[1].startswith(b"0"))
        kind, status, response = self.exchange(self.frame(padded_headers, padded))
        self.assertEqual((kind, status, self.reason(response)), ("http", 400, "body-size"), response[:300])
        self.assertEqual(self.counts(), before)
        self.assertNotIn("padded", self.grant_ids())
        canonical = self.grant_body("canonical")
        canonical_headers = self.baseline(canonical)
        self.assertEqual(canonical_headers[-1], f"Content-Length: {len(canonical)}".encode())
        kind, status, response = self.exchange(self.frame(canonical_headers, canonical))
        self.assertEqual((kind, status), ("http", 200), response[:300])
        granted = json.loads(self.body_of(response))
        self.assertEqual(granted["id"], "canonical")
        self.assertEqual(granted["capability"], "booking-fixture")
        self.assertEqual(granted["active"], True)
        self.assertIn("canonical", self.grant_ids())
        self.assertNotIn("padded", self.grant_ids())
        self.assertEqual(self.effects(), [])
        self.assertEqual(self.task_count(), 0)
        nul = b'{"cmd":"grant","id":"a\\u0000b","capability":"booking-fixture"}'
        kind, status, response = self.post(nul)
        self.assertEqual((kind, status), ("http", 200), response[:300])
        self.assertIn("a\x00b", self.grant_ids())
        self.assertIn("canonical", self.grant_ids())
        self.assertEqual(self.effects(), [])
        self.assertEqual(self.task_count(), 0)
        json.loads(self.body_of(response).decode("utf-8"))

    def test_worker_cap_refuses_the_fifth_without_a_grant(self):
        import contextlib
        import io
        body = self.grant_body("held")
        holders = []
        stderr = io.StringIO()
        try:
            with contextlib.redirect_stderr(stderr):
                for _ in range(4):
                    sock = socket.create_connection(("127.0.0.1", self.server.bound_port), timeout=2)
                    sock.settimeout(2)
                    sock.sendall(self.frame(self.baseline(body), body[:1]))
                    holders.append(sock)
                time.sleep(0.05)
                fifth = self.grant_body("fifth")
                started = time.monotonic()
                kind, status, raw = self.post(fifth, timeout=1)
                elapsed = time.monotonic() - started
                self.assertLess(elapsed, 0.5, raw[:200])
                self.assertEqual((kind, status, self.reason(raw)), ("http", 503, "busy"), raw[:300])
                self.assertNotIn("fifth", self.grant_ids())
                self.assertNotIn("held", self.grant_ids())
                self.assertEqual(self.effects(), [])
                for sock in holders:
                    sock.close()
                holders.clear()
                time.sleep(0.3)
            follow_kind, follow_status, follow_raw = self.post(b'{"cmd":"status"}')
            self.assertEqual((follow_kind, follow_status), ("http", 200), follow_raw[:200])
            self.assertNotIn("fifth", self.grant_ids())
            self.assertEqual(self.effects(), [])
            self.assertNotIn("Exception occurred", stderr.getvalue(), stderr.getvalue()[:1200])
        finally:
            for sock in holders:
                sock.close()

    def test_client_abort_during_body_is_contained(self):
        import contextlib
        import io
        body = self.grant_body("aborted-body")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            sock = socket.create_connection(("127.0.0.1", self.server.bound_port), timeout=2)
            try:
                sock.sendall(self.frame(self.baseline(body), body[:1]))
            finally:
                sock.close()
            time.sleep(0.3)
            follow_kind, follow_status, follow_raw = self.post(b'{"cmd":"status"}')
        text = stderr.getvalue()
        self.assertEqual((follow_kind, follow_status), ("http", 200), follow_raw[:200])
        self.assertNotIn("aborted-body", self.grant_ids())
        self.assertEqual(self.effects(), [])
        self.assertNotIn("Exception occurred", text, text)

    def assert_framing_refusal(self, headers, body):
        kind, status, raw = self.exchange(self.frame(headers, body))
        self.assertEqual((kind, status, self.reason(raw)), ("http", 400, "transfer-encoding"), raw[:300])
        self.assertNotIn("frame-grant", self.grant_ids(), raw[:300])
        self.assertEqual(self.effects(), [])

    def reason(self, raw):
        return json.loads(self.body_of(raw))["reason"]

    def assert_alive(self):
        kind, status, raw = self.post(b'{"cmd":"status"}')
        self.assertEqual((kind, status), ("http", 200), raw)
        self.assertEqual(json.loads(self.body_of(raw))["mode"], "synthetic-only")

    def post_json(self, payload):
        kind, status, raw = self.post(json.dumps(payload).encode())
        self.assertEqual(kind, "http", raw)
        return status, json.loads(self.body_of(raw).decode())

    def post(self, body, timeout=2):
        return self.exchange(self.frame(self.baseline(body), body), timeout=timeout)

    def baseline(self, body, content_length=None):
        port = self.server.bound_port
        length = len(body) if content_length is None else content_length
        return [
            f"Host: 127.0.0.1:{port}".encode(),
            f"Origin: http://127.0.0.1:{port}".encode(),
            b"Sec-Fetch-Site: same-origin",
            b"Content-Type: application/json",
            f"X-Imperium-Session: {self.server.token}".encode(),
            f"Content-Length: {length}".encode(),
        ]

    @staticmethod
    def grant_body(grant_id):
        return json.dumps({"cmd": "grant", "id": grant_id, "capability": "booking-fixture"}).encode()

    @staticmethod
    def frame(header_lines, body, start=b"POST /api HTTP/1.1"):
        return start + b"\r\n" + b"\r\n".join(header_lines) + b"\r\n\r\n" + body

    def exchange(self, payload, timeout=2, shutdown_write=True):
        sock = socket.create_connection(("127.0.0.1", self.server.bound_port), timeout=timeout)
        sock.settimeout(timeout)
        chunks = []
        try:
            sock.sendall(payload)
            if shutdown_write:
                try:
                    sock.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
            while True:
                try:
                    part = sock.recv(65536)
                except socket.timeout:
                    break
                except ConnectionResetError:
                    break
                if not part:
                    break
                chunks.append(part)
        finally:
            sock.close()
        data = b"".join(chunks)
        status = self.status_of(data)
        if status is None:
            return ("timeout" if not data else "closed"), None, data
        return "http", status, data

    @staticmethod
    def status_of(data):
        if not data:
            return None
        parts = data.split(b"\r\n", 1)[0].split()
        if len(parts) < 2 or not parts[0].startswith(b"HTTP/"):
            return None
        try:
            return int(parts[1])
        except ValueError:
            return None

    @staticmethod
    def body_of(data):
        return data.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in data else b""

    def effects(self):
        with self._read("simulated-provider.sqlite3") as database:
            return list(database.execute("SELECT operation, intent_hash, receipt FROM effects ORDER BY operation"))

    def grant_ids(self):
        with self._read("tasks.sqlite3") as database:
            return [row[0] for row in database.execute("SELECT id FROM grants ORDER BY id")]

    def issued_flags(self):
        with self._read("tasks.sqlite3") as database:
            return [row[0] for row in database.execute("SELECT issued FROM tasks ORDER BY id")]

    def task_count(self):
        with self._read("tasks.sqlite3") as database:
            return database.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]

    def counts(self):
        with self._read("tasks.sqlite3") as database:
            grants = database.execute("SELECT COUNT(*) FROM grants").fetchone()[0]
            tasks = database.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        with self._read("simulated-provider.sqlite3") as database:
            effects = database.execute("SELECT COUNT(*) FROM effects").fetchone()[0]
        return grants, tasks, effects

    def _read(self, name):
        uri = (Path(self.tmp.name) / name).resolve().as_uri() + "?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=1)
        return _Closing(connection)


class _Closing:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self.connection

    def __exit__(self, exc_type, exc, traceback):
        self.connection.close()


if __name__ == "__main__":
    unittest.main()
