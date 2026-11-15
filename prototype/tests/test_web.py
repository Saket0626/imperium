"""Browser-shell policy tests. The session token is not same-user authentication."""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.broker import Broker
from imperium.web import BODY_CAP, _Client, _allow, _parse_json, create_server, service_url


class WebTests(unittest.TestCase):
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

    def test_idle_server_retires_expired_calendar_fingerprints_only(self):
        from unittest.mock import patch

        from imperium.broker import CALENDAR_RETAINED_REVIEW_KEY, database
        from imperium.google_calendar import CalendarRetentionStore

        broker = self.server.broker
        clock = [100]
        broker.clock = lambda: clock[0]
        store = CalendarRetentionStore(broker)
        window = ('2030-03-10T06:00:00Z', '2030-03-11T05:00:00Z')
        earlier = store.retain('calendar', 'a' * 64, window, {b'a' * 32: b'b' * 32}, lambda: True)
        clock[0] += 30
        later = store.retain('workspace', 'c' * 64, window, {}, lambda: True)
        clock[0] = earlier['expires']

        def records():
            with database(broker.task_path) as db:
                row = db.execute('SELECT value FROM meta WHERE key=?', (CALENDAR_RETAINED_REVIEW_KEY,)).fetchone()
            return json.loads(row[0]) if row else {}

        self.assertEqual(records(), {'calendar': earlier, 'workspace': later})
        backup = Path(self.tmp.name) / "calendar-fixture-backup.sqlite3"
        with database(broker.task_path) as source, contextlib.closing(sqlite3.connect(backup)) as destination:
            source.backup(destination)
        original_backup = backup.read_bytes()
        observed = threading.Event()
        service = self.server.service_actions

        def tick():
            service()
            observed.set()

        self.server._calendar_retention_check_due = 0
        with patch.object(self.server, 'service_actions', tick):
            self.assertTrue(observed.wait(3))
        self.assertEqual(records(), {'workspace': later})
        self.assertEqual(backup.read_bytes(), original_backup)

    def test_calendar_cleanup_retries_after_contention_and_preserves_quarantine(self):
        from unittest.mock import patch

        from imperium.broker import CALENDAR_RETAINED_REVIEW_KEY, database
        from imperium.google_calendar import CalendarRetentionStore

        broker = self.server.broker
        broker.clock = lambda: 100
        window = ('2030-03-10T06:00:00Z', '2030-03-11T05:00:00Z')
        entry = CalendarRetentionStore(broker).retain('calendar', 'a' * 64, window, {}, lambda: True)
        broker.clock = lambda: entry['expires']

        def stored():
            with database(broker.task_path) as db:
                row = db.execute("SELECT value FROM meta WHERE key=?", (CALENDAR_RETAINED_REVIEW_KEY,)).fetchone()
                return json.loads(row[0]) if row else None

        service = self.server.service_actions
        with patch.object(self.server, 'service_actions', lambda: None):
            with broker.ownership():
                self.server._calendar_retention_check_due = 0
                service()
            self.assertGreater(self.server._calendar_retention_check_due, time.monotonic())
            self.assertEqual(stored(), {'calendar': entry})
            broker.quarantine_restore()
            self.server._calendar_retention_check_due = 0
            service()
            self.assertEqual(stored(), {'calendar': entry})
            with database(broker.task_path) as db:
                db.execute("UPDATE meta SET value='0' WHERE key='recovery_required'")
            self.server._calendar_retention_check_due = 0
            service()
            self.assertIsNone(stored())

    def effects(self):
        return Broker(self.tmp.name).effects()

    def grant_ids(self):
        with contextlib.closing(sqlite3.connect(Path(self.tmp.name) / "tasks.sqlite3")) as db:
            return [row[0] for row in db.execute("SELECT id FROM grants")]

    def test_canvas_reminders_are_excluded_from_the_generic_reviewed_briefing(self):
        from unittest.mock import Mock

        rows = [dict(title='Synthetic assignment', day='2030-12-03', zone='America/Chicago')]
        due = Mock(return_value=rows)
        self.server.canvas_assignment_store = Mock(due_reminders=due)
        for command in ('reviewed-day-briefing', 'local-day-briefing'):
            status, _, body = self.request('POST', '/api', {'cmd': command})
            self.assertEqual(status, 200)
            result = json.loads(body)
            if command == 'local-day-briefing':
                self.assertEqual(result['canvas_reminders'], rows)
            else:
                self.assertNotIn('canvas_reminders', result)
        due.assert_called_once_with()

    def test_direct_canvas_reminders_do_not_read_the_reviewed_plan(self):
        from unittest.mock import Mock, patch
        from imperium.broker import Rejected

        for command, method in (("canvas-due-reminders", "due_reminders"),
                                ("canvas-upcoming-reminders", "upcoming_reminders")):
            with self.subTest(command=command):
                self.server.canvas_assignment_store = None
                rows = [dict(title='Synthetic assignment', day='2030-12-03', zone='America/Chicago')]
                status, _, body = self.request('POST', '/api', {'cmd':command})
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), {'status':command,'canvas_reminders':None,'effects':[]})
                due = Mock(return_value=rows)
                guard = Mock()
                self.server.canvas_assignment_store = Mock(assignment_view_guard=Mock(return_value=guard), **{method: due})
                status, _, _ = self.request('POST', '/api', {'cmd':command,'account':'synthetic-other'})
                self.assertEqual(status, 400)
                due.assert_not_called()
                with patch.object(self.server.agent, "reviewed_plan", side_effect=AssertionError("unrelated planning read")):
                    status, _, body = self.request('POST', '/api', {'cmd':command})
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(body), {'status':command,'canvas_reminders':rows,'effects':[]})
                    due.assert_called_once_with()
                    guard.assert_called_once_with()
                    guard.side_effect = Rejected("canvas-assignment-account-changed")
                    status, _, body = self.request('POST', '/api', {'cmd': command})
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(body), {'status': command, 'canvas_reminders': None, 'effects': []})
                    guard.side_effect = None

                    def retired():
                        self.server.agent.clear()
                        return rows

                    due.side_effect = retired
                    status, _, body = self.request('POST', '/api', {'cmd':command})
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(body), {'status':'rejected','reason':'conversation-cleared','authority':'text-only'})

    def test_desktop_briefing_discards_reminders_after_conversation_clear(self):
        from unittest.mock import Mock

        def due_reminders():
            self.server.agent.clear()
            return [dict(title='Stale assignment', day='2030-12-03', zone='America/Chicago')]

        self.server.canvas_assignment_store = Mock(due_reminders=due_reminders)
        status, _, body = self.request('POST', '/api', {'cmd': 'local-day-briefing'})
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertEqual(result['status'], 'rejected')
        self.assertEqual(result['reason'], 'conversation-cleared')
        self.assertNotIn('canvas_reminders', result)

    def test_bootstrap_embeds_token_only_in_html(self):
        status, headers, body = self.request("GET", "/")
        text = body.decode()
        self.assertEqual(status, 200)
        self.assertIn(f'<meta name="imperium-session" content="{self.server.token}">', text)
        self.assertNotIn(self.server.token, service_url(self.server))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        policy = headers["Content-Security-Policy"]
        self.assertIn("script-src 'self'", policy)
        self.assertIn("style-src 'self'", policy)
        self.assertIn("connect-src 'self'", policy)
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertNotIn("access-control-allow-origin", {key.lower() for key in headers})
        disk = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text()
        self.assertIn("__IMPERIUM_SESSION__", disk)
        self.assertNotIn(self.server.token, disk)
        css = self.request("GET", "/style.css")[2]
        script = self.request("GET", "/app.js")[2]
        self.assertNotIn(self.server.token.encode(), css + script)

    def test_static_allowlist_rejects_other_paths(self):
        for path in ("/api", "/fixtures/syllabus.txt", "/../broker.py", "/style.css/../../web.py", "/%2e%2e/web.py", "/style.css?callback=leak"):
            status, headers, body = self.request("GET", path)
            self.assertIn(status, {403, 404, 405}, path)
            self.assertNotIn(self.server.token.encode(), body)
            self.assertNotIn(b"sqlite", body.lower())

    def test_missing_and_cross_site_checks_refuse_before_mutation(self):
        cases = (
            {"token": False, "reason": "session"},
            {"token": "wrong-token", "reason": "session"},
            {"origin": "http://localhost:9", "reason": "origin"},
            {"omit_origin": True, "reason": "origin"},
            {"fetch": "cross-site", "reason": "fetch-site"},
            {"fetch": "same-site", "reason": "fetch-site"},
            {"fetch": None, "reason": "fetch-site"},
            {"host": "localhost", "reason": "host"},
        )
        for case in cases:
            expected = case["reason"]
            options = {key: value for key, value in case.items() if key != "reason"}
            status, _headers, body = self.request("POST", "/api", {"cmd": "demo"}, **options)
            self.assertEqual(status, 403, case)
            self.assertEqual(json.loads(body)["reason"], expected)
            self.assertEqual(self.effects(), [], case)

    def test_get_and_bad_body_do_not_grant(self):
        status, _headers, _body = self.request("GET", "/api")
        self.assertEqual(status, 405)
        big = b'{"cmd":"grant","id":"wide","capability":"booking-fixture"}' + b" " * BODY_CAP
        status, _headers, body = self.request("POST", "/api", raw=big)
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["reason"], "body-size")
        status, _headers, body = self.request("POST", "/api", {"cmd": "grant", "id": "extra", "capability": "booking-fixture", "extra": True})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["reason"], "fields")
        status, _headers, body = self.request("POST", "/api", {"cmd": "grant", "id": 1, "capability": "booking-fixture"})
        self.assertEqual(json.loads(body)["reason"], "type")
        status, _headers, body = self.request("POST", "/api", {"cmd": "effects"})
        self.assertEqual(json.loads(body)["reason"], "command")
        status, _headers, body = self.request("POST", "/api", raw=b"{")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["reason"], "json")
        status, _headers, body = self.request("POST", "/api", {"cmd": "status"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["mode"], "synthetic-only")
        self.assertEqual(self.effects(), [])

    def test_allowed_commands_round_trip_synthetic_state(self):
        status, _headers, body = self.request("POST", "/api", {"cmd": "status"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["mode"], "synthetic-only")
        self.request("POST", "/api", {"cmd": "grant", "id": "booking", "capability": "booking-fixture"})
        prepared = json.loads(self.request("POST", "/api", {
            "cmd": "prepare",
            "venue": "Synthetic Tea Room",
            "date": "2030-06-12",
            "time": "18:00",
            "timezone": "America/Chicago",
            "party_size": 2,
            "grant": "booking",
            "valid_seconds": 900,
        })[2])
        self.assertEqual(prepared["outcome"], "prepared")
        checked = json.loads(self.request("POST", "/api", {"cmd": "check", "value": "2/4"})[2])
        self.assertEqual(checked["status"], "equivalent")
        revoked = json.loads(self.request("POST", "/api", {"cmd": "revoke", "id": "booking"})[2])
        self.assertEqual(revoked["state"], "applied")
        prepared_without_grant = json.loads(self.request("POST", "/api", {
            "cmd": "prepare",
            "venue": "Synthetic Tea Room",
            "date": "2030-06-12",
            "time": "18:00",
            "timezone": "America/Chicago",
            "party_size": 2,
            "grant": "missing-grant",
            "valid_seconds": 900,
        })[2])
        denied = json.loads(self.request("POST", "/api", {"cmd": "admit", "id": prepared_without_grant["id"]})[2])
        self.assertEqual(denied["status"], "rejected")
        self.assertEqual(denied["reason"], "grant-denied")

    def test_demo_dispatch_is_closed_and_the_page_states_its_scope(self):
        extra = json.loads(self.request("POST", "/api", {"cmd": "demo", "url": "http://example.test"})[2])
        self.assertEqual(extra["reason"], "fields")
        demo = json.loads(self.request("POST", "/api", {"cmd": "demo"})[2])
        task = demo["task"]
        self.assertEqual(task["adapter"], "simulated")
        self.assertEqual(task["outcome"], "committed-witness")
        self.assertEqual(task["desired"], "running")
        self.assertEqual(task["evidence_freshness"], "same-epoch")
        self.assertEqual(task["venue"] if "venue" in task else task["intent"]["venue"], "Synthetic Tea Room")
        witnesses = self.effects()
        self.assertEqual(len(witnesses), 1)
        witness = witnesses[0]
        receipt = json.loads(witness["receipt"])
        self.assertEqual(witness["operation"], task["id"])
        self.assertEqual(witness["intent_hash"], task["intent_hash"])
        self.assertEqual(receipt, task["receipt"])
        self.assertEqual(receipt["adapter"], "simulated")
        self.assertTrue(demo["memory_after_restart"])
        page = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text()
        script = (Path(__file__).resolve().parents[1] / "ui" / "app.js").read_text()
        self.assertIn("Local companion development build", page)
        for control in ("model-badge", "model-start", "model-stop", "chat-text", "chat-send", "chat-clear"):
            self.assertIn(f'id="{control}"', page)
        self.assertIn("Model-driven task execution: unimplemented", page)
        self.assertIn("Microphone: prototype capture control; live permission and capture remain unverified", page)
        self.assertIn("selected mono16-bit22050Hz WAV locally into editable text; it does not send", page)
        self.assertIn("Typed-text clips are available in Local speech output", page)
        self.assertNotIn("<li>Speech: unimplemented</li>", page)
        self.assertIn("Accounts: unimplemented", page)
        self.assertIn("Native automation: unimplemented", page)
        self.assertNotIn("Real model: unimplemented", page)
        self.assertIn("only control that grants for you", page)
        self.assertNotIn("innerHTML", script)
        self.assertNotIn("eval(", script)
        self.assertIn("textContent", script)
        self.assertIn('cmd: "demo"', script)
        self.assertIn("Grant this fixture capability before prepare, admit, or issue.", script)
        self.assertIn("Selected task evidence", page)
        self.assertIn("does not replace them", page)
        self.assertIn("Checker status ", script)
        self.assertIn("selectedTaskPayload", script)

    def test_closed_request_rejects_malformed_values_before_mutation(self):
        for capability in ([], {}):
            with self.assertRaises(_Client) as caught:
                _allow({"cmd": "grant", "id": "x", "capability": capability})
            self.assertEqual(caught.exception.reason, "type")
        self.assertEqual(_allow({"cmd": "grant", "id": "x", "capability": "booking-fixture"})[1]["capability"], "booking-fixture")
        cases = (
            ('{"cmd":"grant","id":"first","id":"second","capability":"booking-fixture"}', "json"),
            ('{"cmd":"grant","id":"\\uD800","capability":"booking-fixture"}', "json"),
            ('{"cmd":"grant","id":"wide","capability":"booking-fixture","n":' + "1" * 17 + "}", "json"),
            ('{"a":' * 9 + "1" + "}" * 9, "json"),
            ('{"cmd":"grant","id":"x","capability":[]}', "type"),
            ('{"cmd":"grant","id":"x","capability":{"nested":1}}', "type"),
        )
        for body, reason in cases:
            status, payload = self.raw_post("/api", self.valid_headers(body.encode()), body.encode())
            self.assertEqual(status, 400, body)
            self.assertEqual(json.loads(payload)["reason"], reason, body)
            self.assertEqual(self.effects(), [], body)
            self.assertEqual(self.grant_ids(), [], body)
        self.assertEqual(_parse_json('{"id":"\\uD800\\uDC00"}')["id"], "\U00010000")
        with self.assertRaises(_Client):
            _parse_json('{"n":NaN}')
        with self.assertRaises(_Client):
            _parse_json('{"n":1.5}')

    def test_duplicate_headers_transfer_encoding_and_absolute_form_do_not_dispatch(self):
        demo = b'{"cmd":"demo"}'
        headers = self.valid_headers(demo)
        duplicate_host = headers + [("Host", f"127.0.0.1:{self.server.bound_port}")]
        status, payload = self.raw_post("/api", duplicate_host, demo)
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(payload)["reason"], "host")
        duplicate_length = headers + [("Content-Length", str(len(demo)))]
        status, payload = self.raw_post("/api", duplicate_length, demo)
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(payload)["reason"], "body-size")
        status, payload = self.raw_post("/api", headers + [("Transfer-Encoding", "chunked")], demo)
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(payload)["reason"], "transfer-encoding")
        status, payload = self.raw_post(f"http://127.0.0.1:{self.server.bound_port}/api", headers, demo)
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(payload)["reason"], "not-found")
        self.assertEqual(self.effects(), [])

    def test_long_content_length_is_a_complete_refusal(self):
        body = b'{"cmd":"demo"}'
        for raw_length in ("9" * 5000, "08"):
            headers = [(name, raw_length if name == "Content-Length" else value) for name, value in self.valid_headers(body)]
            status, payload = self.raw_post("/api", headers, body)
            self.assertEqual(status, 400, raw_length)
            self.assertEqual(json.loads(payload), {"status": "refused", "reason": "body-size"}, raw_length)
            self.assertEqual(self.effects(), [], raw_length)
            self.assertEqual(self.grant_ids(), [], raw_length)

    def test_inspect_returns_metadata_without_granting(self):
        denied = json.loads(self.request("POST", "/api", {"cmd": "inspect"}, token=False)[2])
        self.assertEqual(denied["reason"], "session")
        extra = json.loads(self.request("POST", "/api", {"cmd": "inspect", "limit": 1})[2])
        self.assertEqual(extra["reason"], "fields")
        self.assertEqual(self.effects(), [])
        self.assertEqual(self.grant_ids(), [])
        self.request("POST", "/api", {"cmd": "grant", "id": "mem", "capability": "memory-fixture"})
        self.request("POST", "/api", {"cmd": "grant", "id": "booking", "capability": "booking-fixture"})
        self.request("POST", "/api", {"cmd": "remember", "id": "canary", "value": "synthetic-secret-canary", "grant": "mem"})
        prepared = json.loads(self.request("POST", "/api", {
            "cmd": "prepare",
            "venue": "Synthetic Tea Room",
            "date": "2030-06-12",
            "time": "18:00",
            "timezone": "America/Chicago",
            "party_size": 2,
            "grant": "booking",
            "valid_seconds": 900,
        })[2])
        status, _headers, payload = self.request("POST", "/api", {"cmd": "inspect"})
        self.assertEqual(status, 200)
        inspected = json.loads(payload)
        self.assertEqual(inspected["adapter"], "synthetic-metadata")
        self.assertEqual(inspected["limit"], 50)
        self.assertEqual(set(inspected["truncated"]), {"grants", "tasks", "memory", "sources"})
        self.assertFalse(any(inspected["truncated"].values()))
        self.assertEqual(inspected["memory"], [{
            "id": "canary", "grant_id": "mem", "generation": 1, "forgotten": 0, "eligible": True,
        }])
        self.assertNotIn(b"synthetic-secret-canary", payload)
        task = inspected["tasks"][0]
        self.assertEqual(task["id"], prepared["id"])
        self.assertEqual(task["stored_outcome"], "prepared")
        self.assertNotIn("outcome", task)
        self.assertIn("stored outcomes only", inspected["task_evidence"])
        self.assertEqual(sorted(row["id"] for row in inspected["grants"]), ["booking", "mem"])
        self.assertEqual(sorted(self.grant_ids()), ["booking", "mem"])
        self.assertEqual(self.effects(), [])
        page = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text()
        script = (Path(__file__).resolve().parents[1] / "ui" / "app.js").read_text()
        self.assertIn("Inspect fixture state", page)
        self.assertIn("does not grant a capability", page)
        self.assertIn('post({cmd: "inspect"})', script)

    def test_stalled_body_returns_a_complete_refusal(self):
        body = b'{"cmd":"demo"}'
        started = time.monotonic()
        sock = socket.create_connection(("127.0.0.1", self.server.bound_port), timeout=3)
        try:
            sock.settimeout(3)
            sock.sendall(self.frame(self.valid_headers(body), body[:1]))
            raw = self.recv_all(sock)
        finally:
            sock.close()
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertIn(b"HTTP/1.1 400", raw)
        self.assertEqual(json.loads(self.body_of(raw)), {"status": "refused", "reason": "body-size"})
        self.assertEqual(self.effects(), [])
        self.assertEqual(self.grant_ids(), [])

    def test_client_close_during_body_does_not_log_or_replay(self):
        body = b'{"cmd":"demo"}'
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            sock = socket.create_connection(("127.0.0.1", self.server.bound_port), timeout=2)
            try:
                sock.sendall(self.frame(self.valid_headers(body), body[:1]))
            finally:
                sock.close()
            time.sleep(0.3)
            status, _headers, payload = self.request("POST", "/api", {"cmd": "status"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(payload)["mode"], "synthetic-only")
        self.assertEqual(self.effects(), [])
        self.assertEqual(self.grant_ids(), [])
        self.assertNotIn("Exception occurred", stderr.getvalue())

    def test_malformed_http2_is_a_framed_refusal(self):
        body = b'{"cmd":"demo"}'
        headers = self.valid_headers(body)
        lines = [b"POST /api HTTP/2.0"]
        lines.extend(f"{name}: {value}".encode() for name, value in headers)
        sock = socket.create_connection(("127.0.0.1", self.server.bound_port), timeout=2)
        try:
            sock.settimeout(2)
            sock.sendall(b"\r\n".join(lines) + b"\r\n\r\n" + body)
            raw = self.recv_all(sock)
        finally:
            sock.close()
        self.assertTrue(raw.startswith(b"HTTP/1.1 505"), raw[:160])
        self.assertNotIn(b"HTTP/0.9", raw)
        self.assertEqual(self.effects(), [])
        self.assertEqual(self.grant_ids(), [])

    def test_accepted_socket_times_out_without_a_witness(self):
        started = time.monotonic()
        sock = socket.create_connection(("127.0.0.1", self.server.bound_port), timeout=3)
        try:
            sock.sendall(b"POST /api HTTP/1.1\r\nHost: ")
            sock.settimeout(3)
            data = sock.recv(128)
        finally:
            sock.close()
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertEqual(data, b"")
        self.assertEqual(self.effects(), [])

    def valid_headers(self, body):
        port = self.server.bound_port
        return [
            ("Host", f"127.0.0.1:{port}"),
            ("Origin", f"http://127.0.0.1:{port}"),
            ("Sec-Fetch-Site", "same-origin"),
            ("Content-Type", "application/json"),
            ("X-Imperium-Session", self.server.token),
            ("Content-Length", str(len(body))),
        ]

    def frame(self, headers, body):
        lines = [b"POST /api HTTP/1.1"]
        lines.extend(f"{name}: {value}".encode() for name, value in headers)
        return b"\r\n".join(lines) + b"\r\n\r\n" + body

    def recv_all(self, sock):
        chunks = []
        while True:
            part = sock.recv(65536)
            if not part:
                break
            chunks.append(part)
        return b"".join(chunks)

    def body_of(self, raw):
        return raw.split(b"\r\n\r\n", 1)[1]

    def raw_post(self, target, headers, body):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.bound_port, timeout=2)
        try:
            connection.putrequest("POST", target, skip_host=True, skip_accept_encoding=True)
            for name, value in headers:
                connection.putheader(name, value)
            connection.endheaders(body)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_module_prints_url_without_the_session_token(self):
        with tempfile.TemporaryDirectory() as directory:
            proc = subprocess.Popen(
                [sys.executable, "-m", "imperium.web", "--port", "0", "--state", directory],
                cwd=Path(__file__).resolve().parents[1],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                line = proc.stdout.readline()
                self.assertRegex(line, r"^http://127\.0\.0\.1:[0-9]+/\n$")
                with urllib.request.urlopen(line.strip(), timeout=2) as response:
                    html = response.read().decode()
                marker = 'name="imperium-session" content="'
                start = html.index(marker) + len(marker)
                token = html[start:html.index('"', start)]
                self.assertNotIn(token, line)
                self.assertTrue(token)
            finally:
                proc.terminate()
                stdout, stderr = proc.communicate(timeout=3)
            self.assertNotIn(token, stdout)
            self.assertNotIn(token, stderr)

    def request(self, method, path, payload=None, raw=None, host=None, origin=None, omit_origin=False, fetch="same-origin", token=True, content_type="application/json"):
        port = self.server.bound_port
        url = f"http://127.0.0.1:{port}{path}"
        headers = {"Host": host or f"127.0.0.1:{port}"}
        data = None
        if method == "POST":
            if not omit_origin:
                headers["Origin"] = origin or f"http://127.0.0.1:{port}"
            if fetch is not None:
                headers["Sec-Fetch-Site"] = fetch
            if content_type is not None:
                headers["Content-Type"] = content_type
            if token is True:
                headers["X-Imperium-Session"] = self.server.token
            elif isinstance(token, str):
                headers["X-Imperium-Session"] = token
            data = raw if raw is not None else json.dumps(payload).encode()
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=2) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as error:
            try:
                return error.code, dict(error.headers), error.read()
            finally:
                error.close()


if __name__ == "__main__":
    unittest.main()
