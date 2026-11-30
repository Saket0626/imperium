"""One-use public ISBN proof, disposable same-host HTTP, no live requests."""

import json
import threading
import unittest

from imperium.pilot.studio_openlibrary_public import PREVIEW, CONFIRM, RESULT, RETIRE, PublicIsbnPanel
from imperium.pilot.transient_read import audit_receipt_matches
import test_pilot_openlibrary_public_provider as fixture


class StudioOpenLibraryPublicTests(unittest.TestCase):
    def setUp(self):
        self.h = fixture.OpenLibraryPublicTests()
        self.h.setUp()
        self.scope, self.generation, self.active = 2, 7, True
        self.frames = []
        self.done = threading.Event()
        self.panel = PublicIsbnPanel(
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
            "public_isbn_reviewed": True,
            **overrides,
        }

    def test_composer_suggestion_exact_and_unavailable_without_ordinary_match(self):
        from imperium.pilot.studio_public_research_intent import prepare, VERSION

        text = 'Please look up the Open Library metadata for ISBN "978-0-14-032872-1".'
        available = {"openlibrary-isbn": True}
        self.assertEqual(
            prepare(text, available=available),
            {"version": VERSION, "kind": "openlibrary-isbn", "status": "ready", "args": fixture.ARGS},
        )
        self.assertEqual(prepare(text, available={})["status"], "unavailable")
        self.assertEqual(
            prepare('Read Open Library metadata for ISBN "9780140328722"', available=available)["status"],
            "invalid",
        )
        self.assertIsNone(prepare("Can you find a good book about statistics?", available=available))
        self.assertIsNone(
            prepare('I was told to read Open Library metadata for ISBN "9780140328721"', available=available)
        )
        self.assertEqual(prepare(text + " and send it", available=available)["status"], "invalid")

    def test_preview_only_exact_confirm_once_and_ephemeral_literal_audit(self):
        h = self.h
        with h.server(h.response()) as calls:
            review = self.preview({"isbn": "978-0-14-032872-1"})
            self.assertEqual(review["review"]["args"], fixture.ARGS)
            self.assertEqual(len(review["review"]["review_digest"]), 64)
            self.assertFalse(calls)
            frame = self.confirm_frame(review)
            self.assertIsNone(self.panel.confirm(frame))
            self.assertTrue(self.done.wait(3))
            self.assertEqual(len(self.frames), 1)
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
            self.assertEqual(result["view"]["record"]["title"], h.item["title"])
            self.assertEqual(result["view"]["isbn"], fixture.ARGS["isbn"])
            self.assertTrue(0 < result["display_ms"] <= 60000)
            self.assertEqual(
                set(audit),
                {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"},
            )
            self.assertTrue(audit_receipt_matches(audit, "openlibrary-public", "openlibrary.isbn.get"))
            for private in (
                fixture.ARGS["isbn"],
                h.item["title"],
                frame["review_id"],
                frame["review_digest"],
            ):
                self.assertNotIn(private, json.dumps(audit))
            self.assertEqual(self.panel.confirm(frame)["status"], "unavailable")
            self.assertEqual(len(calls), 1)
        self.assertTrue(self.panel.close(timeout=3))

    def test_wrong_digest_material_and_context_never_send(self):
        h = self.h
        with h.server(h.response()) as calls:
            pre = self.preview()
            self.assertIsNone(self.panel.confirm(self.confirm_frame(pre, public_isbn_reviewed=False)))
            self.assertEqual(
                self.panel.confirm(self.confirm_frame(pre, review_digest="d" * 64))["status"], "unavailable"
            )
            self.assertEqual(self.panel.confirm(self.confirm_frame(pre))["status"], "unavailable")
            pre = self.preview()
            self.assertEqual(
                self.panel.confirm(self.confirm_frame(pre, args={"isbn": "978-0-14-032872-1"}))["status"],
                "unavailable",
            )
            self.assertEqual(self.panel.confirm(self.confirm_frame(pre))["status"], "unavailable")
            invalid = self.preview({"isbn": "https://openlibrary.org/isbn/9780140328721"})
            self.assertIsNone(invalid["review"])
            pre = self.preview()
            self.assertEqual(
                self.panel.confirm(self.confirm_frame(pre, generation=8))["status"], "unavailable"
            )
            self.generation = 8
            self.assertEqual(self.panel.confirm(self.confirm_frame(pre))["status"], "unavailable")
            self.active = False
            self.assertIsNone(self.preview()["review"])
            self.assertFalse(calls)
            self.assertFalse(self.frames)

    def test_retire_while_get_inflight_drops_late_projection(self):
        h = self.h
        entered, release = threading.Event(), threading.Event()

        def pause():
            entered.set()
            release.wait(3)

        with h.server(h.response(), callback=pause) as calls:
            pre = self.preview()
            self.assertIsNone(self.panel.confirm(self.confirm_frame(pre)))
            try:
                self.assertTrue(entered.wait(2))
                self.panel.retire({"type": RETIRE, "scope": 2, "generation": 7, "preview_request": "d" * 24})
                self.assertIsNotNone(self.panel._review)
                self.panel.retire(
                    {"type": RETIRE, "scope": 2, "generation": 7, "preview_request": pre["request"]}
                )
            finally:
                release.set()
            self.assertTrue(self.panel.close(timeout=3))
            self.assertEqual(len(calls), 1)
        self.assertFalse(self.frames)

    def test_read_statuses_expiry_and_no_auto_retry(self):
        h = self.h
        pre = self.preview()
        h.mono += 121
        with h.server(h.response()) as calls:
            self.assertEqual(self.panel.confirm(self.confirm_frame(pre))["status"], "unavailable")
            self.assertFalse(calls)
        h.mono += 1
        with h.server({}, status=429, headers={"Retry-After": "120"}) as calls:
            pre = self.preview()
            self.assertIsNone(self.panel.confirm(self.confirm_frame(pre)))
            self.assertTrue(self.done.wait(3))
            result, audit = self.frames[-1]
            self.assertEqual(
                (result["status"], result["view"], result["display_ms"], audit), ("throttled", None, 0, None)
            )
            self.assertEqual(len(calls), 1)
        self.panel._worker.join(3)
        self.done.clear()
        h.mono += 120
        with h.server({}) as calls:
            pre = self.preview()
            self.assertIsNone(self.panel.confirm(self.confirm_frame(pre)))
            self.assertTrue(self.done.wait(3))
            result, audit = self.frames[-1]
            self.assertEqual((result["status"], result["view"], audit), ("not-found", None, None))
            self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
