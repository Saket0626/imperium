"""Finite reviewed recurrence, exact civil time and durable visual-only states."""

from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
import unittest

from imperium.pilot import studio_reminder_series as series
from imperium.pilot.store import encode
import test_pilot_studio_conversation_focus as fixture


def epoch(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


ZONE = "America/Chicago"
FIELDS = {
    "text": "Synthetic local series <literal>",
    "frequency": "daily",
    "timezone": ZONE,
    "clock": "11:00",
    "start_date": "2026-11-16",
    "end_date": "2026-11-19",
    "fold": "first",
    "missing": "skip",
}


class StudioReminderSeriesTests(unittest.TestCase):
    def fixture(self, offline=False):
        self.f = fixture.StudioConversationFocusTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.base, self.session = self.f.fixture(offline=offline)
        self.store, self.owner = self.f.store, self.f.owner
        self.clock_owner = self.base.f if offline else self.base
        self.base.pilot.local_reminders_enabled = True
        self.session.local_reminders_enabled = True
        self.session.local_review_enabled = True
        with self.store.read_db() as db:
            self.assertIsNotNone(
                db.execute("SELECT name FROM sqlite_master WHERE name='studio_reminder_series'").fetchone()
            )
        self.clock_owner.now = epoch("2026-11-16T16:00:00Z")
        self.rejoin()

    def rejoin(self, now=None):
        self.session.close()
        if now is not None:
            self.clock_owner.now = now
        self.session = self.f.session(self.base.pilot)
        self.session.local_reminders_enabled = True
        self.session.local_review_enabled = True

    def binding(self):
        return self.session.context_generation(), self.session.generation

    def browse(self):
        return series.browse(self.session, *self.binding())

    def preview(self, operation, fields):
        return series.preview(self.session, *self.binding(), operation, fields)

    def confirm(self, pending, **overrides):
        scope, generation = self.binding()
        return series.confirm(
            self.session,
            pending,
            **(
                {"scope": scope, "generation": generation, "token": pending.token, "confirmed": True}
                | overrides
            ),
        )

    def create(self, fields=FIELDS):
        pending, review = self.preview("create", fields)
        self.assertEqual(review["plan"], series.plan(fields, ZONE, self.clock_owner.now))
        result = self.confirm(pending)
        self.assertEqual(result["status"], "created")
        self.assertEqual(self.confirm(pending), {"status": "unavailable"})
        return result

    def item(self, sid=None):
        return next(x for x in self.browse()["series"] if sid is None or x["id"] == sid)

    def notices(self):
        return series.projection(self.session)["notices"]

    def ack(self, notice):
        return series.acknowledge(
            self.session, *self.binding(), notice["series_id"], notice["occurrence_id"], notice["digest"]
        )

    def prefs(self, **values):
        current = self.store.account(self.owner)["preferences"]
        with self.store.db() as db:
            db.execute("UPDATE accounts SET preferences=? WHERE id=?", (encode(current | values), self.owner))

    def events(self, sid):
        with self.store.read_db() as db:
            return [
                r[0]
                for r in db.execute(
                    "SELECT event_key FROM studio_reminder_series_events WHERE account_id=? AND series_id=? ORDER BY recorded,event_key",
                    (self.owner, sid),
                )
            ]

    def test_dst_fold_nonexistent_skip_weekday_and_date_bounds(self):
        fields = FIELDS | {"clock": "01:30", "start_date": "2026-10-31", "end_date": "2026-11-02"}
        now = epoch("2026-10-30T15:00:00Z")
        early = series.plan(fields, ZONE, now)
        late = series.plan(fields | {"fold": "second"}, ZONE, now)
        self.assertEqual(early["occurrences"][1]["local_at"], "2026-11-01T01:30:00-05:00")
        self.assertEqual(late["occurrences"][1]["local_at"], "2026-11-01T01:30:00-06:00")
        self.assertEqual(early["occurrences"][1]["utc_at"], "2026-11-01T06:30:00+00:00")
        self.assertEqual(late["occurrences"][1]["utc_at"], "2026-11-01T07:30:00+00:00")
        weekday = series.plan(fields | {"frequency": "weekdays"}, ZONE, now)
        self.assertEqual([r["date"] for r in weekday["occurrences"]], ["2026-11-02"])
        spring = series.plan(
            FIELDS | {"clock": "02:30", "start_date": "2027-03-13", "end_date": "2027-03-15"},
            ZONE,
            epoch("2027-03-12T12:00:00Z"),
        )
        self.assertEqual(
            spring["occurrences"][1],
            {
                "date": "2027-03-14",
                "status": "skipped-nonexistent",
                "local_at": None,
                "utc_at": None,
                "notify_until": None,
            },
        )
        self.assertEqual(spring["occurrences"][0]["local_at"], "2027-03-13T02:30:00-06:00")
        self.assertEqual(spring["occurrences"][2]["local_at"], "2027-03-15T02:30:00-05:00")
        for bad in (
            fields | {"start_date": "2026-10-01"},
            fields | {"end_date": "2026-12-01"},
            fields | {"fold": "auto"},
            fields | {"missing": "shift"},
            fields | {"frequency": "monthly"},
            fields | {"timezone": "UTC"},
            fields | {"text": " "},
            fields | {"end_date": "2026-02-29"},
        ):
            self.assertIsNone(series.plan(bad, ZONE, now))
        self.assertIsNone(
            series.plan(
                fields | {"clock": "02:30", "start_date": "2027-03-14", "end_date": "2027-03-14"},
                ZONE,
                epoch("2027-03-12T12:00:00Z"),
            )
        )

    def test_exact_review_create_replay_no_core_work_or_memory(self):
        self.fixture()
        before = self.f.snapshot()
        pending, review = self.preview("create", FIELDS)
        self.assertEqual(self.browse()["series"], [])
        self.assertEqual(review["plan"]["timezone"], ZONE)
        self.assertEqual(review["expires_in"], 90)
        self.assertEqual(self.confirm(pending, token="f" * 32), {"status": "unavailable"})
        result = self.confirm(pending)
        self.assertEqual(result, {"status": "created", "id": pending.series_id, "scheduled": 4, "skipped": 0})
        self.assertEqual(self.confirm(pending), {"status": "unavailable"})
        item = self.item()
        self.assertEqual(item["plan"], review["plan"])
        self.assertEqual(len({x["id"] for x in item["occurrences"]}), 4)
        self.assertEqual(self.events(item["id"]), ["created"])
        self.assertEqual(self.f.snapshot(), before)
        p, _ = self.preview("create", FIELDS)
        self.assertEqual(self.confirm(p, confirmed=False), {"status": "unavailable"})
        self.assertEqual(self.confirm(p), {"status": "unavailable"})
        p, _ = self.preview("create", FIELDS)
        self.clock_owner.now += series.REVIEW_SECONDS
        self.assertEqual(self.confirm(p), {"status": "unavailable"})
        self.assertEqual(len(self.browse()["series"]), 1)

    def test_missed_days_reconnect_no_burst_and_exact_ack(self):
        self.fixture(offline=True)
        created = self.create()
        due = epoch("2026-11-16T17:00:00Z")
        self.rejoin(due + 1)
        self.assertEqual(series.tick(self.session)["due"], 1)
        notice = self.notices()[0]
        self.assertEqual(notice["date"], "2026-11-16")
        self.assertEqual(series.tick(self.session)["due"], 0)
        self.assertEqual(self.notices(), [notice])
        self.assertEqual(self.ack(notice), "acknowledged")
        self.assertEqual(self.ack(notice), "unavailable")
        self.assertEqual(self.notices(), [])
        self.rejoin(epoch("2026-11-19T17:01:00Z"))
        result = series.tick(self.session)
        self.assertEqual((result["due"], result["expired"]), (1, 2))
        self.assertEqual([n["date"] for n in self.notices()], ["2026-11-19"])
        self.assertEqual(series.tick(self.session)["due"], 0)
        self.assertEqual(
            [x["state"] for x in self.item()["occurrences"]], ["acknowledged", "expired", "expired", "due"]
        )
        self.assertEqual(sum(key.endswith(":due") for key in self.events(created["id"])), 2)
        self.rejoin(epoch("2026-11-20T17:01:00Z"))
        self.assertEqual(series.tick(self.session)["finished"], 1)
        self.assertEqual(self.item()["state"], "finished")
        self.assertEqual(self.notices(), [])

    def test_stop_stale_snapshot_preserves_already_due_and_cancels_only_future(self):
        self.fixture()
        created = self.create()
        item = self.item()
        fields = {"id": item["id"], "digest": item["digest"]}
        p, _ = self.preview("stop", fields)
        self.clock_owner.now += series.REVIEW_SECONDS
        self.assertEqual(self.confirm(p), {"status": "unavailable"})
        self.rejoin(epoch("2026-11-16T16:59:50Z"))
        p, _ = self.preview("stop", fields)
        self.clock_owner.now = epoch("2026-11-16T17:00:01Z")
        self.assertEqual(series.tick(self.session)["due"], 1)
        self.assertEqual(self.confirm(p), {"status": "changed"})
        item = self.item()
        notice = self.notices()[0]
        stop, review = self.preview("stop", {"id": item["id"], "digest": item["digest"]})
        self.assertEqual(review["series"]["occurrences"][0]["state"], "due")
        result = self.confirm(stop)
        self.assertEqual(
            result, {"status": "stopped", "id": created["id"], "cancelled": 3, "preserved_due": 1}
        )
        self.assertEqual(
            [x["state"] for x in self.item()["occurrences"]], ["due", "cancelled", "cancelled", "cancelled"]
        )
        self.assertTrue(self.notices()[0]["series_stopped"])
        self.assertEqual(self.ack(notice), "acknowledged")
        self.rejoin(epoch("2026-11-19T17:01:00Z"))
        self.assertEqual(series.tick(self.session)["due"], 0)
        self.assertEqual(self.notices(), [])
        self.assertEqual(sum(key.endswith(":due") for key in self.events(created["id"])), 1)

    def test_quiet_private_priority_peer_and_zone_drift(self):
        self.fixture()
        self.create()
        self.prefs(quiet_start="00:00", quiet_end="00:00")
        self.rejoin(epoch("2026-11-16T17:01:00Z"))
        self.assertEqual(series.tick(self.session)["due"], 0)
        self.assertEqual(self.notices(), [])
        self.assertEqual(self.item()["occurrences"][0]["state"], "scheduled")
        self.prefs(quiet_start=None, quiet_end=None)
        generation, event, token = self.session.begin("Company on habitat", browser_request="a" * 24)
        frame = self.session.generate("Company on habitat", generation, event, token)
        self.assertTrue(self.session.acknowledge_displayed(generation, "a" * 24, len(frame["text"])))
        self.assertIsNone(self.browse())
        self.assertIsNone(self.notices())
        self.assertEqual(series.tick(self.session)["due"], 0)
        generation, event, token = self.session.begin("Company off", browser_request="b" * 24)
        frame = self.session.generate("Company off", generation, event, token)
        self.assertTrue(self.session.acknowledge_displayed(generation, "b" * 24, len(frame["text"])))
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=1 WHERE account_id=?", (self.owner,))
        self.assertIsNone(self.notices())
        self.assertEqual(series.tick(self.session)["due"], 0)
        with self.store.db() as db:
            db.execute("UPDATE company_state SET muted=0 WHERE account_id=?", (self.owner,))
        peer = self.f.session(self.base.pilot)
        self.assertEqual(series.tick(self.session)["due"], 0)
        peer.close()
        self.assertEqual(series.tick(self.session)["due"], 1)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET timezone='UTC' WHERE id=?", (self.owner,))
        self.assertEqual(self.notices(), [])
        self.assertEqual(series.tick(self.session)["invalidated"], 4)
        self.assertEqual(self.item()["state"], "invalidated")
        self.assertEqual(self.notices(), [])

    def test_forged_occurrence_and_epoch_fail_closed_and_capacity(self):
        self.fixture()
        created = self.create()
        for n in range(series.MAX_ACTIVE - 1):
            self.create(FIELDS | {"text": f"Finite {n}"})
        self.assertIsNone(self.preview("create", FIELDS))
        self.rejoin(epoch("2026-11-16T17:01:00Z"))
        item = self.item(created["id"])
        first = item["occurrences"][0]
        with self.store.db() as db:
            db.execute(
                "UPDATE studio_reminder_series_occurrences SET state='due',due_recorded=? WHERE account_id=? AND id=?",
                (self.clock_owner.now, self.owner, first["id"]),
            )
        self.assertIsNone(self.browse())
        self.assertEqual(series.tick(self.session)["due"], series.MAX_ACTIVE - 1)
        self.assertFalse(any(n["series_id"] == created["id"] for n in self.notices()))
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id=?", (self.owner,))
        self.assertIsNone(series.projection(self.session))
        self.assertIsNone(series.tick(self.session))

    def test_crossed_first_due_confirm_and_corrupt_peer_does_not_block_valid_series(self):
        self.fixture()
        self.rejoin(epoch("2026-11-16T16:59:50Z"))
        pending, _ = self.preview("create", FIELDS)
        self.clock_owner.now = epoch("2026-11-16T17:00:01Z")
        self.assertEqual(self.confirm(pending), {"status": "changed"})
        self.assertEqual(self.browse()["series"], [])
        self.rejoin(epoch("2026-11-16T16:58:00Z"))
        bad = self.create(FIELDS | {"text": "Corrupted synthetic peer"})
        good = self.create(FIELDS | {"text": "Independently valid synthetic peer"})
        with self.store.db() as db:
            db.execute(
                "UPDATE studio_reminder_series SET plan='not-json' WHERE account_id=? AND id=?",
                (self.owner, bad["id"]),
            )
        self.rejoin(epoch("2026-11-16T17:01:00Z"))
        self.assertIsNone(self.browse())
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: series.tick(self.session), range(2)))
        self.assertEqual(sum(result["due"] for result in results if result is not None), 1)
        self.assertEqual([notice["series_id"] for notice in self.notices()], [good["id"]])
        self.assertEqual(sum(key.endswith(":due") for key in self.events(good["id"])), 1)
        self.assertEqual(self.events(bad["id"]), ["created"])

    def test_settled_history_exact_delete_frees_capacity_without_replay(self):
        self.fixture()
        original = self.create(FIELDS | {"text": "Exact deletable private literal"})
        item = self.item(original["id"])
        selector = {"id": item["id"], "digest": item["digest"]}
        self.assertIsNone(self.preview("delete", selector))
        self.rejoin(epoch("2026-11-16T17:00:01Z"))
        self.assertEqual(series.tick(self.session)["due"], 1)
        notice = self.notices()[0]
        item = self.item(original["id"])
        stop, _ = self.preview("stop", {"id": item["id"], "digest": item["digest"]})
        self.assertEqual(self.confirm(stop)["status"], "stopped")
        item = self.item(original["id"])
        self.assertIsNone(self.preview("delete", {"id": item["id"], "digest": item["digest"]}))
        self.assertEqual(self.ack(notice), "acknowledged")
        item = self.item(original["id"])
        exact = {"id": item["id"], "digest": item["digest"]}
        left, _ = self.preview("delete", exact)
        right, _ = self.preview("delete", exact)
        self.assertEqual(self.confirm(left), {"status": "deleted", "id": item["id"]})
        self.assertEqual(self.confirm(left), {"status": "unavailable"})
        self.assertEqual(self.confirm(right), {"status": "changed"})
        self.assertEqual(self.ack(notice), "unavailable")
        with self.store.read_db() as db:
            self.assertIsNone(
                db.execute("SELECT 1 FROM studio_reminder_series WHERE id=?", (item["id"],)).fetchone()
            )
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM studio_reminder_series_occurrences WHERE series_id=?", (item["id"],)
                ).fetchone()
            )
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM studio_reminder_series_events WHERE series_id=?", (item["id"],)
                ).fetchone()
            )
            self.assertIsNotNone(
                db.execute(
                    "SELECT 1 FROM studio_reminder_series_tombstones WHERE id=?", (item["id"],)
                ).fetchone()
            )
            self.assertNotIn("Exact deletable private literal", "\n".join(db.iterdump()))
        # Use real retained capacity, not a changed threshold or fake DB rows.
        next_fields = FIELDS | {"start_date": "2026-11-17", "end_date": "2026-11-17"}
        for i in range(series.MAX_RETAINED):
            record = self.create(next_fields | {"text": f"Retained {i}"})
            saved = self.item(record["id"])
            p, _ = self.preview("stop", {"id": saved["id"], "digest": saved["digest"]})
            self.assertEqual(self.confirm(p)["status"], "stopped")
        self.assertIsNone(self.preview("create", next_fields))
        saved = self.item()
        p, _ = self.preview("delete", {"id": saved["id"], "digest": saved["digest"]})
        self.assertEqual(self.confirm(p)["status"], "deleted")
        self.assertEqual(self.create(next_fields)["status"], "created")
        self.assertEqual(len(self.browse()["series"]), series.MAX_RETAINED)


if __name__ == "__main__":
    unittest.main()
