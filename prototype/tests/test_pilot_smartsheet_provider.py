"""Exact selected Smartsheet metadata and own channel proof using actual disposable HTTP."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import unittest
import requests
from cryptography.fernet import Fernet
from imperium.pilot import smartsheet_provider as p
from imperium.pilot.smartsheet_connection import SmartsheetConnectionStore
from imperium.pilot.smartsheet_plan import exact_arguments
from test_pilot_google_workspace_provider import FixtureServer, provider

ACCOUNT = "fixture-owner"
SUBJECT = "48569348493401200"
SMART_ACCOUNT = "122454719915908"
CLIENT = "fixture-smartsheet-client"
HOST = "api.smartsheet.com"
SHEET = "9007199254740993"
ROW = "9007199254740995"
COLUMN = "9007199254740997"
TOKEN = "fixture-smartsheet-oauth-value"
PRIVATE = "Private cell <img src=x onerror=forbidden()>"
EMAIL = "private-smartsheet-owner@example.invalid"
LINK = "https://example.invalid/private"
NOW = 1795899600.0
EXACT = f'Read Smartsheet cell sheet ID "{SHEET}" row ID "{ROW}" column ID "{COLUMN}"'
ARGS = {"sheet_id": SHEET, "row_id": ROW, "column_id": COLUMN}
IDENTITY = "/2.0/users/me"
CELL_PATH = "/2.0/sheets/" + SHEET
META = {
    "sheet_title": "Private fixture sheet",
    "column_title": "Selected quantity",
    "row_number": 17,
    "cell_kind": "text",
    "value": PRIVATE,
    "sheet_version": "44",
}


def identity(**changes):
    return provider(
        IDENTITY,
        {
            "id": int(SUBJECT),
            "account": {"id": int(SMART_ACCOUNT), "name": "Private org"},
            "licensedSheetCreator": True,
            "email": EMAIL,
            "firstName": "Private name",
            "workPhone": "private phone",
        }
        | changes,
    )


def cell(*, cell_fields=None, column_fields=None, row_fields=None, **changes):
    cc = (
        {"columnId": int(COLUMN), "value": PRIVATE, "displayValue": PRIVATE}
        if cell_fields is None
        else cell_fields
    )
    column = {
        "id": int(COLUMN),
        "title": "Selected quantity",
        "type": "TEXT_NUMBER",
        "index": 2,
        "width": 180,
        "validation": False,
        "version": 0,
    } | (column_fields or {})
    row = {"id": int(ROW), "rowNumber": 17, "cells": [cc], "modifiedAt": "2026-11-29T15:00:00Z"} | (
        row_fields or {}
    )
    return provider(
        CELL_PATH,
        {
            "id": int(SHEET),
            "ownerId": int(SUBJECT),
            "accessLevel": "OWNER",
            "name": "Private fixture sheet",
            "owner": EMAIL,
            "permalink": LINK,
            "version": 44,
            "columns": [column],
            "rows": [row],
            "totalRowCount": 200,
            "hasSummaryFields": False,
        }
        | changes,
    )


def sequence(*responses):
    return [identity(), *(responses or (cell(), cell())), identity()]


def credentials(now=NOW):
    return {
        "subject": SUBJECT,
        "smartsheet_account_id": SMART_ACCOUNT,
        "client_id": CLIENT,
        "api_host": HOST,
        "sheet_id": SHEET,
        "row_id": ROW,
        "column_id": COLUMN,
        "scopes": sorted(p.SCOPES),
        "access_token": TOKEN,
        "expires_at": now + 1800,
    }


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        split = urlsplit(url)
        paths = {IDENTITY: HOST, CELL_PATH: HOST}
        if (
            method != "GET"
            or split.scheme != "https"
            or paths.get(split.path) != split.netloc
            or split.query
            or split.fragment
            or self.trust_env
            or self.verify is not True
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(k in kwargs for k in ("json", "data", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected fixture request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + split.path, **kwargs
        )


def check_calls(calls):
    assert [c["path"] for c in calls] == [x[0] for x in sequence()]
    for c in calls:
        assert c["params"] == (
            {"include": ["ownerInfo"], "rowIds": [ROW], "columnIds": [COLUMN], "level": ["2"]}
            if c["path"] == CELL_PATH
            else {}
        )
        assert c["method"] == "GET" and c["authorization"] == "Bearer " + TOKEN and c["cookie"] is None


class SmartsheetProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.epoch = 0

        def change(*_):
            self.epoch += 1
            return self.epoch

        self.manager = SmartsheetConnectionStore(
            Path(tmp.name),
            Fernet.generate_key(),
            current_epoch=lambda _: self.epoch,
            on_change=change,
            clock=lambda: NOW,
        )
        self.manager.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=credentials())
        self.grant = self.manager.load(ACCOUNT)

    @contextmanager
    def fixture(self, responses, grant=None):
        server = FixtureServer(responses)
        server.thread.start()
        with LocalSession(server) as session:
            connector = p.SmartsheetConnector(
                ACCOUNT,
                SUBJECT,
                SMART_ACCOUNT,
                CLIENT,
                HOST,
                SHEET,
                ROW,
                COLUMN,
                self.grant.revision,
                self.grant.account_epoch,
                lambda _: self.grant if grant is None else grant,
                transient_output=True,
                session=session,
                clock=lambda: NOW,
            )
            try:
                yield server, connector
            finally:
                connector.close()
                server.close()
                self.assertFalse(server.unexpected)
                self.assertFalse(server.responses)

    def test_exact_owner_literal_and_revoke(self):
        self.assertEqual(exact_arguments(EXACT, p.CELL_GET), ARGS)
        with self.fixture(sequence()) as (server, c):
            e = c.execute(p.CELL_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            self.assertEqual(
                p.transient_display(p.CELL_GET, ARGS, e),
                {"metadata_retention": "transient-only", "cell": META, "formula_evaluated": False},
            )
            for secret in (TOKEN, EMAIL, LINK, "Private org", "Private name", "private phone"):
                self.assertNotIn(secret, str(e))
            self.assertNotIn(PRIVATE, str(p.durable_audit_receipt(p.CELL_GET, ARGS, e)))
        self.manager.revoke(ACCOUNT, expected_revision=self.grant.revision, expected_epoch=self.epoch)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_number_and_empty_and_checkbox_preserve_type(self):
        # Actual HTTP fixture serializes int exactly; 2^53+1 must remain exact.
        for column, fields, kind, val in (
            ({}, {"columnId": int(COLUMN), "value": 9007199254740993}, "number", "9007199254740993"),
            ({}, {"columnId": int(COLUMN), "value": 123.456789}, "number", "123.456789"),
            ({}, {"columnId": int(COLUMN)}, "empty", None),
            ({"type": "CHECKBOX"}, {"columnId": int(COLUMN), "value": False}, "boolean", False),
        ):
            with self.fixture(
                sequence(
                    cell(cell_fields=fields, column_fields=column),
                    cell(cell_fields=fields, column_fields=column),
                )
            ) as (_, c):
                e = c.execute(p.CELL_GET, ARGS, "fixture", lambda: True)
                self.assertEqual(e.data["cell"], META | {"cell_kind": kind, "value": val})

    def test_scope_host_subject_account_target_and_expiry_preflight(self):
        for changes in (
            {"scopes": frozenset({"READ_SHEETS", "WRITE_SHEETS"})},
            {"api_host": "evil.invalid"},
            {"subject": "12"},
            {"smartsheet_account_id": "13"},
            {"client_id": "wrong"},
            {"sheet_id": "11"},
            {"row_id": "11"},
            {"column_id": "11"},
            {"expires_at": NOW - 1},
            {"expires_at": NOW + p.MAX_LEASE + 1},
        ):
            with self.fixture([], replace(self.grant, **changes)) as (server, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.CELL_GET, ARGS, "fixture", lambda: True)
                self.assertFalse(server.calls)

    def test_identity_before_cell_deny(self):
        for response in (
            identity(id=12),
            identity(account={"id": 13}),
            identity(licensedSheetCreator=False),
            identity(data=[{"id": 123}]),
        ):
            with self.fixture([response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.CELL_GET, ARGS, "fixture", lambda: True)

    def test_wrong_owner_scope_columns_rows_formula_and_nonliteral_deny(self):
        for response in (
            cell(ownerId=12),
            cell(accessLevel="ADMIN"),
            cell(id=12),
            cell(rows=[]),
            cell(columns=[]),
            cell(workspace={"id": 12}),
            cell(summary={"fields": []}),
            cell(hasSummaryFields=True),
            cell(dependenciesEnabled=True),
            cell(readOnly=True),
            cell(column_fields={"type": "CONTACT_LIST"}),
            cell(column_fields={"formula": "=1"}),
            cell(column_fields={"hidden": True}),
            cell(row_fields={"id": 12}),
            cell(row_fields={"cells": [{"columnId": int(COLUMN)}, {"columnId": 12}]}),
            cell(cell_fields={"columnId": 12, "value": "other"}),
            cell(cell_fields={"columnId": int(COLUMN), "value": "calc", "formula": "=A1"}),
            cell(cell_fields={"columnId": int(COLUMN), "value": "link", "hyperlink": {"url": LINK}}),
            cell(cell_fields={"columnId": int(COLUMN), "objectValue": {}}),
            cell(cell_fields={"columnId": int(COLUMN), "value": "x" * 513}),
            cell(cell_fields={"columnId": int(COLUMN), "displayValue": "uncertain"}),
            cell(cell_fields={"columnId": int(COLUMN), "value": True}),
        ):
            with self.fixture([identity(), response]) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.CELL_GET, ARGS, "fixture", lambda: True)

    def test_two_read_drift_and_late_identity_denied(self):
        for responses in (
            [identity(), cell(), cell(version=45)],
            [identity(), cell(), cell(cell_fields={"columnId": int(COLUMN), "value": "different"})],
            [identity(), cell(), cell(), identity(id=12)],
        ):
            with self.fixture(responses) as (_, c):
                with self.assertRaises(p.ProviderError):
                    c.execute(p.CELL_GET, ARGS, "fixture", lambda: True)

    def test_local_admission_and_format_bounds(self):
        for expiry in (NOW - 1, NOW + p.MAX_LEASE + 1):
            with self.assertRaises(p.ProviderError):
                self.manager.publish(
                    ACCOUNT,
                    expected_revision=self.grant.revision,
                    expected_epoch=self.epoch,
                    credentials=credentials() | {"expires_at": expiry},
                )
        self.assertIsNone(exact_arguments(EXACT.replace(SHEET, "9223372036854775808"), p.CELL_GET))
        self.assertIsNone(exact_arguments(EXACT + " send", p.CELL_GET))
        self.assertEqual(self.manager.load(ACCOUNT), self.grant)
