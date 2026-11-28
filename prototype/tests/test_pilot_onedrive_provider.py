"""Actual disposable Graph HTTP for an independently admitted preexisting owned OneDrive."""

from contextlib import contextmanager
from dataclasses import asdict, replace
import json
import unittest
from urllib.parse import quote, urlsplit

import requests
from imperium.pilot import onedrive_provider as p, onedrive_plan as plan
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

TOKEN = "synthetic-onedrive-read-fixture-token"
DRIVE = "b!ExactFixtureOwnedDrive"
OTHER_DRIVE = "b!UnadmittedOtherDrive"
FOLDER = "0123ExactFolder"
FILE = "0123ExactFile"
CHILD = "0123ChildFile"
SECOND = "0123ChildFolder"
UNADMITTED = "0123UnadmittedItem"
PARENT = "0123PrivateParent"
DRIVE_PATH = "/v1.0/drives/" + quote(DRIVE, safe="")
FOLDER_PATH = DRIVE_PATH + "/items/" + quote(FOLDER, safe="")
FILE_PATH = DRIVE_PATH + "/items/" + quote(FILE, safe="")
PAGE_PATH = FOLDER_PATH + "/children"
META_ARGS = {"item_id": FOLDER}
PAGE_ARGS = META_ARGS | {"max_results": 2}
FILE_ARGS = {"item_id": FILE}
PRIVATE_OWNER = "Private Owner"
PRIVATE_PARENT = "Private parent title"
PRIVATE_PATH = "/drives/opaque/root:/private/path"
PRIVATE_TITLE = "Private <script>literal file</script>"
PRIVATE_FOLDER = "Private folder"
PRIVATE_HASH = "Synthetic private content fingerprint"
NEXT = "https://graph.microsoft.com/v1.0/drives/opaque/items/opaque/children?$skiptoken=private-cursor"
REQUEST_ID = "45678901-4567-4567-4567-4567890123de"
MODIFIED = "2026-11-28T12:00:00.1234567Z"


def drive(tenant=TENANT, **changes):
    return {
        "id": DRIVE,
        "driveType": "personal" if tenant == p.PERSONAL_TENANT else "business",
        "owner": {"user": {"id": SUBJECT, "displayName": PRIVATE_OWNER}},
        "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#drives/$entity",
    } | changes


def parent(identifier=PARENT, tenant=TENANT, **changes):
    return {
        "driveId": DRIVE,
        "driveType": "personal" if tenant == p.PERSONAL_TENANT else "business",
        "id": identifier,
        "name": PRIVATE_PARENT,
        "path": PRIVATE_PATH,
    } | changes


def folder(identifier=FOLDER, parent_id=PARENT, tenant=TENANT, **changes):
    return {
        "id": identifier,
        "name": PRIVATE_FOLDER,
        "size": 123,
        "lastModifiedDateTime": MODIFIED,
        "parentReference": parent(parent_id, tenant),
        "folder": {"childCount": 2},
        "@odata.etag": "fixture-etag",
    } | changes


def file(identifier=FILE, parent_id=PARENT, tenant=TENANT, **changes):
    return {
        "id": identifier,
        "name": PRIVATE_TITLE,
        "size": 123,
        "lastModifiedDateTime": MODIFIED,
        "parentReference": parent(parent_id, tenant),
        "file": {"mimeType": "text/plain", "hashes": {"sha256Hash": PRIVATE_HASH}},
        "@odata.etag": "fixture-etag",
    } | changes


def drive_response(value=None, *, tenant=TENANT, **kwargs):
    return response(
        DRIVE_PATH, drive(tenant) if value is None else value, params={"$select": [p.DRIVE_FIELDS]}, **kwargs
    )


def item_response(value=None, *, tenant=TENANT, identifier=FOLDER, **kwargs):
    return response(
        DRIVE_PATH + "/items/" + quote(identifier, safe=""),
        (folder(tenant=tenant) if identifier == FOLDER else file(tenant=tenant)) if value is None else value,
        params={"$select": [p.ITEM_FIELDS]},
        **kwargs,
    )


def page_response(rows, *, continuation=None, limit=2, **kwargs):
    body = {"value": rows, "@odata.context": "https://graph.microsoft.com/v1.0/$metadata#driveItems"}
    if continuation is not None:
        body["@odata.nextLink"] = continuation
    return response(PAGE_PATH, body, params={"$select": [p.ITEM_FIELDS], "$top": [str(limit)]}, **kwargs)


def prefix(tenant=TENANT):
    return identity(tenant) + [drive_response(tenant=tenant), item_response(tenant=tenant)]


