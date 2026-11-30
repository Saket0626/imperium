"""Exact verified saved Google Tasks row -> independently reviewed Calendar create."""

from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from cryptography.fernet import Fernet
from imperium.pilot import studio_task_calendar as c, local_review, google_tasks_provider as p
from imperium.pilot.google_tasks_connection import GoogleTasksConnectionStore
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import encode
from test_pilot_local_review import LocalReviewTests
import test_pilot_google_tasks_provider as fx

READ = f"Read Google Tasks tasks from list ID {fx.LIST} limit 2"
EVENT = {
    "summary": "Prepare <review>",
    "start": "2026-11-17T13:00:00-06:00",
    "end": "2026-11-17T14:00:00-06:00",
    "timezone": "America/Chicago",
}
ARGS = EVENT | {"calendar_id": "primary", "attendees": [], "send_updates": "none"}


class TaskCalendarTests(unittest.TestCase):
    def setUp(self):
        f = LocalReviewTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        self.store = f.store
        f.session.close()
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.manager = GoogleTasksConnectionStore(
            Path(d.name),
            Fernet.generate_key(),
            current_epoch=lambda owner: f.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=f.store.apply_external_read_connection_change,
            clock=f.store.clock,
        )
        self.manager.publish(
            "owner",
            expected_revision=0,
            expected_epoch=f.store.read_admission_epoch(p.NAMESPACE, "owner"),
            credentials={
                "subject": fx.SUBJECT,
                "scopes": sorted(p.SCOPES),
                "tasklist_ids": [fx.LIST],
                "access_token": fx.TOKEN,
                "expires_at": f.now + 3600,
            },
        )
        f.pilot.google_tasks_manager = self.manager
        f.pilot.google_tasks_connector = self.connector
        f.pilot.google_tasks_capabilities = dict(p.CAPABILITIES)
        f.pilot.capabilities.update(p.CAPABILITIES)
        f.session = LocalVoiceSession(f.pilot, "owner", browser_live=lambda: True, studio_origin=True)
        f.session.local_review_enabled = True
        self.addCleanup(f.session.close)
        self.session = None
        self.source = self.read()
        self.view = c.preview(f.session, f.session.context_generation(), f.session.generation, self.source)
        self.assertIsNotNone(self.view)
        self.assertEqual([x["task_id"] for x in self.view["tasks"]], ["Task_1", "Task_2"])
        target = self.view["tasks"][0]
        self.form = (
            {k: self.view[k] for k in ("source_action_id", "source_digest")}
            | {k: target[k] for k in ("task_id", "task_digest")}
            | {"event": EVENT}
        )
        self.before = deepcopy(f.http.calls)

    def connector(self, owner, grant):
        if self.session is None:
            raise AssertionError("unexpected provider call")
        return p.GoogleTasksConnector(
            owner,
            grant.subject,
            grant.revision,
            grant.account_epoch,
            self.manager.load,
            session=self.session,
            clock=self.store.clock,
        )

    @contextmanager
    def server(self, partial=False):
        items = [
            fx.task(
                1, title="Project review", due="2026-11-17T00:00:00.000Z", updated="2026-11-16T12:00:00Z"
            ),
            fx.task(2, title="Project review", updated="2026-11-16T12:00:00Z"),
        ]
        page = fx.page(*items, **({"nextPageToken": fx.CONTINUATION} if partial else {}))
        s = fx.FixtureServer(fx.page_reads(page))
        s.thread.start()
        self.session = fx.LocalSession(s)
        try:
            yield s
            self.assertFalse(s.unexpected)
            self.assertEqual(s.responses, [])
            self.assertEqual(len(s.calls), 5)
            self.assertTrue(all(x["method"] == "GET" for x in s.calls))
        finally:
            self.session.close()
            self.session = None
            s.close()

    def turn(self, text):
        with patch.object(self.f.model, "respond", side_effect=AssertionError("model called")):
            return self.f.turn(text)

    def read(self, partial=False):
        result = self.turn(READ)
        a = result["action_id"]
        self.assertIsNotNone(a, result)
        r = local_review.prepare(self.f.session, a)
        self.assertEqual(r["operation"], p.TASKS_LIST)
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        with self.server(partial):
            self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        self.assertEqual(self.store.task(a)["state"], "verified")
        return a

    def propose(self, form=None):
        result = self.turn(c.command(form or self.form))
        a = result["action_id"]
        self.assertIsNotNone(a, result)
        r = local_review.prepare(self.f.session, a)
        self.assertEqual(r["arguments"], ARGS)
        self.assertEqual(r["operation"], "calendar.create")
        self.assertFalse(self.store.approve("owner", a))
        self.assertEqual(self.f.http.calls, self.before)
        return a, r

    def finish(self, a, r):
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.assertTrue(local_review.run_approved(self.f.pilot, "owner", a))
        saved = self.store.task(a)
        self.assertEqual(saved["state"], "verified")
        item = self.f.http.events[("primary", saved["result"]["external_id"])]
        self.assertEqual(
            (item["summary"], item["start"]["dateTime"], item["end"]["dateTime"]),
            (EVENT["summary"], EVENT["start"], EVENT["end"]),
        )
        self.assertFalse(item.get("attendees"))
        self.assertEqual(self.f.http.create_count, 1)
        self.assertEqual(self.f.http.send_count, 0)

    def test_exact_task_and_one_independent_calendar_create(self):
        a, r = self.propose()
        self.finish(a, r)
        self.assertIsNone(self.turn(c.command(self.form))["action_id"])
        self.assertEqual(self.f.http.create_count, 1)

    def test_fresh_read_duplicate_same_task_and_exact_payload(self):
        a, r = self.propose()
        self.finish(a, r)
        new = self.read()
        v = c.preview(self.f.session, self.f.session.context_generation(), self.f.session.generation, new)
        target = v["tasks"][0]
        form = (
            {k: v[k] for k in ("source_action_id", "source_digest")}
            | {k: target[k] for k in ("task_id", "task_digest")}
            | {"event": EVENT}
        )
        self.assertIsNone(self.turn(c.command(form))["action_id"])
        self.assertEqual(self.f.http.create_count, 1)

    def test_wrong_target_digest_no_calendar_effect(self):
        for f in (
            self.form | {"task_id": "Task_2"},
            self.form | {"task_digest": "a" * 64},
            self.form | {"source_digest": "b" * 64},
        ):
            self.assertIsNone(self.turn(c.command(f))["action_id"])
        self.assertEqual(self.f.http.calls, self.before)

    def test_partial_page_ineligible(self):
        new = self.read(partial=True)
        self.assertIsNone(
            c.preview(self.f.session, self.f.session.context_generation(), self.f.session.generation, new)
        )
        self.assertEqual(self.f.http.calls, self.before)

    def test_source_changed_refuse_approval(self):
        a, r = self.propose()
        src = self.store.task(self.source)["result"]
        src["data"]["tasks"][0]["etag"] = "changed"
        with self.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (encode(src), self.source))
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "unavailable")
        self.assertEqual(self.f.http.calls, self.before)

    def test_revoked_read_grant_after_review_no_calendar_effect(self):
        a, r = self.propose()
        self.assertEqual(local_review.approve(self.f.session, a, r["digest"]), "approved")
        self.manager.revoke(
            "owner",
            expected_revision=self.manager.revision("owner"),
            expected_epoch=self.store.read_admission_epoch(p.NAMESPACE, "owner"),
        )
        local_review.run_approved(self.f.pilot, "owner", a)
        self.assertNotEqual(self.store.task(a)["state"], "verified")
        self.assertEqual(self.f.http.calls, self.before)
