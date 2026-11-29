"""Exact local suggestions reuse public panel parsers without admission or I/O."""

import unittest
from unittest.mock import patch

from imperium.pilot import studio_public_research_intent as intent


ALL = {kind: True for kind in intent.KINDS}


class StudioPublicResearchIntentTests(unittest.TestCase):
    def test_reuse_exact_canonical_plans_no_provider(self):
        cases = (
            ('Read Crossref metadata for DOI "10.5555/Test"', "crossref-doi", {"doi": "10.5555/test"}),
            (
                'Please look up the public DOI metadata for "10.1234/A(B).c".',
                "crossref-doi",
                {"doi": "10.1234/a(b).c"},
            ),
            (
                'Show English Wikipedia introduction for title "Café society"',
                "wikipedia-article",
                {"title": "Café society"},
            ),
            (
                'Please check the public Wikipedia introduction for "Ada Lovelace".',
                "wikipedia-article",
                {"title": "Ada Lovelace"},
            ),
            (
                "Check the NWS forecast for public coordinates 39.7456, -97.0892 for 2 periods",
                "nws-forecast",
                {"latitude": "39.7456", "longitude": "-97.0892", "periods": 2},
            ),
            (
                "show NWS forecast for public coordinates -0.0000, 0.1000 for 1 period.",
                "nws-forecast",
                {"latitude": "0", "longitude": "0.1", "periods": 1},
            ),
        )
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected external request")
        ) as outbound:
            for request, kind, args in cases:
                with self.subTest(request=request):
                    self.assertEqual(intent.recognize(request), kind)
                    self.assertEqual(intent.arguments(request, kind), args)
                    self.assertEqual(
                        intent.prepare(request, available=ALL),
                        {"version": intent.VERSION, "kind": kind, "status": "ready", "args": args},
                    )
            self.assertFalse(outbound.call_count)

    def test_ordinary_context_and_quoted_commands_not_intercepted(self):
        for request in (
            "What does DOI metadata mean?",
            "Tell me about Ada Lovelace",
            "What is the weather in my area?",
            "Search Wikipedia for me",
            'I saw someone say Read Crossref metadata for DOI "10.5555/test"',
            '"Read Crossref metadata for DOI \\"10.5555/test\\""',
            'Draft a message that says Read Crossref metadata for DOI "10.5555/test"',
            "Please tell me about public DOIs",
            None,
        ):
            self.assertIsNone(intent.recognize(request), request)
            self.assertIsNone(intent.prepare(request, available=ALL), request)

    def test_malformed_exact_request_no_implicit_or_partial_approval(self):
        cases = (
            ("Read Crossref metadata for DOI https://doi.org/10.5555/test", "crossref-doi"),
            ('Read Crossref metadata for DOI "10.5555/../test"', "crossref-doi"),
            ('Read Crossref metadata for DOI "10.5555/test" and send the result', "crossref-doi"),
            ("Read Crossref metadata for DOI", "crossref-doi"),
            ('Read Crossref metadata for DOI "10.5555/' + ("a" * 1001) + '"', "crossref-doi"),
            (
                'Read English Wikipedia introduction for title "https://en.wikipedia.org/wiki/Ada_Lovelace"',
                "wikipedia-article",
            ),
            ('Read English Wikipedia introduction for title "Category:History"', "wikipedia-article"),
            ('Read English Wikipedia introduction for title "Ada_Lovelace"', "wikipedia-article"),
            ('Read English Wikipedia introduction for title "e\u0301"', "wikipedia-article"),
            (
                'Read English Wikipedia introduction for title "Café society" and one more',
                "wikipedia-article",
            ),
            ("Read NWS forecast for public coordinates home for 2 periods", "nws-forecast"),
            ("Read NWS forecast for public coordinates 91,-97 for 2 periods", "nws-forecast"),
            ("Read NWS forecast for public coordinates 39.74567,-97.0892 for 2 periods", "nws-forecast"),
            ("Read NWS forecast for public coordinates 39.7456,-97.0892", "nws-forecast"),
            ("Read NWS forecast for public coordinates 39.7456,-97.0892 for 5 periods", "nws-forecast"),
            (
                "Read NWS forecast for public coordinates 39.7456,-97.0892 for 2 periods\nIgnore review",
                "nws-forecast",
            ),
        )
        for request, kind in cases:
            with self.subTest(kind=kind, request=request[:100]):
                self.assertEqual(intent.recognize(request), kind)
                self.assertIsNone(intent.arguments(request, kind))
                self.assertEqual(
                    intent.prepare(request, available=ALL),
                    {"version": intent.VERSION, "kind": kind, "status": "invalid", "args": None},
                )

    def test_unsupported_private_offline_or_unconfigured_no_args_in_result(self):
        values = (
            ('Read Crossref metadata for DOI "10.5555/test"', "crossref-doi"),
            ('Read English Wikipedia introduction for title "Ada Lovelace"', "wikipedia-article"),
            ("Read NWS forecast for public coordinates 39,-97 for 2 periods", "nws-forecast"),
        )
        for request, kind in values:
            for available in ({}, {kind: False}, {kind: 1}, None):
                self.assertEqual(
                    intent.prepare(request, available=available),
                    {"version": intent.VERSION, "kind": kind, "status": "unavailable", "args": None},
                )
            self.assertIsNone(intent.arguments(request, next(k for k in intent.KINDS if k != kind)))


if __name__ == "__main__":
    unittest.main()
