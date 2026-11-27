"""Disposable loopback HTTP, with only synthetic OAuth and spreadsheet evidence."""

from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import copy
import json
import unittest
from urllib.parse import urlsplit

import requests

from imperium.pilot import google_sheets_provider as sheets, google_sheets_plan as plan
from imperium.pilot import google_workspace_provider as workspace
from imperium.pilot.contracts import ProviderError
from test_pilot_google_workspace_provider import (
    ACCOUNT,
    SUBJECT,
    TOKEN,
    NOW,
    IDENTITY_PATH,
    FixtureServer,
    identity,
    provider,
)


FILE = "fixture-sheet-42"
PATH = "/v4/spreadsheets/" + FILE
TITLE = "L'été 予算"
META = {"spreadsheet_id": FILE}
ARGS = META | {"sheet_title": TITLE, "range": "B2:D3"}


def tab(title=TITLE, sheet_id=0, kind="GRID", **changes):
    return {
        "properties": {
            "sheetId": sheet_id,
            "title": title,
            "sheetType": kind,
            "gridProperties": {"rowCount": 100, "columnCount": 20},
            **changes,
        }
    }


def meta(tabs=None):
    return {
        "spreadsheetId": FILE,
        "properties": {"title": "Fixture workbook", "locale": "en_US", "timeZone": "America/Chicago"},
        "sheets": [tab()] if tabs is None else tabs,
    }


def value(kind, contents):
    return {"userEnteredValue": {kind: contents}}


def grid(rows=None, start_row=1, start_col=1, selected=None):
    current = copy.deepcopy(tab() if selected is None else selected)
    current["data"] = [
        {
            "startRow": start_row,
            "startColumn": start_col,
            "rowData": [
                {"values": row}
                for row in (
                    rows
                    if rows is not None
                    else [
                        [
                            value("stringValue", "=literal"),
                            value("formulaValue", "=SUM(A1:A3)"),
                            value("boolValue", False),
                        ],
                        [{}, value("numberValue", 12.5)],
                    ]
                )
            ],
        }
    ]
    return {"spreadsheetId": FILE, "sheets": [current]}


class LocalSheetsSession(requests.Session):
    def __init__(self, http):
        super().__init__()
        self.http = http

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.query
            or parsed.fragment
            or not (
                (parsed.netloc == "openidconnect.googleapis.com" and parsed.path == IDENTITY_PATH)
                or (parsed.netloc == "sheets.googleapis.com" and parsed.path == PATH)
            )
        ):
            self.http.unexpected = True
            raise AssertionError("unapproved destination")
        assert (
            kwargs["allow_redirects"] is False
            and kwargs["stream"] is True
            and "data" not in kwargs
            and "json" not in kwargs
        )
        assert 0 < kwargs["timeout"][0] <= 5 and 0 < kwargs["timeout"][1] <= 15
        return super().request(
            method, f"http://127.0.0.1:{self.http.server.server_port}{parsed.path}", **kwargs
        )


class SheetsProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = sheets.SheetsGrant(
            sheets.NAMESPACE, ACCOUNT, SUBJECT, 7, 3, sheets.SCOPES, (FILE,), TOKEN, NOW + 3600
        )
        self.allowed = True
        self.now = NOW

    @contextmanager
    def fixture(self, responses):
        http = FixtureServer(responses)
        http.thread.start()
        session = LocalSheetsSession(http)
        adapter = sheets.GoogleSheetsConnector(
            ACCOUNT, SUBJECT, 7, 3, lambda _: self.grant, session=session, clock=lambda: self.now
        )
        try:
            yield adapter, http
        finally:
            adapter.close()
            session.close()
            http.close()
            self.assertFalse(http.unexpected)
            self.assertEqual(http.responses, [])
            for call in http.calls:
                self.assertEqual(call["method"], "GET")
                self.assertEqual(call["authorization"], "Bearer " + TOKEN)
                self.assertEqual(call["accept"], "application/json")
                self.assertEqual(call["encoding"], "identity")
                self.assertIsNone(call["cookie"])

    def run_read(self, adapter, operation=sheets.RANGE_READ, args=ARGS):
        return adapter.execute(operation, args, "fixture-op", lambda: self.allowed)

    def assert_failure(self, responses, code, operation=sheets.RANGE_READ, args=ARGS):
        with self.fixture(responses) as (adapter, _):
            with self.assertRaises(ProviderError) as failure:
                self.run_read(adapter, operation, args)
            self.assertEqual(failure.exception.code, code)

    def test_metadata_exact_scope_and_omitted_tabs(self):
        payload = meta([tab(str(i), i) for i in range(26)])
        with self.fixture([identity(), provider(PATH, payload), identity()]) as (adapter, http):
            result = self.run_read(adapter, sheets.METADATA, META)
            self.assertEqual(
                http.calls[1]["params"], {"fields": [sheets.METADATA_FIELDS], "includeGridData": ["false"]}
            )
            self.assertEqual(result.data["omitted_sheets"], 2)
            self.assertEqual(len(result.data["sheets"]), 24)
            self.assertFalse(result.data["content_retrieved"])
            self.assertTrue(plan.receipt_matches(self.grant, META, result.data))
            self.assertIn("26 tabs", sheets.render_sheets_receipt(result))
            self.assertNotIn(TOKEN, repr(result))
            self.assertEqual(
                result.data["responses"]["metadata"]["sha256"],
                sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest(),
            )

    def test_range_only_entered_values_exact_boundaries(self):
        with self.fixture([identity(), provider(PATH, meta()), provider(PATH, grid()), identity()]) as (
            adapter,
            http,
        ):
            result = self.run_read(adapter)
            self.assertEqual(
                http.calls[2]["params"], {"fields": [sheets.GRID_FIELDS], "ranges": ["'L''été 予算'!B2:D3"]}
            )
            self.assertEqual(
                [(c["cell"], c["kind"], c["value"]) for c in result.data["cells"]],
                [
                    ("B2", "text", "=literal"),
                    ("C2", "formula", "=SUM(A1:A3)"),
                    ("D2", "boolean", False),
                    ("C3", "number", 12.5),
                ],
            )
            self.assertEqual(result.data["cells_without_returned_entered_value"], 2)
            self.assertEqual(result.data["formula_cells"], 1)
            self.assertEqual(set(result.data["responses"]), {"metadata", "grid"})
            reply = sheets.render_sheets_receipt(result.as_dict())
            self.assertIn("4 of the 6 requested cells", reply)
            self.assertNotIn("=SUM", reply)
            self.assertNotIn(TITLE, reply)
            self.assertTrue(plan.receipt_matches(self.grant, ARGS, result.data))
            self.assertFalse(plan.receipt_matches(self.grant, ARGS | {"range": "A1"}, result.data))
            for key, value_ in (
                ("requested_cells", 5),
                ("formula_cells", 0),
                ("sheet_id", True),
                ("grant_namespace", "workspace"),
                ("account_epoch", 4),
            ):
                forged = replace(result, data=result.data | {key: value_})
                with self.assertRaises(ProviderError):
                    sheets.render_sheets_receipt(forged)
            cells = copy.deepcopy(result.data["cells"])
            cells[0]["cell"] = "A1"
            with self.assertRaises(ProviderError):
                sheets.render_sheets_receipt(replace(result, data=result.data | {"cells": cells}))

    def test_truncation_and_empty_grid(self):
        payload = grid([[value("stringValue", "x" * 1200) for _ in range(7)] for _ in range(2)])
        with self.fixture([identity(), provider(PATH, meta()), provider(PATH, payload), identity()]) as (
            adapter,
            _,
        ):
            result = self.run_read(adapter, args=ARGS | {"range": "B2:H3"})
            self.assertEqual(result.data["truncated_cells"], 14)
            self.assertEqual(result.data["returned_text_characters"], 12000)
            self.assertIn("14 cells were shortened", sheets.render_sheets_receipt(result))
        with self.fixture(
            [
                identity(),
                provider(PATH, meta()),
                provider(PATH, {"spreadsheetId": FILE, "sheets": [tab()]}),
                identity(),
            ]
        ) as (adapter, _):
            result = self.run_read(adapter)
            self.assertFalse(result.data["grid_block_returned"])
            self.assertIn(
                "0 of the 6 requested cells returned entered values", sheets.render_sheets_receipt(result)
            )

    def test_exact_results_and_non_grid(self):
        for payload, code in [
            (meta([tab(kind="DATA_SOURCE")]), "sheets-non-grid-tab"),
            (meta([tab(kind="OBJECT")]), "sheets-non-grid-tab"),
            (meta([tab(), tab("other")]), "sheets-result-mismatch"),
            (meta([tab("Other")]), "sheets-tab-not-found"),
            (meta([tab(gridProperties={"rowCount": 2, "columnCount": 2})]), "sheets-range-outside-tab"),
            (meta() | {"spreadsheetId": "wrong"}, "sheets-result-mismatch"),
        ]:
            with self.subTest(code=code):
                self.assert_failure([identity(), provider(PATH, payload)], code)
        for payload, code in [
            (grid(start_row=0), "sheets-result-mismatch"),
            (grid(start_col=0), "sheets-result-mismatch"),
            (grid(selected=tab(sheet_id=3)), "sheets-result-mismatch"),
            (grid([[{}, {}, {}, {}]]), "sheets-result-mismatch"),
            (grid([[], [], []]), "sheets-result-mismatch"),
            (grid([[{"effectiveValue": {"numberValue": 5}}]]), "sheets-response-invalid"),
            (
                grid([[{"userEnteredValue": {"numberValue": 2, "stringValue": "also"}}]]),
                "sheets-response-invalid",
            ),
            (grid([[value("formulaValue", "not formula")]]), "sheets-response-invalid"),
        ]:
            with self.subTest(code=code):
                self.assert_failure([identity(), provider(PATH, meta()), provider(PATH, payload)], code)

    def test_revocation_separate_grant_and_identity(self):
        original = self.grant
        for grant, code in [
            (
                workspace.WorkspaceGrant(
                    workspace.NAMESPACE, ACCOUNT, SUBJECT, 7, 3, workspace.SCOPES, TOKEN, NOW + 3600
                ),
                "sheets-connection-changed",
            ),
            (
                replace(original, scopes=original.scopes | {"https://www.googleapis.com/auth/spreadsheets"}),
                "sheets-scope-missing-or-unapproved",
            ),
            (replace(original, spreadsheet_ids=("other",)), "sheets-spreadsheet-not-admitted"),
            (replace(original, expires_at=NOW), "sheets-reconnect-required"),
        ]:
            self.grant = grant
            self.assert_failure([], code)
        self.grant = original
        self.assert_failure([identity("different")], "sheets-identity-mismatch")
        self.assert_failure(
            [identity(), provider(PATH, meta()), provider(PATH, grid()), identity("different")],
            "sheets-identity-mismatch",
        )
        self.assert_failure(
            [identity(), provider(PATH, meta(), hook=lambda: setattr(self, "allowed", False))],
            "permission-revoked",
        )
        self.allowed = True
        self.assert_failure(
            [
                identity(),
                provider(
                    PATH, meta(), hook=lambda: setattr(self, "grant", replace(original, account_epoch=4))
                ),
            ],
            "sheets-connection-changed",
        )

    def test_transport_limits_and_redirects(self):
        for payload, status, headers, code in [
            (b'{"x":1,"x":2}', 200, {}, "sheets-response-invalid"),
            (b'{"value":NaN}', 200, {}, "sheets-response-invalid"),
            (b"x" * (sheets.MAX_RESPONSE + 1), 200, {}, "sheets-response-limit"),
            ({}, 302, {"Location": "https://example.invalid"}, "sheets-http-error"),
            ({}, 403, {}, "sheets-access-denied"),
            ({}, 429, {}, "sheets-rate-limited"),
            ({}, 200, {"Content-Type": "text/html"}, "sheets-response-invalid"),
        ]:
            with self.subTest(code=code):
                self.assert_failure(
                    [identity(), provider(PATH, payload, status=status, headers=headers)], code
                )

    def test_literal_plan_only(self):
        self.assertEqual(
            plan.exact_arguments(f"Read Google Sheets metadata for spreadsheet ID {FILE}", sheets.METADATA),
            META,
        )
        self.assertEqual(
            plan.exact_arguments(
                f'Read Google Sheets spreadsheet ID {FILE} sheet "{TITLE}" range b2:d3.', sheets.RANGE_READ
            ),
            ARGS,
        )
        for requested in (
            "A:A",
            "A1:",
            "A1:A1000",
            "A1:Z2",
            "A3:A1",
            "Sheet!A1",
            "A1,A2",
            "A1 and email Joe",
            "A1:B2 then write C3",
            "NamedRange",
        ):
            self.assertIsNone(
                plan.exact_arguments(
                    f'Read Google Sheets spreadsheet ID {FILE} sheet "{TITLE}" range {requested}',
                    sheets.RANGE_READ,
                )
            )
        self.assertIsNone(
            plan.exact_arguments(
                f'Read Google Sheets spreadsheet ID https://docs.google.com/{FILE} sheet "{TITLE}" range B2',
                sheets.RANGE_READ,
            )
        )
        self.assertIsNone(plan.exact_arguments("read the first spreadsheet", sheets.METADATA))
        self.assertFalse(plan.matches_admitted(self.grant, META | {"spreadsheet_id": "different"}))
        self.assertTrue(plan.matches_admitted(self.grant, ARGS))


if __name__ == "__main__":
    unittest.main()
