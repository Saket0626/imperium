"""Exact fixed GraphQL query boundary, actual disposable local HTTP, no live provider."""

from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
import requests

from imperium.pilot import monday_provider as p
from imperium.pilot.monday_connection import MondayConnectionStore
from imperium.pilot.monday_plan import exact_arguments
from tempfile import TemporaryDirectory
from pathlib import Path

ACCOUNT = "fixture-owner"
SUBJECT = "728419472"
TENANT = "318937528"
BOARD = "8327691432"
TOKEN = "synthetic-monday-oauth-example"
PRIVATE = "Confidential fixture <img src=x onerror=forbidden()>"
STAMP = "2026-11-28T12:30:00Z"
NOW = 1795899600.0
PATH = "/v2"
EXACT = f'Read monday.com metadata for board ID "{BOARD}"'
ARGS = {"board_id": BOARD}
IDENTITY_PAYLOAD = {"query": p.IDENTITY_QUERY, "variables": {}}
BOARD_PAYLOAD = {"query": p.BOARD_QUERY, "variables": {"ids": [BOARD]}}


def identity(**changes):
    return IDENTITY_PAYLOAD, {"data": {"version": {"value": p.API_VERSION},
        "me": {"id": SUBJECT, "account_id": TENANT, "status": "ACTIVE", "is_deleted": False} | changes},
        "account_id": int(TENANT), "extensions": {"request_id": "fixture-identity"}}, 200


def board(**changes):
    return BOARD_PAYLOAD, {"data": {"version": {"value": p.API_VERSION},
        "boards": [{"id": BOARD, "name": PRIVATE, "board_kind": "private", "state": "active", "type": "board",
                    "updated_at": STAMP, "owners": [{"id": SUBJECT}], "team_owners": []} | changes]},
        "account_id": int(TENANT), "extensions": {"request_id": "fixture-board"}}, 200


def alter(response, **changes):
    payload, value, status = response
    return payload, value | changes, status


def credentials(now=NOW):
    return {"subject": SUBJECT, "monday_account_id": TENANT, "grant_context": "oauth-2.1",
            "scopes": sorted(p.SCOPES), "targets": [BOARD], "access_token": TOKEN, "expires_at": now + 1800}


class FixtureServer:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.error = None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                outer.error = "unexpected GET"
                self.send_error(405)

            def do_POST(self):
                try:
                    parsed = urlsplit(self.path)
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                    outer.calls.append({"method": self.command, "path": parsed.path, "body": body,
                        "authorization": self.headers.get("Authorization"), "version": self.headers.get("API-Version"),
                        "cookie": self.headers.get("Cookie"), "query": parsed.query})
                    assert parsed.path == PATH and not parsed.query and not parsed.fragment
                    assert self.headers.get("Authorization") == "Bearer " + TOKEN
                    assert self.headers.get("Content-Type") == "application/json"
                    assert self.headers.get("Cookie") is None and self.headers.get("API-Version") == p.API_VERSION
                    expected, value, status = outer.responses.pop(0)
                    assert body == expected and body["query"] in {p.IDENTITY_QUERY, p.BOARD_QUERY}
                    raw = json.dumps(value).encode()
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except BaseException as exc:
                    outer.error = type(exc).__name__
                    self.send_error(500)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=.01), daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        if (method != "POST" or url != p.API or self.trust_env or not self.verify
            or kwargs.get("allow_redirects") is not False or kwargs.get("stream") is not True
            or set(kwargs.get("json", {})) != {"query", "variables"}
            or any(field in kwargs for field in ("params", "data", "files"))):
            self.fixture.error = "unexpected request"
            raise AssertionError("unexpected fixture request")
        return super().request(method, f"http://127.0.0.1:{self.fixture.server.server_port}{PATH}", **kwargs)


def check_calls(calls):
    assert [call["body"] for call in calls] == [IDENTITY_PAYLOAD, BOARD_PAYLOAD, IDENTITY_PAYLOAD]
    assert all(call["method"] == "POST" and call["path"] == PATH and not call["query"]
               and call["cookie"] is None and call["version"] == p.API_VERSION
               and call["authorization"] == "Bearer " + TOKEN for call in calls)


class MondayProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.epoch = 0
        def changed(namespace, account, epoch, revision, event):
            self.assertEqual(namespace, p.NAMESPACE)
            self.assertEqual(account, ACCOUNT)
            self.assertEqual(epoch, self.epoch)
            self.epoch += 1
            return self.epoch
        self.manager = MondayConnectionStore(self.path, Fernet.generate_key(),
            current_epoch=lambda _: self.epoch, on_change=changed, clock=lambda: NOW)
        self.manager.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=credentials())
        self.grant = self.manager.load(ACCOUNT)

    @contextmanager
    def fixture(self, responses, grant=None):
        fixture = FixtureServer(responses)
        candidate = self.grant if grant is None else grant
        with LocalSession(fixture) as session:
            connector = p.MondayConnector(ACCOUNT, self.grant.subject, self.grant.monday_account_id,
                self.grant.revision, self.grant.account_epoch,
                lambda _: candidate, transient_output=True, session=session, clock=lambda: NOW)
            try:
                yield fixture, connector
            finally:
                connector.close()
                fixture.close()
                self.assertIsNone(fixture.error)
                self.assertEqual(fixture.responses, [])

    def test_exact_query_and_receipt(self):
        self.assertEqual(exact_arguments(EXACT, p.BOARD_GET), ARGS)
        self.assertIsNone(exact_arguments(EXACT.replace("monday.com","mondayXcom"), p.BOARD_GET))
        with self.fixture([identity(), board(), identity()]) as (server, connector):
            evidence = connector.execute(p.BOARD_GET, ARGS, "fixture", lambda: True)
            check_calls(server.calls)
            projection = p.transient_display(p.BOARD_GET, ARGS, evidence)
            self.assertEqual(projection["board"], {"name": PRIVATE, "updated_at": STAMP,
                                                  "board_kind": "private", "state": "active"})
            self.assertEqual(set(p.durable_audit_receipt(p.BOARD_GET, ARGS, evidence)),
                             {"provider","operation","verified","retrieved_at","provider_metadata_persisted"})
        self.assertEqual(self.manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=self.epoch), 2)
        self.assertIsNone(self.manager.load(ACCOUNT))
        self.assertEqual(self.manager._row(ACCOUNT)[2:], ("revoked", None))

    def test_wrong_identity_version_scope_account_or_board_fail_closed(self):
        for responses in (
            [identity(id="999")], [identity(account_id="999")], [identity(status="INACTIVE")],
            [identity(is_deleted=True)], [alter(identity(), account_id=11)],
            [alter(identity(), errors=[{"message":"private fixture error"}])],
            [alter(identity(), data={"version":{"value":"2026-07"},"me":identity()[1]["data"]["me"]})],
            [identity(), board(id="999")], [identity(), board(board_kind="public")],
            [identity(), board(state="archived")], [identity(), board(type="document")],
            [identity(), board(owners=[{"id":"999"}])], [identity(), board(owners=[{"id":SUBJECT},{"id":"999"}])],
            [identity(), board(team_owners=[{"id":"999"}])], [identity(), board(team_owners=None)],
            [identity(), board(items_page={})], [identity(), board(updated_at="invalid")],
            [identity(), alter(board(), errors=[{"message":"private fixture error"}])],
            [identity(), board(), identity(account_id="999")],
        ):
            with self.subTest(count=len(responses)), self.fixture(responses) as (_, connector):
                with self.assertRaises(p.ProviderError):
                    connector.execute(p.BOARD_GET, ARGS, "fixture", lambda: True)
        for grant, args in (
            (replace(self.grant, scopes=frozenset({"me:read"})), ARGS),
            (replace(self.grant, scopes=self.grant.scopes | {"boards:write"}), ARGS),
            (replace(self.grant, grant_context="legacy"), ARGS),
            (replace(self.grant, expires_at=NOW-1), ARGS),
            (self.grant, {"board_id":"999"}),
        ):
            with self.fixture([], grant) as (server, connector), self.assertRaises(p.ProviderError):
                connector.execute(p.BOARD_GET, args, "fixture", lambda: True)
                self.assertFalse(server.calls)

    def test_invalid_publication_does_not_replace_exact_grant(self):
        for changes in ({"grant_context":"legacy"}, {"scopes":["boards:read"]}, {"scopes":sorted(p.SCOPES|{"boards:write"})},
                        {"monday_account_id":42}, {"refresh_token":"unused"}, {"targets":[BOARD,BOARD]}, {"expires_at":NOW-1}):
            with self.assertRaises(p.ProviderError):
                self.manager.publish(ACCOUNT, expected_revision=1, expected_epoch=self.epoch,
                                     credentials=credentials() | changes)
            self.assertEqual(self.manager.load(ACCOUNT),self.grant)


if __name__ == "__main__":
    unittest.main()
