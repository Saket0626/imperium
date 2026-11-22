"""Read-only native route and exact-row evidence using a synthetic Messages schema."""

from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.messages_conversation import MessagesDelivery, MessagesOutboundRoute, MessagesRoute
from imperium.pilot import privacy
from imperium.pilot.cli import main
from imperium.pilot.engine import Pilot
from imperium.pilot.mac_messages import (
    MacMessagesInbox,
    MacMessagesReceipts,
    MacMessagesWatcher,
    inspect_readiness,
)
from imperium.pilot.messages import MessagesChannel
from imperium.pilot.sqlite_reads import read_connection
from imperium.pilot.store import Store
from test_pilot_mac_attributed_text import HAS_TYPEDSTREAM, attributed_archive


PEER = "+13125550101"
LOGIN = "E:assistant@example.test"
MESSAGE = "C7FBB45F-AB56-4CE1-8B51-A2967247389E"
REPLY = "A3AB1EC2-F88D-4359-8ABE-B4808D53B916"
OTHER_REPLY = "FBA00771-A68A-4175-91DD-66E6A4C4019B"


class MacMessagesTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "Messages # fixture.db"
        self.binding = {"participant": PEER, "account_login": LOGIN}
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.executescript(
            """
            CREATE TABLE chat (guid TEXT, chat_identifier TEXT, service_name TEXT, account_login TEXT);
            CREATE TABLE handle (id TEXT, service TEXT);
            CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER);
            CREATE TABLE message (guid TEXT, service TEXT, is_from_me INTEGER, handle_id INTEGER,
                is_sent INTEGER, is_delivered INTEGER, date_delivered INTEGER, error INTEGER);
            CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
            """
        )
        # The schema contains no body, attachment, or display-name columns.
        self.write("INSERT INTO chat VALUES(?,?,?,?)", ("iMessage;-;" + PEER, PEER, "iMessage", LOGIN))
        self.write("INSERT INTO handle VALUES(?,?)", (PEER, "iMessage"))
        self.write("INSERT INTO chat_handle_join VALUES(1,1)")
        self.write("INSERT INTO message VALUES(?, 'iMessage', 1, 0, 1, 0, 0, 0)", (MESSAGE,))
        self.write("INSERT INTO chat_message_join VALUES(1,1)")

    def write(self, sql, args=()):
        with self.db:
            self.db.execute(sql, args)

    def read(self, *, guid=MESSAGE):
        binding = self.binding | ({"message_guid": guid} if guid is not None else {})
        return inspect_readiness(self.path, binding)

    def test_local_outbound_row_is_distinct_from_delivery_mark_and_handset(self):
        before = self.path.read_bytes()
        self.assertEqual(self.read(guid=None)["message_record"], "not-requested")
        self.assertEqual(
            self.read(),
            {"route": "matched", "message_record": "outbound-sent-locally", "handset_delivery": "unverified"},
        )
        self.assertEqual(self.path.read_bytes(), before)
        self.write("UPDATE message SET is_delivered=1")
        self.assertEqual(self.read()["message_record"], "outbound-sent-locally")
        self.write("UPDATE message SET date_delivered=1234567")
        self.assertEqual(self.read()["message_record"], "outbound-delivery-marked")
        self.assertEqual(self.read()["handset_delivery"], "unverified")
        self.write("UPDATE message SET is_sent=0")
        self.assertEqual(self.read()["message_record"], "outbound-pending")
        self.write("UPDATE message SET error=4")
        self.assertEqual(self.read()["message_record"], "outbound-error-recorded")

    def test_wrong_alias_group_or_carrier_cannot_match_the_bound_route(self):
        self.write("UPDATE chat SET account_login='E:other@example.test'")
        self.assertEqual(self.read()["route"], "route-mismatch")
        self.write("UPDATE chat SET account_login=?", (LOGIN,))
        self.write("UPDATE chat SET service_name='RCS'")
        self.assertEqual(self.read()["route"], "route-mismatch")
        self.write("UPDATE chat SET service_name='iMessage'")
        self.write("INSERT INTO handle VALUES('+13125550102','iMessage')")
        self.write("INSERT INTO chat_handle_join VALUES(1,2)")
        self.assertEqual(self.read()["route"], "participant-mismatch")
        self.assertEqual(self.read()["message_record"], "not-checked")

    def test_resolves_inbound_by_exact_guid_sender_and_unique_chat(self):
        self.write("UPDATE message SET is_from_me=0, handle_id=1")
        self.assertEqual(self.read()["message_record"], "inbound-observed")
        self.assertEqual(self.read(guid="F17B-OTHER")["message_record"], "missing")
        self.write("UPDATE message SET handle_id=2")
        self.assertEqual(self.read()["message_record"], "route-mismatch")
        self.write("UPDATE message SET handle_id=1, service='SMS'")
        self.assertEqual(self.read()["message_record"], "route-mismatch")
        self.write("UPDATE message SET service='iMessage'")
        self.write("INSERT INTO chat_message_join VALUES(2,1)")
        self.assertEqual(self.read()["message_record"], "route-mismatch")

    def test_duplicate_chat_and_message_guids_refuse_unambiguous_evidence(self):
        self.write("INSERT INTO message SELECT * FROM message WHERE rowid=1")
        self.assertEqual(self.read()["message_record"], "ambiguous")
        self.write("INSERT INTO chat SELECT * FROM chat WHERE rowid=1")
        self.assertEqual(self.read()["route"], "ambiguous")

    def test_unknown_schema_and_missing_database_do_not_create_a_journal(self):
        path = self.path.with_name("unknown.db")
        self.assertEqual(inspect_readiness(path, self.binding)["route"], "unreadable")
        self.assertFalse(path.exists())
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE chat (guid TEXT)")
        self.assertEqual(inspect_readiness(path, self.binding)["route"], "schema-unverified")
        self.write("ALTER TABLE message RENAME TO unknown_messages")
        self.assertEqual(self.read()["route"], "matched")
        self.assertEqual(self.read()["message_record"], "schema-unverified")

    def test_reads_latest_wal_commit_without_checking_other_messages(self):
        self.assertEqual(self.db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        self.write("UPDATE message SET is_delivered=1, date_delivered=42")
        path = self.path.with_name(self.path.name + "-wal")
        before = path.read_bytes()
        self.assertEqual(self.read()["message_record"], "outbound-delivery-marked")
        self.assertEqual(path.read_bytes(), before)

    def test_cli_works_without_pilot_config_and_keeps_identifiers_private(self):
        binding = self.path.with_name("private.json")
        binding.write_text(json.dumps(self.binding | {"message_guid": MESSAGE}), encoding="utf-8")
        argv = ["imessage-readiness", "--database", str(self.path), "--binding-file", str(binding)]
        out, err = StringIO(), StringIO()
        with patch("imperium.pilot.cli.read_config", side_effect=AssertionError), redirect_stdout(out):
            self.assertEqual(main(argv), 0)
        self.assertEqual(json.loads(out.getvalue())["route"], "matched")
        for private in (PEER, LOGIN, MESSAGE, str(self.path)):
            self.assertNotIn(private, out.getvalue())
        binding.write_text(json.dumps(self.binding | {"message_guid": None}), encoding="utf-8")
        with redirect_stderr(err):
            self.assertEqual(main(argv), 2)
        self.assertNotIn(PEER, err.getvalue())


class MacMessagesInboxTests(unittest.TestCase):
    write = MacMessagesTests.write

    def setUp(self):
        MacMessagesTests.setUp(self)
        self.now = 1794900000.0
        self.cutoff = self.now - 60
        self.route = MessagesRoute("assistant", "owner-thread", "owner")
        self.grant = "current-grant"
        self.db.executescript(
            """
            ALTER TABLE message ADD date INTEGER;
            ALTER TABLE message ADD item_type INTEGER DEFAULT 0;
            ALTER TABLE message ADD associated_message_type INTEGER DEFAULT 0;
            ALTER TABLE message ADD date_edited INTEGER DEFAULT 0;
            ALTER TABLE message ADD date_retracted INTEGER DEFAULT 0;
            ALTER TABLE message ADD cache_has_attachments INTEGER DEFAULT 0;
            ALTER TABLE message ADD text TEXT;
            ALTER TABLE message ADD attributedBody BLOB;
            """
        )
        self.write(
            "UPDATE message SET is_from_me=0, handle_id=1, date=?, text=?",
            (self.apple_time(self.now - 5), "Tell me about orchids."),
        )
        self.inbox = MacMessagesInbox(
            self.path,
            route=self.route,
            participant=PEER,
            account_login=LOGIN,
            grant=self.grant,
            input_since=self.cutoff,
            authorized=lambda _: self.grant,
            clock=lambda: self.now,
        )

    @staticmethod
    def apple_time(unix):
        return int((unix - 978307200) * 1_000_000_000)

    def test_only_authorized_fresh_direct_text_reaches_shared_intake(self):
        self._verify_shared_intake()

    @unittest.skipUnless(HAS_TYPEDSTREAM, "optional Mac Messages archive reader")
    def test_fresh_attributed_text_reaches_the_same_shared_intake(self):
        self.write(
            "UPDATE message SET text=NULL, attributedBody=?",
            (attributed_archive("Tell me about orchids."),),
        )
        self._verify_shared_intake(watch=True)

    def pilot_fixture(self, *, use_mac_receipts=False):
        store = Store(self.path.with_name("pilot.sqlite3"), clock=lambda: self.now)
        store.register("owner", PEER, "+13125550102", "1234567", "America/Chicago", sms_provider="bandwidth")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        outgoing = []

        def send(dispatch, text):
            outgoing.append((dispatch, text))
            return True

        def passthrough(proof):
            return proof

        verify_delivery = passthrough
        if use_mac_receipts:
            self.acceptance = {}
            self.mac_receipts = MacMessagesReceipts(
                self.inbox, store, "owner", resolve_acceptance=self.acceptance.get
            )
            verify_delivery = self.mac_receipts.resolve
        channel = MessagesChannel(
            self.route,
            resolve=self.inbox.resolve,
            authorized=lambda _: self.grant,
            prepare=lambda route, _: MessagesOutboundRoute(route, "iMessage", True, False, send),
            verify_delivery=verify_delivery,
            require_native_receipt=True,
        )
        model_history = []

        def respond(**context):
            model_history.extend(context["history"])
            return {"action": None, "reply": "Orchids are a diverse family of flowering plants."}, {}

        pilot = Pilot(
            store,
            reasoner=SimpleNamespace(respond=respond),
            sms_adapter=None,
            messages={"owner": channel},
            daily_model_calls=4,
        )
        return pilot, model_history, outgoing

    def _verify_shared_intake(self, *, watch=False):
        pilot, model_history, outgoing = self.pilot_fixture()
        store = pilot.store
        if watch:
            self.assertEqual(MacMessagesWatcher(self.inbox, pilot, "owner").poll_once(), {"accepted": 1})
        else:
            self.assertEqual(pilot.ingest_messages("owner", MESSAGE), "accepted")
        self.assertEqual(pilot.ingest_messages("owner", MESSAGE.lower()), "duplicate")
        self.assertTrue(pilot.run_once())
        self.assertTrue(pilot.run_once())
        ((dispatch, reply),) = outgoing
        self.assertEqual(model_history[-1]["content"], "Tell me about orchids.")
        self.assertIn("flowering plants", reply)
        with store.db() as db:
            row = db.execute("SELECT imessage_sent_at,rcs_sent_at FROM receipts").fetchone()
        self.assertEqual(tuple(row), (self.now - 5, None))
        for status in ("accepted", "delivered"):
            self.assertEqual(
                pilot.messages_delivery(
                    "owner", MessagesDelivery(self.route, dispatch, status, "iMessage", REPLY)
                ),
                "reconciled",
            )
        self.assertEqual(store.task(dispatch)["state"], "delivered")
        self.assertFalse(pilot.run_once())

    def add_message(self, guid, sent_at, text, *, chat_id=1):
        with self.db:
            row = self.db.execute(
                "INSERT INTO message(guid,service,is_from_me,handle_id,date,text) VALUES(?,'iMessage',0,1,?,?)",
                (guid, self.apple_time(sent_at), text),
            )
            if chat_id is not None:
                self.db.execute("INSERT INTO chat_message_join VALUES(?,?)", (chat_id, row.lastrowid))
        return row.lastrowid

    def test_watcher_sees_late_wal_link_and_restart_skips_received_bodies(self):
        self.db.execute("PRAGMA journal_mode=WAL")
        pilot, model_history, outgoing = self.pilot_fixture()
        watcher = MacMessagesWatcher(self.inbox, pilot, "owner")
        self.write("DELETE FROM chat_message_join WHERE message_id=1")
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("INSERT INTO chat_message_join VALUES(1,1)")
            self.assertEqual(watcher.poll_once(), {})
            writer.commit()
        self.assertEqual(watcher.poll_once(), {"accepted": 1})
        restarted = MacMessagesWatcher(self.inbox, pilot, "owner")
        with patch.object(
            pilot, "ingest_messages", side_effect=AssertionError("received GUID re-entered intake")
        ):
            self.assertEqual(watcher.poll_once(), {})
            self.assertEqual(restarted.poll_once(), {})
        self.assertEqual(outgoing, [])
        self.assertTrue(pilot.run_once())
        self.assertTrue(pilot.run_once())
        self.assertFalse(pilot.run_once())
        self.assertEqual(model_history[-1]["content"], "Tell me about orchids.")
        self.assertEqual(len(outgoing), 1)

    def test_watcher_pages_and_revisits_unfinished_rows_without_admitting_stale_input(self):
        pilot, _, _ = self.pilot_fixture()
        watcher = MacMessagesWatcher(self.inbox, pilot, "owner")
        self.write("UPDATE message SET date=?, text=NULL", (self.apple_time(self.now - 30),))
        for ix in range(31):
            self.add_message(f"empty-{ix}", self.now - 29, None)
        self.add_message("next-page", self.now - 5, "My new request")
        self.add_message("wrong-thread", self.now - 1, "Private other chat", chat_id=2)
        self.add_message("expired", self.now - 301, "Expired history")
        self.assertEqual(watcher.poll_once(), {"refused": 32})
        self.write("UPDATE message SET text='An older synced request' WHERE rowid=1")
        self.assertEqual(watcher.poll_once(), {"accepted": 1})
        self.assertEqual(watcher.poll_once(), {"stale-inbound": 1, "refused": 31})
        self.assertEqual([row["content"] for row in pilot.store.history("owner")], ["My new request"])

    def test_watcher_wraps_to_find_delayed_lower_rowid_at_same_send_time(self):
        pilot, _, _ = self.pilot_fixture()
        watcher = MacMessagesWatcher(self.inbox, pilot, "owner")
        self.write("DELETE FROM chat_message_join")
        for ix in range(32):
            self.add_message(f"other-{ix}", self.now - 5, None)
        self.assertEqual(watcher.poll_once(), {"refused": 32})
        self.write("INSERT INTO chat_message_join VALUES(1,1)")
        self.assertEqual(watcher.poll_once(), {})
        self.assertEqual(watcher.poll_once(), {"accepted": 1, "refused": 31})

    def test_watcher_only_sends_valid_scoped_identifiers_to_resolver(self):
        pilot, _, _ = self.pilot_fixture()
        watcher = MacMessagesWatcher(self.inbox, pilot, "owner")
        self.write("UPDATE message SET date_retracted=1 WHERE rowid=1")
        self.add_message("other-thread", self.now - 5, "Other chat", chat_id=2)
        self.add_message("has spaces", self.now - 4, "Bad GUID")
        self.add_message("too-early", self.cutoff - 1, "Pre-grant")
        self.add_message("too-late", self.now + 31, "Future")
        self.add_message("valid", self.now - 1, "Keep this one")
        with patch.object(pilot, "ingest_messages", wraps=pilot.ingest_messages) as intake:
            self.assertEqual(watcher.poll_once(), {"refused": 1, "accepted": 1})
        self.assertEqual([call.args[1] for call in intake.call_args_list], [MESSAGE.lower(), "valid"])
        self.assertEqual([row["content"] for row in pilot.store.history("owner")], ["Keep this one"])

    def test_watcher_checks_grant_before_opening_database_and_stops(self):
        pilot, _, _ = self.pilot_fixture()
        watcher = MacMessagesWatcher(self.inbox, pilot, "owner")
        stop = Event()
        with patch.object(self.inbox, "_watch_page", side_effect=AssertionError("opened without grant")):
            stop.set()
            self.assertEqual(watcher.poll_once(stop=stop), {})
            stop.clear()
            self.grant = "rotated-grant"
            self.assertEqual(watcher.poll_once(), {"inactive": 1})
        self.grant = "current-grant"
        with patch.object(stop, "wait", side_effect=lambda _: stop.set()) as wait:
            watcher.run(stop)
            wait.assert_called_once_with(1)
        self.assertEqual(len(pilot.store.history("owner")), 1)

    def test_watcher_defers_missing_schema_then_recovers_without_an_advanced_cursor(self):
        pilot, _, _ = self.pilot_fixture()
        watcher = MacMessagesWatcher(self.inbox, pilot, "owner")
        self.write("ALTER TABLE chat_message_join RENAME TO unseen_links")
        self.assertEqual(watcher.poll_once(), {"unavailable": 1})
        self.write("ALTER TABLE unseen_links RENAME TO chat_message_join")
        self.assertEqual(watcher.poll_once(), {"accepted": 1})

    def test_watcher_cannot_admit_an_old_page_to_a_replaced_relay(self):
        pilot, _, _ = self.pilot_fixture()
        watcher = MacMessagesWatcher(self.inbox, pilot, "owner")
        original = pilot.messages["owner"]
        replacement = MessagesChannel(
            self.route,
            resolve=lambda _: self.fail("old candidate reached a different resolver"),
            authorized=lambda _: self.grant,
            prepare=lambda *_: None,
            verify_delivery=lambda _: None,
        )

        def swap(*args):
            pending = get_pending(*args)
            pilot.messages["owner"] = replacement
            return pending

        get_pending = original.unseen_ingress
        with patch.object(original, "unseen_ingress", side_effect=swap):
            self.assertEqual(watcher.poll_once(), {"refused": 1})
        self.assertEqual(watcher.poll_once(), {"inactive": 1})
        self.assertEqual(pilot.store.history("owner"), [])

    def issued_reply(self, *, company=False):
        pilot, _, outgoing = self.pilot_fixture(use_mac_receipts=True)
        if company:
            start = "56F5904B-5251-47AA-AFD5-9E271CC1885E"
            self.add_message(start, self.now - 6, "Company on habitat")
            self.assertEqual(pilot.ingest_messages("owner", start), "accepted")
            self.assertTrue(pilot.store.finish(pilot.store.claim(), "verified"))
        self.assertEqual(MacMessagesWatcher(self.inbox, pilot, "owner").poll_once(), {"accepted": 1})
        self.assertTrue(pilot.run_once())
        self.assertTrue(pilot.run_once())
        ((operation, text),) = outgoing
        for guid in (REPLY, OTHER_REPLY):
            rowid = self.add_message(guid, self.now - 1, text)
            self.write("UPDATE message SET is_from_me=1, is_sent=1, error=0 WHERE rowid=?", (rowid,))
        self.assertEqual(pilot.store.task(operation)["state"], "uncertain")
        return pilot, outgoing, operation

    def accept_reply(self, pilot, operation):
        accepted = MessagesDelivery(self.route, operation, "accepted", "iMessage", REPLY)
        event = object()
        self.acceptance[event] = accepted
        self.assertEqual(pilot.messages_delivery("owner", event), "reconciled")
        self.assertEqual(pilot.store.task(operation)["state"], "submitted")

    def reopen_receipt_watcher(self, path):
        reopened = Store(path, clock=lambda: self.now)
        receipts = MacMessagesReceipts(self.inbox, reopened, "owner", resolve_acceptance=lambda _: None)
        pilot = Pilot(
            reopened,
            reasoner=None,
            sms_adapter=None,
            messages={
                "owner": MessagesChannel(
                    self.route,
                    resolve=self.inbox.resolve,
                    authorized=lambda _: self.grant,
                    prepare=lambda *_: self.fail("transport retried"),
                    verify_delivery=receipts.resolve,
                    require_native_receipt=True,
                )
            },
        )
        return pilot, receipts

    def test_delivery_requires_bound_guid_and_observes_exact_wal_commit_after_restart(self):
        pilot, outgoing, operation = self.issued_reply()
        self.assertEqual(self.db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        self.write(
            "UPDATE message SET is_delivered=1, date_delivered=? WHERE guid=?",
            (self.apple_time(self.now), OTHER_REPLY),
        )
        self.assertEqual(self.mac_receipts.poll_once(pilot), {})
        self.assertEqual(pilot.messages_delivery("owner", operation), "refused")
        untrusted = MessagesDelivery(self.route, operation, "accepted", "iMessage", REPLY)
        self.assertEqual(pilot.messages_delivery("owner", untrusted), "refused")
        self.accept_reply(pilot, operation)
        self.assertEqual(self.mac_receipts.poll_once(pilot), {"refused": 1})
        self.assertEqual(pilot.store.task(operation)["state"], "submitted")

        pilot, receipts = self.reopen_receipt_watcher(pilot.store.path)
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute(
                "UPDATE message SET is_delivered=1,date_delivered=? WHERE guid=?",
                (self.apple_time(self.now), REPLY),
            )
            self.assertEqual(receipts.poll_once(pilot), {"refused": 1})
            writer.commit()
        stop = Event()
        with patch.object(stop, "wait", side_effect=lambda _: stop.set()):
            MacMessagesWatcher(self.inbox, pilot, "owner").run(stop, receipts=receipts)
        self.assertEqual(receipts.poll_once(pilot), {})
        self.assertEqual(pilot.store.task(operation)["state"], "delivered")
        self.assertEqual(pilot.store.task(operation)["native_message_id"], REPLY.lower())
        self.assertFalse(pilot.run_once())
        self.assertEqual(len(outgoing), 1)

    def test_bound_imessage_can_reconcile_after_company_erasure_starts(self):
        pilot, outgoing, operation = self.issued_reply(company=True)
        self.accept_reply(pilot, operation)
        job = privacy.erase_company(pilot.store, "owner", "habitat")
        self.assertEqual(job["state"], "awaiting-reconciliation")
        self.assertEqual(job["unresolved_tasks"], [operation])
        saved = pilot.store.task(operation)
        self.assertEqual((saved["state"], saved["native_message_id"]), ("uncertain", REPLY.lower()))
        accepted = saved["result"]
        self.assertEqual(accepted["provider_message_id"], REPLY.lower())

        pilot, receipts = self.reopen_receipt_watcher(pilot.store.path)
        self.write(
            "UPDATE message SET is_delivered=1,date_delivered=? WHERE guid=?",
            (self.apple_time(self.now), OTHER_REPLY),
        )
        self.assertEqual(receipts.poll_once(pilot).get("reconciled", 0), 0)
        pending = privacy.erase_company(pilot.store, "owner", None, resume_job=job["job_id"])
        self.assertFalse(pending["local_content_erased"])
        self.assertEqual(pilot.store.task(operation)["state"], "uncertain")
        self.assertFalse(pilot.run_once())

        self.write(
            "UPDATE message SET is_delivered=1,date_delivered=? WHERE guid=?",
            (self.apple_time(self.now), REPLY),
        )
        with pilot.store.db() as db:
            db.execute(
                "UPDATE tasks SET result=json_remove(result,'$.provider_message_id') WHERE id=?", (operation,)
            )
        self.assertIsNone(receipts.resolve(operation))
        self.assertEqual(receipts.poll_once(pilot), {})
        with pilot.store.db() as db:
            db.execute("UPDATE tasks SET result=? WHERE id=?", (json.dumps(accepted), operation))
        self.assertEqual(receipts.poll_once(pilot), {"reconciled": 1})
        self.assertEqual(pilot.store.task(operation)["state"], "delivered")
        complete = privacy.erase_company(pilot.store, "owner", None, resume_job=job["job_id"])
        self.assertTrue(complete["local_content_erased"])
        saved = pilot.store.task(operation)
        self.assertEqual((saved["state"], saved["stage"]), ("delivered", "erased"))
        self.assertEqual(saved["args"], {"content_erased": True})
        self.assertIsNone(saved["native_message_id"])
        self.assertEqual(receipts.poll_once(pilot), {})
        self.assertFalse(pilot.run_once())
        self.assertEqual(len(outgoing), 1)
        text = outgoing[0][1]
        self.assertNotIn(text.encode(), Path(pilot.store.path).read_bytes())
        self.assertEqual(
            self.db.execute("SELECT text FROM message WHERE guid=?", (REPLY,)).fetchone()[0], text
        )

    def test_delivery_keeps_invalid_or_ambiguous_native_rows_pending(self):
        pilot, _, operation = self.issued_reply()
        self.accept_reply(pilot, operation)
        self.write(
            "UPDATE message SET is_delivered=1,date_delivered=? WHERE guid=?",
            (self.apple_time(self.now), REPLY),
        )
        for column, invalid, valid in (
            ("is_from_me", 0, 1),
            ("is_sent", 0, 1),
            ("service", "SMS", "iMessage"),
            ("error", 4, 0),
            ("date", self.apple_time(self.cutoff - 1), self.apple_time(self.now - 1)),
            ("date_delivered", self.apple_time(self.now - 2), self.apple_time(self.now)),
            ("date_delivered", self.apple_time(self.now + 31), self.apple_time(self.now)),
        ):
            with self.subTest(column=column, invalid=invalid):
                self.write(f"UPDATE message SET {column}=? WHERE guid=?", (invalid, REPLY))
                self.assertEqual(self.mac_receipts.poll_once(pilot), {"refused": 1})
                self.assertEqual(pilot.store.task(operation)["state"], "submitted")
                self.write(f"UPDATE message SET {column}=? WHERE guid=?", (valid, REPLY))
        self.write("INSERT INTO message(guid) VALUES(?)", (REPLY.lower(),))
        self.assertEqual(self.mac_receipts.poll_once(pilot), {"refused": 1})
        self.write("DELETE FROM message WHERE guid=?", (REPLY.lower(),))
        self.write("INSERT INTO chat_message_join VALUES(2,2)")
        self.assertEqual(self.mac_receipts.poll_once(pilot), {"refused": 1})
        self.write("DELETE FROM chat_message_join WHERE chat_id=2")
        self.assertEqual(self.mac_receipts.poll_once(pilot), {"reconciled": 1})

    def test_delivery_grant_rotation_prevents_lookup_and_cross_grant_reconciliation(self):
        pilot, _, operation = self.issued_reply()
        self.accept_reply(pilot, operation)
        self.grant = "second-grant"
        with patch("imperium.pilot.mac_messages.read_connection", side_effect=AssertionError):
            self.assertEqual(self.mac_receipts.poll_once(pilot), {"inactive": 1})
            self.assertEqual(pilot.messages_delivery("owner", operation), "refused")
            inbox = MacMessagesInbox(
                self.path,
                route=self.route,
                participant=PEER,
                account_login=LOGIN,
                grant=self.grant,
                input_since=self.cutoff,
                authorized=lambda _: self.grant,
                clock=lambda: self.now,
            )
            receipts = MacMessagesReceipts(inbox, pilot.store, "owner", resolve_acceptance=lambda _: None)
            self.assertIsNone(receipts.resolve(operation))
        self.assertEqual(pilot.store.task(operation)["state"], "submitted")

    def test_plain_text_has_precedence_and_oversized_rows_never_use_the_archive(self):
        proof = self.inbox.resolve(MESSAGE)
        with patch("imperium.pilot.mac_messages.decode_attributed_text") as decoder:
            self.assertEqual(proof.read_text(), "Tell me about orchids.")
            self.write("UPDATE message SET attributedBody=?, text=?", (b"archive", "x" * 1025))
            self.assertEqual(proof.read_text(), "")
            self.write("UPDATE message SET attributedBody=zeroblob(65537), text=NULL")
            self.assertEqual(proof.read_text(), "")
            decoder.assert_not_called()

    def test_opt_in_timestamp_and_message_type_checks_precede_body_read(self):
        for column, bad, normal in (
            ("date", self.apple_time(self.cutoff), self.apple_time(self.now - 5)),
            ("date", self.apple_time(self.now + 31), self.apple_time(self.now - 5)),
            ("date_edited", 1, 0),
            ("date_retracted", 1, 0),
            ("associated_message_type", 2000, 0),
            ("cache_has_attachments", 1, 0),
            ("is_from_me", 1, 0),
            ("service", "SMS", "iMessage"),
        ):
            with self.subTest(column=column, value=bad):
                self.write(f"UPDATE message SET {column}=?", (bad,))
                self.assertIsNone(self.inbox.resolve(MESSAGE))
                self.write(f"UPDATE message SET {column}=?", (normal,))
        self.write("INSERT INTO chat_message_join VALUES(2,1)")
        self.assertIsNone(self.inbox.resolve(MESSAGE))

    def test_schema_without_retraction_column_still_rejects_edits_and_missing_text(self):
        self.write("ALTER TABLE message DROP COLUMN date_retracted")
        proof = self.inbox.resolve(MESSAGE)
        self.assertIsNotNone(proof)
        self.assertEqual(proof.read_text(), "Tell me about orchids.")
        self.write("UPDATE message SET date_edited=1")
        self.assertIsNone(self.inbox.resolve(MESSAGE))
        self.write("UPDATE message SET date_edited=0,text=NULL")
        self.assertEqual(proof.read_text(), "")

    def test_lazy_body_revalidates_exact_membership_and_grant(self):
        reads = []

        @contextmanager
        def observed(*args, **kwargs):
            with read_connection(*args, **kwargs) as db:

                def authorize(action, table, column, *_):
                    if (
                        action == sqlite3.SQLITE_READ
                        and table == "message"
                        and column in ("text", "attributedBody")
                    ):
                        reads.append(column)
                    return sqlite3.SQLITE_OK

                db.set_authorizer(authorize)
                yield db

        with patch("imperium.pilot.mac_messages.read_connection", observed):
            proof = self.inbox.resolve(MESSAGE)
            self.assertIsNotNone(proof)
            self.assertEqual(reads, [])
            self.write("UPDATE chat SET account_login='E:other@example.test'")
            self.assertEqual(proof.read_text(), "")
            self.assertEqual(reads, [])
            self.write("UPDATE chat SET account_login=?", (LOGIN,))
            self.grant = "rotated-grant"
            self.assertEqual(proof.read_text(), "")
            self.assertEqual(reads, [])
            self.assertIsNone(self.inbox.resolve(MESSAGE))
