"""Saved Calendar offer contract; owner-positive receipt and literal proof."""

from copy import deepcopy
from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from imperium.pilot import studio_calendar_offer as offer
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google import CALENDAR_FREEBUSY
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import encode
import test_pilot_calendar_open_times as fixture


OWNER = "owner"
ZONE = "America/Chicago"


class CalendarOfferFormTests(unittest.TestCase):
    def form(self):
        return {
            "source_action_id": "a" * 32,
            "source_digest": "f" * 64,
            "to": "joe@example.test",
            "timezone": ZONE,
            "windows": [
                {"start": "2026-11-01T01:00:00-05:00", "end": "2026-11-01T01:00:00-06:00"},
                {"start": "2026-11-01T01:00:00-06:00", "end": "2026-11-01T01:30:00-06:00"},
            ],
        }

    def test_dst_fold_exact_distinct_offsets_and_reordered_form_canonicalized(self):
        form = self.form()
        text = offer.command(form)
        self.assertTrue(offer.recognizes(text))
        self.assertEqual(offer.parse(text), form)
        self.assertEqual(offer.command(dict(reversed(list(form.items())))), text)
        self.assertFalse(offer.recognizes("Please " + text))
        for bad in (
            text + "\n",
            text.replace('"to":', '"to":"other@example.test","to":'),
            text.replace('"source_action_id":', '"extra":null,"source_action_id":'),
        ):
            with self.subTest(bad=bad), self.assertRaises(ProviderError):
                offer.parse(bad)

    def test_reject_address_headers_busy_shape_noncanonical_and_overlap(self):
        form = self.form()
        attempts = [
            form | {"to": "Joe <joe@example.test>"},
            form | {"to": "joe@example.test,other@example.test"},
            form | {"to": "joe@example.test\r\nBcc:evil@example.test"},
            form | {"source_digest": "f" * 63},
            form | {"windows": form["windows"] * 2},
            form | {"windows": list(reversed(form["windows"]))},
            form | {"windows": []},
            form | {"windows": [form["windows"][0] | {"anything": "x"}]},
            form | {"windows": [form["windows"][0] | {"start": "2026-11-01T01:00:00-04:00"}]},
            form | {"windows": [{"start": "2026-03-08T02:00:00-06:00", "end": "2026-03-08T04:00:00-05:00"}]},
        ]
        for bad in attempts:
            with self.subTest(bad=bad), self.assertRaises(ProviderError):
                offer.command(bad)


