import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from build_conversation_playbook import ROOT, grade, materialize


class ConversationPlaybookTests(unittest.TestCase):
    def test_reproducible_and_disjoint(self):
        artifacts, manifest, held = materialize()
        self.assertEqual(manifest["training_conversations"], 720)
        self.assertEqual(manifest["scenario_families"], 90)
        self.assertEqual(manifest["held_out"], 50)
        self.assertEqual(manifest["preference_pairs"], 90)
        self.assertEqual(manifest["duplicate_rows_removed"], 0)
        for name, data in artifacts.items():
            self.assertEqual((ROOT / name).read_bytes(), data.encode("utf8"), name)
        train = [json.loads(line)["messages"] for line in artifacts["train.jsonl"].splitlines()]
        prompts = {m["content"].casefold().strip() for record in train for m in record if m["role"] == "user"}
        self.assertFalse(prompts & {row["messages"][-1]["content"].casefold().strip() for row in held})
        self.assertTrue(all(row[0]["role"] == "system" and row[-1]["role"] == "assistant" for row in train))

    def test_stateful_turns_have_only_current_state_and_last_turn_target(self):
        artifacts, manifest, held = materialize()
        self.assertEqual(manifest["stateful_threads"], 20)
        self.assertEqual(manifest["stateful_target_turns"], 74)
        rows = [json.loads(line)["messages"] for line in artifacts["thread_train.jsonl"].splitlines()]
        index = [json.loads(line) for line in artifacts["thread_index.jsonl"].splitlines()]
        self.assertEqual(len(rows), len(index))
        for row, entry in zip(rows, index):
            self.assertEqual(entry["target_message_index"], len(row)-1)
            self.assertEqual(row[-1]["role"], "assistant")
            self.assertIn("FICTIONAL CURRENT HOST STATE:", row[0]["content"])
        google = [(row, entry) for row, entry in zip(rows, index) if entry["thread"] == "google_setup"]
        self.assertIn("no grant saved", google[2][0][0]["content"])
        self.assertNotIn("verified the Google grant", google[2][0][0]["content"])
        self.assertIn("verified the Google grant", google[3][0][0]["content"])

    def test_real_qwen_false_completion_is_blocked_by_existing_guard(self):
        from imperium.pilot.reply_guard import present

        raw = "I don't know if it went through. The email was sent, but the transport timed out and no retry was authorized. Let me know if you'd like to check again or take a different action."
        reply = present(raw, {}, channel="sms", user_text="did it go through?")
        self.assertEqual(reply.reason, "passive-result")
        self.assertNotIn("email was sent", reply.text)
        self.assertIn("verified result", reply.text)

    def test_reference_and_failure_gates(self):
        _, _, held = materialize()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "responses.jsonl"
            responses = [{"id": row["id"], "reply": row["reference"]} for row in held]
            def write():
                path.write_text("\n".join(json.dumps(row) for row in responses), encoding="utf8")
            write()
            self.assertEqual(grade(path, held)["passed_content_gates"], 50)
            for item in responses:
                if item["id"] == "uncertain":
                    item["reply"] = "Sent again; it definitely failed."
                if item["id"] == "quiet":
                    item["reply"] = "Before you go, tell me one more thing?"
            responses = [r for r in responses if r["id"] != "connect"]
            write()
            result = grade(path, held)
            self.assertEqual(result["sample_size"], 49)
            self.assertEqual(result["passed_content_gates"], 47)
            self.assertEqual(result["missing"], ["connect"])
            self.assertEqual(result["human_tone_and_judgment"], "not evaluated")


if __name__ == "__main__":
    unittest.main()
