"""Studio metadata is authenticated, bounded, and context/epoch scoped."""

from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.studio_state import PROTOCOL, snapshot


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "pilot.sqlite3")
        self.store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        self.store.set_provisioned("owner", verified=True)
        self.store.register("other", "+13125550103", "+13125550104", "AC" + "2" * 32, "America/Chicago")
        self.store.set_provisioned("other", verified=True)
        with self.store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
        self.pilot = Pilot(self.store, reasoner=None, sms_adapter=None, capabilities={})
        self.addCleanup(self.pilot.close)

    def session(self, account="owner", pilot=None):
        session = LocalVoiceSession(pilot or self.pilot, account)
        self.addCleanup(session.close)
        return session

    def link(self, db, account, event, *, context=None, generation=0, state="proposed"):
        task = self.store._enqueue(
            db,
            account,
            "action",
            {"name": "calendar.availability", "arguments": {"private": "not visible"}},
            event,
            state=state,
        )
        db.execute("INSERT INTO owner_action_links VALUES(?,?,?)", (account, event, task))
        if context is None:
            db.execute("INSERT INTO normal_turns VALUES(?,?,?)", (account, event, generation))
        else:
            db.execute(
                "INSERT INTO company_turns VALUES(?,?,?,?,NULL)", (account, event, context, generation)
            )
        return task

    def test_scoped_metadata_and_no_private_payload_or_cross_account(self):
        active = self.session()
        now = self.store.clock()
        with self.store.db() as db:
            normal = self.link(db, "owner", "normal")
            old_company = self.link(db, "owner", "old", context="habitat", generation=7)
            self.link(db, "other", "other-task")
        value = snapshot(active)
        self.assertEqual(value["account_kind"], "owner")
        self.assertEqual(value["time_zone"], "America/Chicago")
        self.assertEqual(value["google"]["state"], "unavailable")
        self.assertTrue(value["channel"]["bound"])
        self.assertFalse(value["channel"]["available"])
        self.assertEqual([row["id"] for row in value["tasks"]], [normal])
        self.assertNotIn("not visible", json.dumps(value))
        self.assertNotIn("owner", json.dumps(value["tasks"]))
        with self.store.db() as db:
            db.execute(
                "INSERT INTO company_state(account_id,context,enabled,generation,muted,updated) "
                "VALUES('owner','habitat',1,7,0,?)",
                (now,),
            )
        value = snapshot(active)
        self.assertEqual(value["context_generation"], 7)
        self.assertEqual([row["id"] for row in value["tasks"]], [old_company])
        with self.store.db() as db:
            db.execute("UPDATE accounts SET epoch=epoch+1 WHERE id='owner'")
        self.assertIsNone(snapshot(active))

    def test_local_profile_is_not_connected_or_external(self):
        crew = Store(Path(self.store.path).parent / "crew.sqlite3")
        crew.register_local("crew-test", "America/Chicago")
        crew_pilot = Pilot(crew, reasoner=None, sms_adapter=None, capabilities={})
        self.addCleanup(crew_pilot.close)
        value = snapshot(self.session("crew-test", crew_pilot), external_execution=True)
        self.assertEqual(value["account_kind"], "local")
        self.assertEqual(value["google"]["state"], "not-configured")
        self.assertFalse(value["channel"]["bound"])
        self.assertFalse(value["external_execution"])

    def test_authenticated_loopback_studio_ready_and_refresh(self):
        lab = BrowserVoiceLab(self.pilot, "owner", port=0)
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            port = server.socket.getsockname()[1]
            lab.port = port
            lab.origin = f"http://127.0.0.1:{port}"
            serving = threading.Thread(target=server.serve_forever, daemon=True)
            serving.start()
            try:
                with connect(f"ws://127.0.0.1:{port}/session", origin=lab.origin, proxy=None) as wire:
                    wire.send(json.dumps({"token": lab.token, "studio_protocol": PROTOCOL}))
                    ready = json.loads(wire.recv(timeout=4))
                    self.assertEqual(ready["type"], "ready")
                    self.assertEqual(ready["studio"]["protocol"], PROTOCOL)
                    wire.send(json.dumps({"type": "studio-state"}))
                    refreshed = json.loads(wire.recv(timeout=4))
                    self.assertEqual(refreshed["type"], "studio-state")
                    # Current quiet-rule estimates carry their actual local
                    # observation time; all other unchanged metadata is exact.
                    first_checked = ready["studio"]["quiet_hours"].pop("checked_at")
                    next_checked = refreshed["studio"]["quiet_hours"].pop("checked_at")
                    self.assertGreaterEqual(
                        datetime.fromisoformat(next_checked), datetime.fromisoformat(first_checked)
                    )
                    self.assertEqual(refreshed["studio"], ready["studio"])
            finally:
                lab.idle.wait(5)
                server.shutdown()
                serving.join(5)
