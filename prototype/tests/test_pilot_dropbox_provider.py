"""Actual disposable HTTP for fixed scoped Dropbox metadata RPCs."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest
from urllib.parse import urlsplit

import requests

from imperium.pilot import dropbox_provider as p, dropbox_plan as plan
from imperium.pilot.contracts import ProviderError

ACCOUNT = "owner-fixture"
SUBJECT = "dbid:SyntheticAccountFixture"
WRONG_SUBJECT = "dbid:WrongAccountFixture"
TEAM = "dbtid:SyntheticTeamFixture"
MEMBER = "dbmid:SyntheticMemberFixture"
HOME = "1234567"
TEAM_ROOT = "2345678"
PERSONAL = p.DropboxRootBinding("user", HOME, HOME, None, None)
TEAM_USER = p.DropboxRootBinding("user", HOME, HOME, TEAM, MEMBER)
TEAM_SPACE = p.DropboxRootBinding("team", TEAM_ROOT, HOME, TEAM, MEMBER)
FOLDER = "id:FolderFixture_123"
FILE = "id:FileFixture_456"
OTHER = "id:OtherFixture_789"
CHILD = "id:ChildFixture_012"
TOKEN = "synthetic-opaque-dropbox-metadata-fixture"
NOW = 1795824000.0
ACCOUNT_PATH = "/2" + p.ACCOUNT_PATH
META_PATH = "/2" + p.METADATA_PATH
LIST_PATH = "/2" + p.LIST_PATH
META_ARGS = {"item_id": FILE}
FOLDER_ARGS = {"folder_id": FOLDER, "max_results": 2}
REQUEST_ID = "fixture-request-abc123"
PRIVATE_NAME = "Private <img src=x> assignment.pdf"
PRIVATE_CURSOR = "opaque-private-cursor-never-retain"


def identity(root=PERSONAL, **changes):
    value = {
        "account_id": SUBJECT,
        "disabled": False,
        "email": "private-email@example.test",
        "name": {"display_name": "PRIVATE OWNER"},
        "profile_photo_url": "https://example.invalid/private-photo",
        "referral_link": "https://example.invalid/no-fetch",
        "root_info": {
            ".tag": root.kind,
            "root_namespace_id": root.root_namespace_id,
            "home_namespace_id": root.home_namespace_id,
        },
    }
    if root.kind == "team":
        value["root_info"]["home_path"] = "/Private Owner"
    if root.team_id is not None:
        value["team"] = {
            "id": root.team_id,
            "name": "PRIVATE TEAM",
            "sharing_policies": {"private": "metadata"},
        }
        value["team_member_id"] = root.team_member_id
    return value | changes


def folder(**changes):
    return {
        ".tag": "folder",
        "id": FOLDER,
        "name": "Notices",
        "path_lower": "/work/notices",
        "path_display": "/Work/Notices",
        "sharing_info": {"parent_shared_folder_id": "SECRET SHARING ID"},
        "property_groups": [{"fields": [{"name": "Sensitive", "value": "PRIVATE PROPERTY"}]}],
    } | changes


def file(**changes):
    return {
        ".tag": "file",
        "id": FILE,
        "name": PRIVATE_NAME,
        "path_lower": "/work/notices/" + PRIVATE_NAME.lower(),
        "path_display": "/Work/Notices/" + PRIVATE_NAME,
        "client_modified": "2026-11-27T11:00:00Z",
        "server_modified": "2026-11-28T12:34:56Z",
        "rev": "a1c10ce0dd78",
        "size": 12345,
        "is_downloadable": True,
        "sharing_info": {"modified_by": WRONG_SUBJECT},
        "file_lock_info": {"lockholder_name": "PRIVATE LOCKHOLDER"},
        "content_hash": "DO NOT STORE HASH",
        "property_groups": [{"fields": [{"name": "Private", "value": "PRIVATE PROPERTY"}]}],
    } | changes


def child(**changes):
    return (
        folder(
            id=CHILD,
            name="Homework",
            path_lower="/work/notices/homework",
            path_display="/Work/Notices/Homework",
        )
        | changes
    )


def other(**changes):
    return (
        file(
            id=OTHER,
            name="Omitted private.pdf",
            path_lower="/work/notices/omitted private.pdf",
            path_display="/Work/Notices/Omitted private.pdf",
        )
        | changes
    )


def response(path, value, *, root=None, body=None, status=200, headers=None, hook=None):
    return {
        "path": path,
        "value": value,
        "root": root,
        "body": body,
        "status": status,
        "headers": headers or {},
        "hook": hook,
    }


def account_response(root=PERSONAL, value=None, **kwargs):
    return response(ACCOUNT_PATH, identity(root) if value is None else value, **kwargs)


def metadata_response(selected=FILE, root=PERSONAL, value=None, **kwargs):
    return response(
        META_PATH,
        file() if value is None else value,
        root=root.root_namespace_id,
        body={
            "path": selected,
            "include_media_info": False,
            "include_deleted": False,
            "include_has_explicit_shared_members": False,
        },
        **kwargs,
    )


def folder_response(root=PERSONAL, value=None, **kwargs):
    return metadata_response(FOLDER, root, folder() if value is None else value, **kwargs)


def page_response(rows, *, root=PERSONAL, limit=2, more=False, value=None, **kwargs):
    return response(
        LIST_PATH,
        {"entries": rows, "cursor": PRIVATE_CURSOR, "has_more": more} if value is None else value,
        root=root.root_namespace_id,
        body={
            "path": FOLDER,
            "recursive": False,
            "include_media_info": False,
            "include_deleted": False,
            "include_has_explicit_shared_members": False,
            "include_mounted_folders": False,
            "include_non_downloadable_files": True,
            "include_restorable_info": False,
            "limit": limit,
        },
        **kwargs,
    )


def read_page(rows, *, root=PERSONAL, more=False, after=None):
    return [
        account_response(root),
        folder_response(root),
        page_response(rows, root=root, more=more),
        folder_response(root, after),
        account_response(root),
    ]


class FixtureServer:
    def __init__(self, responses):
        self.pending = list(responses)
        self.calls = []
        self.unexpected = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                outer.unexpected = True
                self.send_error(405)

            def do_POST(self):
                parsed = urlsplit(self.path)
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length < 0 or length > 4096:
                        raise ValueError()
                    raw = self.rfile.read(length)
                    body = json.loads(raw) if raw else None
                    root = self.headers.get("Dropbox-API-Path-Root")
                    root = json.loads(root) if root is not None else None
                    outer.calls.append(
                        {
                            "path": parsed.path,
                            "body": body,
                            "root": root,
                            "method": self.command,
                            "auth": self.headers.get("Authorization"),
                            "cookie": self.headers.get("Cookie"),
                        }
                    )
                    if not outer.pending:
                        raise ValueError()
                    expected = outer.pending.pop(0)
                    requested_root = (
                        None if expected["root"] is None else {".tag": "root", "root": expected["root"]}
                    )
                    if (
                        parsed.query
                        or parsed.path != expected["path"]
                        or body != expected["body"]
                        or root != requested_root
                        or self.headers.get("Authorization") != "Bearer " + TOKEN
                        or self.headers.get("Cookie") is not None
                        or self.headers.get("Dropbox-API-Select-Admin") is not None
                        or self.headers.get("Dropbox-API-Select-User") is not None
                        or self.headers.get("Dropbox-API-Arg") is not None
                        or self.headers.get("Accept-Encoding") != "identity"
                    ):
                        raise ValueError()
                    if expected["hook"]:
                        expected["hook"]()
                    value = expected["value"]
                    payload = (
                        value if type(value) is bytes else json.dumps(value, ensure_ascii=False).encode()
                    )
                    heads = dict(expected["headers"])
                    self.send_response(expected["status"])
                    self.send_header("Content-Type", heads.pop("Content-Type", "application/json"))
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("X-Dropbox-Request-Id", heads.pop("X-Dropbox-Request-Id", REQUEST_ID))
                    for key, val in heads.items():
                        self.send_header(key, val)
                    self.end_headers()
                    try:
                        self.wfile.write(payload)
                    except OSError:
                        pass
                except (ValueError, TypeError, KeyError, AttributeError):
                    outer.unexpected = True
                    self.send_error(500)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class LocalOnlySession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "POST"
            or parsed.scheme != "https"
            or parsed.netloc != "api.dropboxapi.com"
            or parsed.path not in {ACCOUNT_PATH, META_PATH, LIST_PATH}
            or parsed.query
            or parsed.fragment
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("data", "files", "params"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected provider destination")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs
        )


class DropboxProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.DropboxGrant(
            p.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            PERSONAL,
            7,
            3,
            p.SCOPES,
            (p.DropboxItemBinding(FOLDER, "folder"), p.DropboxItemBinding(FILE, "file")),
            TOKEN,
            NOW + 600,
        )
        self.now = NOW
        self.monotonic = 10.0
        self.authorized = True
        self.gate = p.DropboxRateGate()

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        session = LocalOnlySession(server)
        connector = p.DropboxReadConnector(
            ACCOUNT,
            SUBJECT,
            self.grant.root,
            7,
            3,
            lambda _: self.grant,
            session=session,
            clock=lambda: self.now,
            monotonic=lambda: self.monotonic,
            rate_gate=self.gate,
        )
        try:
            yield server, connector
        finally:
            connector.close()
            session.close()
            server.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.pending, [])

    def execute(self, connector, operation=p.FOLDER_LIST, args=FOLDER_ARGS):
        return connector.execute(operation, args, "owner-reviewed-fixture", lambda: self.authorized)

    def refused(self, responses, code, *, operation=p.FOLDER_LIST, args=FOLDER_ARGS):
        with self.fixture(responses) as (_, connector):
            with self.assertRaisesRegex(ProviderError, code):
                self.execute(connector, operation, args)

    def test_personal_exact_file_metadata_identity_root_bracket(self):
        with self.fixture([account_response(), metadata_response(), account_response()]) as (f, c):
            result = self.execute(c, p.METADATA_GET, META_ARGS)
            self.assertEqual([call["path"] for call in f.calls], [ACCOUNT_PATH, META_PATH, ACCOUNT_PATH])
            self.assertEqual(result.data["item"]["name"], PRIVATE_NAME)
            self.assertEqual(result.data["item"]["size_bytes"], 12345)
            self.assertEqual(result.data["metadata_before"]["request_id"], REQUEST_ID)
            self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, result.data))
            reply = p.render_dropbox_receipt(p.METADATA_GET, META_ARGS, result)
            self.assertIn("No file contents", reply)
            self.assertNotIn(PRIVATE_NAME, reply)
            serialized = json.dumps(result.as_dict())
            for private in (
                TOKEN,
                "private-email",
                "PRIVATE OWNER",
                "private-photo",
                "PRIVATE LOCKHOLDER",
                "DO NOT STORE HASH",
                "PRIVATE PROPERTY",
                WRONG_SUBJECT,
                "SECRET SHARING ID",
            ):
                self.assertNotIn(private, serialized)

    def test_team_root_approximate_page_limit_partial_and_no_cursor(self):
        self.grant = replace(self.grant, root=TEAM_SPACE)
        with self.fixture(read_page([file(), child(), other()], root=TEAM_SPACE, more=True)) as (f, c):
            result = self.execute(c)
            self.assertEqual(
                [call["path"] for call in f.calls],
                [ACCOUNT_PATH, META_PATH, LIST_PATH, META_PATH, ACCOUNT_PATH],
            )
            self.assertEqual(result.data["root"]["team_id"], TEAM)
            self.assertEqual(result.data["root"]["team_member_id"], MEMBER)
            self.assertEqual(result.data["root"]["root_namespace_id"], TEAM_ROOT)
            self.assertEqual([row["item_id"] for row in result.data["entries"]], [FILE, CHILD])
            self.assertEqual(result.data["coverage"]["provider_returned"], 3)
            self.assertEqual(result.data["coverage"]["local_omitted"], 1)
            self.assertTrue(result.data["coverage"]["provider_has_more"])
            self.assertEqual(result.data["partial_reason"], "provider-continuation-and-local-limit")
            self.assertFalse(result.data["complete"])
            serialized = json.dumps(result.as_dict())
            for private in (
                PRIVATE_CURSOR,
                OTHER,
                "Omitted private",
                "PRIVATE TEAM",
                "PRIVATE OWNER",
                "PRIVATE PROPERTY",
                "SECRET SHARING ID",
            ):
                self.assertNotIn(private, serialized)
            self.assertTrue(plan.receipt_matches(self.grant, FOLDER_ARGS, result.data))
            reply = p.render_dropbox_receipt(p.FOLDER_LIST, FOLDER_ARGS, result)
            self.assertIn("1 more item", reply)
            self.assertIn("another page", reply)
            self.assertNotIn(PRIVATE_NAME, reply)
            self.assertFalse(plan.matches_admitted(self.grant, {"item_id": CHILD}))

    def test_complete_filtered_page_and_local_limit_are_distinct(self):
        self.grant = replace(self.grant, root=TEAM_USER)
        for rows, more, reason in (
            ([file()], False, None),
            ([file(), child(), other()], False, "local-limit"),
            ([], True, "provider-continuation"),
        ):
            with (
                self.subTest(reason=reason),
                self.fixture(read_page(rows, root=TEAM_USER, more=more)) as (_, c),
            ):
                result = self.execute(c)
                self.assertEqual(result.data["partial_reason"], reason)
                self.assertIs(result.data["complete"], reason is None)
                reply = p.render_dropbox_receipt(p.FOLDER_LIST, FOLDER_ARGS, result)
                self.assertIn("one Dropbox folder page", reply)
                self.assertIn("No recursive or mounted-folder traversal", reply)
                if not more:
                    self.assertIn("no additional page for this filtered listing", reply)

    def test_wrong_account_disabled_team_or_root_fails_before_item_read(self):
        for value, code in (
            (identity(account_id=WRONG_SUBJECT), "account-identity"),
            (identity(disabled=True), "account-identity"),
            (identity(TEAM_USER), "root-or-team-changed"),
            (identity(TEAM_SPACE), "root-or-team-changed"),
            (
                identity(
                    root_info={
                        ".tag": "team",
                        "root_namespace_id": HOME,
                        "home_namespace_id": HOME,
                        "home_path": "/Home",
                    }
                ),
                "root-invalid",
            ),
        ):
            with self.subTest(code=code):
                self.refused([account_response(value=value)], code)
        self.grant = replace(self.grant, root=TEAM_SPACE)
        wrong = identity(TEAM_SPACE, team_member_id="dbmid:OtherMemberFixture")
        self.refused([account_response(TEAM_SPACE, wrong)], "root-or-team-changed")

    def test_root_migration_http_error_never_rebinds_or_retries(self):
        self.grant = replace(self.grant, root=TEAM_SPACE)
        self.refused(
            [
                account_response(TEAM_SPACE),
                folder_response(
                    TEAM_SPACE,
                    value={
                        "error": {
                            ".tag": "invalid_root",
                            "invalid_root": {".tag": "user", "root_namespace_id": "99999"},
                        }
                    },
                    status=422,
                ),
            ],
            "root-or-team-changed",
        )
        self.assertEqual(self.grant.root, TEAM_SPACE)

    def test_exact_identity_kind_and_mount_path_refusal(self):
        for value, code in (
            (file(id=OTHER), "item-mismatch"),
            (folder(id=FILE), "item-mismatch"),
            (file(path_lower=None), "response-invalid"),
            (file(path_lower="/work/notices/not-the-name.pdf"), "path-unverified"),
            (file(path_display="/someone/else/file.pdf"), "path-unverified"),
            (file(content="PRIVATE RAW BYTES"), "item-mismatch"),
            ({" .tag": "deleted", "name": "Deleted", "path_lower": "/deleted"}, "item-mismatch"),
        ):
            with self.subTest(code=code):
                self.refused(
                    [account_response(), metadata_response(value=value)],
                    code,
                    operation=p.METADATA_GET,
                    args=META_ARGS,
                )

    def test_folder_children_must_be_direct_unique_valid_and_bounded(self):
        cases = (
            (
                [file(path_lower="/elsewhere/" + PRIVATE_NAME.lower(), path_display=None)],
                "folder-child-unverified",
            ),
            (
                [file(path_lower="/work/notices/nested/" + PRIVATE_NAME.lower(), path_display=None)],
                "folder-child-unverified",
            ),
            ([file(), file()], "folder-child-unverified"),
            ([file(), file(id=OTHER)], "folder-child-unverified"),
            ([file(id=FOLDER)], "folder-child-unverified"),
            ([{".tag": "deleted", "name": "Gone", "path_lower": "/work/notices/gone"}], "item-mismatch"),
            ([file()] * 41, "page-invalid"),
            # Validate omitted tail too; don't claim partial success on a bad row.
            (
                [file(), child(), other(path_lower="/another/omitted private.pdf", path_display=None)],
                "folder-child-unverified",
            ),
        )
        for rows, code in cases:
            with self.subTest(code=code):
                self.refused([account_response(), folder_response(), page_response(rows)], code)

    def test_folder_or_identity_changed_after_page_discards_all(self):
        moved = folder(path_lower="/new/notices", path_display="/New/Notices")
        self.refused(
            [account_response(), folder_response(), page_response([file()]), folder_response(value=moved)],
            "folder-changed",
        )
        self.refused(
            [
                account_response(),
                folder_response(),
                page_response([file()]),
                folder_response(),
                account_response(value=identity(TEAM_USER)),
            ],
            "root-or-team-changed",
        )

    def test_unadmitted_file_as_folder_invalid_scope_and_revoke_no_egress(self):
        self.refused([], "item-not-admitted", args={"folder_id": FILE, "max_results": 2})
        self.refused([], "item-not-admitted", args={"folder_id": CHILD, "max_results": 2})
        self.refused([], "invalid-arguments", args={"folder_id": "/work/notices", "max_results": 2})
        self.refused([], "invalid-arguments", args={"folder_id": FOLDER, "max_results": True})
        self.authorized = False
        self.refused([], "permission-revoked")
        self.authorized = True
        self.grant = replace(self.grant, expires_at=NOW)
        self.refused([], "reconnect-required")
        self.grant = replace(self.grant, expires_at=NOW + 600, scopes=p.SCOPES | {"files.content.read"})
        self.refused([], "connection-changed")

    def test_mid_page_revoke_or_exact_grant_change_drops_result(self):
        def revoke():
            self.authorized = False

        self.refused(
            [account_response(), folder_response(), page_response([file()], hook=revoke)],
            "permission-revoked",
        )
        self.authorized = True

        def replace_grant():
            self.grant = replace(self.grant, revision=8)

        self.refused(
            [account_response(), folder_response(), page_response([file()], hook=replace_grant)],
            "connection-changed",
        )

    def test_rate_limit_redirect_no_retry_and_response_strictness(self):
        self.refused(
            [account_response(status=302, headers={"Location": "https://example.invalid/no-fetch"})],
            "http-error",
        )
        self.refused([account_response(status=429, headers={"Retry-After": "3"})], "rate-limited")
        self.refused([], "rate-limited")
        self.monotonic += 4
        self.refused(
            [account_response(value=b'{"account_id":"dbid:first","account_id":"dbid:second"}')],
            "response-invalid",
        )
        self.refused([account_response(headers={"Content-Encoding": "gzip"})], "response-invalid")
        self.refused([account_response(status=429)], "rate-limited")
        self.monotonic += 86400
        self.refused([], "rate-limited")

    def test_receipt_recovery_strict_projection_and_current_root(self):
        with self.fixture(read_page([file(), child(), other()], more=True)) as (_, c):
            result = self.execute(c)
            reply = p.render_dropbox_receipt(p.FOLDER_LIST, FOLDER_ARGS, result)
            serialized = deepcopy(result.as_dict())
            serialized["data"]["task_epoch"] = 9
            self.assertEqual(p.render_dropbox_receipt(p.FOLDER_LIST, FOLDER_ARGS, serialized), reply)
            self.assertTrue(plan.receipt_matches(self.grant, FOLDER_ARGS, serialized["data"]))
            for mutation in (
                "false-complete",
                "wrong-root",
                "wrong-item",
                "wrong-child",
                "cursor",
                "wrong-task-epoch",
                "missing-verified",
                "wrong-count",
            ):
                bad = deepcopy(serialized)
                if mutation == "false-complete":
                    bad["data"]["complete"] = True
                if mutation == "wrong-root":
                    bad["data"]["root"]["root_namespace_id"] = "999999"
                if mutation == "wrong-item":
                    bad["data"]["item"]["item_id"] = OTHER
                if mutation == "wrong-child":
                    bad["data"]["entries"][0]["path_lower"] = "/outside"
                if mutation == "cursor":
                    bad["data"]["cursor"] = PRIVATE_CURSOR
                if mutation == "wrong-task-epoch":
                    bad["data"]["task_epoch"] = True
                if mutation == "missing-verified":
                    del bad["verified"]
                if mutation == "wrong-count":
                    bad["data"]["coverage"]["local_omitted"] = 0
                self.assertIsNone(p.render_dropbox_receipt(p.FOLDER_LIST, FOLDER_ARGS, bad))
                if mutation != "missing-verified":
                    self.assertFalse(plan.receipt_matches(self.grant, FOLDER_ARGS, bad["data"]))
            self.assertFalse(
                plan.receipt_matches(replace(self.grant, root=TEAM_USER), FOLDER_ARGS, result.data)
            )

    def test_closed_literal_plan_does_not_infer_paths_or_workspace(self):
        self.assertEqual(
            plan.exact_arguments(f"Read Dropbox metadata for item ID {FILE}", p.METADATA_GET), META_ARGS
        )
        self.assertEqual(
            plan.exact_arguments(f'List Dropbox folder ID "{FOLDER}" limit 2.', p.FOLDER_LIST), FOLDER_ARGS
        )
        self.assertEqual(
            plan.exact_arguments(f"Show 2 Dropbox entries from folder ID {FOLDER}", p.FOLDER_LIST),
            FOLDER_ARGS,
        )
        self.assertNotIn(FOLDER, plan.mask_literals(f"List Dropbox folder ID {FOLDER}"))
        self.assertNotIn(FOLDER, plan.mask_literals(f"https://example.invalid/{FOLDER}"))
        self.assertIsNone(
            plan.exact_arguments(f"Read Dropbox folder metadata for folder ID {FILE}", p.METADATA_GET)
        )
        for text in (
            "List Dropbox folder Work",
            "List Dropbox folder ID /Work/Notices",
            f"List Dropbox folder ID {FOLDER} limit 21",
            f"List Dropbox folder ID {FOLDER} and share it",
            f"List Dropbox folder ID {FOLDER} or {OTHER}",
            f"List Dropbox folder ID https://example.invalid/{FOLDER}",
            "List Dropbox folder ID ns:123/Work",
            "List Dropbox folder ID id:../../escape",
        ):
            self.assertIsNone(plan.exact_arguments(text, p.FOLDER_LIST))
