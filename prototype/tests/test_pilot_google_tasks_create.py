"""Disposable HTTP create-only workflow; synthetic identities and tokens only."""

from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
import time
import unittest
from urllib.parse import urlsplit, parse_qs
from unittest.mock import patch

from cryptography.fernet import Fernet

from imperium.pilot import google_tasks_create_provider as create, google_tasks_provider as read
from imperium.pilot.google_tasks_create_connection import GoogleTasksCreateConnectionStore
from imperium.pilot.google_tasks_connection import GoogleTasksConnectionStore
from imperium.pilot.google_tasks_create_journal import TaskCreateJournal
from imperium.pilot.contracts import ProviderError

ACCOUNT = "owner-fixture"
SUBJECT = "fixture-subject-1"
TOKEN = "fixture-created-token"
LIST = "List_fixture_123"
TASK = "Task_fixture_456"
ARGS = {"tasklist_id": LIST, "title": "Literal <note> ñ", "due_date": "2027-02-03"}
OP = "a" * 32
SESSION = "b" * 32
REVIEW = "c" * 32


class Crash(BaseException):
    pass


class TasksCreateFixture(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(prefix="vance-task-create-fixture-")
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        self.key = Fernet.generate_key()
        self.journal = TaskCreateJournal(self.path, self.key)
        self.now = time.time()
        self.grant = create.GoogleTasksCreateGrant(
            create.NAMESPACE, ACCOUNT, SUBJECT, 3, 5, create.SCOPES, (LIST,), TOKEN, self.now + 1800
        )
        self.approval = self.approve()
        self.allowed = True
        self.calls = []
        self.created = {}
        self.post_mode = "normal"
        self.post_callback = None
        self.change_identity = None
        self.before_list_id = LIST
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
        return create.GoogleTasksCreateConnector(
            ACCOUNT, SUBJECT, 3, 5, lambda _: self.grant, journal or self.journal, clock=lambda: self.now
        )

    def execute(self, connector=None, args=None, approval=None):
        approval = approval or self.approval
        return (connector or self.connector()).execute(
            create.CREATE,
            approval.args if args is None else args,
            approval.operation_id,
            lambda: self.allowed,
            approval=approval,
        )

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
                if url.path == "/userinfo" and method == "GET" and not params:
                    self.response(200, {"sub": f.change_identity or SUBJECT, "email_verified": True})
                    return
                if (
                    url.path == "/tasks/v1/users/@me/lists/" + LIST
                    and method == "GET"
                    and params == {"fields": [read.METADATA_FIELDS]}
                ):
                    if f.list_callback:
                        f.list_callback()
                    self.response(
                        200,
                        {
                            "kind": "tasks#taskList",
                            "id": f.before_list_id,
                            "etag": "list-etag",
                            "title": "Local fixture list",
                            "updated": "2026-11-28T00:00:00Z",
                        },
                    )
                    return
                if (
                    url.path == "/tasks/v1/lists/" + LIST + "/tasks"
                    and method == "POST"
                    and params == {"fields": [create._FIELDS]}
                ):
                    try:
                        assert f.journal.status(f.approval)["state"] == "issuing"
                        assert body == create.canonical_body(f.approval.args)
                    except AssertionError as e:
                        f.error = e
                        self.response(500, {})
                        return
                    # The actual fixture provider side effect occurs before a
                    # transport error, malformed response or local revocation.
                    task = {
                        "kind": "tasks#task",
                        "id": TASK,
                        "etag": "created-etag",
                        "title": body["title"],
                        "updated": "2026-11-28T00:00:00Z",
                        "status": "needsAction",
                    }
                    if "due" in body:
                        task["due"] = body["due"]
                    assert TASK not in f.created
                    f.created[TASK] = task
                    if f.post_callback:
                        f.post_callback()
                    if f.post_mode == "close":
                        self.close_connection = True
                        return
                    if f.post_mode == "timeout":
                        time.sleep(0.45)
                        self.response(200, task)
                        return
                    if f.post_mode == "malformed":
                        self.response(200, b'{"kind":"tasks#task"')
                        return
                    if f.post_mode == "missing-id":
                        self.response(200, {"kind": "tasks#task"})
                        return
                    if f.post_mode == "redirect":
                        self.send_response(302)
                        self.send_header("Location", "https://fixture.invalid/forbidden")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    if f.post_mode == "mismatch":
                        self.response(200, task | {"title": "Wrong response"})
                        return
                    self.response(200, task)
                    return
                if (
                    url.path == "/tasks/v1/lists/" + LIST + "/tasks/" + TASK
                    and method == "GET"
                    and params == {"fields": [create._FIELDS]}
                ):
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
                patch.object(create, "API", base + "/tasks/v1"),
                patch.object(create, "USERINFO_URL", base + "/userinfo"),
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

    def test_exact_reviewed_create_one_post_read_back_and_durable_encryption(self):
        with self.server():
            evidence = self.execute()
            self.assertEqual(self.methods(), ["GET", "GET", "POST", "GET", "GET", "GET"])
            self.assertEqual(evidence.external_id, TASK)
            self.assertEqual(evidence.data["task"]["title"], ARGS["title"])
            self.assertEqual(evidence.data["task"]["due_date"], ARGS["due_date"])
            self.assertTrue(evidence.data["provider_accepted"] and evidence.data["externally_verified"])
            self.assertEqual(set(self.created), {TASK})
            self.assertEqual(self.created[TASK]["due"], "2027-02-03T00:00:00.000Z")
            self.assertEqual(self.journal.status(self.approval)["state"], "verified")
            self.failure("tasks-create-operation-already-recorded", self.execute)
            self.failure(
                "tasks-create-approval-reused",
                lambda: self.execute(approval=self.approve(operation_id="d" * 32)),
            )
            self.assertEqual(self.methods().count("POST"), 1)
        raw = self.journal.path.read_bytes()
        for secret in (ARGS["title"], ARGS["due_date"], TASK, TOKEN, SUBJECT, LIST):
            self.assertNotIn(secret.encode(), raw)

    def test_primary_broker_reservation_before_post_and_refusal_no_effect(self):
        observed = []

        def reserve():
            observed.append((self.journal.status(self.approval)["state"], self.methods()))
            return False

        with self.server():
            self.failure(
                "tasks-create-broker-reservation-refused",
                lambda: self.connector().execute(
                    create.CREATE,
                    self.approval.args,
                    self.approval.operation_id,
                    lambda: self.allowed,
                    approval=self.approval,
                    before_insert=reserve,
                ),
            )
            self.assertEqual(observed, [("issuing", ["GET", "GET"])])
            self.assertEqual(self.methods(), ["GET", "GET"])
            self.assertFalse(self.created)
            self.assertEqual(self.journal.status(self.approval)["state"], "not-dispatched")

    def test_forged_receipt_or_erased_operation_cannot_claim_success(self):
        with self.server():
            evidence = self.execute()
        self.assertTrue(
            create.receipt_matches(self.grant, self.approval, evidence, self.journal, now=self.now)
        )
        self.assertIn(
            "date only",
            create.render_tasks_create_receipt(
                self.grant, self.approval, evidence.as_dict(), self.journal, now=self.now
            ),
        )
        for data in (
            evidence.data | {"provider_accepted": False},
            evidence.data | {"approval_digest": "0" * 64},
            evidence.data | {"task": evidence.data["task"] | {"title": "Changed"}},
            evidence.data | {"task": evidence.data["task"] | {"etag": "Forged etag"}},
        ):
            forged = evidence.as_dict() | {"data": data}
            self.assertFalse(
                create.receipt_matches(self.grant, self.approval, forged, self.journal, now=self.now)
            )
        self.assertFalse(
            create.receipt_matches(
                replace(self.grant, revision=4), self.approval, evidence, self.journal, now=self.now
            )
        )
        self.journal.erase(self.approval)
        self.assertIsNone(
            create.render_tasks_create_receipt(
                self.grant, self.approval, evidence, self.journal, now=self.now
            )
        )

    def test_fresh_reconciliation_replaces_only_current_receipt_proof(self):
        with self.server():
            initial = self.execute()
            first = self.journal.status(self.approval)["verified_at"]
            self.now += 30
            later = self.reconcile()
        state = self.journal.status(self.approval)
        self.assertEqual(state["verified_at"], first)
        self.assertNotEqual(state["last_verified_at"], first)
        self.assertFalse(
            create.receipt_matches(self.grant, self.approval, initial, self.journal, now=self.now)
        )
        self.assertTrue(create.receipt_matches(self.grant, self.approval, later, self.journal, now=self.now))
        self.assertEqual(self.methods().count("POST"), 1)

    def test_accepted_mismatched_response_never_initial_success_but_exact_get_recovery(self):
        self.post_mode = "mismatch"
        with self.server():
            self.failure("tasks-create-accepted-unverified", self.execute, uncertain=True)
            self.assertEqual(self.journal.status(self.approval)["state"], "accepted")
            self.assertEqual(self.methods(), ["GET", "GET", "POST"])
            evidence = self.reconcile()
        self.assertTrue(evidence.data["reconciliation"])
        self.assertEqual(self.methods().count("POST"), 1)
        self.assertEqual(self.created[TASK]["title"], ARGS["title"])

    def test_concurrent_duplicate_only_one_actual_insert(self):
        gate = Barrier(2)
        results = []

        def run():
            gate.wait(timeout=5)
            try:
                results.append(self.execute())
            except ProviderError as error:
                results.append(error)

        with self.server():
            threads = [Thread(target=run, daemon=True) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(10)
                self.assertFalse(thread.is_alive())
        self.assertEqual(len(results), 2)
        self.assertEqual(
            [result.code for result in results if isinstance(result, ProviderError)],
            ["tasks-create-operation-already-recorded"],
        )
        self.assertEqual(self.methods().count("POST"), 1)
        self.assertEqual(set(self.created), {TASK})
        self.assertEqual(self.journal.status(self.approval)["state"], "verified")

    def test_expiry_between_list_proof_and_dispatch(self):
        self.list_callback = lambda: setattr(self, "now", self.now + 121)
        with self.server():
            self.failure("tasks-create-approval-changed", self.execute)
        self.assertEqual(self.methods(), ["GET", "GET"])
        self.assertFalse(self.created)
        self.assertEqual(self.journal.status(self.approval)["state"], "not-dispatched")

    def test_optional_due_omitted_and_literal_bounds(self):
        self.approval = self.approve({"tasklist_id": LIST, "title": "Exact no date"})
        self.assertEqual(create.canonical_body(self.approval.args), {"title": "Exact no date"})
        with self.server():
            evidence = self.execute()
        self.assertIsNone(evidence.data["task"]["due_date"])
        self.assertNotIn("due", self.created[TASK])
        self.assertEqual(self.methods().count("POST"), 1)
        for args in (
            ARGS | {"due_date": "2027-02-03T10:30:00Z"},
            ARGS | {"due_date": "tomorrow"},
            ARGS | {"due_date": "2027-02-30"},
            ARGS | {"notes": "hidden"},
            ARGS | {"parent": "bad"},
            ARGS | {"title": "x" * 201},
            ARGS | {"title": "\r\n"},
            ARGS | {"tasklist_id": "@default"},
        ):
            self.failure("invalid-arguments", lambda a=args: self.approve(a))

    def test_wrong_scope_list_approval_and_changed_payload_no_request(self):
        self.failure("tasks-create-exact-approval-required", lambda: self.approve(owner_confirmed=False))
        self.failure("tasks-create-approval-changed", lambda: self.execute(args=ARGS | {"title": "Changed"}))
        self.failure(
            "tasks-create-grant-unavailable", lambda: self.approve(ARGS | {"tasklist_id": "other-list"})
        )
        original = self.grant
        self.grant = replace(original, scopes=read.SCOPES)
        self.failure("tasks-create-grant-unavailable", self.execute)
        self.grant = original
        self.now += 121
        self.failure("tasks-create-approval-changed", self.execute)
        self.assertFalse(self.calls)
        self.assertIsNone(self.journal.status(self.approval))

    def test_wrong_account_identity_preflight_not_dispatched(self):
        self.change_identity = "other-subject"
        with self.server():
            self.failure("tasks-create-identity-mismatch", self.execute)
        self.assertEqual(self.methods(), ["GET"])
        self.assertEqual(self.journal.status(self.approval)["state"], "not-dispatched")
        self.assertFalse(self.created)

    def test_wrong_list_response_preflight_not_dispatched(self):
        self.before_list_id = "wrong-list"
        with self.server():
            self.failure("tasks-list-mismatch", self.execute)
        self.assertEqual(self.methods(), ["GET", "GET"])
        self.assertEqual(self.journal.status(self.approval)["state"], "not-dispatched")
        self.assertFalse(self.created)

    def test_revocation_before_dispatch(self):
        self.list_callback = lambda: setattr(self, "allowed", False)
        with self.server():
            self.failure("permission-revoked", self.execute)
        self.assertEqual(self.methods(), ["GET", "GET"])
        self.assertEqual(self.journal.status(self.approval)["state"], "not-dispatched")
        self.assertFalse(self.created)

    def test_revoked_after_acceptance_preserve_id_no_publish_no_retry(self):
        self.post_callback = lambda: setattr(self, "allowed", False)
        with self.server():
            self.failure("tasks-create-accepted-unverified", self.execute, uncertain=True)
        self.assertEqual(self.methods(), ["GET", "GET", "POST"])
        self.assertEqual(self.journal.status(self.approval)["state"], "accepted")
        self.assertEqual(self.journal.status(self.approval)["task_id"], TASK)
        self.allowed = True
        self.grant = replace(self.grant, account_epoch=6, revision=4)
        self.failure("tasks-create-grant-changed", self.reconcile)
        self.assertEqual(self.methods().count("POST"), 1)

    def test_malformed_post_after_effect_uncertain_not_reissued(self):
        self.post_mode = "malformed"
        with self.server():
            self.failure("tasks-create-uncertain", self.execute, uncertain=True)
            self.failure("tasks-create-operation-already-recorded", self.execute, uncertain=True)
            self.failure("tasks-create-uncertain", self.reconcile, uncertain=True)
        self.assertEqual(self.methods(), ["GET", "GET", "POST"])
        self.assertEqual(set(self.created), {TASK})
        self.assertEqual(self.journal.status(self.approval)["state"], "uncertain")

    def test_actual_socket_timeout_after_effect_uncertain(self):
        self.post_mode = "timeout"
        connector = self.connector()
        ordinary = connector._duration

        def bounded(deadline):
            remaining = ordinary(deadline)
            state = self.journal.status(self.approval)
            return min(0.2, remaining) if state and state["state"] == "issuing" else remaining

        with self.server(), patch.object(connector, "_duration", side_effect=bounded):
            self.failure("tasks-create-uncertain", lambda: self.execute(connector), uncertain=True)
        self.assertEqual(self.methods(), ["GET", "GET", "POST"])
        self.assertEqual(set(self.created), {TASK})
        self.assertEqual(self.journal.status(self.approval)["state"], "uncertain")

    def test_crash_after_durable_acceptance_recovers_exact_original_id_get_only(self):
        connector = self.connector()
        with self.server(), patch.object(connector, "_verified", side_effect=Crash):
            with self.assertRaises(Crash):
                self.execute(connector)
        self.assertEqual(self.methods(), ["GET", "GET", "POST"])
        reopened = TaskCreateJournal(self.path, self.key)
        approval = reopened.recover(ACCOUNT, OP)
        self.assertEqual(approval.digest, self.approval.digest)
        self.assertEqual(reopened.status(approval)["task_id"], TASK)
        self.now += 121  # Old mutation approval cannot dispatch, even on restart.
        self.failure(
            "tasks-create-approval-changed", lambda: self.execute(self.connector(reopened), approval=approval)
        )
        self.failure(
            "tasks-create-reconciliation-review-required",
            lambda: self.reconcile(self.connector(reopened), approval, False),
        )
        with self.server():
            evidence = self.reconcile(self.connector(reopened), approval)
        self.assertEqual(self.methods(), ["GET", "GET", "POST", "GET", "GET", "GET", "GET", "GET"])
        self.assertTrue(evidence.data["reconciliation"])
        self.assertEqual(reopened.status(approval)["state"], "verified")
        self.assertEqual(len(self.created), 1)

    def test_issuing_crash_unknown_no_new_post_or_guessed_title_lookup(self):
        self.journal.prepare(self.approval)
        self.journal.issuing(self.approval)
        reopened = TaskCreateJournal(self.path, self.key)
        approval = reopened.recover(ACCOUNT, OP)
        with self.server():
            self.failure(
                "tasks-create-operation-already-recorded",
                lambda: self.execute(self.connector(reopened), approval=approval),
                uncertain=True,
            )
            self.failure(
                "tasks-create-uncertain",
                lambda: self.reconcile(self.connector(reopened), approval),
                uncertain=True,
            )
        self.assertFalse(self.calls)
        self.assertEqual(reopened.status(approval)["state"], "issuing")

    def test_read_back_mismatch_not_verified_and_accepted_exact_id_only(self):
        self.task_change = {"due": "2027-02-04T00:00:00.000Z"}
        with self.server():
            self.failure("tasks-create-accepted-unverified", self.execute, uncertain=True)
        self.assertEqual(self.methods(), ["GET", "GET", "POST", "GET"])
        self.assertEqual(self.journal.status(self.approval)["state"], "accepted")
        self.task_change = {"assignmentInfo": {"linkToTask": "https://fixture.invalid"}}
        with self.server():
            self.failure("tasks-create-accepted-unverified", self.reconcile, uncertain=True)
        self.assertEqual(self.methods().count("POST"), 1)

    def test_erase_retains_replay_fence_and_no_plaintext(self):
        self.journal.prepare(self.approval)
        self.assertTrue(self.journal.erase(self.approval))
        self.failure("tasks-create-content-erased", lambda: self.journal.recover(ACCOUNT, OP), uncertain=True)
        self.failure("tasks-create-content-erased", self.execute, uncertain=True)
        self.assertFalse(self.calls)


class CreateGrantFixture(unittest.TestCase):
    def test_separate_write_scope_namespace_and_peer_grant(self):
        with TemporaryDirectory(prefix="vance-task-create-grant-fixture-") as folder:
            now = time.time()
            epochs = {create.NAMESPACE: 0, read.NAMESPACE: 0}

            def manager(cls, namespace, key):
                def on_change(name, account, expected, revision, event):
                    self.assertEqual(name, namespace)
                    self.assertEqual(account, ACCOUNT)
                    self.assertEqual(epochs[name], expected)
                    epochs[name] += 1
                    return epochs[name]

                return cls(
                    folder,
                    key,
                    current_epoch=lambda account: epochs[namespace],
                    on_change=on_change,
                    clock=lambda: now,
                )

            write = manager(GoogleTasksCreateConnectionStore, create.NAMESPACE, Fernet.generate_key())
            readonly = manager(GoogleTasksConnectionStore, read.NAMESPACE, Fernet.generate_key())

            def fields(scopes, token):
                return {
                    "subject": SUBJECT,
                    "scopes": sorted(scopes),
                    "tasklist_ids": [LIST],
                    "access_token": token,
                    "expires_at": now + 600,
                }

            with self.assertRaises(ProviderError):
                write.publish(
                    ACCOUNT,
                    expected_revision=0,
                    expected_epoch=0,
                    credentials=fields(read.SCOPES, "read-token"),
                )
            readonly.publish(
                ACCOUNT, expected_revision=0, expected_epoch=0, credentials=fields(read.SCOPES, "read-token")
            )
            write.publish(
                ACCOUNT, expected_revision=0, expected_epoch=0, credentials=fields(create.SCOPES, TOKEN)
            )
            self.assertEqual(readonly.load(ACCOUNT).scopes, read.SCOPES)
            self.assertEqual(write.load(ACCOUNT).scopes, create.SCOPES)
            self.assertNotEqual(readonly.path, write.path)
            self.assertNotIn(TOKEN.encode(), write.path.read_bytes())
            write.revoke(ACCOUNT, expected_revision=1, expected_epoch=1)
            self.assertIsNone(write.load(ACCOUNT))
            self.assertEqual(readonly.load(ACCOUNT).account_epoch, 1)
            self.assertEqual(epochs[read.NAMESPACE], 1)


if __name__ == "__main__":
    unittest.main()
