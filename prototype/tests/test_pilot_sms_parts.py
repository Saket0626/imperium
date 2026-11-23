"""Durable restricted-provider output, review delivery, and quota boundaries."""

from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot.bandwidth import fits_trial_sms
from imperium.pilot.store import SCHEMA, Store, bandwidth_sms_parts


class SmsPartsTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "pilot.sqlite3"
        self.now = 1794844800.0
        self.store = Store(self.path, clock=lambda: self.now)
        self.store.register(
            "owner",
            "+13125550101",
            "+13125550102",
            "123456",
            "America/Chicago",
            sms_provider="bandwidth",
        )
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")

    def sms(self):
        with self.store.db() as db:
            ids = [row[0] for row in db.execute("SELECT id FROM tasks WHERE kind='sms' ORDER BY rowid")]
        return [self.store.task(task_id) for task_id in ids]

    def decode(self, tasks):
        bodies = [task["args"]["body"] for task in tasks]
        if len(bodies) > 1:
            bodies = [re.sub(r"^\(\d+/\d+\) ", "", body) for body in bodies]
        return json.loads('"' + "".join(bodies) + '"')

    def submit_all(self):
        while True:
            task = self.store.claim()
            if task is None:
                return
            self.assertEqual(task["kind"], "sms")
            decision = self.store.prepare_sms(task)
            if not decision["allowed"]:
                self.assertEqual(decision["reason"], "sms-provider-pacing")
                self.store.finish(task, "waiting", retry_at=decision["next_at"])
                self.now = decision["next_at"]
                continue
            self.store.finish(task, "submitted", result={"external_id": "receipt-" + task["id"]})

    def test_ascii_encoding_is_reversible_and_every_part_is_bounded(self):
        body = (('Quoted "yes", literal \\u00e9, café, 月, 😀, [1] {' + chr(96) + "}\n") * 25) + "end"
        first = self.store.enqueue("owner", "sms", {"body": body}, "unicode")
        self.store = Store(self.path, clock=lambda: self.now)
        tasks = self.sms()
        self.assertGreater(len(tasks), 2)
        self.assertEqual(first, tasks[0]["id"])
        self.assertEqual(len({task["id"] for task in tasks}), len(tasks))
        self.assertEqual(self.decode(tasks), body)
        for index, task in enumerate(tasks):
            self.assertRegex(task["id"], r"^[0-9a-f]{32}$")
            self.assertLessEqual(len(task["args"]["body"]), 129)
            rendered = "Bandwidth Free Trial Message - " + task["args"]["body"]
            self.assertLessEqual(len(rendered) + sum(c in "^{}\\[~]|" for c in rendered), 160)
            self.assertNotIn(chr(96), rendered)
            self.assertTrue(all(32 <= ord(c) <= 126 for c in task["args"]["body"]))
            self.assertEqual(task["sms_previous"], tasks[index - 1]["id"] if index else None)
            # No part cuts an escape, including an astral surrogate pair.
            payload = re.sub(r"^\(\d+/\d+\) ", "", task["args"]["body"])
            json.loads('"' + payload + '"')
        self.store.enqueue("owner", "sms", {"body": body + "changed" * 100}, "unicode")
        self.assertEqual([task["args"] for task in self.sms()], [task["args"] for task in tasks])

    def test_gsm_extension_characters_change_the_single_segment_boundary(self):
        for character in "^{}[~]|":
            with self.subTest(character=character):
                at_limit = "a" * 127 + character
                self.assertEqual(bandwidth_sms_parts(at_limit), [at_limit])
                parts = bandwidth_sms_parts("a" + at_limit)
                self.assertEqual(len(parts), 2)
                self.assertTrue(parts[0].startswith("(1/2) "))
        self.assertEqual(bandwidth_sms_parts(chr(96)), [r"\u0060"])

    def test_printable_receipt_parts_preserve_literal_ascii_and_trial_bounds(self):
        body = 'I added "Radio practice" to your calendar. ' + r"Reference: crew\audio [checked]. " * 8
        parts = bandwidth_sms_parts(body, literal_ascii=True)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(fits_trial_sms(part) for part in parts))
        self.assertEqual("".join(part.split(") ", 1)[1] for part in parts), body)
        for unsupported in ("café", "one\ntwo", "`", "Two\twords"):
            with self.subTest(unsupported=unsupported):
                self.assertEqual(
                    bandwidth_sms_parts(unsupported, literal_ascii=True), bandwidth_sms_parts(unsupported)
                )

    def test_trial_wrap_keeps_calendar_words_and_email_addresses_whole(self):
        texts = (
            "I checked your selected calendars: Fri, Nov 20, 2026 at 8:00 AM CST to 12:00 PM CST "
            "(America/Chicago). No busy time was returned for that window. This covers only the selected calendars.",
            "Can you review the attached calendar note and check that the following address is correct, then use "
            "jose.smith+review@example.test as the exact destination for the approved message?",
        )
        for text in texts:
            with self.subTest(text=text):
                parts = bandwidth_sms_parts(text)
                self.assertEqual(len(parts), 2)
                self.assertTrue(all(fits_trial_sms(part) for part in parts))
                first, second = (part.split(") ", 1)[1] for part in parts)
                self.assertEqual(first + second, text)
                self.assertTrue(first[-1].isspace() or second[0].isspace(), parts)

    def test_trial_wrap_fits_numbered_parts_and_reversible_unicode(self):
        body = "Café [lunar] 😀, literal \\u00e9 and a line break\n" * 40
        parts = bandwidth_sms_parts(body)
        self.assertGreater(len(parts), 9)
        decoded = []
        for number, part in enumerate(parts, start=1):
            label = f"({number}/{len(parts)}) "
            self.assertTrue(part.startswith(label), part)
            self.assertTrue(fits_trial_sms(part), part)
            decoded.append(json.loads('"' + part[len(label) :] + '"'))
        self.assertEqual("".join(decoded), body)
        for prior, following in zip(decoded, decoded[1:]):
            self.assertTrue(prior[-1].isspace() or following[0].isspace(), (prior, following))

    def test_overlong_unbroken_trial_value_uses_existing_part_budget(self):
        body = "Reference " + "a" * 250
        parts = bandwidth_sms_parts(body)
        self.assertEqual(parts, bandwidth_sms_parts(body, wrap_words=False))
        self.assertTrue(all(fits_trial_sms(part) for part in parts))

    def test_trial_word_at_labelled_capacity_stays_whole(self):
        word = "X" * 123
        text = f"Reference {word} confirmed."
        parts = bandwidth_sms_parts(text)
        self.assertTrue(all(fits_trial_sms(part) for part in parts))
        pieces = [part.split(") ", 1)[1] for part in parts]
        self.assertIn(word, pieces)
        self.assertEqual("".join(pieces), text)

    def test_legacy_review_keeps_its_original_parts_and_exact_payload(self):
        arguments = {
            "to": "recipient@example.test",
            "subject": "Fixture review",
            "body": "The Calendar window for the rehearsal is ready for your review. " * 4,
        }
        with patch(
            "imperium.pilot.store.bandwidth_sms_parts",
            lambda text: bandwidth_sms_parts(text, wrap_words=False),
        ):
            action = self.store.propose_from_channel(
                "owner", "legacy-parts", "gmail.send", arguments, current=lambda: True
            )
        tasks = self.sms()
        payload = self.decode(tasks)
        original = [task["args"]["body"] for task in tasks]
        self.assertNotEqual(original, bandwidth_sms_parts(payload))
        with self.store.db() as db:
            db.execute("UPDATE tasks SET action_digest=NULL WHERE id=?", (action,))
        self.submit_all()
        for task in tasks[:-1]:
            self.store.delivery("owner", task["id"], "receipt-" + task["id"], "delivered")
        self.store = Store(self.path, clock=lambda: self.now)
        self.assertFalse(self.store.approve("owner", action))
        last = tasks[-1]
        self.store.delivery("owner", last["id"], "receipt-" + last["id"], "delivered")
        self.assertTrue(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["args"]["arguments"], arguments)
        self.assertEqual([task["args"]["body"] for task in self.sms()], original)

    def test_boundary_journal_survives_crash_without_turning_candidate_into_delivery(self):
        operation = self.store.enqueue("owner", "sms", {"body": "Test"}, "boundary")
        task = self.store.claim()
        with self.assertRaises(ValueError):
            self.store.record_sms_boundary("owner", operation, {"status": 202})
        self.assertTrue(self.store.prepare_sms(task)["allowed"])
        record = {"phase": "response-object", "status": 202, "external_id": "candidate-receipt"}
        self.store.record_sms_boundary("owner", operation, record)
        restarted = Store(self.path, clock=lambda: self.now)
        with restarted.db() as db:
            row = db.execute(
                "SELECT detail FROM activity WHERE task_id=? AND event='provider-boundary'", (operation,)
            ).fetchone()
        self.assertEqual(json.loads(row[0]), {"provider": "bandwidth", "attempt": 1, **record})
        self.assertEqual(restarted.task(operation)["state"], "running")
        self.assertIsNone(restarted.task(operation)["result"])
        with self.assertRaises(ValueError):
            restarted.record_sms_boundary("someone-else", operation, record)

    def test_crash_leaves_uncertain_prefix_and_does_not_send_suffix(self):
        self.store.enqueue("owner", "sms", {"body": "A" * 300}, "crash")
        first = self.store.claim()
        self.assertTrue(self.store.prepare_sms(first)["allowed"])
        self.assertFalse(self.store.prepare_sms(first)["allowed"])
        self.now += 121
        self.store = Store(self.path, clock=lambda: self.now)
        self.assertIsNone(self.store.claim())
        self.assertEqual(self.store.task(first["id"])["state"], "uncertain")
        self.assertTrue(all(task["state"] == "waiting" for task in self.sms()[1:]))
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 1)

    def test_minute_and_day_pacing_survive_restart_without_reserving_blocked_attempts(self):
        for index in range(7):
            self.store.enqueue("owner", "sms", {"body": "Short reply"}, str(index))
        for _ in range(6):
            task = self.store.claim()
            self.assertTrue(self.store.prepare_sms(task)["allowed"])
            self.store.finish(task, "submitted")
        self.store = Store(self.path, clock=lambda: self.now)
        blocked = self.store.claim()
        decision = self.store.prepare_sms(blocked)
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["next_at"], self.now + 60)
        self.store.finish(blocked, "waiting", retry_at=decision["next_at"])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 6)
        self.now += 60
        task = self.store.claim()
        self.assertTrue(self.store.prepare_sms(task)["allowed"])
        self.store.finish(task, "submitted")
        with self.store.db() as db:
            db.executemany(
                "INSERT INTO usage(account_id,task_id,provider,unit,outcome,created) "
                "VALUES('owner',?,'bandwidth-attempt','attempt','reserved',?)",
                [(str(index), self.now - 100) for index in range(193)],
            )
        self.store.enqueue("owner", "sms", {"body": "Day cap"}, "day")
        task = self.store.claim()
        decision = self.store.prepare_sms(task)
        self.assertEqual(decision["next_at"], self.now - 100 + 86400)
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM usage").fetchone()[0], 200)

    def test_exact_proposal_requires_all_parts_delivered_and_cancel_stops_remaining_parts(self):
        text = "Please send the test reply"
        self.store.receive("owner", "proposal-input", text)
        conversation = self.store.claim()
        arguments = {"to": "test@example.test", "subject": "Café", "body": "Approved text " * 20}
        self.assertTrue(self.store.propose(conversation, "gmail.send", arguments, False))
        action = self.store.task(conversation["id"])["result"]["action"]
        self.assertFalse(self.store.approve("owner", action))
        self.submit_all()
        tasks = self.sms()
        self.assertGreater(len(tasks), 1)
        self.assertTrue(all(task["sms_review_action"] == action for task in tasks))
        self.assertIn("Café", self.decode(tasks))
        self.assertFalse(self.store.approve("owner", action))
        for task in tasks[:-1]:
            self.store.delivery("owner", task["id"], "receipt-" + task["id"], "delivered")
        self.assertFalse(self.store.approve("owner", action))
        last = tasks[-1]
        self.store.delivery("owner", last["id"], "receipt-" + last["id"], "delivered")
        self.assertTrue(self.store.approve("owner", action))
        self.assertEqual(self.store.task(action)["args"]["arguments"], arguments)
        self.store.cancel("owner", action)
        next_action = self.store.propose_from_channel(
            "owner", "voice-proposal", "gmail.send", arguments, current=lambda: True
        )
        next_part = self.store.claim()
        self.now += 60
        self.assertTrue(self.store.prepare_sms(next_part)["allowed"])
        self.store.finish(next_part, "submitted")
        self.store.cancel("owner", next_action)
        remaining = [task for task in self.sms() if task["sms_review_action"] == next_action]
        self.assertEqual(remaining[0]["state"], "submitted")
        self.assertTrue(all(task["state"] == "cancelled" for task in remaining[1:]))
        self.assertFalse(self.store.approve("owner", next_action))

    def test_link_welcome_and_long_worker_reply_use_the_same_splitter(self):
        self.store.set_provisioned("owner", verified=True)
        code = self.store.begin_link("owner")
        self.assertEqual(self.store.receive("owner", "link", code), "link-proved")
        welcome = self.sms()
        self.assertIn("I'm Vance", self.decode(welcome))
        self.assertTrue(all(len(task["args"]["body"]) <= 129 for task in welcome))
        self.submit_all()
        self.store.receive("owner", "long-reply", "Describe the result")
        task = self.store.claim()
        reply = "Result: " + "long value " * 200
        self.store.finish(task, "verified", reply=reply)
        parts = self.sms()[len(welcome) :]
        self.assertEqual(self.decode(parts), reply)
        self.assertEqual(len(parts), len(bandwidth_sms_parts(reply)))

    def test_policy_is_rechecked_for_each_part(self):
        self.store.enqueue("owner", "sms", {"body": "A" * 300}, "policy")
        first = self.store.claim()
        self.assertTrue(self.store.prepare_sms(first)["allowed"])
        self.store.finish(first, "submitted")
        second = self.store.claim()
        self.store.set_preferences("owner", {"preferred_channels": ["voice"]})
        decision = self.store.prepare_sms(second)
        self.assertFalse(decision["allowed"])
        self.assertEqual(decision["reason"], "channel-not-preferred")

    def test_existing_schema_migrates_to_twilio_without_changing_its_output(self):
        old_path = self.path.parent / "old.sqlite3"
        with closing(sqlite3.connect(old_path)) as db, db:
            db.executescript(SCHEMA)
            db.execute(
                "INSERT INTO accounts(id,owner,number,provider_account,timezone,preferences,created) "
                "VALUES('old','+13125550103','+13125550104',?,'America/Chicago',?,?)",
                ("AC" + "a" * 32, '{"timezone":"America/Chicago"}', self.now),
            )
        migrated = Store(old_path, clock=lambda: self.now)
        self.assertEqual(migrated.account("old")["sms_provider"], "twilio")
        body = "Café " * 100
        task = migrated.enqueue("old", "sms", {"body": body}, "original")
        self.assertEqual(migrated.task(task)["args"]["body"], body)
        self.assertIsNone(migrated.task(task)["sms_previous"])


if __name__ == "__main__":
    unittest.main()
