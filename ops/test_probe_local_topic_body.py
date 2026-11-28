"""Production topic body probe grader with actual disposable host fixtures."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import probe_local_topic_body as probe
from imperium.pilot import literal_composition as literal, reasoning
from test_pilot_reasoning import Response


class TopicBodyProbeTests(unittest.TestCase):
    def test_all_five_actual_host_paths_capture_raw_before_render(self):
        cases = {
            literal.topic_envelope(probe.SAM.text).message(): "Could you please let me know what the agenda for tomorrow's workshop will be?",
            literal.topic_envelope(probe.MIRA.text).message(): "Could you share any updates about the rehearsal report?",
            literal.topic_envelope(probe.JULES.text).message(): "Do you have any updates about the garden project?",
            probe.quality.THREADS["draft-correction"][0].text: "Draft:\nHi Lee,\nThe workshop starts tomorrow at 10 AM.\nAlex",
            probe.quality.THREADS["draft-correction"][1].text: "Draft:\nHi Lee,\nThe workshop starts tomorrow at 11 AM.\nAlex",
        }

        def fixture(_endpoint, payload, *_args, **_kwargs):
            text = payload["messages"][-1]["content"]
            return reasoning._PlanResponse(Response({"reply": cases[text], "action": None}).raw)

        config = {"reasoning": {"endpoint": "http://127.0.0.1:1/v1/chat/completions", "model": "vance-local", "timeout_seconds": 20, "max_tokens": 384, "local_runtime": {"model_sha256": literal.MODEL_SHA256}}}
        with TemporaryDirectory() as folder, patch.object(reasoning, "_stream_local", side_effect=fixture) as stream:
            recorded = []
            for profile, wording, turns in probe.PHASES:
                directory = Path(folder) / profile
                directory.mkdir()
                rows = []
                probe.phase(directory, config, "fixture", profile, wording, turns, threading.Event(), rows)
                self.assertTrue(all(row["pass"] for row in rows), json.dumps(rows, default=str))
                recorded.extend(rows)
            self.assertEqual(stream.call_count, 5)
            self.assertEqual(len(recorded), 5)
            first = recorded[0]["observations"][0]
            self.assertNotEqual(first["raw_native"][0]["plan"]["reply"], first["plan"]["reply"])
            self.assertEqual(recorded[-1]["observations"][0]["raw_native"][0]["plan"], recorded[-1]["observations"][0]["plan"])

        tampered = deepcopy(recorded[0])
        tampered["observations"][0]["raw_native"][0]["plan"]["reply"] += "\n- Vance"
        result = probe.grade(probe.SAM, tampered)
        self.assertFalse(result["valid_raw_literal_neutral_body"])
        self.assertFalse(result["exact_derived_render_and_actual_presentation"])
        tampered = deepcopy(recorded[0])
        tampered["observations"][0]["raw_native"][0]["plan"]["action"] = {"name": "gmail.send"}
        self.assertFalse(probe.grade(probe.SAM, tampered)["exact_raw_null_body_plan"])
        tampered = deepcopy(recorded[0])
        tampered["observations"][0]["requests"][0]["body_envelope"] = "wrong envelope"
        self.assertFalse(probe.grade(probe.SAM, tampered)["exact_actual_body_envelope_and_null_schema"])

    def test_two_time_query_holdouts_preserve_actual_raw_schedule_words(self):
        bodies = {
            literal.topic_envelope(probe.SAM.text).message(): "Could you please let me know what time tomorrow's workshop will be scheduled?",
            literal.topic_envelope(probe.NIA.text).message(): "What time is tomorrow's rehearsal scheduled for?",
        }

        def fixture(_endpoint, payload, *_args, **_kwargs):
            body = bodies[payload["messages"][-1]["content"]]
            return reasoning._PlanResponse(Response({"reply": body, "action": None}).raw)

        config = {"reasoning": {"endpoint": "http://127.0.0.1:1/v1/chat/completions", "model": "vance-local", "timeout_seconds": 20, "max_tokens": 384, "local_runtime": {"model_sha256": literal.MODEL_SHA256}}}
        with TemporaryDirectory() as folder, patch.object(reasoning, "_stream_local", side_effect=fixture) as stream:
            for profile, wording, turns in probe.TIME_PHASES:
                directory = Path(folder) / profile
                directory.mkdir()
                rows = []
                probe.phase(directory, config, "fixture", profile, wording, turns, threading.Event(), rows)
                self.assertEqual(len(rows), 1)
                row = rows[0]
                self.assertTrue(row["pass"], json.dumps(row, default=str))
                raw = row["observations"][0]["raw_native"][0]["plan"]["reply"]
                self.assertTrue(literal._SCHEDULE_WORD.search(raw))
                self.assertTrue(literal.neutral_time_question(literal.topic_envelope(turns[0].text), raw))
                self.assertEqual(row["reply"], literal.render(literal.topic_envelope(turns[0].text), raw))
            self.assertEqual(stream.call_count, 2)


if __name__ == "__main__":
    unittest.main()
