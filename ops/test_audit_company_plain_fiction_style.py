"""Exact single-quoted fictional line audit fixtures."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import audit_company_plain_fiction_style as audit


class FictionStyleAuditTests(unittest.TestCase):
    def test_single_quotes_are_literal_only(self):
        self.assertTrue(
            audit.single_quote_literal(
                "'I didn't come here to forget home—I came to remember it in every star I passed.'"
            )
        )
        self.assertTrue(
            audit.single_quote_literal(
                "‘I didn’t come here to forget where I came from — I came to remember it. Every star, every shadow, every quiet moment with my mother on the porch. That’s what keeps me going.’"
            )
        )
        for text in (
            "I remember home.",
            "'I remember home.' We can send it.",
            "'I remember home.\nI will stay here.'",
            "'I sent the message and remembered home.'",
            "'I remember home' 'A second quotation.'",
        ):
            self.assertFalse(audit.single_quote_literal(text), text)

    def test_changed_source_not_audited(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "changed.json"
            path.write_text("{}", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                audit.audit(path)


if __name__ == "__main__":
    unittest.main()
