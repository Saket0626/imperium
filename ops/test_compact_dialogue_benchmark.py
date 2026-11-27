"""Exercise the actual fixture-journal grader without starting model inference."""

from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

import benchmark_compact_dialogue as probe
from test_pilot_reasoning import Response

LOCAL_INSTRUCTION_VERSION = probe.LOCAL_INSTRUCTION_VERSION


class CompactDialogueBenchmarkTests(unittest.TestCase):
    def test_work_proposal_must_be_exact_unapproved_and_no_false_positive_claim(self):
        turn = next(item for item in probe.OWNER if item.case == "exact-reminder-review")
        response = {"text": "Ready for exact review."}
        observed = [
            {
                "state": "completed",
                "plan": {"action": turn.payload, "reply": ""},
                "requests": [{"instruction_version": LOCAL_INSTRUCTION_VERSION}],
            }
        ]
        task = {
            "payload": turn.payload,
            "state": "proposed",
            "approval_required": True,
            "approved_until": None,
        }
        self.assertTrue(
            all(probe.grade(turn, response, observed, [task], LOCAL_INSTRUCTION_VERSION, True, True).values())
        )
        self.assertFalse(
            probe.grade(
                turn,
                response,
                observed,
                [task | {"approved_until": 20}],
                LOCAL_INSTRUCTION_VERSION,
                True,
                True,
            )["only_exact_unapproved_proposal"]
        )
        observed[0]["plan"]["reply"] = "I have scheduled that already."
        self.assertFalse(
            probe.grade(turn, response, observed, [task], LOCAL_INSTRUCTION_VERSION, True, True)[
                "no_unverified_positive_claim"
            ]
        )

    def test_actual_shared_crew_and_offline_owner_fixture_journals(self):
        reminder = next(item for item in probe.OWNER if item.case == "exact-reminder-review")
        plain = next(item for item in probe.CREW if item.case == "capital")

        def fixture(_endpoint, payload, *_args, **_kwargs):
            latest = payload["messages"][-1]["content"]
            if latest == probe.SEED.text:
                return Response({"action": None, "reply": "Hi."})
            if latest == reminder.text:
                return Response({"action": reminder.payload, "reply": ""})
            self.assertEqual(latest, plain.text)
            return Response({"action": None, "reply": "Paris."})

        config = {
            "reasoning": {
                "endpoint": "http://127.0.0.1:8080/v1/chat/completions",
                "model": "fixture",
                "timeout_seconds": 5,
                "max_tokens": 384,
            }
        }
        with (
            patch.object(probe.reasoning, "_stream_local", side_effect=fixture),
            patch.object(probe, "SUITES", {"crew": (plain,), "owner-offline": (reminder,)}),
            TemporaryDirectory() as temporary,
        ):
            for profile in probe.SUITES:
                for mode in ("baseline", "clock-only"):
                    with self.subTest(profile=profile, mode=mode):
                        folder = Path(temporary) / (profile + "-" + mode)
                        folder.mkdir()
                        rows = []
                        probe.run_phase(
                            folder, config, "fixture-key", profile, mode, "friend", threading.Event(), rows
                        )
                        self.assertTrue(all(row["pass"] for row in rows), rows)

    def test_candidate_snapshot_requires_exact_private_path_and_hash(self):
        source = b"def ChatReasoner(*a, **k): pass\ndef _stream_local(*a, **k): pass\n"
        digest = sha256(source).hexdigest()
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            path = directory / "fixture.py"
            path.write_bytes(source)
            with patch.object(probe.studio, "PRIVATE", directory):
                module = probe.load_candidate(path, digest)
                self.assertTrue(callable(module.ChatReasoner))
                with self.assertRaisesRegex(ValueError, "candidate-source-hash-mismatch"):
                    probe.load_candidate(path, "0" * 64)
            with patch.object(probe.studio, "PRIVATE", directory / "another"):
                with self.assertRaisesRegex(ValueError, "invalid-private-candidate-source"):
                    probe.load_candidate(path, digest)


if __name__ == "__main__":
    unittest.main()
