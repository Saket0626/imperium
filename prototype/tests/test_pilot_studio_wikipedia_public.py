"""Exact one-use session review and late-result retirement, loopback HTTP only."""

import json
import threading
import unittest

from imperium.pilot.studio_wikipedia_public import PREVIEW, CONFIRM, RESULT, RETIRE, PublicArticlePanel
from imperium.pilot.transient_read import audit_receipt_matches
import test_pilot_wikipedia_public_provider as fixture


class StudioWikipediaPublicTests(unittest.TestCase):
    def setUp(self):
        self.h = fixture.WikipediaPublicTests()
        self.h.setUp()
        self.scope, self.generation, self.active = 2, 7, True
        self.frames = []
        self.done = threading.Event()
        self.panel = PublicArticlePanel(
            "a" * 32,
            fixture.UA,
            self.h.gate,
            lambda scope, generation: self.active and (scope, generation) == (self.scope, self.generation),
            self.publish,
            clock=lambda: self.h.now,
            monotonic=lambda: self.h.mono,
        )
        self.addCleanup(self.panel.close)

    def publish(self, panel, review, frame, audit):
        # Stand-in for the host's serialized scope/retire publication check.
        if panel.current(review):
            self.frames.append((frame, audit))
        self.done.set()

    def preview(self, args=None, request="b" * 24):
        return self.panel.preview(
            {
                "type": PREVIEW,
                "request": request,
                "scope": self.scope,
                "generation": self.generation,
                "args": dict(fixture.ARGS if args is None else args),
            }
        )

    def confirm_frame(self, preview, **overrides):
        return {
            "type": CONFIRM,
            "request": "c" * 24,
            "scope": preview["scope"],
            "generation": preview["generation"],
            "preview_request": preview["request"],
            "review_id": preview["review"]["review_id"],
            "review_digest": preview["review"]["review_digest"],
            "args": dict(preview["review"]["args"]),
            "public_title_reviewed": True,
            **overrides,
        }

    def test_exact_preview_confirm_ephemeral_literal_and_generic_audit(self):
        with self.h.server(self.h.response()) as calls:
            pre = self.preview()
            self.assertEqual(pre["review"]["args"], fixture.ARGS)
            self.assertTrue(self.panel.poll())
            self.assertFalse(calls)
            frame = self.confirm_frame(pre)
            self.assertIsNone(self.panel.confirm(frame))
            self.assertTrue(self.done.wait(3))
            result, audit = self.frames[0]
            self.assertEqual(
                set(result),
                {
                    "type",
                    "request",
                    "scope",
                    "generation",
                    "review_id",
                    "review_digest",
                    "status",
                    "view",
                    "display_ms",
                },
            )
            self.assertEqual(
                (result["type"], result["status"], result["request"]), (RESULT, "verified", frame["request"])
            )
            self.assertEqual(result["review_digest"], frame["review_digest"])
            self.assertEqual(result["view"]["title"], fixture.ARGS["title"])
            self.assertEqual(result["view"]["record"]["intro"], self.h.page["extract"])
            self.assertTrue(0 < result["display_ms"] <= 60000)
            self.assertTrue(audit_receipt_matches(audit, "wikipedia-public", "wikipedia.article.get"))
            for literal in (
                fixture.ARGS["title"],
                self.h.page["extract"],
                frame["review_id"],
                frame["review_digest"],
            ):
                self.assertNotIn(literal, json.dumps(audit))
            self.assertEqual(self.panel.confirm(frame)["status"], "unavailable")
            self.assertEqual(len(calls), 1)
            self.assertTrue(self.panel.close(timeout=3))
            self.assertFalse(self.panel.poll())

    def test_wrong_digest_material_context_and_review_replacement_no_get(self):
        with self.h.server(self.h.response()) as calls:
            pre = self.preview()
            self.assertIsNone(self.panel.confirm(self.confirm_frame(pre, public_title_reviewed=False)))
            self.assertEqual(
                self.panel.confirm(self.confirm_frame(pre, review_digest="d" * 64))["status"], "unavailable"
            )
            self.assertEqual(self.panel.confirm(self.confirm_frame(pre))["status"], "unavailable")
            pre = self.preview()
            self.assertEqual(
                self.panel.confirm(self.confirm_frame(pre, args={"title": "Other"}))["status"], "unavailable"
            )
            self.assertFalse(self.panel.poll())
            self.assertIsNone(self.preview({"title": "https://en.wikipedia.org/wiki/Earth"})["review"])
            pre = self.preview()
            newer = self.preview(request="d" * 24)
            self.assertEqual(self.panel.confirm(self.confirm_frame(pre))["status"], "unavailable")
            self.assertEqual(
                self.panel.confirm(self.confirm_frame(newer, generation=8))["status"], "unavailable"
            )
            self.generation = 8
            self.assertFalse(self.panel.poll())
            self.assertEqual(self.panel.confirm(self.confirm_frame(newer))["status"], "unavailable")
            self.active = False
            self.assertIsNone(self.preview()["review"])
            self.assertFalse(calls)
            self.assertFalse(self.frames)

    def test_retire_inflight_wrong_nonce_no_effect_correct_nonce_drops_late(self):
        entered, release = threading.Event(), threading.Event()

        def pause():
            entered.set()
            release.wait(3)

        with self.h.server(self.h.response(), callback=pause) as calls:
            pre = self.preview()
            self.assertIsNone(self.panel.confirm(self.confirm_frame(pre)))
            try:
                self.assertTrue(entered.wait(2))
                self.assertIsNone(self.preview(request="e" * 24)["review"])
                self.panel.retire({"type": RETIRE, "scope": 2, "generation": 7, "preview_request": "d" * 24})
                self.assertTrue(self.panel.poll())
                self.panel.retire(
                    {"type": RETIRE, "scope": 2, "generation": 7, "preview_request": pre["request"]}
                )
                self.assertFalse(self.panel.poll())
            finally:
                release.set()
            self.assertTrue(self.panel.close(timeout=3))
            self.assertEqual(len(calls), 1)
        self.assertFalse(self.frames)

    def test_expiry_and_explicit_provider_statuses_no_retry(self):
        pre = self.preview()
        self.h.mono += 121
        with self.h.server(self.h.response()) as calls:
            self.assertFalse(self.panel.poll())
            self.assertEqual(self.panel.confirm(self.confirm_frame(pre))["status"], "unavailable")
            self.assertFalse(calls)
        cases = (
            (self.h.response({"ns": 0, "title": fixture.ARGS["title"], "missing": True}), 200, "not-found"),
            (self.h.response(self.h.page | {"redirect": True}), 200, "redirect"),
            (self.h.response(self.h.page | {"pageprops": {"disambiguation": ""}}), 200, "disambiguation"),
            ({}, 429, "throttled"),
        )
        for raw, code, status in cases:
            self.h.mono += 11
            with self.subTest(status=status), self.h.server(raw, status=code) as calls:
                pre = self.preview()
                self.assertIsNone(self.panel.confirm(self.confirm_frame(pre)))
                self.assertTrue(self.done.wait(3))
                result, audit = self.frames[-1]
                self.assertEqual(
                    (result["status"], result["view"], result["display_ms"], audit), (status, None, 0, None)
                )
                self.assertEqual(len(calls), 1)
                self.panel._worker.join(3)
                self.done.clear()
        self.assertTrue(self.panel.close(timeout=3))


if __name__ == "__main__":
    unittest.main()
