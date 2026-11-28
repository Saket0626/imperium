"""Explicit experimental offline scope only; default remains unchanged."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot.engine import LOCAL_CAPABILITIES, INTERNAL_READ_CAPABILITIES
from imperium.pilot.literal_composition import MODEL_SHA256
from imperium.pilot.local_voice import LocalVoiceSession, _studio_reasoner
from imperium.pilot.same_turn_repair import analyze
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_reasoning import CAPABILITIES as EXTERNAL, Response


SOURCE = "what is the capital of canada i meant australia tell me the capital and one thing about the city"
REPLY = "Canberra is Australia's capital. It is home to Parliament House."
CONFIG = {
    "endpoint": "http://127.0.0.1:8080/v1/chat/completions",
    "model": "vance-local",
    "local_runtime": {"model_sha256": MODEL_SHA256},
}
MODE = dict(owner_local_review=True, owner_offline=True, crew_timezone=None)


class OfflineRepairCandidateTests(unittest.TestCase):
    def model(self, enabled, **changes):
        result = _studio_reasoner(
            CONFIG, "fixture", None, **(MODE | changes), _research_offline_repair=enabled
        )
        self.addCleanup(result.close)
        return result

    def request(self, model, source, **changes):
        context = (
            dict(
                history=[{"role": "user", "content": source}],
                memories=[],
                capabilities={},
                now="2026-11-28T19:00:00Z",
                timezone="America/Chicago",
                wording_profile="friend",
                channel="voice",
            )
            | changes
        )
        snapshot = deepcopy(context)
        with patch(
            "imperium.pilot.reasoning._stream_local", return_value=Response({"reply": REPLY, "action": None})
        ) as stream:
            model.respond(**context)
        self.assertEqual(context, snapshot)
        return stream.call_args.args[1]

    def test_actual_default_offline_constructor_unchanged_and_research_empty_only(self):
        baseline, candidate = self.model(False), self.model(True)
        self.assertFalse(baseline._same_turn_repair_offline)
        self.assertTrue(candidate._same_turn_repair_offline)
        raw = self.request(baseline, SOURCE)
        derived = self.request(candidate, SOURCE)
        self.assertEqual(derived["messages"][-1]["content"], analyze(SOURCE).derived)
        derived["messages"][-1]["content"] = SOURCE
        self.assertEqual(derived, raw)
        for text in (
            "What is the capital of Canada actually?",
            "What is the capital of Canada actually maybe Australia?",
            "What is the capital of Canada and Australia?",
            "What is the capital of Canada, actually Australia instead? Send the answer to Joe.",
        ):
            self.assertEqual(self.request(baseline, text), self.request(candidate, text))
        for changes in (
            {"conversation_mode": "company"},
            {"channel": "sms"},
            {"capabilities": {"reminder.create": LOCAL_CAPABILITIES["reminder.create"]}},
            {"capabilities": LOCAL_CAPABILITIES | INTERNAL_READ_CAPABILITIES},
            {"capabilities": EXTERNAL},
            {"capabilities": {}, "catalog_capabilities": LOCAL_CAPABILITIES},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(
                    self.request(baseline, SOURCE, **changes), self.request(candidate, SOURCE, **changes)
                )

    def test_research_requires_exact_admitted_offline_owner(self):
        for changes in ({"owner_local_review": False}, {"owner_offline": False}, {"crew_timezone": "UTC"}):
            with self.assertRaises(ValueError):
                self.model(True, **changes)
        with self.assertRaises(ValueError):
            _studio_reasoner(
                CONFIG | {"local_runtime": {"model_sha256": "other"}},
                "fixture",
                None,
                **MODE,
                _research_offline_repair=True,
            )

    def test_actual_offline_host_no_provider_and_prior_connected_data_excluded(self):
        with TemporaryDirectory(prefix="vance-offline-repair-") as folder:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            store.remember("owner", "Imported", "SYNTHETIC_PROVIDER_MARKER", "github:fixture")
            online = build_owner_pilot(
                {"state_directory": folder}, store, None, "owner", allow_local_only=True
            )
            old = LocalVoiceSession(online, "owner")
            old.begin("SYNTHETIC_OLD_CONNECTED_MARKER")
            old.close()
            online.close()
            with (
                patch(
                    "imperium.pilot.studio_owner.build_read_services",
                    side_effect=AssertionError("provider read"),
                ),
                patch(
                    "imperium.pilot.studio_owner.EncryptedTokenStore",
                    side_effect=AssertionError("provider key"),
                ),
            ):
                pilot = build_owner_pilot(
                    {"state_directory": folder},
                    store,
                    self.model(True),
                    "owner",
                    allow_local_only=True,
                    daily_model_calls=10,
                    offline=True,
                )
            session = LocalVoiceSession(pilot, "owner")
            session.local_review_enabled = session.local_reminders_enabled = True
            try:
                with (
                    # Historical experimental model lane, not production.
                    patch("imperium.pilot.offline_reference_projection.answer", return_value=None),
                    patch(
                        "imperium.pilot.reasoning._stream_local",
                        return_value=Response({"reply": REPLY, "action": None}),
                    ) as stream,
                ):
                    result = session.generate(SOURCE, *session.begin(SOURCE))
                request = stream.call_args.args[1]
                wire = json.dumps(request)
                self.assertEqual(request["messages"][-1]["content"], analyze(SOURCE).derived)
                self.assertNotIn("SYNTHETIC_", wire)
                self.assertEqual(result["text"], REPLY)
                self.assertIsNone(result.get("action_id"))
                self.assertEqual(result["timing"]["planning_path"], "offline-owner-dialogue")
                self.assertTrue(session.acknowledge(result["generation"], len(REPLY), complete=True))
                with store.read_db() as db:
                    self.assertEqual(
                        db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0], 0
                    )
                    self.assertEqual(
                        db.execute("SELECT COUNT(*) FROM messages WHERE content=?", (SOURCE,)).fetchone()[0],
                        1,
                    )
                    self.assertEqual(
                        db.execute(
                            "SELECT COUNT(*) FROM messages WHERE content=?", (analyze(SOURCE).derived,)
                        ).fetchone()[0],
                        0,
                    )
            finally:
                session.close()
                pilot.close()


if __name__ == "__main__":
    unittest.main()
