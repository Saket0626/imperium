"""Exact saved Home reconnect status without dispatch or provider checks."""

import test_pilot_studio_home_discard as existing
from test_pilot_studio_home_discard import PAYLOAD
from imperium.pilot.crew_mute import publish_request, request_path
from imperium.pilot import presence
from imperium.pilot.studio_home_reconnect import inspect
from imperium.pilot.contracts import Evidence
from imperium.pilot.store import encode, utc
import time
import unittest


def seed(store, account, draft, state, stage="ready", receipt=None, args=None):
    with store.db() as db:
        task = store._enqueue(
            db,
            account,
            "action",
            {"name": "gmail.send", "arguments": args or draft["payload"], "approval_required": True},
            "home:" + draft["id"],
            state=state,
        )
        db.execute(
            "UPDATE home_drafts SET review_id=?,state='review-proposed' WHERE id=?",
            (task, draft["id"]),
        )
        db.execute(
            "UPDATE tasks SET stage=?,result=? WHERE id=?",
            (stage, encode(receipt) if receipt else None, task),
        )
    return task


def receipt(draft, at):
    return Evidence(
        "google",
        "gmail.send",
        "fixture-external-id",
        utc(at),
        {
            "to": draft["payload"]["to"],
            "subject": draft["payload"]["subject"],
            "message_id": "<fixture@example.test>",
            "thread_id": "fixture-thread",
            "status": "verified-in-sent-mailbox",
        },
    ).as_dict()


class HomeReconnectTests(unittest.TestCase):
    setup_profile = existing.HomeDiscardTests.setup_profile
    make = existing.HomeDiscardTests.make
    turn = existing.HomeDiscardTests.turn
    home = existing.HomeDiscardTests.home
    rows = existing.HomeDiscardTests.rows

    def inspect(self, draft, scope=None, generation=None, priority=None):
        return inspect(
            self.s,
            self.s.context_generation() if scope is None else scope,
            self.s.generation if generation is None else generation,
            draft["id"],
            draft["version"],
            priority,
        )

    def draft(self, subject):
        return self.home("save", payload=PAYLOAD | {"subject": subject})["draft"]

    def dump(self):
        with self.store.read_db() as db:
            return "\n".join(db.iterdump())

    def test_multi_day_recovery_exact_saved_result_and_no_replay(self):
        self.setup_profile()
        self.turn("Company online")
        local = self.draft("Local")
        pending = self.draft("Pending")
        issuing = self.draft("Issued")
        verified = self.draft("Sent folder")
        malformed = self.draft("Wrong receipt")
        wrong = self.draft("Wrong payload")
        before_at = self.store.clock()
        seed(self.store, self.account, pending, "proposed")
        seed(self.store, self.account, issuing, "running", "issuing")
        seed(self.store, self.account, verified, "verified", "issuing", receipt(verified, before_at))
        seed(self.store, self.account, malformed, "verified", "issuing", receipt(verified, before_at))
        seed(self.store, self.account, wrong, "verified", "issuing", receipt(wrong, before_at), args=PAYLOAD)
        saved = self.dump()
        self.assertEqual(self.inspect(local)["link_marker"], "this-session")
        self.assertEqual(self.inspect(local)["outcome"], "local-only")
        self.assertEqual(self.inspect(verified)["outcome"], "verified-saved")
        self.assertEqual(self.inspect(malformed)["outcome"], "unconfirmed")
        self.assertEqual(self.inspect(wrong)["outcome"], "unconfirmed")
        self.assertEqual(self.dump(), saved)
        self.s.close()
        self.store.clock = lambda: time.time() + 3 * 86400
        # Browser-only restart truthfully labels an old analog marker.
        self.s = self.make()
        old = self.inspect(local)
        self.assertEqual(old["link_marker"], "prior-session")
        self.s.close()
        presence.recover_home_link(self.store)
        self.s = self.make()
        after = self.dump()
        self.assertEqual(self.inspect(local)["link"], "unknown")
        self.assertEqual(self.inspect(pending)["outcome"], "review-required")
        self.assertEqual(self.inspect(issuing)["outcome"], "uncertain")
        r = self.inspect(verified)
        self.assertEqual(r["outcome"], "verified-saved")
        self.assertEqual(r["receipt_at"], utc(before_at))
        self.assertIn("Recipient delivery is unconfirmed", r["message"])
        self.assertEqual(self.dump(), after)
        self.turn("Company online")
        self.assertEqual(self.inspect(local)["link_marker"], "this-session")
        self.assertEqual(self.inspect(issuing)["outcome"], "uncertain")
        self.assertEqual(len(self.rows("SELECT id FROM tasks")), 5)

    def test_crew_no_route_and_priority_signal(self):
        self.setup_profile(crew=True)
        draft = self.draft("Crew private")
        r = self.inspect(draft)
        self.assertEqual(r["outcome"], "local-only")
        self.assertEqual(r["route"], "local-profile-no-send")
        publish_request(request_path(self.store.path))
        self.assertEqual(self.inspect(draft), {"status": "unavailable"})

    def test_scope_version_and_deactivation(self):
        self.setup_profile()
        draft = self.draft("Private habitat")
        original = self.s.context_generation()
        self.assertEqual(self.inspect(draft, scope=original + 1), {"status": "unavailable"})
        self.assertEqual(self.inspect(draft, generation=self.s.generation + 1), {"status": "unavailable"})
        changed = self.home("update", id=draft["id"], version=draft["version"], payload=PAYLOAD)["draft"]
        self.assertEqual(self.inspect(draft), {"status": "changed"})
        self.turn("Company on personal")
        self.assertEqual(self.inspect(changed), {"status": "changed"})
        self.turn("Company on habitat")
        self.assertEqual(self.inspect(changed)["outcome"], "local-only")
        self.turn("Company off")
        self.assertEqual(self.inspect(changed), {"status": "unavailable"})


if __name__ == "__main__":
    unittest.main()

