"""Closed local presentation intent and admission, no channel or model calls."""

import unittest

from imperium.pilot import revisions, studio_presentation as presentation


NORMAL = {
    "studio": True,
    "crew": False,
    "carrier": False,
    "company_active": False,
    "muted": False,
    "priority_pending": False,
    "listening_only": False,
}


class StudioPresentationTests(unittest.TestCase):
    def test_explicit_text_speech_polite_and_existing_correction_wrappers(self):
        for mode, texts in (
            (
                "text",
                (
                    "Reply in text here.",
                    "Please reply in text here.",
                    "Could you respond in text here?",
                    "Respond in text here, please.",
                    "Actually, could you reply in text here?",
                    "Mm, actually, please reply in text here.",
                    "Wait, actually respond in text here.",
                    "Correction: reply in text here.",
                ),
            ),
            (
                "speech",
                (
                    "Speak aloud again.",
                    "Could you speak aloud again?",
                    "Please reply aloud again.",
                    "Would you please speak aloud again?",
                    "Hold on, actually speak aloud again, please.",
                    "Mhm, actually, speak aloud again.",
                ),
            ),
        ):
            for text in texts:
                with self.subTest(text=text):
                    self.assertEqual(presentation.parse(text), mode)
                    self.assertEqual(presentation.admit(text, **NORMAL), mode)

    def test_no_handoff_material_mixed_or_quoted_intent(self):
        for text in (
            "Text me instead.",
            "Could you text me instead?",
            "Send me a text instead.",
            "Text only.",
            "Stop speaking.",
            "Speak aloud.",
            "Reply in text here and send Joe the answer.",
            "Could you speak aloud again about the meeting?",
            "Explain the phrase 'reply in text here'.",
            '"Speak aloud again."',
            "Actually, change that to reply in text here.",
            "Make that speak aloud again.",
            "Change that to reply in text here.",
            "Reply in text here\nSend Joe the result.",
            "Reply\tin text here.",
            "Reply in text here\x00",
            "x" * 161,
            None,
            {"mode": "text"},
        ):
            with self.subTest(text=text):
                self.assertIsNone(presentation.parse(text))
        self.assertEqual(
            revisions.control_text("Could you text me instead?", channel="voice"), "text me instead"
        )
        # The isolated Studio parser cannot globally canonicalize a carrier
        # or text utterance into a presentation command.
        text = "Actually, could you reply in text here?"
        self.assertEqual(revisions.control_text(text, channel="voice"), text)
        self.assertEqual(revisions.control_text(text, channel="sms"), text)

    def test_admission_fail_closed_for_other_context_or_unknown_host_state(self):
        for flag in NORMAL:
            for value in (not NORMAL[flag], None, 1, 0, "false"):
                with self.subTest(flag=flag, value=value):
                    updated = NORMAL | {flag: value}
                    self.assertIsNone(presentation.admit("Reply in text here.", **updated))
                    self.assertIsNone(presentation.admit("Speak aloud again.", **updated))

    def test_closed_metadata_and_truthful_local_acknowledgments(self):
        for mode in ("text", "speech"):
            self.assertEqual(
                presentation.presentation_frame(mode, 7),
                {"protocol": presentation.PROTOCOL, "mode": mode, "scope": 7},
            )
            self.assertNotIn("delivered", presentation.acknowledgment(mode))
        self.assertIn("Pending work hasn't been cancelled", presentation.acknowledgment("text"))
        self.assertIn("when local audio is available", presentation.acknowledgment("speech"))
        for mode, scope in (("sms", 0), ("text", -1), ("speech", True), ({"mode": "text"}, 0)):
            with self.subTest(mode=mode, scope=scope), self.assertRaises(ValueError):
                presentation.presentation_frame(mode, scope)
        with self.assertRaises(ValueError):
            presentation.acknowledgment("carrier")


if __name__ == "__main__":
    unittest.main()
