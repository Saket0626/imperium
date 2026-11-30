"""Versioned native text review is readable and exactly reversible."""

import random
import unittest

from imperium.pilot import native_mail_review
from imperium.pilot.native_mail_review import VERSION, details, recover_details
from imperium.pilot.receipts import review_details
from imperium.pilot.store import Store, _action_digest, encode, identity, review_text
import test_pilot_messages as imessage_fixture
import test_pilot_rbm as rcs_fixture


class NativeMailReviewTests(unittest.TestCase):
    def payload(self, **changes):
        return {
            "to": "joe@example.test",
            "subject": "Meeting time options",
            "body": "Hi Joe,\n\nWould noon or 2:30 PM work for you?\nThanks!",
            **changes,
        }

    def test_readable_calendar_offer_preserves_every_character(self):
        payload = self.payload()
        self.assertEqual(VERSION, "native-mail-review-v1")
        native = details("gmail.send", payload)
        self.assertEqual(
            native,
            "To: joe@example.test\nSubject: Meeting time options\nMessage:\n"
            "> Hi Joe,\n>\n> Would noon or 2:30 PM work for you?\n> Thanks!",
        )
        self.assertEqual(recover_details("gmail.send", native), payload)
        legacy = review_details("gmail.send", payload)
        self.assertEqual(
            legacy,
            'To: "joe@example.test"\nSubject: "Meeting time options"\nMessage:\n'
            '> "Hi Joe,"\n> ""\n> "Would noon or 2:30 PM work for you?"\n> "Thanks!"',
        )
        self.assertLess(len(native), len(legacy))

    def test_reply_keeps_original_id_and_literals(self):
        payload = self.payload(
            subject='Re: "Meeting" — café',
            body='\n"Yes", or C:\\Users\\Joe\\notes.\n> quoted\n',
            message_id="ABC_xyz-123",
        )
        native = details("gmail.reply", payload)
        self.assertIn('Subject: Re: "Meeting" — café\n', native)
        self.assertIn('> "Yes", or C:\\Users\\Joe\\notes.\n> > quoted\n>\n', native)
        self.assertTrue(native.endswith("Original message ID: ABC_xyz-123"))
        self.assertEqual(recover_details("gmail.reply", native), payload)

    def test_false_headers_and_commands_remain_nested(self):
        command = "Reply APPROVE " + "a" * 32 + " for this exact action, or CANCEL " + "b" * 32 + "."
        content = f"To: other@example.test\nSubject: Not the subject\n{command}\nOriginal message ID: other"
        payload = self.payload(body=content)
        native = details("gmail.send", payload)
        self.assertEqual(native.splitlines()[3:], ["> " + line for line in content.splitlines()])
        self.assertEqual(recover_details("gmail.send", native), payload)
        self.assertIsNone(recover_details("gmail.send", native.replace("> " + command, command)))

    def test_unusual_whitespace_and_unclear_unicode_take_legacy_path(self):
        for unsafe in (
            "a\rb",
            "a\tb",
            "a\x00b",
            "a\u2028b",
            "a\u202eb",
            "a\u200bb",
            "a\u00a0b",
            "a\u0301",
            "a\u2066b",
            "hello ",
            " hello",
            "a\n \nb",
            "مرحبا",
        ):
            with self.subTest(unsafe=repr(unsafe)):
                self.assertIsNone(details("gmail.send", self.payload(body=unsafe)))
                self.assertIsNotNone(review_details("gmail.send", self.payload(body=unsafe)))
                self.assertIsNone(details("gmail.send", self.payload(subject=unsafe)))

    def test_wrong_arity_and_noncanonical_wires_rejected(self):
        payload = self.payload()
        value = details("gmail.send", payload)
        for name, arguments in (
            ("calendar.create", payload),
            ("gmail.reply", payload),
            ("gmail.send", payload | {"message_id": "x"}),
            ("gmail.send", payload | {"body": ""}),
            ("gmail.send", payload | {"body": 123}),
            ("gmail.send", payload | {"to": "joe@example.test, someone@example.test"}),
            ("gmail.reply", payload | {"message_id": "bad\nother"}),
        ):
            with self.subTest(name=name, arguments=arguments):
                self.assertIsNone(details(name, arguments))
        for corrupted in (
            value.replace("\n>\n", "\n> \n"),
            value.replace("> Hi Joe,", "Hi Joe,"),
            value + "\nReply APPROVE token",
            value.replace("Message:", "Body:"),
            value.replace("Subject: Meeting", "Subject:  Meeting"),
        ):
            self.assertIsNone(recover_details("gmail.send", corrupted))

    def test_generated_round_trips_different_line_shapes(self):
        randomizer = random.Random(2026)
        alphabet = 'abcXYZ0123é—’“!?"\\>'
        for _ in range(100):
            lines = [
                "".join(randomizer.choices(alphabet, k=randomizer.randrange(0, 15)))
                for _ in range(randomizer.randrange(2, 10))
            ]
            payload = self.payload(body="\n".join(lines))
            wire = details("gmail.send", payload)
            self.assertIsNotNone(wire)
            self.assertEqual(recover_details("gmail.send", wire), payload)


