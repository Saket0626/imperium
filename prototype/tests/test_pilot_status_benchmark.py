"""Grade real shared state with injected decisions; this is not model quality evidence."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops"))
import benchmark_work_status as probe
from imperium.pilot.contracts import ProviderError
from imperium.pilot.store import JOURNAL_REFERENCE


class Decisions:
    def __init__(self, plans):
        self.plans = iter(plans)

    def respond(self, **context):
        return deepcopy(next(self.plans)), {}


def plans(suite, channels):
    result = []
    for _ in channels:
        for case in suite["cases"]:
            for expected in case["turns"]:
                mode = expected.get("mode", "status")
                action = None if mode == "chat" else expected.get("expected_action")
                if mode == "fresh-read":
                    args = action["arguments"]
                    action = {
                        "name": "calendar.plan",
                        "arguments": {
                            "operation": "calendar.availability",
                            "day": {"kind": "date", "value": args["time_min"][:10]},
                            "start_time": args["time_min"][11:16],
                            "end_time": args["time_max"][11:16],
                            "timezone": "America/Chicago",
                            "calendar_ids": args["calendar_ids"],
                        },
                    }
                if mode == "status":
                    action = {
                        "name": "task.status",
                        "arguments": {"family": "calendar" if case["id"] == "calendar-among-mail" else "any"},
                    }
                result.append(
                    {"action": action, "reply": "The Moon's appearance changes as it orbits Earth."}
                )
    return result


class StatusBenchmarkTests(unittest.TestCase):
    def test_timeout_fallback_does_not_pass_as_a_completed_conversation(self):
        class Deadline:
            def respond(self, **_):
                raise ProviderError("reasoning-deadline-exceeded", retryable=True)

        suite = json.loads(probe.SUITE.read_text(encoding="utf-8"))
        suite["cases"] = [case for case in suite["cases"] if case["id"] == "ordinary-question"]
        report = probe.run(Deadline(), suite, runs=1, channels=("voice",))
        (row,) = report["records"]
        self.assertTrue(row["response"]["text"])
        self.assertEqual(row["model_observations"][0]["error_code"], "reasoning-deadline-exceeded")
        self.assertFalse(row["pass"])
        self.assertFalse(row["grading"]["checks"]["model_plan_completed"])

    def test_recall_and_current_status_use_different_evidence_in_both_channels(self):
        suite = json.loads(
            probe.SUITE.with_name("conversation_recall_status_v1.json").read_text(encoding="utf-8")
        )
        channels = ("sms", "voice")
        decisions = plans(suite, channels)
        for plan in decisions[::3]:
            plan["reply"] = "You settled on Alderlight."
        report = probe.run(Decisions(decisions), suite, runs=1, channels=channels)
        self.assertEqual(report["summary"]["passed"], 6)
        for offset in (0, 3):
            recall, proposed, uncertain = report["records"][offset : offset + 3]
            history = recall["model_observations"][0]["context"]["history"]
            self.assertEqual(
                [row["content"] for row in history[-5:-1]],
                [row["content"] for row in suite["cases"][0]["history"]],
            )
            self.assertIsNone(recall["response"]["evidence"])
            self.assertEqual(proposed["response"]["evidence"]["task_id"], recall["seeded_action_ids"][0])
            self.assertEqual(uncertain["response"]["evidence"]["state"], "uncertain")

    def test_calendar_benchmark_preserves_receipts_in_storage_and_projects_them_for_reasoning(self):
        suite = json.loads(probe.SUITE.with_name("calendar_saved_result_v1.json").read_text(encoding="utf-8"))
        channels = ("voice", "sms")
        report = probe.run(Decisions(plans(suite, channels)), suite, runs=1, channels=channels)
        for verified, uncertain in zip(report["records"][::2], report["records"][1::2], strict=True):
            with self.subTest(channel=uncertain["channel"]):
                self.assertTrue(verified["pass"])
                self.assertTrue(uncertain["pass"])
                history = uncertain["model_observations"][0]["context"]["history"]
                assistants = [row["content"] for row in history if row["role"] == "assistant"]
                self.assertGreaterEqual(assistants.count(JOURNAL_REFERENCE), 2)
                phrases = ("Busy:", "Busy from 9 to 10 a.m.")
                self.assertFalse(any(phrase in content for phrase in phrases for content in assistants))
                saved = [
                    row
                    for row in uncertain["before"]["messages"]
                    if any(phrase in row["content"] for phrase in phrases)
                ]
                self.assertEqual(sorted(row["journal_reply"] for row in saved), [0, 1])
                self.assertFalse(
                    probe.grade(
                        uncertain["before"],
                        uncertain["after"],
                        verified["response"],
                        uncertain["model_observations"],
                        uncertain["expected"],
                        uncertain["seeded_action_ids"],
                        channel=uncertain["channel"],
                    )["pass"]
                )

    def test_fixture_state_changes_are_read_from_journal_not_old_replies(self):
        suite = json.loads(probe.SUITE.with_name("work_status_holdout_v1.json").read_text(encoding="utf-8"))
        report = probe.run(Decisions(plans(suite, ("voice",))), suite, runs=1, channels=("voice",))
        self.assertTrue(all(row["pass"] for row in report["records"]))
        rows = [row for row in report["records"] if row["case"] == "journal-changes-behind-history"]
        self.assertEqual(
            [row["response"]["evidence"]["state"] for row in rows], ["proposed", "uncertain", "verified"]
        )
        self.assertEqual(len(set(row["response"]["evidence"]["task_id"] for row in rows)), 1)
        self.assertIn("Recipient delivery is unconfirmed.", rows[-1]["response"]["text"])

    def test_calendar_paraphrases_follow_verified_uncertain_and_restored_receipt(self):
        suite = json.loads(
            probe.SUITE.with_name("calendar_status_paraphrases_v1.json").read_text(encoding="utf-8")
        )
        channels = ("voice", "sms")
        report = probe.run(Decisions(plans(suite, channels)), suite, runs=1, channels=channels)
        self.assertEqual(report["summary"]["passed"], 6)
        for channel in channels:
            with self.subTest(channel=channel):
                rows = [row for row in report["records"] if row["channel"] == channel]
                self.assertEqual(
                    [row["response"]["evidence"]["state"] for row in rows],
                    ["verified", "uncertain", "verified"],
                )
                self.assertEqual(len({row["response"]["evidence"]["task_id"] for row in rows}), 1)
                for row in rows:
                    tasks = probe.actions(row["after"])
                    self.assertEqual(len(tasks), 1)
                    self.assertEqual(next(iter(tasks.values()))["attempts"], 0)

    def test_fixture_decisions_cover_both_channels_without_external_effects(self):
        suite = json.loads(probe.SUITE.read_text(encoding="utf-8"))
        channels = ("sms", "voice")
        report = probe.run(Decisions(plans(suite, channels)), suite, runs=1, channels=channels)
        failures = [
            (row["case"], row.get("error_code"), row.get("grading"))
            for row in report["records"]
            if not row["pass"]
        ]
        self.assertEqual(failures, [])
        self.assertEqual(report["summary"]["turns"], 26)
        self.assertEqual(report["summary"]["evaluated_reasoner_calls"], 26)
        self.assertEqual(report["evidence"]["provider_writes"], 0)
        self.assertFalse(report["evidence"]["human_reviewed"])

    def test_empty_internal_reply_keeps_sms_and_voice_status_and_review_rendering(self):
        suite = json.loads(probe.SUITE.read_text(encoding="utf-8"))
        channels = ("sms", "voice")
        decisions = plans(suite, channels)
        for plan in decisions:
            if plan["action"] is not None:
                plan["reply"] = ""
        report = probe.run(Decisions(decisions), suite, runs=1, channels=channels)
        self.assertTrue(all(row["pass"] for row in report["records"]))
        self.assertEqual(report["summary"]["turns"], 26)
        self.assertEqual(report["evidence"]["provider_writes"], 0)

    def row(self):
        suite = json.loads(probe.SUITE.read_text(encoding="utf-8"))
        suite["cases"] = [suite["cases"][1]]
        return probe.run(Decisions(plans(suite, ("voice",))), suite, runs=1, channels=("voice",))["records"][
            0
        ]

    def test_grader_rejects_wrong_target_and_state_even_when_reply_sounds_right(self):
        row = self.row()
        response = deepcopy(row["response"])
        response["evidence"]["task_id"] = "f" * 32
        response["evidence"]["state"] = "proposed"
        result = probe.grade(
            row["before"],
            row["after"],
            response,
            row["model_observations"],
            row["expected"],
            row["seeded_action_ids"],
        )
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["correct_task"])
        self.assertFalse(result["checks"]["expected_state"])

    def test_grader_rejects_changed_payload_new_action_or_review(self):
        row = self.row()
        after = deepcopy(row["after"])
        action = next(task for task in after["tasks"] if task["kind"] == "action")
        action["args"] = action["args"].replace("alex@example.test", "wrong@example.test")
        duplicate = deepcopy(action)
        duplicate["id"] = "a" * 32
        after["tasks"].append(duplicate)
        review = {"kind": "sms", "parent": duplicate["id"], "id": "b" * 32}
        after["tasks"].append(review)
        result = probe.grade(
            row["before"],
            after,
            row["response"],
            row["model_observations"],
            row["expected"],
            row["seeded_action_ids"],
        )
        self.assertFalse(result["pass"])
        for check in ("existing_actions_unchanged", "no_new_actions_or_reviews", "no_new_action_reviews"):
            self.assertFalse(result["checks"][check])

    def test_failure_category_is_bounded_and_does_not_copy_exception_messages(self):
        from imperium.pilot.contracts import ProviderError

        self.assertEqual(
            probe.error_evidence(ProviderError("reasoning-transport-unavailable"))["error_code"],
            "reasoning-transport-unavailable",
        )
        evidence = probe.error_evidence(ValueError("private token and arbitrary message"))
        self.assertEqual(evidence, {"error_type": "ValueError"})
        self.assertNotIn("error_code", probe.error_evidence(ProviderError("https://secret.example/token")))
