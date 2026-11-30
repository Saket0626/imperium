"""Exact selected Calendar -> independently admitted Tasks fixture write."""

from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from cryptography.fernet import Fernet
from imperium.pilot import (
    studio_calendar_task as c,
    local_review,
    studio_tasks_create as task,
    tasks_create_admission as fence,
)
from imperium.pilot.google_tasks_create_connection import GoogleTasksCreateConnectionStore
from imperium.pilot.google_tasks_create_journal import TaskCreateJournal
from imperium.pilot.google_tasks_create_provider import SCOPES
from imperium.pilot.google import CALENDAR_EVENTS
from imperium.pilot.store import encode
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_google_tasks_create import TasksCreateFixture, SUBJECT, TOKEN, LIST, TASK
from test_pilot_studio_calendar_reminder import CalendarEventReminderTests

ARGS = {"tasklist_id": LIST, "title": "Prepare <notes>", "due_date": "2026-11-17"}


class CalendarTaskTests(unittest.TestCase):
    def setUp(self):
        h = CalendarEventReminderTests()
        h.setUp()
        self.addCleanup(h.doCleanups)
        self.h, self.f = h, h.f
        self.pilot = self.f.base.pilot
        self.store = self.f.store
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        key = Fernet.generate_key()
        initial = fence.current_fence(self.store, "owner")
        self.manager = GoogleTasksCreateConnectionStore(
            Path(d.name),
            key,
            current_epoch=lambda owner: fence.admission_epoch(self.store, owner),
            on_change=lambda *v: fence.apply_change(self.store, *v, expected_owner_epoch=initial.owner_epoch),
            clock=self.store.clock,
        )
        self.manager.publish(
            "owner",
            expected_revision=0,
            expected_epoch=initial.admission_epoch,
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(SCOPES),
                "tasklist_ids": [LIST],
                "access_token": TOKEN,
                "expires_at": self.store.clock() + 1800,
            },
        )
        self.pilot.tasks_create_owner = "owner"
        self.pilot.tasks_create_manager = self.manager
        self.pilot.tasks_create_journal = TaskCreateJournal(Path(d.name), key)
        self.provider = TasksCreateFixture()
        self.provider.setUp()
        self.addCleanup(self.provider.doCleanups)
        self.provider.grant = self.manager.load("owner")
        self.provider.journal = self.pilot.tasks_create_journal
        self.provider.now = self.store.clock()
        # Publishing a new independent write admission advances the read context;
        # reopen authenticated normal Studio and verify the Calendar source anew.
        self.f.session.close()
        self.f.session = LocalVoiceSession(self.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        self.f.session.local_review_enabled = self.f.session.local_reminders_enabled = True
        self.addCleanup(self.f.session.close)
        h.h.before = deepcopy(h.http.calls)
        h.source, reviewed = h.h.proposed()
        self.assertEqual(h.h.approve_run(h.source, reviewed)["state"], "verified")
        self.view = c.preview(
            self.f.session, self.f.session.context_generation(), self.f.session.generation, h.source
        )
        self.assertIsNotNone(self.view)
        target = next(v for v in self.view["events"] if v["event_id"] == "event-1")
        self.form = (
            {k: self.view[k] for k in ("source_action_id", "source_digest")}
            | {k: target[k] for k in ("event_id", "event_digest")}
            | {"task": ARGS}
        )
        self.before = deepcopy(h.http.calls)
        self.events = deepcopy(h.http.events)

    def turn(self, form=None):
        return self.h.h.turn(c.command(form or self.form))[0]

    def proposal(self, form=None):
        res = self.turn(form)
        a = res["action_id"]
        self.assertIsNotNone(a, res)
        review = local_review.prepare(self.f.session, a)
        self.assertIsNotNone(review)
        self.assertEqual(review["arguments"], (form or self.form)["task"])
        self.assertEqual(review["operation"], "tasks.task.create")
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.h.http.calls, self.before)
        self.assertFalse(self.store.approve("owner", a))
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))
        return a, review

    def approve(self, a, r):
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.provider.approval = task._approval(self.pilot, self.store.task(a), self.provider.grant)

    def test_exact_one_create_edit_title_date_and_neighbor_unchanged(self):
        a, r = self.proposal()
        self.approve(a, r)
        with self.provider.server():
            self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.provider.methods(), ["GET", "GET", "POST", "GET", "GET", "GET"])
        self.assertEqual(self.provider.created[TASK]["title"], ARGS["title"])
        self.assertEqual(self.provider.created[TASK]["due"], "2026-11-17T00:00:00.000Z")
        self.assertEqual(self.h.http.calls, self.before)
        self.assertEqual(self.h.http.events, self.events)
        self.assertIsNone(self.turn()["action_id"])
        self.assertFalse(local_review.run_approved(self.pilot, "owner", a))

    def test_blank_optional_due_no_inference(self):
        args = {k: v for k, v in ARGS.items() if k != "due_date"}
        a, r = self.proposal(self.form | {"task": args})
        self.approve(a, r)
        with self.provider.server():
            self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "verified")
        self.assertNotIn("due", self.provider.created[TASK])
        self.assertEqual(self.h.http.calls, self.before)

    def test_wrong_target_digest_or_list_refused(self):
        for f in (
            self.form | {"event_id": "event-neighbor"},
            self.form | {"event_digest": "a" * 64},
            self.form | {"source_digest": "b" * 64},
            self.form | {"task": ARGS | {"tasklist_id": "OtherList"}},
        ):
            self.assertIsNone(self.turn(f)["action_id"])
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.h.http.calls, self.before)

    def test_calendar_revocation_after_approval_no_provider(self):
        a, r = self.proposal()
        self.approve(a, r)
        old = self.f.base.tokens.load("owner")
        self.f.base.tokens.save("owner", old | {"scopes": [s for s in old["scopes"] if s != CALENDAR_EVENTS]})
        self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.assertNotEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.provider.calls, [])

    def test_refreshed_exact_source_cannot_duplicate_verified_task(self):
        a, r = self.proposal()
        self.approve(a, r)
        with self.provider.server():
            self.assertTrue(local_review.run_approved(self.pilot, "owner", a))
        self.h.h.before = deepcopy(self.h.http.calls)
        fresh, r = self.h.h.proposed()
        self.assertEqual(self.h.h.approve_run(fresh, r)["state"], "verified")
        view = c.preview(
            self.f.session, self.f.session.context_generation(), self.f.session.generation, fresh
        )
        self.assertIsNotNone(view)
        target = next(e for e in view["events"] if e["event_id"] == "event-1")
        form = (
            {k: view[k] for k in ("source_action_id", "source_digest")}
            | {k: target[k] for k in ("event_id", "event_digest")}
            | {"task": ARGS}
        )
        self.assertIsNone(self.turn(form)["action_id"])
        self.assertEqual(self.provider.methods().count("POST"), 1)

    def test_expired_source_blocks_approval(self):
        a, r = self.proposal()
        self.f.clock_owner.now += 901
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "unavailable")
        self.assertEqual(self.provider.calls, [])

    def test_tampered_source_refused_before_approval(self):
        a, r = self.proposal()
        src = self.store.task(self.h.source)["result"]
        src["data"]["events"][0]["summary"] = "changed"
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(src), self.h.source))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "unavailable")
        self.assertEqual(self.provider.calls, [])
