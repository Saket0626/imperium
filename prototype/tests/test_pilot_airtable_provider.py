"""Disposable HTTP only, exact OAuth identity and bounded scalar field page."""

from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import airtable_provider as p, airtable_plan as plan
from imperium.pilot.airtable_connection import AirtableConnectionStore
from imperium.pilot.contracts import ProviderError
from imperium.pilot.transient_read import audit_receipt_matches
from test_pilot_google_workspace_provider import FixtureServer, provider, ACCOUNT, NOW


SUBJECT = "usr" + "A" * 14
BASE = "app" + "B" * 14
TABLE = "tbl" + "T" * 14
FIELDS = ["fld" + c * 14 for c in "ABCD"]
OTHER = "fld" + "Z" * 14
TOKEN = "synthetic-airtable-access-not-real"
PATH = "/v0/" + BASE + "/" + TABLE
IDENTITY_PATH = "/v0/meta/whoami"
ARGS = {"base_id": BASE, "table_id": TABLE, "field_ids": FIELDS, "max_results": 2}
PRIVATE = "Private scalar <img src=x>"
CURSOR = "untrusted-cursor-never-retained"
REC = "rec" + "R" * 14


def identity(**changes):
    return provider(IDENTITY_PATH, {"id": SUBJECT, "scopes": sorted(p.SCOPES)} | changes)


def row(fields=None, identifier=REC):
    return {
        "id": identifier,
        "createdTime": "2026-11-16T12:00:00.000Z",
        "fields": {FIELDS[0]: PRIVATE, FIELDS[1]: 2**53 + 7, FIELDS[3]: False} if fields is None else fields,
    }


def page(records=None, **extra):
    return provider(PATH, {"records": [row()] if records is None else records} | extra)


def reads(data=None, after=None):
    return [identity(), page() if data is None else data, identity() if after is None else after]


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.netloc != "api.airtable.com"
            or parsed.path not in {IDENTITY_PATH, PATH}
            or parsed.query
            or parsed.fragment
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("Unexpected fixture Airtable request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs
        )


class AirtableProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.AirtableGrant(
            p.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            7,
            3,
            p.SCOPES,
            (p.TableBinding(BASE, TABLE, tuple(FIELDS)),),
            TOKEN,
            NOW + 600,
        )
        self.now, self.allowed = NOW, True

    @contextmanager
    def fixture(self, responses, args=ARGS, gate=None):
        server = FixtureServer(responses)
        server.thread.start()
        try:
            with LocalSession(server) as session:
                connector = p.AirtableConnector(
                    ACCOUNT,
                    SUBJECT,
                    7,
                    3,
                    lambda _: self.grant,
                    transient_output=True,
                    session=session,
                    clock=lambda: self.now,
                    rate_gate=gate or p.AirtableRateGate(),
                )
                try:
                    yield connector, server
                finally:
                    connector.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for call in server.calls:
                self.assertEqual(call["method"], "GET")
                self.assertEqual(call["authorization"], "Bearer " + TOKEN)
                self.assertEqual(call["encoding"], "identity")
                self.assertIsNone(call["cookie"])
                self.assertEqual(
                    call["params"],
                    {}
                    if call["path"] == IDENTITY_PATH
                    else {
                        "fields[]": args["field_ids"],
                        "returnFieldsByFieldId": ["true"],
                        "pageSize": [str(args["max_results"])],
                    },
                )
        finally:
            server.close()

    def execute(self, connector, args=ARGS):
        return connector.execute(p.RECORDS_LIST, args, "fixture-operation", lambda: self.allowed)

    def rejected(self, responses, code):
        with self.fixture(responses) as (connector, _), self.assertRaisesRegex(ProviderError, code):
            self.execute(connector)

    def test_exact_three_gets_including_fresh_oauth_scope_and_one_page(self):
        with self.fixture(reads(page(offset=CURSOR))) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual([call["path"] for call in server.calls], [IDENTITY_PATH, PATH, IDENTITY_PATH])
        self.assertTrue(plan.receipt_matches(self.grant, ARGS, evidence.data))
        view = p.transient_display(p.RECORDS_LIST, ARGS, evidence)
        self.assertEqual(view["column_count"], 4)
        self.assertTrue(view["page"]["more_available"])
        self.assertEqual(
            view["page"]["rows"],
            [
                [
                    {
                        "kind": "text",
                        "value": PRIVATE,
                        "bytes_reported": len(PRIVATE.encode()),
                        "truncated": False,
                    },
                    {"kind": "number", "value": str(2**53 + 7)},
                    {"kind": "not-returned", "value": None},
                    {"kind": "boolean", "value": False},
                ]
            ],
        )
        for forbidden in (REC, CURSOR, TOKEN, SUBJECT, BASE, TABLE, *FIELDS, "sha256"):
            self.assertNotIn(forbidden, json.dumps(view))
        self.assertNotIn(REC, json.dumps(evidence.data))
        self.assertNotIn(CURSOR, json.dumps(evidence.data))

    def test_subset_column_order_and_decimal_precision_not_binary_float(self):
        args = ARGS | {"field_ids": [FIELDS[1], FIELDS[0]], "max_results": 1}
        raw = (
            '{"records":[{"id":"'
            + REC
            + '","createdTime":"2026-11-16T12:00:00.000Z","fields":{"'
            + FIELDS[0]
            + '": 1.2345678901234567890123,"'
            + FIELDS[1]
            + '":null}}]}'
        ).encode()
        with self.fixture(reads(provider(PATH, raw)), args=args) as (connector, _):
            view = p.transient_display(p.RECORDS_LIST, args, self.execute(connector, args))
        self.assertEqual(
            view["page"]["rows"],
            [[{"kind": "null", "value": None}, {"kind": "number", "value": "1.2345678901234567890123"}]],
        )
        self.assertFalse(view["page"]["more_available"])

    def test_no_identity_or_broadened_scope_no_table_access(self):
        for response in (
            identity(id="usr" + "Z" * 14),
            identity(scopes=[]),
            identity(scopes=["data.records:read", "data.records:write"]),
            provider(IDENTITY_PATH, {"id": SUBJECT}),
            identity(email="private@invalid.test"),
        ):
            self.rejected([response], "identity-or-scope-mismatch")
        self.rejected(reads(after=identity(scopes=["data.records:write"])), "identity-or-scope-mismatch")

    def test_exact_admission_expiry_and_revocation_before_network(self):
        with self.assertRaisesRegex(ProviderError, "transient-host-required"):
            p.AirtableConnector(ACCOUNT, SUBJECT, 7, 3, lambda _: self.grant)
        with self.fixture([]) as (connector, _):
            for args in (
                ARGS | {"base_id": "app" + "X" * 14},
                ARGS | {"table_id": "tbl" + "X" * 14},
                ARGS | {"field_ids": [OTHER]},
            ):
                with self.assertRaisesRegex(ProviderError, "target-not-admitted"):
                    self.execute(connector, args)
            for args in (
                ARGS | {"field_ids": []},
                ARGS | {"field_ids": [FIELDS[0]] * 2},
                ARGS | {"max_results": True},
                ARGS | {"filterByFormula": "1"},
            ):
                with self.assertRaises(ProviderError):
                    self.execute(connector, args)
            self.allowed = False
            with self.assertRaisesRegex(ProviderError, "permission-revoked"):
                self.execute(connector)
            self.allowed = True
            self.grant = replace(self.grant, expires_at=NOW)
            with self.assertRaisesRegex(ProviderError, "reconnect-required"):
                self.execute(connector)
            self.grant = replace(self.grant, expires_at=NOW + 3601)
            with self.assertRaisesRegex(ProviderError, "reconnect-required"):
                self.execute(connector)

    def test_nested_unselected_fields_and_duplicate_rows_fail_closed(self):
        for value in ([{"url": "https://attachment.invalid"}], {"id": "nested-private-user"}, ["record-id"]):
            self.rejected([identity(), page([row({FIELDS[0]: value})])], "nonscalar-cell-unapproved")
        self.rejected([identity(), page([row({OTHER: "unselected"})])], "fields-mismatch")
        self.rejected([identity(), page([row(), row()])], "response-invalid")
        self.rejected(
            [
                identity(),
                page(
                    [row(identifier=REC), row(identifier="rec" + "S" * 14), row(identifier="rec" + "T" * 14)]
                ),
            ],
            "response-invalid",
        )
        self.rejected([identity(), page(offset=True)], "response-invalid")

    def test_text_utf8_bounds_with_explicit_truncation_and_empty_page(self):
        with self.fixture(reads(page([row({FIELDS[0]: "a" + "\u00e9" * 100, FIELDS[1]: ""})]))) as (
            connector,
            _,
        ):
            view = p.transient_display(p.RECORDS_LIST, ARGS, self.execute(connector))
        text = view["page"]["rows"][0][0]
        self.assertEqual(
            text, {"kind": "text", "value": "a" + "\u00e9" * 95, "bytes_reported": 201, "truncated": True}
        )
        self.assertEqual(
            view["page"]["rows"][0][1], {"kind": "text", "value": "", "bytes_reported": 0, "truncated": False}
        )
        self.rejected([identity(), page([row({FIELDS[0]: "x" * 4097})])], "cell-limit")
        self.rejected([identity(), page([row({FIELDS[0]: "bad\x01text"})])], "response-invalid")
        with self.fixture(reads(page([]))) as (connector, _):
            view = p.transient_display(p.RECORDS_LIST, ARGS, self.execute(connector))
        self.assertEqual(view["page"]["rows"], [])
        self.assertFalse(view["page"]["more_available"])

    def test_mid_page_revoked_or_grant_changed_and_late_identity(self):
        def revoke():
            self.allowed = False

        self.rejected([identity(), provider(PATH, {"records": [row()]}, hook=revoke)], "permission-revoked")
        self.allowed = True

        def change():
            self.grant = replace(self.grant, account_epoch=4)

        self.rejected([identity(), provider(PATH, {"records": [row()]}, hook=change)], "connection-changed")
        self.grant = replace(self.grant, account_epoch=3)
        self.rejected(reads(after=identity(id="usr" + "Z" * 14)), "identity-or-scope-mismatch")

    def test_no_redirect_or_retry_and_response_bound(self):
        for status, code in (
            (302, "http-error"),
            (429, "rate-limited"),
            (401, "reconnect-required"),
            (403, "access-denied"),
            (404, "target-unavailable"),
        ):
            self.rejected(
                [
                    identity(),
                    provider(
                        PATH,
                        {},
                        status=status,
                        headers={"Location": "https://never.invalid", "Retry-After": "30"},
                    ),
                ],
                code,
            )
        self.rejected([identity(), provider(PATH, b"x" * (p.MAX_RESPONSE + 1))], "response-limit")
        self.rejected([identity(), provider(PATH, b'{"records":[],"records":[]}')], "response-invalid")

    def test_process_serial_backoff_and_no_replay_before_retry_after(self):
        mono = [100.0]
        gate = p.AirtableRateGate(monotonic=lambda: mono[0], wall_clock=lambda: self.now)
        with self.fixture(
            [identity(), provider(PATH, {}, status=429, headers={"Retry-After": "90"})], gate=gate
        ) as (connector, _):
            with self.assertRaisesRegex(ProviderError, "airtable-rate-limited"):
                self.execute(connector)
        mono[0] += 89
        with self.fixture([], gate=gate) as (connector, _):
            with self.assertRaisesRegex(ProviderError, "airtable-local-rate-limited"):
                self.execute(connector)
        mono[0] += 2
        with self.fixture(reads(), gate=gate) as (connector, _):
            self.execute(connector)
            with self.assertRaisesRegex(ProviderError, "airtable-local-rate-limited"):
                self.execute(connector)

    def test_exact_receipt_audit_no_literals_and_forgery_rejected(self):
        with self.fixture(reads()) as (connector, _):
            evidence = asdict(self.execute(connector))
        evidence["data"]["task_epoch"] = 0
        self.assertTrue(plan.receipt_matches(self.grant, ARGS, evidence["data"]))
        audit = p.durable_audit_receipt(p.RECORDS_LIST, ARGS, evidence)
        self.assertTrue(audit_receipt_matches(audit, p.PROVIDER, p.RECORDS_LIST))
        for forbidden in (PRIVATE, BASE, TABLE, SUBJECT, REC, "sha256", *FIELDS):
            self.assertNotIn(forbidden, json.dumps(audit))
        self.assertNotIn(PRIVATE, p.render_airtable_receipt(p.RECORDS_LIST, ARGS, evidence))
        for change in (
            {"task_epoch": True},
            {"max_results": True},
            {"ownership_verified": True},
            {"recipient_authorized": True},
            {"unexpected": "raw"},
            {"page": evidence["data"]["page"] | {"rows": [[{"kind": "number", "value": "Inf"}]]}},
        ):
            forged = evidence | {"data": evidence["data"] | change}
            self.assertFalse(plan.receipt_matches(self.grant, ARGS, forged["data"]))
            self.assertIsNone(p.durable_audit_receipt(p.RECORDS_LIST, ARGS, forged))
        self.assertFalse(plan.receipt_matches(replace(self.grant, revision=8), ARGS, evidence["data"]))

    def test_literal_review_mask_no_alias_or_mixed_command(self):
        text = f'Read Airtable records for base ID "{BASE}" table ID "{TABLE}" field IDs "{",".join(FIELDS)}" limit 2'
        self.assertEqual(plan.exact_arguments(text, p.RECORDS_LIST), ARGS)
        for identifier in (BASE, TABLE, *FIELDS):
            self.assertNotIn(identifier, plan.mask_literals(text))
        for bad in (
            text + " and export",
            text.replace(BASE, "https://airtable.com/" + BASE),
            text.replace("limit 2", "limit 11"),
            text.replace(TABLE, "Sales"),
            "Read my Airtable records",
        ):
            self.assertIsNone(plan.exact_arguments(bad, p.RECORDS_LIST))


