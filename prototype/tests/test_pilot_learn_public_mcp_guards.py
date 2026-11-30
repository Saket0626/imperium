"""Focused guards for the admitted public docs lane (no live provider)."""

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from imperium.pilot import learn_public_mcp_worker as worker, learn_public_provider as learn
from imperium.pilot.studio_learn_public import PREVIEW, CONFIRM, PublicLearnPanel
from imperium.pilot.studio_public_research_intent import prepare
from test_pilot_learn_public_mcp import SDK, QUERY, command


class LearnPublicGuards(unittest.TestCase):
    def test_exact_schema_drift_and_no_arbitrary_tool(self):
        schema = {"type": "object", "properties": {"query": {"type": "string"}}}

        def manifest(name=worker.ALLOWED_NAME, value=schema, read=True):
            tool = SimpleNamespace(
                name=name,
                inputSchema=value,
                model_dump=lambda **_: {"annotations": {"readOnlyHint": read, "destructiveHint": False}},
            )
            return SimpleNamespace(nextCursor=None, tools=[tool])

        with patch.object(worker, "OBSERVED_SCHEMA", worker.digest(schema)):
            self.assertTrue(worker.manifest_admitted(manifest()))
            self.assertFalse(worker.manifest_admitted(manifest(value={**schema, "description": "drift"})))
            self.assertFalse(worker.manifest_admitted(manifest("microsoft_code_sample_search")))
            self.assertFalse(worker.manifest_admitted(manifest(read=False)))
        self.assertFalse(worker.manifest_admitted(manifest()))

    def test_composer_only_exact_public_review(self):
        args = {"query": QUERY}
        text = f'Search Microsoft Learn public docs for "{QUERY}"'
        self.assertEqual(prepare(text, available={"learn-docs": True})["args"], args)
        self.assertEqual(prepare(text, available={})["status"], "unavailable")
        self.assertEqual(prepare(text + " and send it", available={"learn-docs": True})["status"], "invalid")
        self.assertIsNone(prepare("How do I write a C# class?", available={"learn-docs": True}))

    def test_changed_query_and_revoked_review_never_start_worker(self):
        active = True
        panel = PublicLearnPanel(
            "a" * 32,
            SDK,
            learn.LearnRateGate(monotonic=lambda: 100),
            lambda scope, gen: active and (scope, gen) == (2, 7),
            lambda *_: None,
            clock=lambda: 1000000,
            monotonic=lambda: 100,
        )
        self.addCleanup(panel.close)

        def preview():
            return panel.preview(
                {"type": PREVIEW, "request": "b" * 24, "scope": 2, "generation": 7, "args": {"query": QUERY}}
            )

        def confirm(r, args):
            return {
                "type": CONFIRM,
                "request": "c" * 24,
                "scope": 2,
                "generation": 7,
                "preview_request": r["request"],
                "review_id": r["review"]["review_id"],
                "review_digest": r["review"]["review_digest"],
                "args": args,
                "public_learn_reviewed": True,
            }

        with patch.object(learn, "_worker_search") as search:
            p = preview()
            self.assertEqual(
                panel.confirm(confirm(p, {"query": "What are C# classes?"}))["status"], "unavailable"
            )
            p = preview()
            active = False
            self.assertEqual(panel.confirm(confirm(p, {"query": QUERY}))["status"], "unavailable")
        search.assert_not_called()

    def test_revocation_during_sdk_child_reaps_without_result(self):
        if not learn.sdk_available(SDK):
            self.skipTest("pinned isolated wheels not available")
        active = threading.Event()
        active.set()

        def launch(root, target):
            # Race-free: revoke after we have selected the controlled owned child.
            timer = threading.Timer(0.08, active.clear)
            timer.start()
            self.addCleanup(timer.cancel)
            return command(root, target)

        with patch.object(learn, "_worker_command", side_effect=launch) as mock:
            with self.assertRaises(learn.ProviderError) as error:
                learn._worker_search(SDK, QUERY, active.is_set)
            self.assertEqual(error.exception.code, "permission-revoked")
            mock.assert_called_once()

    def test_only_literal_bounded_official_source_projection(self):
        for source in (
            "https://learn.microsoft.com.evil.invalid/x",
            "https://learn.microsoft.com@evil.invalid/x",
            "https://learn.microsoft.com/x y",
            "http://learn.microsoft.com/x",
        ):
            with self.assertRaises(learn.ProviderError):
                learn.validated_sources([{"title": "literal", "url": source}])
        with self.assertRaises(learn.ProviderError):
            learn.validated_sources(
                [{"title": "literal", "url": "https://learn.microsoft.com/x", "raw": "no"}]
            )

    def test_shared_cooldown_and_access_block(self):
        now = 100
        gate = learn.LearnRateGate(monotonic=lambda: now)
        gate.reserve()
        gate.release()
        with self.assertRaises(learn.ProviderError):
            gate.reserve()
        now = 161
        gate.reserve()
        gate.blocked()
        gate.release()
        now = 500
        with self.assertRaises(learn.ProviderError):
            gate.reserve()
