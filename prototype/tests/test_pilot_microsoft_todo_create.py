"""Disposable HTTP create-only workflow; synthetic identities and tokens only."""

from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
import unittest
from urllib.parse import urlsplit, parse_qs, quote
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import microsoft_todo_create_provider as create, microsoft_todo_provider as read
from imperium.pilot.microsoft_todo_create_connection import MicrosoftTodoCreateConnectionStore
from imperium.pilot.microsoft_todo_connection import MicrosoftTodoConnectionStore
from imperium.pilot.microsoft_todo_create_journal import TodoCreateJournal
from imperium.pilot.contracts import ProviderError

ACCOUNT = "owner-fixture"
SUBJECT = "12345678-1234-1234-1234-1234567890ab"
TENANT = "23456789-2345-2345-2345-2345678901bc"
OTHER_TENANT = "34567890-3456-3456-3456-3456789012cd"
TOKEN = "fixture-created-token"
LIST = "AAMkFixture+/="
LIST_PATH = "/v1.0/me/todo/lists/" + quote(LIST, safe="")
TASK_PATH = LIST_PATH + "/tasks"
TASK = "Task_fixture_456"
EXACT_PATH = TASK_PATH + "/" + quote(TASK, safe="")
ARGS = {"list_id": LIST, "title": "Literal <note> ñ", "due_utc": "2027-02-03T14:30:00Z"}
OP = "a" * 32
SESSION = "b" * 32
REVIEW = "c" * 32


class Crash(BaseException):
    pass


