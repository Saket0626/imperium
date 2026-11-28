"""Actual disposable Graph OneNote metadata and independent admission."""

from contextlib import contextmanager
from dataclasses import asdict, replace
import json
from urllib.parse import urlsplit
import unittest
from unittest.mock import Mock

import requests
from imperium.pilot import microsoft_onenote_provider as p, microsoft_onenote_plan as plan
from imperium.pilot.contracts import ProviderError
from test_pilot_microsoft_todo_provider import (
    FixtureServer,
    response,
    identity,
    ACCOUNT,
    SUBJECT,
    TENANT,
    WRONG,
    NOW,
    ME_PATH,
    ORG_PATH,
)

TOKEN = "synthetic-onenote-read-fixture-token"
NOTEBOOK = "1-11111111-1111-1111-1111-111111111111"
SECOND_NOTEBOOK = "1-22222222-2222-2222-2222-222222222222"
SECTION = "1-33333333-3333-3333-3333-333333333333"
SECOND_SECTION = "1-44444444-4444-4444-4444-444444444444"
PAGE = "0-55555555!1-66666666"
OTHER_PAGE = "0-77777777!1-88888888"
NOTEBOOK_PATH = "/v1.0/me/onenote/notebooks/" + NOTEBOOK
SECTION_PATH = "/v1.0/me/onenote/sections/" + SECTION
PAGE_PATH = SECTION_PATH + "/pages"
NOTEBOOK_ARGS = {"notebook_id": NOTEBOOK}
SECTION_ARGS = NOTEBOOK_ARGS | {"section_id": SECTION}
PAGE_ARGS = SECTION_ARGS | {"max_results": 2}
PRIVATE_NOTEBOOK = "Private notebook title"
PRIVATE_SECTION = "Private section <img src=x>"
PRIVATE_PAGE = "Private <script>literal</script> page title"
MODIFIED = "2026-11-28T12:00:00.1234567Z"
NEXT = "https://example.test/private-cursor-must-not-follow"


def notebook(**changes):
    return {
        "id": NOTEBOOK,
        "displayName": PRIVATE_NOTEBOOK,
        "userRole": "Owner",
        "isShared": False,
        "lastModifiedDateTime": MODIFIED,
    } | changes


def section(**changes):
    return {
        "id": SECTION,
        "displayName": PRIVATE_SECTION,
        "lastModifiedDateTime": MODIFIED,
        "parentNotebook": {"id": NOTEBOOK},
    } | changes


def row(identifier=PAGE, **changes):
    return {
        "id": identifier,
        "title": PRIVATE_PAGE,
        "lastModifiedDateTime": MODIFIED,
        "parentNotebook": {"id": NOTEBOOK},
        "parentSection": {"id": SECTION},
    } | changes


def meta(value=None, **kwargs):
    return response(
        NOTEBOOK_PATH,
        notebook() if value is None else value,
        params={"$select": [p.NOTEBOOK_FIELDS]},
        **kwargs,
    )


def section_meta(value=None, **kwargs):
    return response(
        SECTION_PATH,
        section() if value is None else value,
        params={"$select": [p.SECTION_FIELDS], "$expand": [p.SECTION_EXPAND]},
        **kwargs,
    )


def page(rows, continuation=None, **kwargs):
    data = {"value": rows}
    if continuation is not None:
        data["@odata.nextLink"] = continuation
    return response(
        PAGE_PATH,
        data,
        params={"$select": [p.PAGE_FIELDS], "$expand": [p.PAGE_EXPAND], "$top": ["2"]},
        **kwargs,
    )


def prefix(tenant=TENANT):
    return identity(tenant) + [meta(), section_meta()]


def page_reads(rows=None, continuation=None, tenant=TENANT):
    return (
        prefix(tenant)
        + [page([] if rows is None else rows, continuation), section_meta(), meta()]
        + identity(tenant)
    )


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.netloc != "graph.microsoft.com"
            or parsed.path not in {ME_PATH, ORG_PATH, NOTEBOOK_PATH, SECTION_PATH, PAGE_PATH}
            or parsed.query
            or parsed.fragment
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected external or content request")
        return super().request(
            method, "http://127.0.0.1:" + str(self.fixture.server.server_port) + parsed.path, **kwargs
        )


class OneNoteProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.OneNoteGrant(
            p.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            TENANT,
            7,
            3,
            p.SCOPES,
            (NOTEBOOK,),
            (p.SectionBinding(NOTEBOOK, SECTION),),
            TOKEN,
            NOW + 600,
        )
        self.now = NOW
        self.allowed = True

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        try:
            with LocalSession(server) as session:
                connector = p.OneNoteConnector(
                    ACCOUNT,
                    SUBJECT,
                    self.grant.tenant_id,
                    7,
                    3,
                    lambda _: self.grant,
                    transient_output=True,
                    session=session,
                    clock=lambda: self.now,
                )
                try:
                    yield connector, server
                finally:
                    connector.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for call in server.calls:
                self.assertEqual(call["method"], "GET")
                self.assertEqual(call["auth"], "Bearer " + TOKEN)
                self.assertEqual(call["encoding"], "identity")
                self.assertIsNone(call["cookie"])
        finally:
            server.close()

    def execute(self, connector, operation=p.PAGES_LIST, args=PAGE_ARGS):
        return connector.execute(operation, args, "fixture", lambda: self.allowed)

    def refused(self, responses, code, operation=p.PAGES_LIST, args=PAGE_ARGS):
        with self.fixture(responses) as (connector, _), self.assertRaisesRegex(ProviderError, code):
            self.execute(connector, operation, args)

    def test_notebook_exact_owner_and_personal_tenant_bracket(self):
        self.grant = replace(self.grant, tenant_id=p.PERSONAL_TENANT)
        with self.fixture(identity(p.PERSONAL_TENANT) + [meta(), meta()] + identity(p.PERSONAL_TENANT)) as (
            connector,
            server,
        ):
            evidence = self.execute(connector, p.NOTEBOOK_GET, NOTEBOOK_ARGS)
            self.assertEqual(
                [c["path"] for c in server.calls], [ME_PATH, NOTEBOOK_PATH, NOTEBOOK_PATH, ME_PATH]
            )
        self.assertTrue(plan.receipt_matches(self.grant, NOTEBOOK_ARGS, evidence.data))
        self.assertEqual(
            p.transient_display(p.NOTEBOOK_GET, NOTEBOOK_ARGS, evidence)["notebook"]["name"]["text"],
            PRIVATE_NOTEBOOK,
        )
        self.assertNotIn(PRIVATE_NOTEBOOK, p.render_onenote_receipt(p.NOTEBOOK_GET, NOTEBOOK_ARGS, evidence))

    def test_section_exact_membership_and_work_tenant(self):
        with self.fixture(prefix() + [section_meta(), meta()] + identity()) as (connector, server):
            evidence = self.execute(connector, p.SECTION_GET, SECTION_ARGS)
            self.assertEqual(len(server.calls), 8)
        self.assertTrue(plan.receipt_matches(self.grant, SECTION_ARGS, evidence.data))
        self.assertEqual(
            p.transient_display(p.SECTION_GET, SECTION_ARGS, evidence)["section"]["name"]["text"],
            PRIVATE_SECTION,
        )

    def test_partial_first_page_and_transient_only_audit(self):
        with self.fixture(page_reads([row(), row(OTHER_PAGE, title="")], NEXT)) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual(
                [c["path"] for c in server.calls],
                [
                    ME_PATH,
                    ORG_PATH,
                    NOTEBOOK_PATH,
                    SECTION_PATH,
                    PAGE_PATH,
                    SECTION_PATH,
                    NOTEBOOK_PATH,
                    ME_PATH,
                    ORG_PATH,
                ],
            )
        data = evidence.data
        self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, data))
        self.assertEqual(data["page_count"], 2)
        self.assertFalse(data["complete"])
        self.assertTrue(data["coverage"]["continuation_reported"])
        self.assertNotIn(NEXT, repr(evidence))
        display = p.transient_display(p.PAGES_LIST, PAGE_ARGS, asdict(evidence))
        self.assertEqual(display["page_metadata"][0]["title"]["text"], PRIVATE_PAGE)
        self.assertNotIn(PAGE, json.dumps(display))
        self.assertNotIn(SECTION, json.dumps(display))
        self.assertNotIn(NOTEBOOK, json.dumps(display))
        self.assertNotIn("sha256", repr(display))
        display["page_metadata"][0]["title"]["text"] = "changed"
        self.assertEqual(data["page_metadata"][0]["title"]["text"], PRIVATE_PAGE)
        audit = p.durable_audit_receipt(p.PAGES_LIST, PAGE_ARGS, evidence)
        self.assertEqual(
            set(audit), {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"}
        )
        for private in (
            PRIVATE_PAGE,
            PRIVATE_SECTION,
            PRIVATE_NOTEBOOK,
            PAGE,
            NOTEBOOK,
            SECTION,
            NEXT,
            SUBJECT,
            TENANT,
            "page_count",
            "sha256",
        ):
            self.assertNotIn(private, repr(audit))
        self.assertFalse(audit["provider_metadata_persisted"])

    def test_empty_page_never_complete(self):
        with self.fixture(page_reads()) as (connector, _):
            evidence = self.execute(connector)
        self.assertEqual(evidence.data["page_count"], 0)
        self.assertFalse(evidence.data["complete"])
        self.assertIn("not a complete inventory", p.render_onenote_receipt(p.PAGES_LIST, PAGE_ARGS, evidence))

    def test_no_unadmitted_or_nontransient_or_unsafe_literal_calls(self):
        load = Mock(side_effect=AssertionError)
        with self.assertRaisesRegex(ProviderError, "transient-host-required"):
            p.OneNoteConnector(ACCOUNT, SUBJECT, TENANT, 7, 3, load)
        load.assert_not_called()
        for args in (
            PAGE_ARGS | {"notebook_id": SECOND_NOTEBOOK},
            PAGE_ARGS | {"section_id": SECOND_SECTION},
        ):
            self.refused([], "target-not-admitted", args=args)
        for invalid in ("../../content", "https://example.test", "root", "a?x", "x%2f", "sections"):
            self.refused([], "invalid-arguments", args=PAGE_ARGS | {"section_id": invalid})
        self.refused([], "invalid-arguments", args=PAGE_ARGS | {"max_results": True})
        self.assertEqual(
            plan.exact_arguments(
                f"Read OneNote pages from notebook ID {NOTEBOOK} section ID {SECTION} limit 2", p.PAGES_LIST
            ),
            PAGE_ARGS,
        )
        self.assertEqual(
            plan.exact_arguments(
                f'Show my Microsoft OneNote section metadata for notebook ID "{NOTEBOOK}" section ID "{SECTION}".',
                p.SECTION_GET,
            ),
            SECTION_ARGS,
        )
        self.assertIsNone(
            plan.exact_arguments(
                f"Read OneNote page body from notebook ID {NOTEBOOK} section ID {SECTION}", p.PAGES_LIST
            )
        )
        masked = plan.mask_literals(
            f"Read OneNote pages from notebook ID {NOTEBOOK} section ID {SECTION} limit 2"
        )
        self.assertNotIn(NOTEBOOK, masked)
        self.assertNotIn(SECTION, masked)

    def test_identity_tenant_owner_and_group_membership_mismatch(self):
        self.refused([identity(subject=WRONG)[0]], "identity-mismatch")
        self.refused(identity(tenant=WRONG), "tenant-mismatch")
        for value in (
            notebook(isShared=True),
            notebook(userRole="Reader"),
            notebook(userRole={}),
            notebook(id=SECOND_NOTEBOOK),
        ):
            self.refused(identity() + [meta(value)], "notebook-owner-mismatch")
        self.refused(
            identity() + [meta(), section_meta(section(parentNotebook={"id": SECOND_NOTEBOOK}))],
            "membership-mismatch",
        )
        for value in (row(parentNotebook={"id": SECOND_NOTEBOOK}), row(parentSection={"id": SECOND_SECTION})):
            self.refused(prefix() + [page([value])], "membership-mismatch")

    def test_no_content_no_link_no_unknown_nested_response(self):
        for value in (
            row(content="PRIVATE BODY"),
            row(contentUrl="https://example.test"),
            row(parentSection={"id": SECTION, "displayName": "private unrequested"}),
            row(previewText="private"),
            row(links={"private": True}),
        ):
            self.refused(prefix() + [page([value])], "response-invalid")
        self.refused(identity() + [meta(notebook(sections=[]))], "response-invalid")
        self.refused(prefix() + [page([row(), row()])], "page-invalid")
        self.refused(prefix() + [page([row(), row(OTHER_PAGE), row("ThirdPage")])], "response-limit")

    def test_full_label_drift_and_membership_after_page(self):
        old = section(displayName="x" * 600 + "A")
        changed = section(displayName="x" * 600 + "B")
        self.refused(
            identity() + [meta(), section_meta(old), page([row()]), section_meta(changed)], "section-changed"
        )
        self.refused(
            prefix() + [page([row()]), section_meta(), meta(notebook(isShared=True))],
            "notebook-owner-mismatch",
        )

    def test_revocation_retry_and_stale_scope(self):
        def revoke():
            self.allowed = False

        self.refused(prefix() + [page([row()], hook=revoke)], "permission-revoked")
        self.allowed = True
        self.refused(prefix() + [page([], status=429)], "rate-limited")
        self.refused(
            prefix() + [page([], status=302, headers={"Location": "https://example.test"})], "http-error"
        )
        self.grant = replace(self.grant, scopes=frozenset({"User.Read", "Notes.ReadWrite"}))
        self.refused([], "scope-missing-or-unapproved")

    def test_forged_receipt_no_persist_and_host_epoch(self):
        with self.fixture(page_reads([row()])) as (connector, _):
            evidence = self.execute(connector)
        serialized = evidence.as_dict()
        serialized["data"]["task_epoch"] = 5
        self.assertIsNotNone(p.durable_audit_receipt(p.PAGES_LIST, PAGE_ARGS, serialized))
        self.assertIsNotNone(p.transient_display(p.PAGES_LIST, PAGE_ARGS, serialized))
        for changes in (
            {"task_epoch": True},
            {"source": "wrong"},
            {"complete": True},
            {"page_count": True},
            {"content_retrieved": True},
            {"section_id": SECOND_SECTION},
            {"extra": "private"},
        ):
            invalid = serialized | {"data": serialized["data"] | changes}
            self.assertIsNone(p.durable_audit_receipt(p.PAGES_LIST, PAGE_ARGS, invalid))
            self.assertIsNone(p.transient_display(p.PAGES_LIST, PAGE_ARGS, invalid))
        self.assertFalse(plan.receipt_matches(replace(self.grant, revision=8), PAGE_ARGS, evidence.data))
