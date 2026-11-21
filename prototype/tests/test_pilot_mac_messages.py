"""Read-only native route and exact-row evidence using a synthetic Messages schema."""

from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.messages_conversation import MessagesDelivery, MessagesOutboundRoute, MessagesRoute
from imperium.pilot.cli import main
from imperium.pilot.engine import Pilot
from imperium.pilot.mac_messages import MacMessagesInbox, inspect_readiness
from imperium.pilot.messages import MessagesChannel
from imperium.pilot.sqlite_reads import read_connection
from imperium.pilot.store import Store
from test_pilot_mac_attributed_text import HAS_TYPEDSTREAM, attributed_archive


PEER = "+13125550101"
LOGIN = "E:assistant@example.test"
MESSAGE = "C7FBB45F-AB56-4CE1-8B51-A2967247389E"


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
        self._verify_shared_intake()

    def _verify_shared_intake(self):
        store = Store(self.path.with_name("pilot.sqlite3"), clock=lambda: self.now)
        store.register("owner", PEER, "+13125550102", "1234567", "America/Chicago", sms_provider="bandwidth")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        outgoing = []

        def send(dispatch, text):
            outgoing.append((dispatch, text))
            return True

        channel = MessagesChannel(
            self.route,
            resolve=self.inbox.resolve,
            authorized=lambda _: self.grant,
            prepare=lambda route, _: MessagesOutboundRoute(route, "iMessage", True, False, send),
            verify_delivery=lambda proof: proof,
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
        native = "A3AB1EC2-F88D-4359-8ABE-B4808D53B916"
        for status in ("accepted", "delivered"):
            self.assertEqual(
                pilot.messages_delivery(
                    "owner", MessagesDelivery(self.route, dispatch, status, "iMessage", native)
                ),
                "reconciled",
            )
        self.assertEqual(store.task(dispatch)["state"], "delivered")
        self.assertFalse(pilot.run_once())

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
