"""Read-only native route and exact-row evidence using a synthetic Messages schema."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from imperium.pilot.cli import main
from imperium.pilot.mac_messages import inspect_readiness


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