class TodoCreateFixture(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(prefix="vance-task-create-fixture-")
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        self.key = Fernet.generate_key()
        self.journal = TodoCreateJournal(self.path, self.key)
        self.now = time.time()
        self.grant = create.MicrosoftTodoCreateGrant(
            create.NAMESPACE, ACCOUNT, SUBJECT, TENANT, 3, 5, create.SCOPES, (LIST,), TOKEN, self.now + 1800
        )
        self.approval = self.approve()
        self.allowed = True
        self.calls = []
        self.created = {}
        self.post_mode = "normal"
        self.post_callback = None
        self.change_identity = None
        self.before_list_id = LIST
        self.change_tenant = None
        self.shared = False
        self.list_kind = "none"
        self.broker_reserved = False
        self.task_change = None
        self.list_callback = None
        self.error = None

    def approve(self, args=None, *, operation_id=OP, review_id=REVIEW, owner_confirmed=True):
        return create.approve(
            self.grant,
            operation_id,
            ARGS if args is None else args,
            task_epoch=6,
            session_id=SESSION,
            review_id=review_id,
            owner_confirmed=owner_confirmed,
            now=self.now,
        )

    def connector(self, journal=None):
        return create.MicrosoftTodoCreateConnector(
            ACCOUNT,
            SUBJECT,
            self.grant.tenant_id,
            3,
            5,
            lambda _: self.grant,
            journal or self.journal,
            clock=lambda: self.now,
        )

    def execute(self, connector=None, args=None, approval=None, before_insert=None):
        approval = approval or self.approval
        return (connector or self.connector()).execute(
            create.CREATE,
            approval.args if args is None else args,
            approval.operation_id,
            lambda: self.allowed,
            approval=approval,
            before_insert=self.reserve if before_insert is None else before_insert,
        )

    def reserve(self):
        self.broker_reserved = True
        return True

    def reconcile(self, connector=None, approval=None, reviewed=True):
        approval = approval or self.approval
        return (connector or self.connector()).reconcile(
            create.CREATE,
            approval.args,
            approval.operation_id,
            lambda: self.allowed,
            approval=approval,
            read_only_reviewed=reviewed,
        )

    def failure(self, code, fn, *, uncertain=None):
        with self.assertRaises(ProviderError) as caught:
            fn()
        self.assertEqual(caught.exception.code, code)
        if uncertain is not None:
            self.assertIs(caught.exception.uncertain, uncertain)

    @contextmanager
    def server(self):
        f = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def response(self, status, payload):
                data = payload if type(payload) is bytes else json.dumps(payload, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                    pass

            def handle_request(self, method):
                url = urlsplit(self.path)
                params = parse_qs(url.query, strict_parsing=True)
                body = (
                    json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                    if method == "POST"
                    else None
                )
                f.calls.append((method, url.path, params, body, self.headers.get("Authorization")))
                if self.headers.get("Authorization") != "Bearer " + TOKEN:
                    self.response(401, {})
                    return
                if url.path == "/v1.0/me" and method == "GET" and params == {"$select": ["id"]}:
                    self.response(200, {"id": f.change_identity or SUBJECT})
                    return
                if url.path == "/v1.0/organization" and method == "GET" and params == {"$select": ["id"]}:
                    self.response(200, {"value": [{"id": f.change_tenant or f.grant.tenant_id}]})
                    return
                if url.path == LIST_PATH and method == "GET" and params == {"$select": [read._LIST_FIELDS]}:
                    if f.list_callback:
                        f.list_callback()
                    self.response(
                        200,
                        {
                            "id": f.before_list_id,
                            "displayName": "Local fixture list",
                            "isOwner": True,
                            "isShared": f.shared,
                            "wellknownListName": f.list_kind,
                        },
                    )
                    return
                if url.path == TASK_PATH and method == "POST" and not params:
                    try:
                        assert f.journal.status(f.approval)["state"] == "issuing"
                        assert f.broker_reserved
                        assert body == create.canonical_body(f.approval.args)
                    except AssertionError as e:
                        f.error = e
                        self.response(500, {})
                        return
                    # The actual fixture provider side effect occurs before a
                    # transport error, malformed response or local revocation.
                    task = {
                        "id": TASK,
                        "@odata.etag": "created-etag",
                        "title": body["title"],
                        "lastModifiedDateTime": "2026-11-28T00:00:00Z",
                        "status": "notStarted",
                        "isReminderOn": False,
                        "body": {"content": "", "contentType": "text"},
                        "hasAttachments": False,
                        "categories": [],
                    }
                    if "dueDateTime" in body:
                        task["dueDateTime"] = body["dueDateTime"] | {
                            "dateTime": body["dueDateTime"]["dateTime"] + ".0000000"
                        }
                    assert TASK not in f.created
                    f.created[TASK] = task
                    if f.post_callback:
                        f.post_callback()
                    if f.post_mode == "close":
                        self.close_connection = True
                        return
                    if f.post_mode == "timeout":
                        time.sleep(0.45)
                        self.response(201, task)
                        return
                    if f.post_mode == "malformed":
                        self.response(201, b'{"id":')
                        return
                    if f.post_mode == "missing-id":
                        self.response(201, {})
                        return
                    if f.post_mode == "redirect":
                        self.send_response(302)
                        self.send_header("Location", "https://fixture.invalid/forbidden")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    if f.post_mode == "mismatch":
                        self.response(201, task | {"title": "Wrong response"})
                        return
                    if f.post_mode == "wrong-status":
                        self.response(200, task)
                        return
                    self.response(201, task)
                    return
                if url.path == EXACT_PATH and method == "GET" and params == {"$select": [create._FIELDS]}:
                    if TASK not in f.created:
                        self.response(404, {})
                        return
                    task = dict(f.created[TASK])
                    task.update(f.task_change or {})
                    self.response(200, task)
                    return
                self.response(400, {})

            def do_GET(self):
                self.handle_request("GET")

            def do_POST(self):
                self.handle_request("POST")

        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        http.daemon_threads = True
        thread = Thread(target=lambda: http.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{http.server_port}"
        try:
            with (
                patch.object(create, "API", base + "/v1.0"),
            ):
                yield
        finally:
            http.shutdown()
            http.server_close()
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertIsNone(f.error)

    def methods(self):
        return [row[0] for row in self.calls]

    def test_exact_reviewed_work_school_create_one_post_get_and_encrypted_journal(self):
        with self.server():
            evidence = self.execute()
            self.assertEqual(self.methods(), ["GET", "GET", "GET", "POST", "GET", "GET", "GET", "GET"])
            self.assertEqual(self.calls[3][1], TASK_PATH)
            self.assertEqual(
                self.calls[3][3],
                {
                    "title": ARGS["title"],
                    "isReminderOn": False,
                    "dueDateTime": {"dateTime": "2027-02-03T14:30:00", "timeZone": "UTC"},
                },
            )
            self.assertEqual(len(self.created), 1)
            self.assertEqual(self.calls[4][1], EXACT_PATH)
            self.assertTrue(
                create.receipt_matches(self.grant, self.approval, evidence, self.journal, now=self.now)
            )
            self.assertEqual(evidence.data["task"]["due_utc"], ARGS["due_utc"])
            self.assertFalse(evidence.data["task"]["reminder_on"])
            self.assertEqual(self.journal.status(self.approval)["state"], "verified")
            self.assertNotIn(
                ARGS["title"],
                create.render_todo_create_receipt(
                    self.grant, self.approval, evidence, self.journal, now=self.now
                ),
            )
        self.assertEqual(self.journal.recover(ACCOUNT, OP), self.approval)
        for raw in (TOKEN, TASK, ARGS["title"], LIST):
            self.assertNotIn(raw.encode("utf8"), self.journal.path.read_bytes())
        with self.assertRaisesRegex(ProviderError, "journal-key-invalid"):
            TodoCreateJournal(self.path, Fernet.generate_key())

    def test_personal_tenant_and_omitted_due_exact_no_org(self):
        self.grant = replace(self.grant, tenant_id=read.PERSONAL_TENANT)
        self.approval = self.approve({"list_id": LIST, "title": "Literal task no due"})
        with self.server():
            evidence = self.execute()
        self.assertEqual(self.methods(), ["GET", "GET", "POST", "GET", "GET", "GET"])
        self.assertEqual(self.calls[2][3], {"title": "Literal task no due", "isReminderOn": False})
        self.assertIsNone(evidence.data["task"]["due_utc"])
        self.assertTrue(
            create.receipt_matches(self.grant, self.approval, evidence, self.journal, now=self.now)
        )

    def test_primary_reservation_required_and_late_refusal_no_effect(self):
        with self.server():
            self.failure(
                "todo-create-broker-reservation-refused",
                lambda: self.connector().execute(
                    create.CREATE, ARGS, OP, lambda: True, approval=self.approval
                ),
            )
            self.assertEqual(self.calls, [])
            self.failure(
                "todo-create-broker-reservation-refused", lambda: self.execute(before_insert=lambda: False)
            )
        self.assertNotIn("POST", self.methods())
        self.assertEqual(self.journal.status(self.approval)["state"], "not-dispatched")
        self.assertEqual(self.created, {})

    def test_review_payload_scope_list_tenant_and_dates_fail_before_network(self):
        with self.server():
            self.failure(
                "todo-create-approval-changed", lambda: self.execute(args=ARGS | {"title": "different"})
            )
            self.failure(
                "todo-create-approval-changed",
                lambda: self.execute(approval=replace(self.approval, tenant_id=OTHER_TENANT)),
            )
            self.failure("todo-create-exact-approval-required", lambda: self.approve(owner_confirmed=False))
            for bad in (
                {"due_utc": "2027-02-03"},
                {"due_utc": "2027-02-03T14:30:00-06:00"},
                {"due_utc": "2027-02-30T14:30:00Z"},
                {"due_utc": "tomorrow"},
                {"title": "\x00"},
                {"title": "x" * 201},
                {"body": "secret"},
                {"isReminderOn": True},
                {"list_id": "../bad"},
            ):
                with self.assertRaises(ProviderError):
                    create.canonical_arguments(create.CREATE, ARGS | bad)
            prior = self.grant
            self.grant = replace(prior, scopes=read.SCOPES)
            self.failure("todo-create-grant-unavailable", self.execute)
            self.grant = replace(prior, list_ids=("OtherList",))
            self.failure("todo-create-grant-unavailable", self.execute)
        self.assertEqual(self.calls, [])

    def test_wrong_tenant_subject_wrong_list_shared_flagged_and_revoked_preflight(self):
        scenarios = [
            ("change_identity", OTHER_TENANT),
            ("change_tenant", OTHER_TENANT),
            ("before_list_id", "DifferentList"),
            ("shared", True),
            ("list_kind", "flaggedEmails"),
        ]
        for index, (field, value) in enumerate(scenarios, 1):
            with self.subTest(field=field):
                prior = getattr(self, field)
                setattr(self, field, value)
                self.approval = self.approve(operation_id=f"{index:032x}", review_id=f"{index + 100:032x}")
                with self.server(), self.assertRaises(ProviderError):
                    self.execute()
                self.assertEqual(self.journal.status(self.approval)["state"], "not-dispatched")
                setattr(self, field, prior)
        self.assertNotIn("POST", self.methods())
        self.assertEqual(self.created, {})

    def test_post_mismatch_accepted_then_get_only_reconcile_expired_original_approval(self):
        self.post_mode = "mismatch"
        with self.server():
            self.failure("todo-create-accepted-unverified", self.execute, uncertain=True)
            self.assertEqual(self.journal.status(self.approval)["task_id"], TASK)
            self.assertEqual(self.methods().count("POST"), 1)
            self.now += 121
            self.assertEqual(self.journal.recover(ACCOUNT, OP), self.approval)
            self.failure("todo-create-reconciliation-review-required", lambda: self.reconcile(reviewed=False))
            restarted = TodoCreateJournal(self.path, self.key)
            evidence = self.reconcile(self.connector(restarted), approval=restarted.recover(ACCOUNT, OP))
            self.assertTrue(evidence.data["reconciliation"])
            self.assertTrue(
                create.receipt_matches(self.grant, self.approval, evidence, self.journal, now=self.now)
            )
            self.assertEqual(self.methods().count("POST"), 1)
            self.assertEqual(self.calls[-4][1], EXACT_PATH)

    def test_crash_after_acceptance_protected_exact_id_recovery(self):
        actual = self.journal.accepted

        def crash(approval, task):
            actual(approval, task)
            raise Crash()

        with self.server(), patch.object(self.journal, "accepted", side_effect=crash):
            with self.assertRaises(Crash):
                self.execute()
        restarted = TodoCreateJournal(self.path, self.key)
        self.assertEqual(restarted.status(self.approval)["state"], "accepted")
        self.now += 121
        with self.server():
            evidence = self.reconcile(self.connector(restarted), approval=restarted.recover(ACCOUNT, OP))
        self.assertTrue(evidence.data["reconciliation"])
        self.assertEqual(self.methods().count("POST"), 1)

    def test_transport_close_after_effect_unknown_id_never_reissued_or_guess(self):
        self.post_mode = "close"
        with self.server():
            self.failure("todo-create-uncertain", self.execute, uncertain=True)
            self.assertEqual(self.journal.status(self.approval)["state"], "uncertain")
            prior = len(self.calls)
            self.failure("todo-create-uncertain", self.reconcile, uncertain=True)
            self.failure("todo-create-operation-already-recorded", self.execute, uncertain=True)
            other = self.approve(operation_id="d" * 32, review_id="e" * 32)
            self.failure(
                "todo-create-literal-unresolved", lambda: self.execute(approval=other), uncertain=True
            )
            self.assertEqual(len(self.calls), prior)
        self.assertEqual(len(self.created), 1)

    def test_actual_socket_timeout_after_provider_effect_unknown_no_retry(self):
        import requests

        real = requests.Session.request

        def slow_post(session, method, url, **kwargs):
            if method == "POST":
                kwargs["timeout"] = (1.0, 0.1)
            return real(session, method, url, **kwargs)

        self.post_mode = "timeout"
        with self.server(), patch.object(requests.Session, "request", slow_post):
            self.failure("todo-create-uncertain", self.execute, uncertain=True)
            self.assertEqual(len(self.created), 1)
            self.assertEqual(self.journal.status(self.approval)["state"], "uncertain")
            self.failure("todo-create-uncertain", self.reconcile, uncertain=True)
        self.assertEqual(self.methods().count("POST"), 1)

    def test_issuing_crash_unknown_id_and_erased_replay_tombstone(self):
        def crash():
            raise Crash()

        with self.server(), self.assertRaises(Crash):
            self.execute(before_insert=crash)
        restarted = TodoCreateJournal(self.path, self.key)
        self.assertEqual(restarted.status(self.approval)["state"], "issuing")
        before = len(self.calls)
        with self.server():
            self.failure(
                "todo-create-uncertain", lambda: self.reconcile(self.connector(restarted)), uncertain=True
            )
            second = self.approve(operation_id="d" * 32, review_id="e" * 32)
            self.failure(
                "todo-create-literal-unresolved",
                lambda: self.execute(self.connector(restarted), approval=second),
                uncertain=True,
            )
        self.assertEqual(len(self.calls), before)
        self.assertEqual(self.created, {})
        with self.assertRaisesRegex(ProviderError, "erase-active"):
            restarted.erase(self.approval)

    def test_bad_post_payload_or_wrong_status_never_verified_or_retried(self):
        # Each fixture gets an independent operation/literal; the provider side
        # effect still occurs before malformed acceptance evidence.
        for index, mode in enumerate(("malformed", "missing-id", "redirect", "wrong-status"), 1):
            with self.subTest(mode=mode):
                self.post_mode = mode
                self.approval = self.approve(
                    ARGS | {"title": f"Fixture task {index}"},
                    operation_id=f"{index:032x}",
                    review_id=f"{index + 100:032x}",
                )
                self.created.clear()
                with self.server():
                    self.failure("todo-create-uncertain", self.execute, uncertain=True)
                    self.assertEqual(len(self.created), 1)
                    before = len(self.calls)
                    self.failure("todo-create-operation-already-recorded", self.execute, uncertain=True)
                    self.failure("todo-create-uncertain", self.reconcile, uncertain=True)
                    self.assertEqual(len(self.calls), before)

    def test_forged_receipt_and_erase_cannot_claim_or_reissue(self):
        with self.server():
            evidence = self.execute()
        self.assertTrue(
            create.receipt_matches(self.grant, self.approval, evidence, self.journal, now=self.now)
        )
        for changes in (
            {"microsoft_tenant_id": OTHER_TENANT},
            {"approval_digest": "0" * 64},
            {"provider_accepted": False},
            {"externally_verified": False},
        ):
            forged = replace(evidence, data=evidence.data | changes)
            self.assertFalse(
                create.receipt_matches(self.grant, self.approval, forged, self.journal, now=self.now)
            )
        self.assertTrue(self.journal.erase(self.approval))
        self.assertFalse(
            create.receipt_matches(self.grant, self.approval, evidence, self.journal, now=self.now)
        )
        before = len(self.calls)
        with self.server():
            self.failure("todo-create-content-erased", self.execute, uncertain=True)
            second = self.approve(operation_id="d" * 32, review_id="e" * 32)
            self.failure(
                "todo-create-literal-unresolved", lambda: self.execute(approval=second), uncertain=True
            )
        self.assertEqual(len(self.calls), before)

    def test_same_decoded_key_alias_cannot_evade_unresolved_literal_fence(self):
        import base64

        self.post_mode = "close"
        with self.server():
            self.failure("todo-create-uncertain", self.execute, uncertain=True)
        key = self.key.decode()
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        alias = key[:-2] + alphabet[alphabet.index(key[-2]) ^ 1] + "="
        self.assertEqual(base64.urlsafe_b64decode(alias), base64.urlsafe_b64decode(key))
        recovered = TodoCreateJournal(self.path, alias)
        self.assertEqual(recovered.status(self.approval)["state"], "uncertain")
        other = self.approve(operation_id="d" * 32, review_id="e" * 32)
        before = len(self.calls)
        with self.server():
            self.failure(
                "todo-create-literal-unresolved",
                lambda: self.execute(self.connector(recovered), approval=other),
                uncertain=True,
            )
        self.assertEqual(len(self.calls), before)

    def test_revoked_after_post_stores_id_but_never_publishes(self):
        self.post_callback = lambda: setattr(self, "allowed", False)
        with self.server():
            self.failure("todo-create-accepted-unverified", self.execute, uncertain=True)
        self.assertEqual(self.methods(), ["GET", "GET", "GET", "POST"])
        self.assertEqual(self.journal.status(self.approval)["task_id"], TASK)
        self.assertEqual(self.journal.status(self.approval)["state"], "accepted")
        self.assertEqual(len(self.created), 1)

    def test_readback_due_zone_reminder_or_mismatched_list_unverified(self):
        self.task_change = {
            "dueDateTime": {"dateTime": "2027-02-03T14:30:00", "timeZone": "Central Standard Time"}
        }
        with self.server():
            self.failure("todo-create-accepted-unverified", self.execute, uncertain=True)
            self.assertEqual(self.journal.status(self.approval)["task_id"], TASK)
            self.task_change = {"isReminderOn": True}
            self.failure("todo-create-accepted-unverified", self.reconcile, uncertain=True)
            self.task_change = None
            evidence = self.reconcile()
            self.assertTrue(
                create.receipt_matches(self.grant, self.approval, evidence, self.journal, now=self.now)
            )
        self.assertEqual(self.methods().count("POST"), 1)

    def test_concurrent_same_literal_distinct_operation_only_one_insert(self):
        entered, release = Event(), Event()

        def wait_accept():
            entered.set()
            if not release.wait(4):
                raise AssertionError("fixture release missed")

        self.post_callback = wait_accept
        results = []

        def first():
            try:
                results.append(self.execute())
            except BaseException as exc:
                results.append(exc)

        with self.server():
            thread = Thread(target=first)
            thread.start()
            try:
                self.assertTrue(entered.wait(4))
                second = self.approve(operation_id="d" * 32, review_id="e" * 32)
                self.failure(
                    "todo-create-literal-unresolved", lambda: self.execute(approval=second), uncertain=True
                )
            finally:
                release.set()
                thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(results), 1)
        self.assertFalse(isinstance(results[0], BaseException), repr(results[0]))
        self.assertEqual(self.methods().count("POST"), 1)

    def test_plan_and_independent_protected_grant_no_read_scope_widening(self):
        from imperium.pilot import microsoft_todo_create_plan as plan

        text = plan.command(ARGS)
        self.assertEqual(plan.exact_arguments(text), ARGS)
        self.assertNotIn(ARGS["title"], plan.mask_literals(text))
        self.assertIsNone(plan.exact_arguments(text + " and send"))
        self.assertIsNone(plan.exact_arguments(plan.PREFIX + '{"title":"a","title":"b","list_id":"test"}'))
        epochs = {create.NAMESPACE: 0, read.NAMESPACE: 0}

        def hooks(namespace):
            def changed(actual, owner, prior, revision, event):
                if actual != namespace or owner != ACCOUNT or prior != epochs[namespace]:
                    return None
                epochs[namespace] += 1
                return epochs[namespace]

            return {
                "current_epoch": lambda owner: epochs[namespace] if owner == ACCOUNT else None,
                "on_change": changed,
                "clock": lambda: self.now,
            }

        manager = MicrosoftTodoCreateConnectionStore(self.path / "write", self.key, **hooks(create.NAMESPACE))
        peer = MicrosoftTodoConnectionStore(
            self.path / "read", Fernet.generate_key(), **hooks(read.NAMESPACE)
        )
        cred = {
            "subject": SUBJECT,
            "tenant_id": TENANT,
            "scopes": sorted(create.SCOPES),
            "list_ids": [LIST],
            "access_token": TOKEN,
            "expires_at": self.now + 1800,
        }
        peer.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=0,
            credentials={
                "subject": SUBJECT,
                "tenant_id": TENANT,
                "scopes": sorted(read.SCOPES),
                "lists": [{"id": LIST, "display_name": "Peer"}],
                "access_token": "fixture-peer-read-token",
                "expires_at": self.now + 1800,
            },
        )
        before = peer.load(ACCOUNT)
        with self.assertRaises(ProviderError):
            manager.publish(
                ACCOUNT,
                expected_revision=0,
                expected_epoch=0,
                credentials=cred | {"scopes": sorted(read.SCOPES)},
            )
        manager.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=cred)
        write = manager.load(ACCOUNT)
        self.assertTrue(plan.matches_admitted(write, ARGS, self.now))
        self.assertFalse(plan.matches_admitted(before, ARGS, self.now))
        self.assertNotIn(TOKEN.encode(), manager.path.read_bytes())
        manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=1)
        self.assertIsNone(manager.load(ACCOUNT))
        self.assertEqual(peer.load(ACCOUNT), before)


if __name__ == "__main__":
    unittest.main()