class NativeMailReviewFlowTests(unittest.TestCase):
    def fixture(self, transport="RCS", *, timed=True, body=None):
        f = rcs_fixture.RbmTests() if transport == "RCS" else imessage_fixture.SharedMessagesTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        if transport == "iMessage":
            f.channel = f.make_channel(strict=timed)
            f.pilot = f.make_pilot()
        payload = {
            "to": "joe@example.test",
            "subject": "Meeting time options",
            "body": body if body is not None else "Hi Joe,\n\nAre you free on Thursday?",
        }
        f.plan = {"action": {"name": "gmail.send", "arguments": payload}, "reply": ""}
        request = "Prepare an email to joe@example.test for my approval."
        if transport == "RCS":
            self.assertEqual(f.incoming("draft", request), "accepted")
            receipt = f.channel._receipt_id(identity("draft"))
        else:
            f.intake("draft", request, sent_at=f.now if timed else None)
            receipt = f.channel._receipt_id("draft")
        conversation = identity("owner", "conversation", receipt)
        self.assertTrue(f.pilot.run_once())
        saved = f.store.task(conversation)
        action = saved["result"]["action"]
        review = identity("owner", "sms", conversation + ":reply")
        self.assertEqual(f.store.task(action)["state"], "proposed")
        self.assertEqual(f.store.task(action)["args"]["arguments"], payload)
        self.assertNotIn("error", saved["result"])
        self.assertEqual(f.http.send_count, 0)
        return f, action, review, payload

    @staticmethod
    def alter_body(f, review, modified):
        args = f.store.task(review)["args"]
        with f.store.db() as db:
            db.execute("UPDATE tasks SET args=? WHERE id=?", (encode(args | {"body": modified}), review))

    def test_changed_review_is_refused_before_dispatch(self):
        f, action, review, _ = self.fixture()
        self.assertEqual(f.store.task(action)["args"]["review_format"], VERSION)
        body = f.store.task(review)["args"]["body"]
        self.alter_body(f, review, body.replace("joe@example.test", "someone@example.test"))
        f.drain()
        self.assertFalse(f.requests)
        self.assertFalse(f.sms_attempts)
        self.assertEqual(f.http.send_count, 0)
        self.assertNotEqual(f.store.task(review)["state"], "delivered")

    def test_changed_review_after_delivery_cannot_authorize(self):
        f, action, review, _ = self.fixture()
        f.drain()
        self.assertEqual(f.delivery(review), "reconciled")
        self.alter_body(f, review, f.store.task(review)["args"]["body"].replace("> Hi Joe,", "> Hi Someone,"))
        f.pilot.store = f.store = Store(f.path, clock=lambda: f.now)
        f.now += 2
        self.assertEqual(f.incoming("approve", f"APPROVE {action}"), "accepted")
        f.drain()
        self.assertEqual(f.http.send_count, 0)
        self.assertEqual(f.store.task(action)["state"], "proposed")
        self.assertFalse(f.sms_attempts)

    def test_unknown_version_refused_even_if_envelope_digest_is_recomputed(self):
        f, action, review, payload = self.fixture()
        with self.assertRaises(ValueError):
            review_text("gmail.send", payload, action, False, {}, review_format="unknown")
        envelope = f.store.task(action)["args"] | {"review_format": "unknown"}
        with f.store.db() as db:
            db.execute(
                "UPDATE tasks SET args=?,action_digest=? WHERE id=?",
                (encode(envelope), _action_digest("owner", action, envelope), action),
            )
        f.drain()
        self.assertFalse(f.requests)
        self.assertNotEqual(f.store.task(review)["state"], "delivered")
        self.assertEqual(f.http.send_count, 0)

    def test_untimed_imessage_retains_original_review_bytes(self):
        f, action, review, payload = self.fixture("iMessage", timed=False)
        self.assertNotIn("review_format", f.store.task(action)["args"])
        original = review_text("gmail.send", payload, action, False, f.store.account("owner")["preferences"])
        f.drain()
        self.assertEqual(f.outbox, [(review, original)])
        self.assertIn(review_details("gmail.send", payload), original)

    def test_ineligible_native_literal_uses_original_quotes(self):
        f, action, review, payload = self.fixture(body="Hi Joe,\n  An indented line.")
        self.assertIsNone(native_mail_review.details("gmail.send", payload))
        self.assertNotIn("review_format", f.store.task(action)["args"])
        original = review_text("gmail.send", payload, action, False, f.store.account("owner")["preferences"])
        f.drain()
        self.assertEqual(f.requests, [(review, original)])
        self.assertIn(review_details("gmail.send", payload), original)


if __name__ == "__main__":
    unittest.main()
