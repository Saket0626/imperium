"""Finite exact offline pack provenance, freshness and bookmark metadata."""

from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from imperium.pilot import studio_offline_library as library
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_offline_owner import OfflineOwnerTests


class OfflineLibraryTests(unittest.TestCase):
    def setUp(self):
        self.case = OfflineOwnerTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.f.now = datetime(2026, 11, 30, tzinfo=timezone.utc).timestamp()
        self.case.build_offline()
        self.case.session.close()
        self.store, self.owner = self.case.store, self.case.owner
        self.session = self.make(self.case.pilot)
        self.serial = 0

    def make(self, pilot):
        s = LocalVoiceSession(pilot, self.owner, browser_live=lambda: True, studio_origin=True)
        self.addCleanup(s.close)
        return s

    def frame(self, op, **values):
        self.serial += 1
        return {
            "type": "studio-offline-library",
            "operation": op,
            "scope": self.session.context_generation(),
            "generation": self.session.generation,
            "request": f"{self.serial:024x}",
            **values,
        }

    def call(self, op, selected=None, **values):
        return library.execute(self.session, self.frame(op, **values), selected)

    def choose(self, pack="science", topic="sky-color"):
        view = self.call("index")
        p = next(x for x in view["packs"] if x["pack"] == pack)
        item = next(t for t in p["topics"] if t["topic"] == topic)
        fields = {"pack": pack, "topic": topic, "digest": item["digest"]}
        frame = self.frame("inspect", **fields)
        result = library.execute(self.session, frame)
        return view, fields, frame, result, library.selection(self.session, frame, result)

    def turn(self, text, display=True):
        req = f"{self.session.generation + 1:024x}"
        g, e, t = self.session.begin(text, browser_request=req)
        r = self.session.generate(text, g, e, t)
        if display:
            self.assertTrue(self.session.acknowledge_displayed(g, req, len(r["text"])))

    def effects(self):
        with self.store.read_db() as db:
            return {
                t: [tuple(r) for r in db.execute(f"SELECT * FROM {t} ORDER BY rowid")]
                for t in (
                    "messages",
                    "memories",
                    "company_facts",
                    "home_drafts",
                    "tasks",
                    "receipts",
                    "usage",
                )
            }

    def test_actual_installed_coverage_and_exact_sources_no_fact_copies(self):
        before = self.effects()
        view, fields, frame, result, pending = self.choose()
        self.assertEqual([len(p["topics"]) for p in view["packs"]], [6, 7])
        self.assertEqual(result["record"]["facts"][0]["publisher"], "NASA Space Place")
        self.assertEqual(result["record"]["facts"][0]["value"], library.science.TOPICS[0].facts[0].value)
        self.assertTrue(all(f["reviewed_on"] == "2026-11-28" for f in result["record"]["facts"]))
        self.assertEqual(
            self.call("bookmark", **fields, selected_request=frame["request"]), {"status": "unavailable"}
        )
        saved = self.call("bookmark", selected=pending, **fields, selected_request=frame["request"])[
            "bookmark"
        ]
        self.assertEqual(saved["status"], "current")
        self.assertEqual(saved["record_digest"], fields["digest"])
        self.assertEqual(
            self.call("bookmark", selected=pending, **fields, selected_request=frame["request"]),
            {"status": "changed"},
        )
        self.assertEqual(self.effects(), before)
        with self.store.read_db() as db:
            row = db.execute("SELECT * FROM studio_offline_bookmarks").fetchone()
            self.assertEqual(
                set(row.keys()),
                {"account_id", "id", "pack", "topic", "version", "label", "record_digest", "saved"},
            )
            self.assertNotIn(result["record"]["facts"][0]["value"], str(tuple(row)))
        self.session.close()
        self.session = self.make(self.case.pilot)
        self.assertEqual(self.call("index")["bookmarks"], [saved])
        self.assertEqual(self.call("remove", id=saved["id"], digest="a" * 64), {"status": "changed"})
        self.assertEqual(self.call("remove", id=saved["id"], digest=saved["digest"])["status"], "removed")
        self.assertEqual(self.call("index")["bookmarks"], [])

    def test_stale_unknown_clock_pack_revision_no_silent_substitution(self):
        _, fields, frame, _, pending = self.choose("geography", "japan")
        saved = self.call("bookmark", selected=pending, **fields, selected_request=frame["request"])[
            "bookmark"
        ]
        with patch.object(library.geography, "VERSION", "synthetic-next-version"):
            view = self.call("index")
            self.assertEqual(view["bookmarks"][0]["status"], "changed")
            self.assertEqual(self.call("inspect", **fields), {"status": "changed"})
        self.session.close()
        self.case.f.now += 366 * 86400
        self.session = self.make(self.case.pilot)
        view, _, _, result, pending = self.choose("geography", "japan")
        self.assertEqual(view["bookmarks"][0]["status"], "stale")
        self.assertEqual(result["freshness"], "review-expired")
        self.assertEqual(result["record"]["facts"], [])
        self.assertIsNone(pending)
        self.session.close()
        self.case.f.now = datetime(2026, 11, 20, tzinfo=timezone.utc).timestamp()
        self.session = self.make(self.case.pilot)
        packs, rows = library.catalog(self.case.f.now)
        self.assertEqual(packs["science"]["freshness"], "clock-before-review")
        self.assertEqual(rows["science"]["sky-color"]["facts"], [])
        with self.assertRaises(ValueError):
            library.catalog(float("nan"))
        self.assertEqual(self.call("remove", id=saved["id"], digest=saved["digest"])["status"], "removed")

    def test_private_mode_peer_revoke_and_normal_excluded(self):
        _, fields, frame, _, pending = self.choose()
        self.turn("Company on habitat")
        self.assertEqual(self.call("index"), {"status": "unavailable"})
        self.assertEqual(
            self.call("bookmark", selected=pending, **fields, selected_request=frame["request"]),
            {"status": "unavailable"},
        )
        self.turn("Company off")
        peer = self.make(self.case.pilot)
        self.assertEqual(self.call("index"), {"status": "unavailable"})
        peer.close()
        self.turn("Priority mute", display=False)
        self.assertEqual(self.call("index"), {"status": "unavailable"})
        self.turn("Resume company")
        self.assertEqual(
            self.call("index", generation=self.session.generation - 1), {"status": "unavailable"}
        )
        self.session.close()
        self.session = self.make(self.case.f.pilot)
        self.assertEqual(self.call("index"), {"status": "unavailable"})
        self.session.close()
        self.session = self.make(self.case.pilot)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (self.owner,))
        self.assertEqual(self.call("index"), {"status": "unavailable"})