def meta_reads(tenant=TENANT, identifier=FOLDER):
    return (
        identity(tenant)
        + [
            drive_response(tenant=tenant),
            item_response(tenant=tenant, identifier=identifier),
            drive_response(tenant=tenant),
        ]
        + identity(tenant)
    )


def page_reads(rows, *, tenant=TENANT, continuation=None, after=None):
    return (
        prefix(tenant)
        + [
            page_response(rows, continuation=continuation, headers={"request-id": REQUEST_ID}),
            item_response(after, tenant=tenant),
            drive_response(tenant=tenant),
        ]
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
            or parsed.path not in {ME_PATH, ORG_PATH, DRIVE_PATH, FOLDER_PATH, FILE_PATH, PAGE_PATH}
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected OneDrive request")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs
        )


class OneDriveProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.OneDriveGrant(
            p.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            TENANT,
            DRIVE,
            7,
            3,
            p.SCOPES,
            (p.ItemBinding(FOLDER, "folder"), p.ItemBinding(FILE, "file")),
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
                connector = p.OneDriveConnector(
                    ACCOUNT,
                    SUBJECT,
                    self.grant.tenant_id,
                    DRIVE,
                    7,
                    3,
                    lambda _: self.grant,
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

    def execute(self, connector, operation=p.FOLDER_LIST, args=PAGE_ARGS):
        return connector.execute(operation, args, "fixture", lambda: self.allowed)

    def refused(self, responses, error, operation=p.FOLDER_LIST, args=PAGE_ARGS):
        with self.fixture(responses) as (connector, _), self.assertRaisesRegex(ProviderError, error):
            self.execute(connector, operation, args)

    def test_work_exact_folder_metadata_brackets_identity_and_owned_drive(self):
        with self.fixture(meta_reads()) as (connector, server):
            evidence = self.execute(connector, p.ITEM_GET, META_ARGS)
            self.assertEqual(
                [c["path"] for c in server.calls],
                [ME_PATH, ORG_PATH, DRIVE_PATH, FOLDER_PATH, DRIVE_PATH, ME_PATH, ORG_PATH],
            )
        self.assertEqual(evidence.data["item"]["name"]["text"], PRIVATE_FOLDER)
        self.assertEqual(evidence.data["drive"]["owner_subject"], SUBJECT)
        self.assertFalse(evidence.data["children_retrieved"])
        self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, evidence.data))
        for private in (PRIVATE_OWNER, PRIVATE_PARENT, PRIVATE_PATH, PARENT, TOKEN):
            self.assertNotIn(private, json.dumps(evidence.data))
        self.assertIn("metadata", p.render_onedrive_receipt(p.ITEM_GET, META_ARGS, evidence))

    def test_personal_exact_graph_owner_pin_and_file_metadata_only(self):
        self.grant = replace(self.grant, tenant_id=p.PERSONAL_TENANT)
        with self.fixture(meta_reads(p.PERSONAL_TENANT, FILE)) as (connector, server):
            evidence = self.execute(connector, p.ITEM_GET, FILE_ARGS)
            self.assertEqual(
                [c["path"] for c in server.calls], [ME_PATH, DRIVE_PATH, FILE_PATH, DRIVE_PATH, ME_PATH]
            )
        self.assertEqual(evidence.data["item"]["kind"], "file")
        self.assertIsNone(evidence.data["item"]["child_count"])
        self.assertFalse(evidence.data["contents_retrieved"])
        for private in (PRIVATE_HASH, "text/plain", PRIVATE_OWNER, PRIVATE_PARENT, PRIVATE_PATH):
            self.assertNotIn(private, json.dumps(evidence.data))
        self.assertTrue(plan.receipt_matches(self.grant, FILE_ARGS, evidence.data))

    def test_bounded_partial_children_exact_parent_and_no_auto_admission(self):
        rows = [file(CHILD, FOLDER, name=PRIVATE_TITLE + "X" * 700), folder(SECOND, FOLDER)]
        with self.fixture(page_reads(rows, continuation=NEXT)) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual(
                [c["path"] for c in server.calls],
                [
                    ME_PATH,
                    ORG_PATH,
                    DRIVE_PATH,
                    FOLDER_PATH,
                    PAGE_PATH,
                    FOLDER_PATH,
                    DRIVE_PATH,
                    ME_PATH,
                    ORG_PATH,
                ],
            )
        data = evidence.data
        self.assertEqual(data["item_count"], 2)
        self.assertTrue(data["coverage"]["continuation_reported"])
        self.assertFalse(data["complete"])
        self.assertTrue(data["items"][0]["name"]["truncated"])
        self.assertEqual(data["items"][0]["parent_item_id"], FOLDER)
        self.assertEqual(data["items"][1]["kind"], "folder")
        self.assertEqual(data["page_response"]["request_id"], REQUEST_ID)
        self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, data))
        self.assertFalse(plan.matches_admitted(self.grant, {"item_id": CHILD}))
        self.assertFalse(plan.matches_admitted(self.grant, {"item_id": SECOND, "max_results": 2}))
        self.refused([], "onedrive-item-not-admitted", p.ITEM_GET, {"item_id": CHILD})
        reply = p.render_onedrive_receipt(p.FOLDER_LIST, PAGE_ARGS, evidence)
        self.assertIn("2 OneDrive items", reply)
        self.assertIn("partial", reply)
        for private in (PRIVATE_TITLE, PRIVATE_FOLDER, DRIVE, FOLDER, CHILD, NEXT, TOKEN):
            self.assertNotIn(private, reply)
        for private in (PRIVATE_OWNER, PRIVATE_PARENT, PRIVATE_PATH, PRIVATE_HASH, NEXT, TOKEN):
            self.assertNotIn(private, json.dumps(data))

    def test_large_integer_file_size_preserves_exact_decimal_receipt(self):
        value = file(size=2**53 + 1)
        responses = (
            identity()
            + [drive_response(), item_response(value, identifier=FILE), drive_response()]
            + identity()
        )
        with self.fixture(responses) as (connector, _):
            evidence = self.execute(connector, p.ITEM_GET, FILE_ARGS)
        self.assertEqual(evidence.data["item"]["size_bytes"], "9007199254740993")
        encoded = json.loads(json.dumps(asdict(evidence)))
        self.assertIsNotNone(p.render_onedrive_receipt(p.ITEM_GET, FILE_ARGS, encoded))
        for bad in (2**53 + 1, "09007199254740993", "9223372036854775808", "1e6"):
            encoded["data"]["item"]["size_bytes"] = bad
            self.assertIsNone(p.render_onedrive_receipt(p.ITEM_GET, FILE_ARGS, encoded))

    def test_empty_page_never_complete_inventory(self):
        with self.fixture(page_reads([])) as (connector, _):
            result = self.execute(connector)
        self.assertFalse(result.data["complete"])
        self.assertEqual(result.data["item_count"], 0)
        reply = p.render_onedrive_receipt(p.FOLDER_LIST, PAGE_ARGS, result)
        self.assertIn("no additional page", reply)
        self.assertIn("complete folder inventory", reply)

    def test_wrong_principal_tenant_drive_owner_library_and_shared_drive_refusal(self):
        self.refused(identity(subject=WRONG)[:1], "onedrive-identity-mismatch")
        self.refused(identity(tenant=WRONG), "onedrive-tenant-mismatch")
        for bad in (
            drive(id=OTHER_DRIVE),
            drive(driveType="documentLibrary"),
            drive(driveType="personal"),
            drive(owner={"user": {"id": WRONG}}),
            drive(owner={"group": {"id": SUBJECT}}),
            drive(owner=None),
        ):
            self.refused(identity() + [drive_response(bad)], "onedrive-owned-drive-mismatch")
        self.grant = replace(self.grant, tenant_id=p.PERSONAL_TENANT)
        self.refused(
            identity(p.PERSONAL_TENANT)
            + [drive_response(drive(p.PERSONAL_TENANT, owner={"user": {"id": "1234567890ABCDEF"}}))],
            "onedrive-identity-invalid",
        )

    def test_exact_item_type_parent_remote_package_deleted_root_and_url_refusal(self):
        for bad, error in (
            (folder(id=UNADMITTED), "onedrive-item-membership-mismatch"),
            (folder(parentReference=parent(driveId=OTHER_DRIVE)), "onedrive-item-membership-mismatch"),
            (folder(parentReference=parent(shareId="unrequested-link")), "onedrive-item-membership-mismatch"),
            (file(FOLDER), "onedrive-item-kind-mismatch"),
            (folder(remoteItem={"id": UNADMITTED}), "onedrive-item-mismatch"),
            (folder(package={"type": "oneNote"}), "onedrive-item-mismatch"),
            (folder(deleted={}), "onedrive-item-mismatch"),
            (folder(root={}), "onedrive-item-mismatch"),
            (
                folder(**{"@microsoft.graph.downloadUrl": "https://example.test/private"}),
                "onedrive-item-mismatch",
            ),
        ):
            self.refused(identity() + [drive_response(), item_response(bad)], error)
        for bad in (
            file(CHILD, UNADMITTED),
            file(CHILD, FOLDER, parentReference=parent(FOLDER, driveId=OTHER_DRIVE)),
        ):
            self.refused(prefix() + [page_response([bad])], "onedrive-item-membership-mismatch")
        self.refused(
            prefix() + [page_response([file(CHILD, FOLDER, remoteItem={"id": UNADMITTED})])],
            "onedrive-item-mismatch",
        )

    def test_folder_metadata_drift_child_duplicates_bound_and_late_drive_change(self):
        self.refused(
            prefix() + [page_response([file(CHILD, FOLDER)]), item_response(folder(name="changed"))],
            "onedrive-item-changed",
        )
        self.refused(
            identity()
            + [
                drive_response(),
                item_response(folder(name="X" * 512 + "old")),
                page_response([]),
                item_response(folder(name="X" * 512 + "new")),
            ],
            "onedrive-item-changed",
        )
        self.refused(
            prefix() + [page_response([file(CHILD, FOLDER), file(CHILD, FOLDER)])], "onedrive-page-mismatch"
        )
        self.refused(
            prefix() + [page_response([file(CHILD, FOLDER), file(SECOND, FOLDER), file(UNADMITTED, FOLDER)])],
            "onedrive-response-limit",
        )
        self.refused(
            prefix()
            + [page_response([]), item_response(), drive_response(drive(owner={"user": {"id": WRONG}}))],
            "onedrive-owned-drive-mismatch",
        )

    def test_http_failure_duplicate_json_bound_and_no_redirect_retry(self):
        for step, error in (
            (item_response(status=429), "onedrive-rate-limited"),
            (
                item_response(status=302, headers={"Location": "https://example.test/download"}),
                "onedrive-http-error",
            ),
            (item_response(b'{"id":"x","id":"y"}'), "onedrive-response-invalid"),
            (item_response(b" " * (p.MAX_RESPONSE + 1)), "onedrive-response-limit"),
        ):
            self.refused(identity() + [drive_response(), step], error)

    def test_pre_http_admission_type_scope_expiry_and_revocation(self):
        self.refused([], "onedrive-folder-not-admitted", p.FOLDER_LIST, FILE_ARGS)
        self.refused([], "onedrive-item-not-admitted", p.ITEM_GET, {"item_id": UNADMITTED})
        self.refused([], "invalid-arguments", p.ITEM_GET, {"item_id": "root"})
        self.refused([], "invalid-arguments", p.ITEM_GET, {"item_id": "abc:/content"})
        self.grant = replace(self.grant, scopes=p.SCOPES | {"Files.Read.All"})
        self.refused([], "onedrive-scope-missing-or-unapproved")
        self.grant = replace(self.grant, scopes=p.SCOPES, expires_at=NOW)
        self.refused([], "onedrive-reconnect-required")
        self.grant = replace(self.grant, expires_at=NOW + 600)
        self.refused(
            prefix() + [page_response([], hook=lambda: setattr(self, "allowed", False))], "permission-revoked"
        )
        self.allowed = True
        self.refused(
            prefix()
            + [
                page_response(
                    [], hook=lambda: setattr(self, "grant", replace(self.grant, drive_id=OTHER_DRIVE))
                )
            ],
            "onedrive-connection-changed",
        )

    def test_exact_literal_and_forged_receipt(self):
        exact = f'Read OneDrive children from folder ID "{FOLDER}" limit 2'
        self.assertEqual(plan.exact_arguments(exact, p.FOLDER_LIST), PAGE_ARGS)
        self.assertNotIn(FOLDER, plan.mask_literals(exact))
        self.assertEqual(
            plan.exact_arguments(f"Show OneDrive item metadata for item ID {FILE}.", p.ITEM_GET), FILE_ARGS
        )
        for text in (
            exact + " and share",
            exact.replace(FOLDER, "root"),
            exact.replace(FOLDER, "https://example.test/item"),
            exact.replace("limit 2", "limit 26"),
        ):
            self.assertIsNone(plan.exact_arguments(text, p.FOLDER_LIST))
        with self.fixture(page_reads([file(CHILD, FOLDER)])) as (connector, _):
            evidence = self.execute(connector)
        data = asdict(evidence)
        data["data"]["task_epoch"] = 0
        self.assertIsNotNone(p.render_onedrive_receipt(p.FOLDER_LIST, PAGE_ARGS, data))
        self.assertFalse(
            plan.receipt_matches(replace(self.grant, drive_id=OTHER_DRIVE), PAGE_ARGS, data["data"])
        )
        data["data"]["items"][0]["parent_item_id"] = UNADMITTED
        self.assertIsNone(p.render_onedrive_receipt(p.FOLDER_LIST, PAGE_ARGS, data))


if __name__ == "__main__":
    unittest.main()
