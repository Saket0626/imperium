"""Local data-backed fact projection with exact receipt and no authority."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.offline_geography import retrieve
from imperium.pilot.offline_geography_pack import Fact, VERSION
from imperium.pilot.offline_reference_projection import answer, render_fact, ROUTE
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_reply_evidence import Model


NOW = "2026-11-28T19:00:00Z"
REPAIR = "what is the capital of canada i meant australia tell me the capital and one thing about the city"
CASES = (
    REPAIR,
    "What's Canada's capital?",
    "Tell me one fact about Paris, France.",
    "Which city is the capital of Argentina? Give me one fact about the city.",
    "What is the capital of Kenya, actually Japan instead? Tell me one fact about the city.",
    "Tell me one interesting thing about the capital of Kenya.",
    "What is the capital of Norway?",
)


class OfflineReferenceProjectionTests(unittest.TestCase):
    def test_generic_relation_renderer_not_question_answer_table(self):
        for fact, expected in (
            (
                Fact("Exampleland", "national capital", "Example City", "x"),
                "Example City is the capital of Exampleland.",
            ),
            (
                Fact(
                    "Imaginary City", "winning capital design competition entry", "Example Person, 1912", "x"
                ),
                "The winning capital design entry for Imaginary City was by Example Person in 1912.",
            ),
            (
                Fact("Sample Place", "capital selected by", "Example Person, 1857", "x"),
                "Sample Place was selected as capital by Example Person in 1857.",
            ),
            (
                Fact("Sample monument", "built for", "Example Exhibition", "x"),
                "The Sample monument was built for the Example Exhibition.",
            ),
            (Fact("Sample theatre", "opening year", "1908", "x"), "The Sample theatre opened in 1908."),
            (
                Fact("Sample monument, Example City", "built for", "Example Exhibition", "x"),
                "The Sample monument in Example City was built for the Example Exhibition.",
            ),
            (
                Fact("Present Sample theatre, Example City", "opening year", "1908", "x"),
                "The present Sample theatre in Example City opened in 1908.",
            ),
            (
                Fact("Sample city", "former name and renaming year", "Oldname; 1868", "x"),
                "Sample city was formerly called Oldname and was renamed in 1868.",
            ),
            (
                Fact("Sample park", "establishment as Exampleland's first national park", "1946", "x"),
                "Sample park was established as Exampleland's first national park in 1946.",
            ),
        ):
            self.assertEqual(render_fact(fact), expected)
        self.assertIsNone(render_fact(Fact("X", "unknown", "Y", "x")))
        self.assertIsNone(render_fact(Fact("X", "former name and renaming year", "invalid", "x")))

    def test_all_covered_relations_have_exact_facts_and_source_receipt_all_profiles(self):
        for query in CASES[:-1]:
            selection = retrieve(query, now=NOW)
            self.assertEqual(selection.status, "covered")
            expected_receipt = {"kind": ROUTE, **selection.evidence()}
            for profile in ("friend", "butler", "robotic"):
                prefs = {"communication": {"wording_profile": profile}}
                response = answer(query, prefs, channel="voice", now=NOW)
                self.assertEqual(response.route, ROUTE)
                self.assertEqual(response.sources, (expected_receipt,))
                self.assertIn("November 28, 2026", response.text)
                for fact in selection.facts:
                    self.assertIn(render_fact(fact), response.text)
                for source in expected_receipt["facts"]:
                    self.assertIn(source["publisher"], response.text)
                    self.assertNotIn(source["url"], response.text)
                self.assertNotIn("looked up", response.text)
        result = answer(REPAIR, {}, channel="voice", now=NOW)
        self.assertIn("Canberra is the capital of Australia", result.text)
        self.assertIn("Walter Burley Griffin in 1912", result.text)
        self.assertNotIn("Ottawa", result.text)
        self.assertNotIn("Acton", result.text)
        self.assertEqual(len(result.sources[0]["facts"]), 2)
        self.assertEqual(result.sources[0]["version"], VERSION)

    def test_uncovered_stale_and_unsupported_no_fabricated_facts(self):
        miss = answer("What is the capital of Norway?", {}, channel="voice", now=NOW)
        self.assertIn("can't verify", miss.text)
        self.assertNotIn("Oslo", miss.text)
        self.assertEqual(miss.sources[0]["status"], "not-covered")
        self.assertEqual(miss.sources[0]["facts"], [])
        stale = answer(REPAIR, {}, channel="voice", now="2027-11-29T19:00:00Z")
        self.assertIn("can't confirm", stale.text)
        self.assertNotIn("Canberra", stale.text)
        self.assertEqual(stale.sources[0]["status"], "stale")
        self.assertEqual(stale.sources[0]["facts"], [])
        for query in (
            "What is the capital of Canada and Australia?",
            "What is the capital of Canada actually maybe Australia?",
            "What is the capital of Canada, actually Australia instead? Send the answer to Joe.",
            "Remind me to learn about Ottawa tomorrow",
            "Tell me the current population of Canberra",
            "Actually France instead, same question.",
        ):
            self.assertIsNone(answer(query, {}, channel="voice", now=NOW))

    def test_actual_offline_host_no_model_usage_no_task_and_exact_public_receipt(self):
        with TemporaryDirectory(prefix="vance-reference-projection-") as folder:
            instant = datetime.fromisoformat(NOW.replace("Z", "+00:00")).timestamp()
            store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: instant)
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            model = Model()
            model.plan = {"action": None, "reply": "The model provided this fixture reply."}
            with (
                patch(
                    "imperium.pilot.studio_owner.build_read_services",
                    side_effect=AssertionError("provider constructor"),
                ),
                patch(
                    "imperium.pilot.studio_owner.EncryptedTokenStore",
                    side_effect=AssertionError("provider key"),
                ),
            ):
                pilot = build_owner_pilot(
                    {"state_directory": folder},
                    store,
                    model,
                    "owner",
                    allow_local_only=True,
                    offline=True,
                    daily_model_calls=20,
                )
            session = LocalVoiceSession(pilot, "owner")
            session.local_review_enabled = session.local_reminders_enabled = True
            try:

                def turn(text):
                    value = session.generate(text, *session.begin(text))
                    self.assertIsNone(value.get("action_id"))
                    self.assertTrue(
                        session.acknowledge(value["generation"], len(value["text"]), complete=True)
                    )
                    return value

                # The real default offline owner builder admits the direct
                # read without an experimental flag or model call.
                for text in CASES:
                    with patch(
                        "requests.Session.send", side_effect=AssertionError("provider request")
                    ) as http:
                        result = turn(text)
                    self.assertFalse(http.called)
                    expected = answer(text, {}, channel="voice", now=NOW)
                    self.assertEqual(result["text"], expected.text)
                    self.assertEqual(result["timing"]["fact_sources"], list(expected.sources))
                    self.assertEqual(result["timing"]["planning_path"], ROUTE)
                    self.assertEqual(result["timing"]["tool_state"], "saved-local-reference")
                    self.assertEqual(result["timing"]["model_ms"], 0)
                    self.assertEqual(model.calls, 0)
                with store.read_db() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0], 0)
                    self.assertEqual(
                        db.execute("SELECT COUNT(*) FROM usage WHERE provider='reasoning-tokens'").fetchone()[
                            0
                        ],
                        0,
                    )
                    self.assertEqual(
                        db.execute(
                            "SELECT COUNT(*) FROM messages WHERE role='user' AND content=?", (REPAIR,)
                        ).fetchone()[0],
                        1,
                    )
                    self.assertEqual(
                        db.execute(
                            "SELECT COUNT(*) FROM messages WHERE role='assistant' AND content LIKE '%Canberra is the capital of Australia%'"
                        ).fetchone()[0],
                        1,
                    )
                for text in (
                    "What is the capital of Canada and Australia?",
                    "What is the capital of Canada actually maybe Australia?",
                    "What is the capital of Canada, actually Australia instead? Send the answer to Joe.",
                ):
                    result = turn(text)
                    self.assertNotIn("fact_sources", result["timing"])
                self.assertEqual(model.calls, 3)
                turn("Company on personal")
                result = turn("What is the capital of Kenya?")
                self.assertNotIn("fact_sources", result["timing"])
                self.assertEqual(model.contexts[-1]["conversation_mode"], "company")
                self.assertEqual(model.calls, 4)
                turn("Company off")
                result = turn("Remind me to review Kenya tomorrow at 10 AM")
                self.assertNotIn("fact_sources", result["timing"])
                self.assertEqual(set(model.contexts[-1]["capabilities"]), {"reminder.create"})
                self.assertEqual(model.calls, 5)
            finally:
                session.close()
                pilot.close()

    def test_normal_nonoffline_owner_does_not_select_offline_pack(self):
        with TemporaryDirectory(prefix="vance-reference-normal-owner-") as folder:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            model = Model()
            model.plan = {"action": None, "reply": "Ordinary model answer."}
            pilot = build_owner_pilot(
                {"state_directory": folder}, store, model, "owner", allow_local_only=True, daily_model_calls=5
            )
            session = LocalVoiceSession(pilot, "owner")
            try:
                result = session.generate(REPAIR, *session.begin(REPAIR))
                self.assertEqual(result["text"], "Ordinary model answer.")
                self.assertNotIn("fact_sources", result["timing"])
                self.assertEqual(model.calls, 1)
            finally:
                session.close()
                pilot.close()


if __name__ == "__main__":
    unittest.main()
