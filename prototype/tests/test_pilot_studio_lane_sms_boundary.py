"""Named Studio dialogue recall cannot authorize work through signed SMS."""

import re
import unittest

from cryptography.fernet import Fernet

from imperium.pilot import studio_conversation_lanes as lanes
from imperium.pilot.engine import Pilot
from imperium.pilot.google import CAPABILITIES, SCOPES, EncryptedTokenStore, GoogleConnector
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.profiles import render_event
from imperium.pilot.service import Application
from imperium.pilot.store import identity
import test_pilot_bandwidth_integration as bandwidth_fixture
from test_pilot_google import GoogleHTTP
from test_pilot_local_voice import Model


class StudioLaneSmsBoundaryTests(unittest.TestCase):
    def test_signed_text_recall_does_not_transfer_work_authority(self):
        f = bandwidth_fixture.BandwidthIntegrationTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        owner, store = "owner", f.store
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id=?", (owner,))
        tokens = EncryptedTokenStore(f.path.parent / "fixture-google", Fernet.generate_key())
        tokens.save(
            owner,
            {
                "access_token": "fixture-token",
                "refresh_token": "fixture-refresh",
                "client_id": "fixture",
                "client_secret": "fixture",
                "expires_at": f.now + 3600,
                "scopes": list(SCOPES),
                "email": "owner@example.test",
                "subject": "fixture",
            },
        )
        model, google = Model(), GoogleHTTP()
        f.pilot = Pilot(
            store,
            reasoner=model,
            sms_adapter=lambda _: f.adapter,
            connector=lambda account: GoogleConnector(account, tokens, session=google, clock=lambda: f.now),
            capabilities=CAPABILITIES,
            daily_model_calls=20,
            local_token_store=tokens,
        )
        f.app = Application(f.pilot)
        s = LocalVoiceSession(f.pilot, owner, browser_live=lambda: True, studio_origin=True)
        self.addCleanup(s.close)

        def switch(lane):
            f.now += 1
            scope, generation = s.context_generation(), s.generation
            pending, _ = lanes.preview(s, scope, generation, lane)
            result = lanes.confirm(
                s, pending, scope=scope, generation=generation, token=pending.token, confirmed=True
            )
            self.assertEqual(result["status"], "switched")
            self.assertEqual(result["view"]["active_lane"], lane)

        def ordinary(text, reply):
            req = f"{s.generation + 1:024x}"
            model.plan = {"reply": reply, "action": None}
            generation, event, token = s.begin(text, browser_request=req)
            frame = s.generate(text, generation, event, token)
            self.assertIsNone(frame["action_id"])
            self.assertEqual(frame["text"], reply)
            self.assertTrue(s.acknowledge_displayed(generation, req, len(reply)))
            with store.read_db() as db:
                self.assertIsNotNone(
                    db.execute(
                        "SELECT 1 FROM normal_conversation_lane_dialogue WHERE account_id=? AND event_id=?",
                        (owner, event),
                    ).fetchone()
                )

        def actions():
            with store.read_db() as db:
                return [
                    tuple(row) for row in db.execute("SELECT * FROM tasks WHERE kind='action' ORDER BY id")
                ]

        def drain():
            for _ in range(32):
                before = len(f.payloads)
                if not f.pilot.run_once():
                    return
                for index, payload in enumerate(f.payloads[before:], before + 1):
                    self.assertEqual(payload["from"], "+13125550102")
                    self.assertEqual(payload["to"], ["+13125550101"])
                    terminal = f.terminal(payload["tag"], "message" + str(index))
                    self.assertEqual(f.post([terminal, terminal]), "200 OK")
                f.now += 11
            self.fail("Synthetic SMS worker did not drain")

        def handset_text(parent, since):
            payloads = f.payloads[since:]
            self.assertTrue(payloads)
            self.assertTrue(all(store.task(p["tag"])["parent"] == parent for p in payloads))
            return "".join(re.sub(r"^\(\d+/\d+\) ", "", p["text"]) for p in payloads)

        switch("work")
        ordinary("My work project is named Juniper.", "Juniper is the project name.")
        switch("personal")
        ordinary("My personal hobby is called Marigold.", "Marigold is the hobby.")
        switch("work")
        s.close()
        before_actions = actions()
        self.assertEqual(f.payloads, [])
        self.assertIn("calendar.create", f.pilot.model_capabilities(owner))
        model.plan = {
            "reply": "I'll schedule Juniper.",
            "action": {
                "name": "calendar.plan",
                "arguments": {
                    "operation": "calendar.create",
                    "day": {"kind": "date", "value": "2026-11-20"},
                    "summary": "Juniper",
                    "start_time": "09:00",
                    "end_time": "10:00",
                    "attendees": [],
                    "send_updates": "none",
                },
            },
        }
        f.now += 1
        callback = f.event("Could you do that?", "lane-ambiguous")
        self.assertEqual(f.post([callback], auth=False), "403 Forbidden")
        self.assertEqual(f.post([callback, callback]), "200 OK")
        scope = {}
        history = store.history(owner, event_id="lane-ambiguous", for_reasoning=True, lane_scope=scope)
        self.assertTrue(scope["cross_focus"])
        self.assertIn("Juniper", str(history))
        self.assertNotIn("Marigold", str(history))
        count = len(model.contexts)
        drain()
        self.assertEqual(len(model.contexts), count + 1)
        self.assertEqual(model.contexts[-1]["channel"], "sms")
        self.assertIn("Juniper", str(model.contexts[-1]["history"]))
        self.assertNotIn("Marigold", str(model.contexts[-1]["history"]))
        parent = identity(owner, "conversation", "lane-ambiguous")
        result = store.task(parent)
        expected = render_event(
            "lane_work_details", preferences=store.account(owner)["preferences"], channel="sms"
        )
        self.assertEqual(result["state"], "verified")
        self.assertEqual(result["result"]["reply"], expected)
        self.assertIsNone(result["result"].get("action"))
        self.assertEqual(handset_text(parent, 0), expected)
        self.assertEqual(actions(), before_actions)
        self.assertEqual(google.calls, [])

        # Replay cannot repeat reasoning, create work, or submit another SMS.
        payload_count = len(f.payloads)
        self.assertEqual(f.post([callback]), "200 OK")
        drain()
        self.assertEqual(len(f.payloads), payload_count)
        self.assertEqual(len(model.contexts), count + 1)

        # Explicit work wording never receives cross-focus recall at all.
        f.now += 1
        explicit = f.event("Schedule a meeting for Friday.", "lane-explicit")
        self.assertEqual(f.post([explicit]), "200 OK")
        scope = {}
        history = store.history(owner, event_id="lane-explicit", for_reasoning=True, lane_scope=scope)
        self.assertFalse(scope["cross_focus"])
        self.assertNotIn("Juniper", str(history))
        self.assertNotIn("Marigold", str(history))
        model.plan = {"reply": "Which time did you mean?", "action": None}
        drain()
        self.assertEqual(len(model.contexts), count + 2)
        self.assertNotIn("Juniper", str(model.contexts[-1]["history"]))
        self.assertNotIn("Marigold", str(model.contexts[-1]["history"]))
        self.assertEqual(model.contexts[-1]["history"][-1]["content"], "Schedule a meeting for Friday.")
        self.assertEqual(actions(), before_actions)
        self.assertEqual(google.calls, [])


if __name__ == "__main__":
    unittest.main()
