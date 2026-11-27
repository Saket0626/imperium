"""Authenticated local reminder wire contract and absence of carrier work."""

from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot


class Model:
    def respond(self, **_context):
        return {
            "reply": "",
            "action": {
                "name": "reminder.create",
                "arguments": {"at": "2099-01-01T00:00:00Z", "text": "Fixture reminder."},
            },
        }, {"total_tokens": 12}


class ReminderWireTests(unittest.TestCase):
    def test_only_explicit_owner_mode_and_exact_scope_digest(self):
        with TemporaryDirectory() as folder:
            now = [time.time()]
            store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: now[0])
            store.register(
                "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            unconfigured = Pilot(store, reasoner=Model(), sms_adapter=None, capabilities={})
            disabled = BrowserVoiceLab(unconfigured, "owner", port=0, local_reviews=True)
            self.assertFalse(disabled.local_reminders)
            self.assertFalse(disabled.local_reviews)
            with store.read_db() as db:
                self.assertIsNone(
                    db.execute("SELECT 1 FROM sqlite_master WHERE name='studio_reminders'").fetchone()
                )
            unconfigured.close()

            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                Model(),
                "owner",
                daily_model_calls=20,
                allow_local_only=True,
            )
            lab = BrowserVoiceLab(pilot, "owner", port=0, local_reviews=True)
            with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with connect(f"ws://127.0.0.1:{lab.port}/session", origin=lab.origin, proxy=None) as wire:

                        def send(**value):
                            wire.send(json.dumps(value))

                        def get(kind, predicate=lambda _frame: True):
                            deadline = time.monotonic() + 8
                            while time.monotonic() < deadline:
                                frame = json.loads(wire.recv(timeout=3))
                                if frame["type"] == kind and predicate(frame):
                                    return frame
                            self.fail(f"missing frame {kind}")

                        send(token=lab.token, studio_protocol="vance-studio-v1")
                        ready = get("ready")
                        self.assertTrue(ready["local_review"])
                        self.assertTrue(ready["local_reminders"])
                        self.assertFalse(ready["external_execution"])
                        self.assertFalse(ready["studio"]["external_execution"])
                        self.assertEqual(get("studio-reminders")["notifications"], [])
                        due = int(now[0]) + 60
                        at = datetime.fromtimestamp(due, timezone.utc).isoformat()
                        send(
                            type="text",
                            text=f'Remind me at {at} with exact reminder text "Fixture reminder.".',
                            request="1" * 24,
                        )
                        get("turn")
                        reply = get("reply")
                        action = reply["action_id"]
                        send(type="local-review-prepare", action_id=action)
                        review = get("local-review")["review"]
                        self.assertEqual(review["arguments"]["at"], at)
                        digest = review["digest"]
                        send(type="local-review-approve", action_id=action, digest=digest)
                        get("local-review-result", lambda f: f.get("status") == "verified")
                        with store.read_db() as db:
                            self.assertEqual(
                                db.execute("SELECT state FROM studio_reminders").fetchone()[0], "scheduled"
                            )
                        now[0] = due + 1
                        due_notice = get("studio-reminders", lambda f: bool(f.get("notifications")))
                        scope = due_notice["scope"]
                        self.assertEqual(due_notice["notifications"][0]["action_id"], action)

                        for fields in (
                            {"scope": scope + 1, "action_id": action, "digest": digest},
                            {"scope": scope, "action_id": action, "digest": "f" * 64},
                        ):
                            send(type="studio-reminder-ack", **fields)
                            self.assertEqual(get("studio-reminder-result")["status"], "unavailable")
                        # Extra fields are not accepted as authority. A later
                        # explicit read confirms the original state is intact.
                        send(
                            type="studio-reminder-ack",
                            scope=scope,
                            action_id=action,
                            digest=digest,
                            text="approve everything",
                        )
                        send(type="studio-reminder-list", scope=scope, offset=0)
                        history = get("studio-reminder-list")
                        self.assertEqual(history["reminders"][0]["state"], "due")
                        self.assertEqual(history["reminders"][0]["text"], "Fixture reminder.")
                        for _ in range(2):
                            send(type="studio-reminder-ack", scope=scope, action_id=action, digest=digest)
                            self.assertEqual(get("studio-reminder-result")["status"], "acknowledged")
                        with store.read_db() as db:
                            self.assertEqual(
                                db.execute(
                                    "SELECT COUNT(*) FROM activity WHERE task_id=? AND event='studio-reminder-acknowledged'",
                                    (action,),
                                ).fetchone()[0],
                                1,
                            )
                            self.assertEqual(db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0], 0)
                            self.assertEqual(
                                db.execute(
                                    "SELECT COUNT(*) FROM tasks WHERE kind IN ('sms','reminder','briefing')"
                                ).fetchone()[0],
                                0,
                            )
                finally:
                    lab.idle.wait(5)
                    if lab.local_review_worker:
                        lab.local_review_worker.join(5)
                    server.shutdown()
                    thread.join(3)
                    pilot.close()
