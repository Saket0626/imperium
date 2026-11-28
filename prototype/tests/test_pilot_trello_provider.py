"""Actual disposable Trello delegated exact metadata reads; no live account."""

from contextlib import contextmanager
from dataclasses import asdict, replace
import json
from urllib.parse import urlsplit
import unittest
from unittest.mock import Mock
import requests
from imperium.pilot import trello_provider as p, trello_plan as plan
from imperium.pilot.contracts import ProviderError
from test_pilot_microsoft_todo_provider import FixtureServer, response, ACCOUNT, NOW

SUBJECT = "1" * 24
WORKSPACE = "2" * 24
BOARD = "3" * 24
LIST = "4" * 24
CARD = "5" * 24
OTHER = "6" * 24
SECOND_BOARD = "7" * 24
SECOND_CARD = "8" * 24
TOKEN = "synthetic-trello-read-oauth-fixture-token"
ME_PATH = "/1/members/me"
BOARD_PATH = "/1/boards/" + BOARD
CARD_PATH = "/1/cards/" + CARD
BOARD_ARGS = {"board_id": BOARD}
CARD_ARGS = BOARD_ARGS | {"card_id": CARD}
PRIVATE_BOARD = "Private board <img src=x>"
PRIVATE_CARD = "Private <script>literal</script> task"
DUE = "2026-11-28T14:15:00.123Z"
ACTIVITY = "2026-11-28T12:00:00.123Z"


def identity(**changes):
    return response(ME_PATH, {"id": SUBJECT} | changes, params={"fields": [p.IDENTITY_FIELDS]})


def board(**changes):
    return {
        "id": BOARD,
        "name": PRIVATE_BOARD,
        "closed": False,
        "idOrganization": WORKSPACE,
        "enterpriseOwned": False,
    } | changes


def card(**changes):
    return {
        "id": CARD,
        "name": PRIVATE_CARD,
        "closed": False,
        "due": DUE,
        "dueComplete": False,
        "dateLastActivity": ACTIVITY,
        "idBoard": BOARD,
        "idList": LIST,
        "cardRole": None,
        "mirrorSourceId": None,
    } | changes


def board_response(value=None, **kwargs):
    return response(
        BOARD_PATH, board() if value is None else value, params={"fields": [p.BOARD_FIELDS]}, **kwargs
    )


def card_response(value=None, **kwargs):
    return response(
        CARD_PATH, card() if value is None else value, params={"fields": [p.CARD_FIELDS]}, **kwargs
    )


def reads(value=None):
    return [
        identity(),
        board_response(),
        card_response(value),
        card_response(value),
        board_response(),
        identity(),
    ]


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.netloc != "api.trello.com"
            or parsed.path not in {ME_PATH, BOARD_PATH, CARD_PATH}
            or parsed.query
            or parsed.fragment
            or self.trust_env
            or not self.verify
            or kwargs.get("allow_redirects") is not False
            or kwargs.get("stream") is not True
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected external or nested request")
        return super().request(
            method, "http://127.0.0.1:" + str(self.fixture.server.server_port) + parsed.path, **kwargs
        )


class TrelloProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.TrelloGrant(
            p.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            WORKSPACE,
            7,
            3,
            p.SCOPES,
            (BOARD,),
            (p.CardBinding(BOARD, CARD, LIST),),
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
                connector = p.TrelloConnector(
                    ACCOUNT,
                    SUBJECT,
                    WORKSPACE,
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
                self.assertNotIn(TOKEN, repr(call["query"]))
                self.assertNotIn("key", call["query"])
                self.assertNotIn("token", call["query"])
        finally:
            server.close()

    def execute(self, connector, operation=p.CARD_GET, args=CARD_ARGS):
        return connector.execute(operation, args, "fixture", lambda: self.allowed)

    def refused(self, responses, code, operation=p.CARD_GET, args=CARD_ARGS):
        with self.fixture(responses) as (connector, _), self.assertRaisesRegex(ProviderError, code):
            self.execute(connector, operation, args)

    def test_exact_board_metadata_and_workspace_bracket(self):
        with self.fixture([identity(), board_response(), board_response(), identity()]) as (
            connector,
            server,
        ):
            evidence = self.execute(connector, p.BOARD_GET, BOARD_ARGS)
            self.assertEqual([c["path"] for c in server.calls], [ME_PATH, BOARD_PATH, BOARD_PATH, ME_PATH])
        self.assertTrue(plan.receipt_matches(self.grant, BOARD_ARGS, evidence.data))
        self.assertEqual(
            p.transient_display(p.BOARD_GET, BOARD_ARGS, evidence)["board"]["name"]["text"], PRIVATE_BOARD
        )
        self.assertNotIn(PRIVATE_BOARD, p.render_trello_receipt(p.BOARD_GET, BOARD_ARGS, evidence))

    def test_exact_card_metadata_and_detached_audit_only(self):
        with self.fixture(reads()) as (connector, server):
            evidence = self.execute(connector)
            self.assertEqual(
                [c["path"] for c in server.calls],
                [ME_PATH, BOARD_PATH, CARD_PATH, CARD_PATH, BOARD_PATH, ME_PATH],
            )
        self.assertTrue(plan.receipt_matches(self.grant, CARD_ARGS, evidence.data))
        display = p.transient_display(p.CARD_GET, CARD_ARGS, asdict(evidence))
        self.assertEqual(display["card"]["name"]["text"], PRIVATE_CARD)
        self.assertEqual(display["card"]["due_at"], DUE)
        self.assertFalse(display["card"]["due_complete"])
        self.assertEqual(display["card"]["last_activity_at"], ACTIVITY)
        for private in (SUBJECT, WORKSPACE, BOARD, CARD, LIST, "sha256", "token"):
            self.assertNotIn(private, json.dumps(display))
        display["card"]["name"]["text"] = "changed"
        self.assertEqual(evidence.data["card"]["name"]["text"], PRIVATE_CARD)
        audit = p.durable_audit_receipt(p.CARD_GET, CARD_ARGS, evidence)
        self.assertEqual(
            set(audit), {"provider", "operation", "verified", "retrieved_at", "provider_metadata_persisted"}
        )
        for private in (
            PRIVATE_BOARD,
            PRIVATE_CARD,
            DUE,
            ACTIVITY,
            SUBJECT,
            WORKSPACE,
            BOARD,
            CARD,
            LIST,
            "sha256",
        ):
            self.assertNotIn(private, repr(audit))
        self.assertFalse(audit["provider_metadata_persisted"])

    def test_no_alias_nontransient_or_unadmitted_card(self):
        load = Mock(side_effect=AssertionError)
        with self.assertRaisesRegex(ProviderError, "transient-host-required"):
            p.TrelloConnector(ACCOUNT, SUBJECT, WORKSPACE, 7, 3, load)
        load.assert_not_called()
        self.refused([], "target-not-admitted", args=CARD_ARGS | {"card_id": SECOND_CARD})
        self.refused([], "target-not-admitted", args=CARD_ARGS | {"board_id": SECOND_BOARD})
        for invalid in (
            "abc123",
            "https://trello.com/c/x",
            "me",
            "../cards",
            BOARD.upper().replace("3", "A"),
            "0" * 25,
        ):
            self.refused([], "invalid-arguments", args=CARD_ARGS | {"card_id": invalid})
        self.assertEqual(
            plan.exact_arguments(
                f"Read Trello card metadata for board ID {BOARD} card ID {CARD}", p.CARD_GET
            ),
            CARD_ARGS,
        )
        self.assertEqual(
            plan.exact_arguments(f'Show my Trello board metadata for board ID "{BOARD}".', p.BOARD_GET),
            BOARD_ARGS,
        )
        self.assertIsNone(
            plan.exact_arguments(f"Read Trello card body for board ID {BOARD} card ID {CARD}", p.CARD_GET)
        )
        masked = plan.mask_literals(f"Read Trello card metadata for board ID {BOARD} card ID {CARD}")
        self.assertNotIn(BOARD, masked)
        self.assertNotIn(CARD, masked)

    def test_identity_workspace_and_card_list_exact_bindings(self):
        self.refused([identity(id=OTHER)], "identity-mismatch")
        self.refused([identity(email="private@example.test")], "identity-mismatch")
        for value in (board(idOrganization=OTHER), board(id=SECOND_BOARD), board(enterpriseOwned=True)):
            self.refused([identity(), board_response(value)], "board-workspace-mismatch")
        for value in (card(id=SECOND_CARD), card(idBoard=SECOND_BOARD), card(idList=OTHER)):
            self.refused([identity(), board_response(), card_response(value)], "card-membership-mismatch")

    def test_mirror_link_role_and_missing_security_projection_refused(self):
        for role in ("mirror", "link", "board", "separator", "unknown"):
            self.refused(
                [identity(), board_response(), card_response(card(cardRole=role))], "card-type-unapproved"
            )
        self.refused(
            [identity(), board_response(), card_response(card(mirrorSourceId=OTHER))], "card-type-unapproved"
        )
        for absent in ("cardRole", "mirrorSourceId"):
            value = card()
            value.pop(absent)
            self.refused([identity(), board_response(), card_response(value)], "response-invalid")

    def test_extra_description_comment_link_member_and_nested_fields_refused(self):
        for changes in (
            {"desc": "private body"},
            {"actions": []},
            {"url": "https://example.test"},
            {"idMembers": [OTHER]},
            {"attachments": []},
            {"dueComplete": 1},
            {"due": "2026-11-28"},
            {"name": {"text": "private"}},
        ):
            self.refused([identity(), board_response(), card_response(card(**changes))], "response-invalid")
        self.refused([identity(), board_response(board(memberships=[]))], "response-invalid")

    def test_due_nullable_completed_and_closed_are_not_inferred(self):
        with self.fixture(reads(card(due=None, dueComplete=True, closed=True))) as (connector, _):
            evidence = self.execute(connector)
        data = p.transient_display(p.CARD_GET, CARD_ARGS, evidence)["card"]
        self.assertIsNone(data["due_at"])
        self.assertTrue(data["due_complete"])
        self.assertTrue(data["closed"])

    def test_full_unclipped_drift_and_post_membership_recheck(self):
        before = card(name="x" * 600 + "A")
        after = card(name="x" * 600 + "B")
        self.refused(
            [identity(), board_response(), card_response(before), card_response(after)], "card-changed"
        )
        self.refused(
            [identity(), board_response(), card_response(), card_response(card(idList=OTHER))],
            "card-membership-mismatch",
        )
        self.refused(
            [
                identity(),
                board_response(),
                card_response(),
                card_response(),
                board_response(board(idOrganization=OTHER)),
            ],
            "board-workspace-mismatch",
        )
        self.refused(
            [
                identity(),
                board_response(),
                card_response(),
                card_response(),
                board_response(),
                identity(id=OTHER),
            ],
            "identity-mismatch",
        )

    def test_stream_revocation_expired_broad_scope_and_fail_no_retry(self):
        def revoke():
            self.allowed = False

        self.refused([identity(), board_response(), card_response(hook=revoke)], "permission-revoked")
        self.allowed = True
        self.refused([identity(), board_response(status=429)], "rate-limited")
        self.refused(
            [identity(), board_response(status=302, headers={"Location": "https://example.test"})],
            "http-error",
        )
        self.grant = replace(self.grant, scopes=p.SCOPES | {"write:board:trello"})
        self.refused([], "scope-missing-or-unapproved")
        self.grant = replace(self.grant, scopes=p.SCOPES, expires_at=NOW + 3601)
        self.refused([], "reconnect-required")
        self.grant = replace(self.grant, expires_at=NOW - 1)
        self.refused([], "reconnect-required")

    def test_forced_serialized_receipt_and_forged_list_scope_rejected(self):
        with self.fixture(reads()) as (connector, _):
            evidence = self.execute(connector)
        serialized = evidence.as_dict()
        serialized["data"]["task_epoch"] = 5
        self.assertIsNotNone(p.durable_audit_receipt(p.CARD_GET, CARD_ARGS, serialized))
        for changes in (
            {"task_epoch": True},
            {"content_retrieved": True},
            {"source": "wrong"},
            {"workspace_id": OTHER},
            {"card_id": SECOND_CARD},
            {"raw_body": "private"},
        ):
            altered = serialized | {"data": serialized["data"] | changes}
            self.assertIsNone(p.durable_audit_receipt(p.CARD_GET, CARD_ARGS, altered))
        self.assertFalse(plan.receipt_matches(replace(self.grant, revision=8), CARD_ARGS, evidence.data))
        self.assertFalse(
            plan.receipt_matches(
                replace(self.grant, cards=(p.CardBinding(BOARD, CARD, OTHER),)), CARD_ARGS, evidence.data
            )
        )
