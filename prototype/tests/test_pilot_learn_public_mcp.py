import unittest
import sys
from pathlib import Path
from unittest.mock import patch
from imperium.pilot import learn_public_provider as learn

ROOT = Path.cwd()
SDK = ROOT / ".vance/microsoft-learn-mcp-20261201-pinned-query"
QUERY = "How does .NET garbage collection work?"


def command(root, target):
    return [
        sys.executable,
        "-I",
        "-B",
        str(ROOT / "ops/learn_public_mcp_fixture_child.py"),
        str(root),
        str(target),
    ]


class LearnMcpTests(unittest.TestCase):
    @unittest.skipUnless(learn.sdk_available(SDK), "pinned isolated wheels not available")
    def test_actual_sdk_fixture_child(self):
        with patch.object(learn, "_worker_command", command):
            result = learn._worker_search(SDK, QUERY, lambda: True)
        self.assertEqual(
            result,
            [
                {
                    "title": "Synthetic <i>documentation</i>",
                    "url": "https://learn.microsoft.com/dotnet/standard/garbage-collection/fundamentals#generations",
                }
            ],
        )

    def test_bounded_exact_public_query(self):
        self.assertEqual(learn.canonical_arguments(learn.SEARCH, {"query": QUERY}), {"query": QUERY})
        for invalid in [
            "http://example.com",
            "My password is hello",
            "ask sam@example.com",
            "a" * 241,
            "abc",
        ]:
            with self.assertRaises(learn.ProviderError):
                learn.canonical_query(invalid)

    def test_user_review_one_use_and_ephemeral(self):
        profile = learn.admit("a" * 32, 1, 7, {"query": QUERY}, public_learn_reviewed=True, now=100)
        gate = learn.LearnRateGate(monotonic=lambda: 100)
        connector = learn.LearnPublicConnector(
            profile, SDK, gate, clock=lambda: 1000000, monotonic=lambda: 100
        )
        source = [{"title": "<b>literal</b>", "url": "https://learn.microsoft.com/dotnet/fundamentals"}]
        with patch.object(learn, "_worker_search", return_value=source) as search:
            result = connector.execute(learn.SEARCH, {"query": QUERY}, "b" * 32, lambda: True)
            self.assertEqual(
                learn.transient_display(learn.SEARCH, {"query": QUERY}, result, now=1000001)["sources"],
                source,
            )
            self.assertNotIn(QUERY, str(learn.durable_audit_receipt(learn.SEARCH, {"query": QUERY}, result)))
            self.assertIsNone(learn.transient_display(learn.SEARCH, {"query": QUERY}, result, now=1000200))
            with self.assertRaises(learn.ProviderError):
                connector.execute(learn.SEARCH, {"query": QUERY}, "b" * 32, lambda: True)
        search.assert_called_once()
