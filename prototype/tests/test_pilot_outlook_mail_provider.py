"""Actual disposable Graph HTTP for independent Outlook basic metadata; never live mail."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
import unittest
from urllib.parse import quote, urlsplit

import requests

from imperium.pilot import outlook_mail_provider as p, outlook_mail_plan as plan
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


TOKEN = "synthetic-outlook-basic-mail-fixture-token"
FOLDER = "AAMkFolderFixture+/=="
OTHER = "AAMkOtherFolder="
PARENT = "AQMkParentFolder="
FOLDER_PATH = "/v1.0/me/mailFolders/" + quote(FOLDER, safe="")
PAGE_PATH = FOLDER_PATH + "/messages"
FOLDER_ARGS = {"folder_id": FOLDER}
PAGE_ARGS = {"folder_id": FOLDER, "max_results": 2}
PRIVATE_FOLDER = "Private <img src=x> folder"
PRIVATE_SUBJECT = "Private subject <script>alert('fixture')</script>"
PRIVATE_FROM = "Private <img src=y> sender"
PRIVATE_ADDRESS = "private-sender@example.test"
CONTINUATION = (
    "https://graph.microsoft.com/v1.0/me/mailFolders/opaque/messages?$skiptoken=synthetic-private-next"
)
REQUEST_ID = "45678901-4567-4567-4567-4567890123de"
RECEIVED = "2026-11-28T12:00:00.1234567Z"


def folder(**changes):
    return {
        "id": FOLDER,
        "displayName": PRIVATE_FOLDER,
        "parentFolderId": PARENT,
        "childFolderCount": 1,
        "unreadItemCount": 4,
        "totalItemCount": 10,
        "isHidden": False,
        "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#mailFolders/$entity",
    } | changes


def message(index=1, **changes):
    return {
        "id": f"ImmutableMessage_{index}==",
        "parentFolderId": FOLDER,
        "subject": PRIVATE_SUBJECT,
        "from": {"emailAddress": {"name": PRIVATE_FROM, "address": PRIVATE_ADDRESS}},
        "receivedDateTime": RECEIVED,
        "isRead": False,
        "isDraft": False,
        "@odata.etag": "fixture-etag",
    } | changes


def folder_response(value=None, **kwargs):
    return response(
        FOLDER_PATH, folder() if value is None else value, params={"$select": [p.FOLDER_FIELDS]}, **kwargs
    )


def page_response(rows, *, limit=2, continuation=None, **kwargs):
    value = {"value": rows, "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#messages"}
    if continuation is not None:
        value["@odata.nextLink"] = continuation
    return response(
        PAGE_PATH,
        value,
        params={"$select": [p.MESSAGE_FIELDS], "$top": [str(limit)], "$orderby": [p.MESSAGE_ORDER]},
        **kwargs,
    )


def metadata_reads(tenant=TENANT):
    return identity(tenant) + [folder_response()] + identity(tenant)


def page_reads(rows, *, tenant=TENANT, limit=2, continuation=None, after=None):
    return (
        identity(tenant)
        + [
            folder_response(),
            page_response(rows, limit=limit, continuation=continuation, headers={"request-id": REQUEST_ID}),
            folder_response(after),
        ]
        + identity(tenant)
    )


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture
        self.prefer = []

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.netloc != "graph.microsoft.com"
            or parsed.path not in {ME_PATH, ORG_PATH, FOLDER_PATH, PAGE_PATH}
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Outlook destination")
        self.prefer.append((parsed.path, kwargs["headers"].get("Prefer")))
        assert kwargs["headers"].get("Prefer") == (
            p.IMMUTABLE_PREFERENCE if parsed.path == PAGE_PATH else None
        )
        assert 0 < kwargs["timeout"][0] <= 5 and 0 < kwargs["timeout"][1] <= 12
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kwargs
        )


class OutlookProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.OutlookMailGrant(
            p.NAMESPACE, ACCOUNT, SUBJECT, TENANT, 7, 3, p.SCOPES, (FOLDER,), TOKEN, NOW + 3600
        )
        self.allowed = True
        self.now = NOW

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        try:
            with LocalSession(server) as session:
                connector = p.OutlookMailConnector(
                    ACCOUNT,
                    SUBJECT,
                    self.grant.tenant_id,
                    7,
                    3,
                    lambda _: self.grant,
                    session=session,
                    clock=lambda: self.now,
                )
                yield connector, server, session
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

    def execute(self, connector, operation=p.MESSAGES_LIST, args=PAGE_ARGS):
        return connector.execute(operation, args, "fixture-operation", lambda: self.allowed)

    def refused(self, responses, code, *, operation=p.MESSAGES_LIST, args=PAGE_ARGS):
        with self.fixture(responses) as (connector, server, _):
            with self.assertRaisesRegex(ProviderError, "^" + code + "$"):
                self.execute(connector, operation, args)
            return list(server.calls)

    def test_work_metadata_identity_and_counts_are_not_message_totals(self):
        with self.fixture(metadata_reads()) as (connector, server, _):
            result = self.execute(connector, p.FOLDER_GET, FOLDER_ARGS)
            self.assertEqual(
                [call["path"] for call in server.calls], [ME_PATH, ORG_PATH, FOLDER_PATH, ME_PATH, ORG_PATH]
            )
            self.assertEqual(result.data["folder"]["display_name"], PRIVATE_FOLDER)
            self.assertEqual(result.data["tenant_verification"], "organization-id-bracketed")
            self.assertFalse(result.data["message_metadata_retrieved"])
            self.assertNotIn("messages", result.data)
            self.assertTrue(plan.receipt_matches(self.grant, FOLDER_ARGS, result.data))
            reply = p.render_outlook_receipt(p.FOLDER_GET, FOLDER_ARGS, result)
            self.assertIn("10 total items, 4 unread", reply)
            self.assertIn("non-message items", reply)
            for private in (PRIVATE_FOLDER, FOLDER, TOKEN, PARENT):
                self.assertNotIn(private, reply)

    def test_one_partial_page_parent_pins_counts_change_inert_headers(self):
        rows = [
            message(1, subject=PRIVATE_SUBJECT + "X" * 700),
            message(2, subject=None, from_=None, receivedDateTime="2026-11-28T10:00:00Z", isRead=True),
        ]
        # The wire member is literally 'from', not Python's reserved spelling.
        rows[1].pop("from_")
        rows[1]["from"] = None
        with self.fixture(
            page_reads(rows, continuation=CONTINUATION, after=folder(unreadItemCount=5, totalItemCount=11))
        ) as (connector, server, session):
            result = self.execute(connector)
            self.assertEqual(
                [call["path"] for call in server.calls],
                [ME_PATH, ORG_PATH, FOLDER_PATH, PAGE_PATH, FOLDER_PATH, ME_PATH, ORG_PATH],
            )
            self.assertEqual([kind for path, kind in session.prefer if kind], [p.IMMUTABLE_PREFERENCE])
            data = result.data
            self.assertEqual(data["coverage"], p._coverage(True))
            self.assertFalse(data["complete"])
            self.assertEqual(data["partial_reason"], "additional-page-reported")
            self.assertEqual((data["message_count"], data["unread_count"]), (2, 1))
            self.assertTrue(data["folder_counts_changed"])
            self.assertEqual(
                (data["folder"]["total_item_count"], data["folder_after"]["total_item_count"]), (10, 11)
            )
            first, second = data["messages"]
            self.assertTrue(first["subject"]["truncated"])
            self.assertEqual(first["subject"]["characters"], len(rows[0]["subject"]))
            self.assertEqual(first["from"], {"display_name": PRIVATE_FROM, "address": PRIVATE_ADDRESS})
            self.assertEqual(first["parent_folder_id"], FOLDER)
            self.assertIsNone(second["from"])
            self.assertIsNone(second["subject"])
            for flag in (
                "bodies_retrieved",
                "attachments_retrieved",
                "recipient_lists_retrieved",
                "sender_identity_verified",
                "recipient_authorized",
                "auto_import",
            ):
                self.assertIs(data[flag], False)
            self.assertEqual(data["page_response"]["request_id"], REQUEST_ID)
            self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, data))
            for private in (TOKEN, CONTINUATION, "synthetic-private-next", "$metadata"):
                self.assertNotIn(private, repr(data))
            for profile in ("friend", "robotic", "butler"):
                reply = p.render_outlook_receipt(p.MESSAGES_LIST, PAGE_ARGS, result, profile=profile)
                self.assertIn("2 Outlook messages", reply)
                self.assertIn("1 unread", reply)
                self.assertIn("partial result", reply)
                self.assertIn("No bodies or attachments", reply)
                for private in (
                    PRIVATE_FOLDER,
                    PRIVATE_SUBJECT,
                    PRIVATE_FROM,
                    PRIVATE_ADDRESS,
                    FOLDER,
                    TOKEN,
                    CONTINUATION,
                    RECEIVED,
                ):
                    self.assertNotIn(private, reply)
            for key, value in (
                ("recipient_authorized", True),
                ("complete", True),
                ("message_count", 3),
                ("max_results", 5),
                ("folder_counts_changed", False),
                ("coverage", data["coverage"] | {"includes_bodies": True}),
                ("unknown", "raw private"),
                ("microsoft_subject", WRONG),
                ("microsoft_tenant_id", WRONG),
            ):
                changed = data | {key: value}
                self.assertFalse(plan.receipt_matches(self.grant, PAGE_ARGS, changed))
                if key not in ("microsoft_subject", "microsoft_tenant_id"):
                    self.assertIsNone(
                        p.render_outlook_receipt(
                            p.MESSAGES_LIST, PAGE_ARGS, result.as_dict() | {"data": changed}
                        )
                    )

    def test_personal_delegated_identity_no_organization_lookup_and_empty_page(self):
        self.grant = replace(self.grant, tenant_id=p.PERSONAL_TENANT)
        with self.fixture(page_reads([], tenant=p.PERSONAL_TENANT, limit=p.DEFAULT_RESULTS)) as (
            connector,
            server,
            _,
        ):
            result = self.execute(connector, args=FOLDER_ARGS)
            self.assertEqual(
                [call["path"] for call in server.calls],
                [ME_PATH, FOLDER_PATH, PAGE_PATH, FOLDER_PATH, ME_PATH],
            )
            self.assertEqual(result.data["tenant_verification"], "personal-tenant-attestation-and-me")
            self.assertIsNone(result.data["identity_before"]["organization"])
            self.assertIsNone(result.data["identity_after"]["organization"])
            self.assertTrue(result.data["complete"])
            self.assertEqual(result.data["messages"], [])
            self.assertTrue(
                plan.receipt_matches(
                    self.grant, p.canonical_arguments(p.MESSAGES_LIST, FOLDER_ARGS), result.data
                )
            )
            self.assertIn(
                "no additional page", p.render_outlook_receipt(p.MESSAGES_LIST, FOLDER_ARGS, result)
            )

    def test_exact_literal_alias_wrong_id_bad_limit_no_http(self):
        for invalid in (
            "inbox",
            "INBOX",
            "sentitems",
            "msgfolderroot",
            "searchfolders",
            "recoverableitemsdeletions",
            "",
            "https://graph.microsoft.com/v1.0/me",
            "../private",
            "AAMk%2Fid",
            "Folder name",
            "AAMk==more",
        ):
            self.refused([], "invalid-arguments", args={"folder_id": invalid, "max_results": 2})
        self.refused([], "outlook-folder-not-admitted", args={"folder_id": OTHER, "max_results": 2})
        self.refused(
            [], "outlook-folder-not-admitted", args={"folder_id": FOLDER.casefold(), "max_results": 2}
        )
        for count in (0, 11, True, 1.5, "2"):
            self.refused([], "invalid-arguments", args={"folder_id": FOLDER, "max_results": count})
        self.refused([], "invalid-arguments", args=PAGE_ARGS | {"query": "private"})
        self.refused([], "unsupported-capability", operation="outlook.message.send")

    def test_scope_subject_tenant_permission_and_mid_read_revocation(self):
        original = self.grant
        for changed, code in (
            (replace(original, scopes=p.SCOPES | {"Mail.Read"}), "outlook-scope-missing-or-unapproved"),
            (
                replace(original, scopes=p.SCOPES | {"Mail.ReadBasic.Shared"}),
                "outlook-scope-missing-or-unapproved",
            ),
            (replace(original, scopes=p.SCOPES - {"User.Read"}), "outlook-scope-missing-or-unapproved"),
            (replace(original, expires_at=NOW), "outlook-reconnect-required"),
            (replace(original, revision=8), "outlook-connection-changed"),
            (replace(original, account_epoch=4), "outlook-connection-changed"),
            (replace(original, subject=WRONG), "outlook-connection-changed"),
        ):
            self.grant = changed
            self.refused([], code)
        self.grant = original
        self.refused(
            [response(ME_PATH, {"id": WRONG}, params={"$select": ["id"]})], "outlook-identity-mismatch"
        )
        self.refused(identity(WRONG), "outlook-tenant-mismatch")
        self.refused(
            [
                response(ME_PATH, {"id": SUBJECT}, params={"$select": ["id"]}),
                response(
                    ORG_PATH,
                    {"value": [{"id": TENANT}], "@odata.nextLink": "untrusted"},
                    params={"$select": ["id"]},
                ),
            ],
            "outlook-tenant-mismatch",
        )
        self.refused(
            identity() + [folder_response()] + [response(ME_PATH, {"id": WRONG}, params={"$select": ["id"]})],
            "outlook-identity-mismatch",
            operation=p.FOLDER_GET,
            args=FOLDER_ARGS,
        )
        self.allowed = False
        self.refused([], "permission-revoked")
        self.allowed = True

        def revoke():
            self.allowed = False

        self.assertEqual(
            len(
                self.refused(
                    identity() + [folder_response(), page_response([message()], hook=revoke)],
                    "permission-revoked",
                )
            ),
            4,
        )
        self.allowed = True

        def rotate():
            self.grant = replace(original, tenant_id=WRONG)

        self.refused(
            identity() + [folder_response(), page_response([message()], hook=rotate)],
            "outlook-connection-changed",
        )

    def test_wrong_hidden_search_or_changed_folder_never_publish(self):
        for changed in (
            folder(id=OTHER),
            folder(isHidden=True),
            folder(**{"@odata.type": "#microsoft.graph.mailSearchFolder"}),
            folder(filterQuery="contains(subject,'private')"),
            folder(totalItemCount=2, unreadItemCount=5),
            folder(parentFolderId=FOLDER),
        ):
            self.refused(identity() + [folder_response(changed)], "outlook-folder-mismatch")
        self.refused(
            identity()
            + [folder_response(), page_response([message()]), folder_response(folder(displayName="Renamed"))],
            "outlook-folder-changed",
        )
        self.refused(
            identity()
            + [folder_response(), page_response([message()]), folder_response(folder(parentFolderId=OTHER))],
            "outlook-folder-changed",
        )

    def test_reject_body_attachments_recipient_lists_bad_parent_and_page_order(self):
        for changed in (
            message(parentFolderId=OTHER),
            message(body={"content": "private"}),
            message(bodyPreview="private"),
            message(attachments=[{}]),
            message(toRecipients=[{}]),
            message(webLink="https://invalid.test"),
            message(**{"@odata.type": "#microsoft.graph.eventMessage"}),
            message(isRead=1),
            message(receivedDateTime="invalid"),
        ):
            code = (
                "outlook-response-invalid"
                if changed["receivedDateTime"] == "invalid"
                else "outlook-message-mismatch"
            )
            self.refused(identity() + [folder_response(), page_response([changed])], code)
        self.refused(
            identity() + [folder_response(), page_response([message(), message()])], "outlook-page-mismatch"
        )
        self.refused(
            identity()
            + [
                folder_response(),
                page_response([message(1, receivedDateTime="2026-11-28T09:00:00Z"), message(2)]),
            ],
            "outlook-page-mismatch",
        )
        self.refused(
            identity()
            + [
                folder_response(),
                page_response(
                    [
                        message(1, receivedDateTime="2026-11-28T12:00:00.1234566Z"),
                        message(2, receivedDateTime="2026-11-28T12:00:00.1234567Z"),
                    ]
                ),
            ],
            "outlook-page-mismatch",
        )
        self.refused(
            identity() + [folder_response(), page_response([message(), message(2), message(3)])],
            "outlook-response-limit",
        )
        self.refused(
            identity() + [folder_response(), page_response([message(subject="bad\x00control")])],
            "outlook-response-invalid",
        )

    def test_bounded_transport_no_retry_redirect_or_continuation_follow(self):
        params = {"$select": [p.MESSAGE_FIELDS], "$top": ["2"], "$orderby": [p.MESSAGE_ORDER]}
        for payload, status, headers, code in (
            ({}, 429, {}, "outlook-rate-limited"),
            ({}, 302, {"Location": "https://invalid.test"}, "outlook-http-error"),
            (b'{"value":[],"value":[]}', 200, {}, "outlook-response-invalid"),
            (b"x" * (p.MAX_RESPONSE + 1), 200, {}, "outlook-response-limit"),
            ({}, 200, {"Content-Type": "text/html"}, "outlook-response-invalid"),
            ({"value": [], "@odata.deltaLink": "opaque"}, 200, {}, "outlook-page-mismatch"),
        ):
            self.assertEqual(
                len(
                    self.refused(
                        identity()
                        + [
                            folder_response(),
                            response(PAGE_PATH, payload, params=params, status=status, headers=headers),
                        ],
                        code,
                    )
                ),
                4,
            )
        with self.fixture(page_reads([message()], continuation="https://invalid.test/never-follow")) as (
            connector,
            server,
            _,
        ):
            data = self.execute(connector).data
            self.assertFalse(data["complete"])
            self.assertNotIn("invalid.test", repr(data))
            self.assertEqual(len(server.calls), 7)

    def test_literal_plan_exact_count_and_receipt_tamper(self):
        for text in (
            f"Read Outlook Mail folder metadata for folder ID {FOLDER}",
            f'Show my Outlook Mail metadata for folder ID "{FOLDER}".',
        ):
            self.assertEqual(plan.exact_arguments(text, p.FOLDER_GET), FOLDER_ARGS)
            self.assertNotIn(FOLDER, plan.mask_literals(text))
        for text in (
            f"Read Outlook Mail message metadata from folder ID {FOLDER} limit 2",
            f'Show 2 Outlook Mail messages from folder ID "{FOLDER}".',
        ):
            self.assertEqual(plan.exact_arguments(text, p.MESSAGES_LIST), PAGE_ARGS)
            self.assertNotIn(FOLDER, plan.mask_literals(text))
        self.assertEqual(
            plan.exact_arguments(f"Read Outlook Mail messages from folder ID {FOLDER}", p.MESSAGES_LIST),
            FOLDER_ARGS | {"max_results": p.DEFAULT_RESULTS},
        )
        for text in (
            "Read Outlook Mail inbox",
            "Read Outlook Mail messages from folder ID inbox",
            f"Read Outlook Mail messages from folder ID {FOLDER} and send email",
            f"Read Outlook Mail messages from folder ID {FOLDER} limit 11",
            f"Read Outlook Mail messages from folder ID https://example.test/{FOLDER}",
        ):
            self.assertIsNone(plan.exact_arguments(text, p.MESSAGES_LIST))
        self.assertFalse(plan.matches_admitted(self.grant, {"folder_id": OTHER, "max_results": 2}))
        with self.fixture(page_reads([message()])) as (connector, _, __):
            result = self.execute(connector)
            data = deepcopy(result.data)
            data["messages"][0]["subject"]["characters"] += 1
            self.assertFalse(plan.receipt_matches(self.grant, PAGE_ARGS, data))


if __name__ == "__main__":
    unittest.main()