class CalendarOfferSourceTests(unittest.TestCase):
    def setUp(self):
        self.workflow = fixture.OpenTimesWorkflowTests()
        self.workflow.setUp()
        self.addCleanup(self.workflow.doCleanups)
        self.f = self.workflow.f
        self.f.session.close()
        self.f.session = LocalVoiceSession(self.f.pilot, OWNER, browser_live=lambda: True, studio_origin=True)
        self.f.session.local_review_enabled = True
        self.addCleanup(self.f.session.close)
        self.session, self.store = self.f.session, self.f.store
        self.action = self.workflow.check()
        self.saved = self.store.task(self.action)
        self.calls = deepcopy(self.f.http.calls)
        self.model_count = len(self.f.model.contexts)

    def preview(self, action=None):
        with self.store.read_db() as db:
            scope = self.session.context_generation(db)
        return offer.offer_preview(self.session, scope, self.session.generation, action or self.action)

    def form(self):
        view = self.preview()
        self.assertIsNotNone(view)
        return {key: view[key] for key in ("source_action_id", "source_digest", "timezone", "windows")} | {
            "to": "joe@example.test"
        }

    def begin(self, form):
        text = offer.command(form)
        generation, event, token = self.session.begin(text)
        return text, event, generation, token

    def current(self, event, args, metadata, *, require_fresh=True):
        with self.store.read_db() as db:
            return offer.source_current(
                db, OWNER, event, offer.OPERATION, args, metadata, self.f.now, require_fresh=require_fresh
            )

    def proof_now(self, event):
        with self.store.read_db() as db:
            return offer.proof(db, OWNER, event, self.f.now)

    def test_actual_verified_receipt_to_exact_literal_slots_and_no_provider(self):
        view = self.preview()
        self.assertEqual(
            view["windows"],
            [
                {"start": "2026-11-17T08:00:00-06:00", "end": "2026-11-17T09:00:00-06:00"},
                {"start": "2026-11-17T10:00:00-06:00", "end": "2026-11-17T12:00:00-06:00"},
            ],
        )
        self.assertEqual(view["observed_at"], "2026-11-17T06:00:00-06:00")
        form = self.form()
        form["windows"][1]["end"] = "2026-11-17T10:30:00-06:00"
        text, event, generation, token = self.begin(form)
        args, proof = self.proof_now(event)
        self.assertEqual(args["to"], "joe@example.test")
        self.assertEqual(args["subject"], "Meeting time options")
        self.assertIn("2026-11-17 8:00 AM (UTC-06:00)", args["body"])
        self.assertIn("2026-11-17 10:30 AM (UTC-06:00)", args["body"])
        self.assertIn("selected calendars", args["body"])
        self.assertIn("Availability may have changed", args["body"])
        self.assertNotIn("12:00 PM", args["body"])
        self.assertTrue(self.current(event, args, proof))
        self.assertFalse(self.current(event, args | {"to": "other@example.test"}, proof))
        self.assertFalse(self.current(event, args | {"body": args["body"] + "!"}, proof))
        self.assertFalse(self.current(event, args, proof | {"availability_digest": "a" * 64}))
        # Exercise the direct exact route in isolation from concurrent host wiring.
        with patch(
            "imperium.pilot.voice_conversation._propose_review", return_value=("action", "LOCAL")
        ) as propose:
            event_account = self.store.account(OWNER)
            reply, action = offer.respond_exact(self.session, event_account, text, event, lambda: True)
            self.assertEqual(action, "action")
            self.assertIn("Nothing has been sent", reply)
            proposed = propose.call_args
            self.assertEqual(proposed.args[-2:], (offer.OPERATION, args))
            self.assertEqual(proposed.kwargs["calendar_offer"], proof)
            self.assertTrue(proposed.kwargs["local_review"])
        self.assertEqual(self.f.http.calls, self.calls)
        self.assertEqual(len(self.f.model.contexts), self.model_count)

    def test_reject_busy_overlap(self):
        form = self.form()
        form["windows"][0]["end"] = "2026-11-17T10:00:00-06:00"
        _, event, _, _ = self.begin(form)
        with self.assertRaises(ProviderError):
            self.proof_now(event)
        self.assertEqual(self.f.http.calls, self.calls)

    def test_reject_canonical_source_mismatch(self):
        source_mismatch = self.form() | {"source_digest": "f" * 64}
        _, event, _, _ = self.begin(source_mismatch)
        with self.assertRaises(ProviderError):
            self.proof_now(event)
        self.assertEqual(self.f.http.calls, self.calls)

    def test_source_receipt_mutation_and_origin_or_link_erasure_block(self):
        _, event, _, _ = self.begin(self.form())
        args, proof = self.proof_now(event)
        altered = deepcopy(self.saved["result"])
        altered["data"]["calendars"]["primary"]["busy"] = []
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(altered), self.action))
        self.assertFalse(self.current(event, args, proof))
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(self.saved["result"]), self.action))
        self.assertTrue(self.current(event, args, proof))
        with self.store.db() as db:
            db.execute(
                "DELETE FROM owner_action_links WHERE account_id=? AND action_id=?", (OWNER, self.action)
            )
        self.assertFalse(self.current(event, args, proof))

    def test_freshness_and_historical_exact_proof_after_expiry(self):
        _, event, _, _ = self.begin(self.form())
        args, proof = self.proof_now(event)
        self.f.now += offer.FRESH_SECONDS
        self.assertFalse(self.current(event, args, proof))
        self.assertTrue(self.current(event, args, proof, require_fresh=False))
        self.session.interrupt()
        self.assertIsNone(self.preview())
        self.assertEqual(self.f.http.calls, self.calls)

    def test_reject_legacy_peer_other_scope_and_missing_calendar_grant(self):
        legacy = LocalVoiceSession(self.f.pilot, OWNER)
        legacy.local_review_enabled = True
        self.addCleanup(legacy.close)
        other = LocalVoiceSession(self.f.pilot, OWNER, browser_live=lambda: True, studio_origin=True)
        other.local_review_enabled = True
        self.addCleanup(other.close)
        for peer in (legacy, other):
            with self.store.read_db() as db:
                scope = peer.context_generation(db)
            self.assertIsNone(offer.offer_preview(peer, scope, peer.generation, self.action))
        with self.store.read_db() as db:
            scope = self.session.context_generation(db)
        self.assertIsNone(offer.offer_preview(self.session, scope + 1, self.session.generation, self.action))
        self.assertIsNone(offer.offer_preview(self.session, scope, self.session.generation + 1, self.action))
        token = self.f.tokens.load(OWNER)
        self.f.tokens.save(OWNER, token | {"scopes": [s for s in token["scopes"] if s != CALENDAR_FREEBUSY]})
        self.assertFalse(offer.grant_ready(self.f.pilot, OWNER))
        self.assertIsNone(self.preview())
        self.assertEqual(self.f.http.calls, self.calls)

    def test_past_window_fence_before_source_freshness(self):
        # The actual check has future openings. Move the source fixture's
        # observation/clock close to its start while preserving the evidence.
        self.f.now = datetime(2026, 11, 17, 14, tzinfo=timezone.utc).timestamp() - 60
        self.assertIsNone(self.preview())  # Old source is never relabeled fresh.


if __name__ == "__main__":
    unittest.main()