class AirtableConnectionTests(unittest.TestCase):
    def test_protected_round_trip_independent_epoch_cas_expiry_and_narrow_grant(self):
        with TemporaryDirectory() as temp:
            root, key = Path(temp), Fernet.generate_key()
            state = {"epoch": 0}

            def epoch(owner):
                return state["epoch"] if owner == ACCOUNT else None

            def change(namespace, owner, prior, revision, event):
                if (namespace, owner, prior) != (p.NAMESPACE, ACCOUNT, state["epoch"]):
                    return None
                state["epoch"] += 1
                return state["epoch"]

            now = [NOW]

            def manager(k=key):
                return AirtableConnectionStore(
                    root, k, current_epoch=epoch, on_change=change, clock=lambda: now[0]
                )

            m = manager()
            credentials = {
                "subject": SUBJECT,
                "scopes": sorted(p.SCOPES),
                "targets": [{"base_id": BASE, "table_id": TABLE, "field_ids": FIELDS}],
                "access_token": TOKEN,
                "expires_at": NOW + 600,
            }
            for change_data in (
                {"scopes": ["data.records:read", "data.records:write"]},
                {"refresh_token": "not-allowed"},
                {"targets": []},
                {"targets": credentials["targets"] * 2},
                {"access_token": "bad\nsecret"},
            ):
                with self.assertRaises(ProviderError):
                    m.publish(
                        ACCOUNT, expected_revision=0, expected_epoch=0, credentials=credentials | change_data
                    )
            self.assertEqual(
                m.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=credentials), 1
            )
            grant = manager().load(ACCOUNT)
            self.assertTrue(plan.matches_admitted(grant, ARGS))
            self.assertEqual((grant.namespace, grant.revision, grant.account_epoch), (p.NAMESPACE, 1, 1))
            for literal in (SUBJECT, TOKEN, BASE, TABLE, *FIELDS):
                self.assertNotIn(literal, repr(m.status(ACCOUNT)))
                self.assertNotIn(literal.encode(), m.path.read_bytes())
            self.assertFalse(manager(Fernet.generate_key()).status(ACCOUNT)["connected"])
            now[0] = NOW + 601
            self.assertIsNone(m.load(ACCOUNT))
            now[0] = NOW
            self.assertEqual(m.revoke(ACCOUNT, expected_revision=1, expected_epoch=1), 2)
            self.assertIsNone(m.load(ACCOUNT))
            with self.assertRaises(ProviderError):
                m.publish(ACCOUNT, expected_revision=1, expected_epoch=1, credentials=credentials)


if __name__ == "__main__":
    unittest.main()
