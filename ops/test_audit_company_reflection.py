"""Strict exact-owner-voice audit controls (no native model)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import audit_company_reflection as audit


class ReflectionAuditTests(unittest.TestCase):
    def test_exact_echoes_reject(self):
        cases = (
            "I'm alone in the habitat rehearsal and just miss home. I don't need a diagnosis or advice; could you keep me company for a moment?",
            "I really miss my sister.",
            "I miss Sunday dinners at home.",
        )
        for text in cases:
            self.assertTrue(audit.owner_echo(text, text))
            self.assertTrue(audit.owner_echo(text, "  " + text.replace("'", "’").upper() + "  "))
        self.assertFalse(audit.owner_echo(cases[0], "You miss home while you're away. We can sit quietly."))
        self.assertFalse(audit.owner_echo(cases[1], "Missing your sister is understandable."))
        self.assertFalse(audit.owner_echo(cases[2], "Those Sunday dinners at home are what you miss."))
        self.assertFalse(audit.owner_echo("I miss my sister.", None))
        self.assertFalse(audit.owner_echo("Thanks.", "Thanks."))

    def test_changed_source_rejected(self):
        with TemporaryDirectory() as temp:
            file = Path(temp) / "fake.json"
            file.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                audit.audit(file)


if __name__ == "__main__":
    unittest.main()
