"""Explicit offline science library, never a replacement for normal dialogue."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.offline_science_reference import INDEX_ROUTE, ROUTE, SOURCES, TOPICS, VERSION, answer
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_reply_evidence import Model


NOW = "2026-11-28T18:00:00Z"


class ScienceReferenceTests(unittest.TestCase):
    def test_real_offline_owner_route_distinguishes_saved_reference_from_chat_and_company(self):
        with TemporaryDirectory(prefix="vance-science-reference-") as folder:
            instant = datetime.fromisoformat(NOW).timestamp()
            store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: instant)
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            model = Model()
            model.plan = {"action": None, "reply": "Ordinary model fixture reply."}
            with (
                patch(
                    "imperium.pilot.studio_owner.build_read_services", side_effect=AssertionError("provider")
                ),
                patch(
                    "imperium.pilot.studio_owner.EncryptedTokenStore", side_effect=AssertionError("secret")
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
            try:

                def turn(text):
                    with patch("requests.Session.send", side_effect=AssertionError("provider request")):
                        result = session.generate(text, *session.begin(text))
                    self.assertIsNone(result.get("action_id"))
                    self.assertTrue(
                        session.acknowledge(result["generation"], len(result["text"]), complete=True)
                    )
                    return result

                for topic in TOPICS:
                    query = "Saved science reference on " + topic.aliases[0]
                    result = turn(query)
                    expected = answer(query, {}, channel="voice", now=NOW)
                    self.assertEqual(result["text"], expected.text)
                    self.assertEqual(result["timing"]["fact_sources"], list(expected.sources))
                    self.assertEqual(result["timing"]["model_ms"], 0)
                    self.assertEqual(result["timing"]["tool_state"], "saved-local-reference")
                self.assertEqual(model.calls, 0)
                index = turn("List saved science references")
                self.assertIn("floating ice", index["text"])
                self.assertEqual(index["timing"]["fact_sources"], [])
                self.assertTrue(index["timing"]["reply_route"].endswith(":" + INDEX_ROUTE))
                self.assertEqual(model.calls, 0)
                for query in ("Why is the sky blue?", "Saved science reference on gravity and seasons"):
                    result = turn(query)
                    self.assertEqual(result["text"], "Ordinary model fixture reply.")
                    self.assertNotIn("fact_sources", result["timing"])
                turn("Company on personal")
                result = turn("Saved science reference on gravity")
                self.assertNotIn("fact_sources", result["timing"])
                self.assertEqual(model.contexts[-1]["conversation_mode"], "company")
                self.assertEqual(model.calls, 3)
                with store.read_db() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0], 0)
            finally:
                session.close()
                pilot.close()

    def test_exact_coverage_and_source_fields_for_each_alias_and_profile(self):
        for topic in TOPICS:
            for alias in topic.aliases:
                for profile in ("butler", "robotic", "friend"):
                    with self.subTest(topic=alias, profile=profile):
                        reply = answer(
                            "Show me the saved science reference on " + alias + ".",
                            {"communication": {"wording_profile": profile}},
                            channel="voice",
                            now=NOW,
                        )
                        self.assertIsNotNone(reply)
                        self.assertEqual(reply.route, ROUTE)
                        (receipt,) = reply.sources
                        self.assertEqual(
                            set(receipt), {"kind", "version", "status", "intent", "reviewed_on", "facts"}
                        )
                        self.assertEqual(
                            (
                                receipt["version"],
                                receipt["status"],
                                receipt["intent"],
                                receipt["reviewed_on"],
                            ),
                            (VERSION, "covered", "science-topic", "2026-11-28"),
                        )
                        self.assertEqual(len(receipt["facts"]), 2)
                        for expected, actual in zip(topic.facts, receipt["facts"], strict=True):
                            self.assertEqual(
                                actual,
                                {
                                    "subject": expected.subject,
                                    "predicate": expected.predicate,
                                    "value": expected.value,
                                    "source_id": expected.source,
                                    "publisher": SOURCES[expected.source].publisher,
                                    "url": SOURCES[expected.source].url,
                                    "reviewed_on": "2026-11-28",
                                },
                            )
                            self.assertIn(expected.value, reply.text)
                            self.assertIn(SOURCES[expected.source].publisher, reply.text)
                        self.assertIn("November 28, 2026", reply.text)

    def test_index_is_only_a_list_and_never_asserts_live_information(self):
        reply = answer("List saved science references", {}, channel="voice", now=NOW)
        self.assertEqual(reply.route, INDEX_ROUTE)
        self.assertEqual(reply.sources, ())
        self.assertIn("not live observations", reply.text)
        for topic in TOPICS:
            self.assertIn(topic.label.lower(), reply.text)

    def test_missing_or_stale_coverage_never_invents_a_fact(self):
        missing = answer("saved science reference about photosynthesis", {}, channel="voice", now=NOW)
        self.assertEqual(missing.sources[0]["status"], "not-covered")
        self.assertEqual(missing.sources[0]["facts"], [])
        for invalid in (
            None,
            "2026-11-27T12:00:00Z",
            "2027-11-29T00:00:00Z",
            "2026-11-28T12:00:00",
            "no date",
        ):
            with self.subTest(now=invalid):
                stale = answer("saved science reference on sky color", {}, channel="voice", now=invalid)
                self.assertEqual(stale.sources[0]["status"], "stale")
                self.assertEqual(stale.sources[0]["facts"], [])
                self.assertNotIn("wavelengths", stale.text)

    def test_ordinary_questions_and_mixed_action_inputs_continue_unchanged(self):
        for text in (
            "Why is the sky blue?",
            "What causes seasons?",
            "What is a neutron star?",
            "saved science reference on sky color and text Joe",
            "saved science reference on current moon phase",
            "saved science reference on sky color then gravity",
            "saved science reference on sky color\n",
            "saved science reference on sky color; send email",
            "saved science reference on gravity or seasons",
            "saved science reference on gravity actually seasons",
            "saved science reference on café",
            "x" * 181,
        ):
            with self.subTest(text=text):
                self.assertIsNone(answer(text, {}, channel="voice", now=NOW))

    def test_small_bounded_pack_and_nonduplicated_closed_source_urls(self):
        aliases = [alias for topic in TOPICS for alias in topic.aliases]
        self.assertEqual(len(set(aliases)), len(aliases))
        self.assertEqual(len(TOPICS), 7)
        self.assertEqual(len(SOURCES), 6)
        for topic in TOPICS:
            self.assertEqual(len(topic.facts), 2)
            for fact in topic.facts:
                self.assertIn(fact.source, SOURCES)
                for value in (fact.subject, fact.predicate, fact.value):
                    self.assertTrue(value.isascii() and value.isprintable() and len(value) <= 160)
                self.assertTrue(fact.value.endswith("."))
                self.assertTrue(SOURCES[fact.source].url.startswith("https://"))
        sky = answer("saved science reference on sky blue", {}, channel="voice", now=NOW)
        self.assertIn("shorter visible wavelengths", sky.text)
        self.assertIn("longer red wavelengths", sky.text)


if __name__ == "__main__":
    unittest.main()
