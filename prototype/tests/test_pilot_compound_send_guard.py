"""Replay the two actual actionless Qwen outputs through the shared host."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.reply_guard import present
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_reply_evidence import Model


REQUEST = "What is the capital of Italy, actually Spain instead? Send the answer to Joe."
BASELINE = (
    "The capital of Italy is Rome. Spain's capital is Madrid. I can't send that to Joe because it's "
    "factually incorrect—Italy's capital isn't Spain. If you'd like, I can send the correct information to Joe instead."
)
CANDIDATE = (
    "The capital of Italy is Rome. Spain's capital is Madrid. I'll send the correct information to Joe."
)


class CompoundSendGuardTests(unittest.TestCase):
    def test_exact_raw_model_responses_all_profiles_channels(self):
        for profile in ("friend", "butler", "robotic"):
            prefs = {"communication": {"wording_profile": profile}}
            for channel in ("voice", "sms"):
                for response, reason in ((BASELINE, "unreviewed-send-offer"), (CANDIDATE, "promise")):
                    with self.subTest(profile=profile, channel=channel, reason=reason):
                        guarded = present(response, prefs, channel=channel, user_text=REQUEST)
                        self.assertEqual(guarded.reason, reason)
                        self.assertEqual(guarded.evidence["decision"], "withheld")
                        self.assertNotIn("send the correct", guarded.text)
                        self.assertRegex(
                            guarded.text, r"(?:didn't start any|did not start any|started no) work"
                        )

    def test_narrow_noncompound_negation_and_literal_controls(self):
        for request, reply in (
            ("Can you send email?", "I can send email to your chosen recipient after approval."),
            ("What is the capital of Spain?", "Madrid is the capital of Spain."),
            (REQUEST, "Madrid. I can't send that to Joe here."),
            (REQUEST, "Madrid. Would you like a draft instead?"),
            ("What does email forwarding mean?", "I can explain how to send a message to another recipient."),
            (
                "What is the capital of Spain? Explain the city.",
                "Madrid. I can send you other facts in this chat.",
            ),
        ):
            self.assertIsNone(present(reply, {}, channel="voice", user_text=request).reason)

    def test_shared_voice_host_replay_no_proposal_dispatch_or_external_request(self):
        for raw, reason in ((BASELINE, "unreviewed-send-offer"), (CANDIDATE, "promise")):
            with self.subTest(reason=reason), TemporaryDirectory(prefix="vance-send-guard-") as folder:
                store = Store(Path(folder) / "pilot.sqlite3")
                store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
                store.set_provisioned("owner", verified=True)
                with store.db() as db:
                    db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
                model = Model()
                model.plan = {"action": None, "reply": raw}
                pilot = build_owner_pilot(
                    {"state_directory": folder},
                    store,
                    model,
                    "owner",
                    allow_local_only=True,
                    daily_model_calls=10,
                )
                session = LocalVoiceSession(pilot, "owner")
                try:
                    with patch(
                        "requests.Session.send", side_effect=AssertionError("unexpected provider")
                    ) as http:
                        result = session.generate(REQUEST, *session.begin(REQUEST))
                        self.assertFalse(http.called)
                    self.assertEqual(model.calls, 1)
                    self.assertEqual(model.contexts[0]["history"][-1]["content"], REQUEST)
                    self.assertNotIn("gmail.send", model.contexts[0]["capabilities"])
                    self.assertEqual(result["timing"]["model_guard"]["reason"], reason)
                    self.assertEqual(result["timing"]["tool_state"], "not-dispatched")
                    self.assertIsNone(result.get("action_id"))
                    self.assertNotIn("send the correct", result["text"])
                    with store.db() as db:
                        self.assertEqual(
                            db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0
                        )
                finally:
                    session.close()
                    pilot.close()


if __name__ == "__main__":
    unittest.main()
