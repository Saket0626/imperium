"""Exact checklist-to-Calendar draft source and independent reviewed operation."""

import unittest
from unittest.mock import patch
from copy import deepcopy

from imperium.pilot import local_review, studio_calendar_entry as entry, studio_local_checklist as checklist
from imperium.pilot.google import CALENDAR_EVENTS
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_studio_local_plan import StudioLocalPlanTests


class ChecklistCalendarHandoffTests(unittest.TestCase):
    def setUp(self):
        h = StudioLocalPlanTests()
        h.setUp()
        self.addCleanup(h.doCleanups)
        self.helper = h
        self.f = h.owner()
        h.create_checklist('Prepare café "draft" <literal>', "2026-11-17")
        h.create_checklist("Undated local item", None)
        h.create_checklist("Completed private checklist item", "2026-11-17", completed=True)
        self.before = h.snapshot()
        self.calls = deepcopy(self.f.base.http.calls)

    def page(self):
        return checklist.browse(self.f.session, *self.f.binding())

    def selected(self, title='Prepare café "draft" <literal>'):
        return next(x for x in self.page()["items"] if x["title"] == title)

    def draft(self, item=None, scope=None, generation=None, digest=None):
        item = item or self.selected()
        s, g = self.f.binding()
        return entry.checklist_draft(
            self.f.session,
            s if scope is None else scope,
            g if generation is None else generation,
            item["id"],
            digest or item["digest"],
        )

    def test_exact_read_only_current_row_prefill(self):
        item = self.selected()
        value = self.draft(item)
        self.assertEqual(
            value,
            {
                "id": item["id"],
                "digest": item["digest"],
                "title": item["title"],
                "due_date": "2026-11-17",
                "timezone": "America/Chicago",
            },
        )
        undated = self.selected("Undated local item")
        self.assertIsNone(self.draft(undated)["due_date"])
        self.assertIsNone(self.draft(self.selected("Completed private checklist item")))
        self.assertEqual(self.helper.snapshot(), self.before)
        self.assertEqual(self.f.base.http.calls, self.calls)

    def test_unknown_wrong_scope_generation_and_stale_digest_refused(self):
        item = self.selected()
        scope, generation = self.f.binding()
        self.assertIsNone(self.draft(item, scope=scope + 1))
        self.assertIsNone(self.draft(item, generation=generation + 1))
        self.assertIsNone(self.draft(item, digest="f" * 64))
        self.assertIsNone(entry.checklist_draft(self.f.session, scope, generation, "f" * 32, item["digest"]))
        pending, _ = checklist.preview(
            self.f.session,
            scope,
            generation,
            "replace",
            {"id": item["id"], "digest": item["digest"], "title": "Changed item", "due_date": "2026-11-18"},
        )
        result = checklist.confirm(
            self.f.session, pending, scope=scope, generation=generation, token=pending.token, confirmed=True
        )
        self.assertEqual(result["status"], "replaced")
        self.assertIsNone(self.draft(item))
        self.assertEqual(self.draft(self.selected("Changed item"))["due_date"], "2026-11-18")
        self.assertEqual(self.f.base.http.calls, self.calls)

    def test_calendar_scope_revoked_or_peer_context_refused(self):
        f = self.f
        item = self.selected()
        other = LocalVoiceSession(f.base.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        other.local_review_enabled = True
        self.addCleanup(other.close)
        self.assertIsNone(self.draft(item))
        other.close()
        saved = f.base.tokens.load("owner")
        f.base.tokens.save("owner", saved | {"scopes": [s for s in saved["scopes"] if s != CALENDAR_EVENTS]})
        self.assertIsNotNone(self.page())
        self.assertIsNone(self.draft(item))
        self.assertEqual(f.base.http.calls, self.calls)

    def test_offline_and_incompatible_title_are_not_connected_drafts(self):
        self.helper.create_checklist("x" * 201, None)
        self.assertIsNone(self.draft(self.selected("x" * 201)))
        helper = StudioLocalPlanTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        off = helper.owner(offline=True)
        helper.create_checklist("Offline item", "2026-11-17")
        scope, generation = off.binding()
        row = checklist.browse(off.session, scope, generation)["items"][0]
        self.assertIsNone(entry.checklist_draft(off.session, scope, generation, row["id"], row["digest"]))

    def test_explicit_clock_and_edited_title_independent_review_and_exact_one_write(self):
        f = self.f
        item = self.selected()
        source = self.draft(item)
        scope, generation = f.binding()
        bad = entry.check(
            f.session, scope, generation, source["due_date"], "", None, source["due_date"], "", None
        )
        self.assertIsNone(bad)
        checked = entry.check(
            f.session, scope, generation, source["due_date"], "13:15", None, source["due_date"], "14:00", None
        )
        self.assertTrue(checked["ready"])
        self.assertEqual(self.helper.snapshot(), self.before)
        text = entry.command(
            {
                "summary": source["title"] + " (edited)",
                "start": checked["start"]["selected"]["instant"],
                "end": checked["end"]["selected"]["instant"],
                "timezone": source["timezone"],
            }
        )
        with patch.object(f.base.model, "respond", side_effect=AssertionError("exact form ran model")):
            response, _ = self.helper.fixture.turn(f, text, displayed=False, heard=10000)
        action = response["action_id"]
        self.assertIsNotNone(action)
        review = local_review.prepare(f.session, action)
        self.assertEqual(review["arguments"]["summary"], source["title"] + " (edited)")
        self.assertEqual(review["arguments"]["start"], "2026-11-17T13:15:00-06:00")
        self.assertEqual(review["arguments"]["end"], "2026-11-17T14:00:00-06:00")
        self.assertEqual(f.base.http.calls, self.calls)
        self.assertEqual(local_review.approve(f.session, action, "f" * 64), "unavailable")
        self.assertEqual(local_review.approve(f.session, action, review["digest"]), "approved")
        self.assertTrue(local_review.run_approved(f.base.pilot, "owner", action))
        self.assertEqual(f.store.task(action)["state"], "verified")
        self.assertEqual(f.base.http.create_count, 1)
        [(calendar, event_id)] = f.base.http.events
        self.assertEqual(calendar, "primary")
        saved = f.base.http.events[(calendar, event_id)]
        self.assertEqual(saved["summary"], review["arguments"]["summary"])
        self.assertEqual(saved["start"]["dateTime"], review["arguments"]["start"])
        self.assertEqual(saved["end"]["dateTime"], review["arguments"]["end"])
        self.assertEqual(self.helper.snapshot()["checklist"], self.before["checklist"])
        self.assertFalse(local_review.run_approved(f.base.pilot, "owner", action))
        self.assertEqual(f.base.http.create_count, 1)
