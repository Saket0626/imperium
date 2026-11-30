"""Exact independent owner completion grant, review and status-only fixture HTTP."""

from contextlib import contextmanager
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from cryptography.fernet import Fernet
from imperium.pilot import local_review, studio_tasks_completion as host
from imperium.pilot import (
    google_tasks_completion_provider as p,
    google_tasks_reschedule_provider as shared,
    google_tasks_provider as read,
)
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot import tasks_completion_admission as admission
from imperium.pilot.google_tasks_completion_connection import GoogleTasksCompletionConnectionStore
import test_pilot_tasks_create_workflow as create
from test_pilot_google_tasks_reschedule import (
    ACCOUNT as OWNER,
    SUBJECT,
    LIST,
    TASK,
    IDENTITY_PATH,
    LIST_PATH,
    TASK_PATH,
)

TOKEN = "synthetic-completion-only-token"


class HttpFixture(unittest.TestCase):
    @contextmanager
    def server(self):
        f = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def response(self, code, value):
                raw = value if type(value) is bytes else json.dumps(value, ensure_ascii=False).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except (ConnectionError, OSError):
                    pass

            def handle_request(self, method):
                try:
                    parsed = urlsplit(self.path)
                    params = parse_qs(parsed.query)
                    body = (
                        json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                        if method == "PATCH"
                        else None
                    )
                    match = self.headers.get("If-Match")
                    f.calls.append((method, parsed.path, params, body, match))
                    assert (
                        self.headers.get("Authorization") == "Bearer " + TOKEN
                        and self.headers.get("Cookie") is None
                        and self.headers.get("Accept-Encoding") == "identity"
                    )
                    if parsed.path == IDENTITY_PATH and method == "GET":
                        assert params == {} and match is None
                        return self.response(200, {"sub": SUBJECT, "email_verified": True})
                    if parsed.path == LIST_PATH and method == "GET":
                        assert params == {"fields": [read.METADATA_FIELDS]} and match is None
                        return self.response(
                            200,
                            {
                                "kind": "tasks#taskList",
                                "id": LIST,
                                "etag": "list-etag",
                                "title": "Fixture List",
                                "updated": "2026-11-28T00:00:00Z",
                            },
                        )
                    assert parsed.path == TASK_PATH and params == {"fields": [shared.create._FIELDS]}
                    if method == "GET":
                        assert match is None
                        result = dict(f.current)
                        if f.after_change is not None and f.effects:
                            result.update(f.after_change)
                        return self.response(200, result)
                    assert method == "PATCH" and f.approval is not None
                    assert f.journal.status(f.approval)["state"] == "issuing"
                    assert match == shared._etag(f.approval.preview.expected_etag)
                    assert body == {"status": "completed"}
                    if f.mode == "conditional-conflict":
                        f.current["etag"] = "external-etag"
                    if match != shared._etag(f.current["etag"]):
                        return self.response(412, {})
                    f.effects += 1
                    f.current.update(
                        {
                            "status": "completed",
                            "completed": "2026-11-28T00:00:01Z",
                            "etag": "completed-etag",
                            "updated": "2026-11-28T00:00:01Z",
                        }
                    )
                    if f.patch_hook:
                        f.patch_hook()
                    if f.mode == "close":
                        self.close_connection = True
                        return
                    if f.mode == "malformed":
                        return self.response(200, b'{"kind":"tasks#task"')
                    if f.mode == "mismatch":
                        return self.response(200, f.current | {"title": "Wrong task"})
                    return self.response(200, f.current)
                except BaseException as error:
                    f.error = error
                    self.response(500, {})

            def do_GET(self):
                self.handle_request("GET")

            def do_PATCH(self):
                self.handle_request("PATCH")

        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        http.daemon_threads = True
        thread = Thread(target=lambda: http.serve_forever(poll_interval=0.01), daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{http.server_port}"
            with (
                patch.object(shared, "API", base + "/tasks/v1"),
                patch.object(shared, "USERINFO_URL", base + "/userinfo"),
            ):
                yield
        finally:
            http.shutdown()
            http.server_close()
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertIsNone(self.error)

    def methods(self):
        return [call[0] for call in self.calls]


class CompletionWorkflow(unittest.TestCase):
    def setUp(self):
        f = create.TasksCreateWorkflow()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        f.session.close()
        f.session = LocalVoiceSession(f.pilot, OWNER, browser_live=lambda: True, studio_origin=True)
        f.session.local_review_enabled = True
        self.addCleanup(f.session.close)
        self.source = f.propose()
        self.source_digest = f.store.task(self.source)["action_digest"]
        f.approve(self.source)
        with f.provider.server():
            self.assertTrue(local_review.run_approved(f.pilot, OWNER, self.source))
        self.current = f.provider.created[TASK]
        f.session.close()
        key = Fernet.generate_key()
        self.fence = admission.current_fence(f.store, OWNER)
        self.manager = GoogleTasksCompletionConnectionStore(
            f.path / "google-tasks-completion",
            key,
            current_epoch=lambda owner: admission.admission_epoch(f.store, owner),
            on_change=lambda *values: admission.apply_change(
                f.store, *values, expected_owner_epoch=self.fence.owner_epoch
            ),
            clock=f.store.clock,
        )
        self.manager.publish(
            OWNER,
            expected_revision=0,
            expected_epoch=self.fence.admission_epoch,
            credentials={
                "subject": SUBJECT,
                "scopes": sorted(p.SCOPES),
                "tasklist_ids": [LIST],
                "access_token": TOKEN,
                "expires_at": f.now + 1800,
            },
        )
        self.grant = self.manager.load(OWNER)
        self.journal = p.CompletionJournal(f.path / "google-tasks-completion", key)
        h = self.http = HttpFixture()
        h.current, h.journal = self.current, self.journal
        h.calls, h.effects, h.mode, h.patch_hook, h.after_change, h.error, h.approval = (
            [],
            0,
            "normal",
            None,
            None,
            None,
            None,
        )

        class Connector(p.GoogleTasksCompletionConnector):
            def execute(inner, *args, approval, **kwargs):
                h.approval = approval
                old = h.patch_hook

                def hook():
                    task = f.store.task(approval.operation_id)
                    self.assertEqual((task["state"], task["stage"]), ("running", "issuing"))
                    self.assertTrue(task["lease"])
                    self.assertEqual(task["args"]["arguments"], approval.args)
                    if old:
                        old()

                h.patch_hook = hook
                try:
                    return super().execute(*args, approval=approval, **kwargs)
                finally:
                    h.patch_hook = old

        f.pilot.tasks_completion_service = host.Service(OWNER, self.manager, self.journal, Connector)
        self.session = f.session = LocalVoiceSession(
            f.pilot, OWNER, browser_live=lambda: True, studio_origin=True
        )
        self.session.local_review_enabled = True
        self.addCleanup(self.session.close)
        self.broker = host.Broker(self.session)

    @property
    def scope(self):
        return self.session.context_generation()

    @property
    def generation(self):
        return self.session.generation

    def preview(self, **kwargs):
        return self.broker.preview(
            **(
                {
                    "action": self.source,
                    "digest": self.source_digest,
                    "scope": self.scope,
                    "generation": self.generation,
                    "authorized": lambda: True,
                }
                | kwargs
            )
        )

    def confirm(self, view, **kwargs):
        return self.broker.confirm(
            **(
                {
                    "action": self.source,
                    "digest": self.source_digest,
                    "token": view["token"],
                    "review_digest": view["review_digest"],
                    "scope": self.scope,
                    "generation": self.generation,
                    "confirmed": True,
                    "authorized": lambda: True,
                }
                | kwargs
            )
        )

    def methods(self):
        return self.http.methods()

    def test_exact_status_only(self):
        original = deepcopy(self.current)
        with self.http.server():
            self.assertEqual(self.preview(digest="f" * 64), ("unavailable", None))
            self.assertEqual(self.methods(), [])
            status, view = self.preview()
            self.assertEqual(status, "review")
            self.assertEqual(self.methods(), ["GET"] * 5)
            self.assertEqual(
                (view["title"], view["before_status"], view["after_status"], view["version"]),
                (original["title"], "needsAction", "completed", original["etag"]),
            )
            self.http.calls.clear()
            status, op = self.confirm(view)
            self.assertEqual(status, "verified")
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"] + ["GET"] * 5)
            self.assertEqual(self.http.effects, 1)
            self.assertEqual(
                self.current,
                original
                | {
                    "status": "completed",
                    "completed": "2026-11-28T00:00:01Z",
                    "etag": "completed-etag",
                    "updated": "2026-11-28T00:00:01Z",
                },
            )
            self.assertTrue(host.detail(self.session, op, self.scope)["verified"])
            self.assertEqual(self.confirm(view), ("unavailable", None))
            self.assertEqual(self.preview(), ("unavailable", None))
        self.assertFalse(self.f.store.approve(OWNER, op))
        self.assertFalse(self.f.pilot.run_once())

    def test_changed_version_after_review(self):
        with self.http.server():
            _, view = self.preview()
            self.current["etag"] = "changed-before-dispatch"
            self.http.calls.clear()
            status, _ = self.confirm(view)
            self.assertNotEqual(status, "verified")
            self.assertNotIn("PATCH", self.methods())
            self.assertEqual(self.http.effects, 0)

    def test_revoked_grant(self):
        with self.http.server():
            _, view = self.preview()
            fence = admission.current_fence(self.f.store, OWNER)
            self.fence = fence
            self.manager.revoke(OWNER, expected_revision=fence.revision, expected_epoch=fence.admission_epoch)
            self.http.calls.clear()
            self.assertEqual(self.confirm(view), ("unavailable", None))
            self.assertEqual(self.methods(), [])

    def test_already_completed_and_wrong_task(self):
        with self.http.server():
            self.current.update(status="completed", completed="2026-11-28T00:00:00Z")
            self.assertEqual(self.preview(), ("already-completed", None))
            self.current["id"] = "wrong-task"
            self.assertEqual(self.preview(), ("unavailable", None))
            self.assertNotIn("PATCH", self.methods())

    def test_ambiguous_acceptance_get_only(self):
        with self.http.server():
            _, view = self.preview()
            self.http.mode = "close"
            status, op = self.confirm(view)
            self.assertEqual(status, "uncertain")
            self.assertEqual(self.http.effects, 1)
            task = self.f.store.task(op)
            token = self.broker.recovery_offer(
                op, task["action_digest"], self.scope, self.generation, lambda: True
            )
            self.assertIsNotNone(token)
            self.http.calls.clear()
            self.assertEqual(
                self.broker.reconcile(
                    op, task["action_digest"], token, self.scope, self.generation, lambda: True
                ),
                ("observed", op),
            )
            self.assertEqual(self.methods(), ["GET"] * 5)
            self.assertEqual(self.http.effects, 1)

    def test_wrong_scope_and_expired_review_no_provider_write(self):
        with self.http.server():
            self.assertEqual(self.preview(scope=self.scope + 1), ("unavailable", None))
            self.assertEqual(self.methods(), [])
            _, view = self.preview()
            self.http.calls.clear()
            self.assertEqual(self.confirm(view, generation=self.generation + 1), ("unavailable", None))
            self.assertEqual(self.methods(), [])
            _, view = self.preview()
            self.http.calls.clear()
            self.f.now += 121
            self.assertEqual(self.confirm(view), ("unavailable", None))
            self.assertEqual(self.methods(), [])

    def test_conditional_rejection_and_changed_readback(self):
        with self.http.server():
            _, view = self.preview()
            self.http.mode = "conditional-conflict"
            self.http.calls.clear()
            status, operation = self.confirm(view)
            self.assertEqual(status, "failed")
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"])
            self.assertEqual(self.http.effects, 0)
            self.assertEqual(self.f.store.task(operation)["state"], "failed")
            self.http.mode = "normal"
            _, view = self.preview()
            self.http.after_change = {"id": "mismatched-readback"}
            status, operation = self.confirm(view)
            self.assertEqual(status, "uncertain")
            self.assertEqual(self.http.effects, 1)
            self.assertFalse(host.detail(self.session, operation, self.scope)["verified"])
            self.assertEqual(self.preview(), ("unavailable", None))

    def test_terminal_receipt_erasure_after_revocation_retains_replay_fence(self):
        from imperium.pilot.google_tasks_completion_setup import revoke_owner_tasks_completion
        from imperium.pilot.tasks_completion_receipt_erase import erase_receipt, receipt_erased

        with self.http.server():
            _, view = self.preview()
            status, action = self.confirm(view)
            self.assertEqual(status, "verified")
            self.session.close()
            self.fence = admission.current_fence(self.f.store, OWNER)
            result = revoke_owner_tasks_completion(
                self.f.store,
                self.manager,
                OWNER,
                current_fence=lambda owner: admission.current_fence(self.f.store, owner),
                confirm=lambda owner, rev: owner == OWNER and rev == self.fence.revision,
            )
            self.assertTrue(result["locally_revoked"])
            self.assertFalse(result["provider_revoked"])
            self.assertIsNone(self.manager.load(OWNER))
            self.http.calls.clear()
            self.assertEqual(
                erase_receipt(self.f.store, self.journal, OWNER, action, confirm=lambda *_: False),
                "cancelled",
            )
            self.assertEqual(
                erase_receipt(
                    self.f.store,
                    self.journal,
                    OWNER,
                    action,
                    confirm=lambda a, state: a == action and state == "verified",
                ),
                "erased",
            )
            self.assertEqual(
                erase_receipt(self.f.store, self.journal, OWNER, action, confirm=lambda *_: False),
                "already-erased",
            )
            with self.f.store.read_db() as db:
                self.assertTrue(receipt_erased(db, self.journal, OWNER, action))
                self.assertTrue(host._pending(db, OWNER, self.source))
            self.assertEqual(self.methods(), [])
            self.assertEqual(self.http.effects, 1)
            self.assertEqual(self.f.store.task(action)["state"], "verified")

    def test_uncertain_erasure_refused_and_no_retry(self):
        from imperium.pilot.tasks_completion_receipt_erase import erase_receipt

        with self.http.server():
            _, view = self.preview()
            self.http.mode = "close"
            status, action = self.confirm(view)
            self.assertEqual(status, "uncertain")
            self.session.close()
            self.http.calls.clear()
            self.assertEqual(
                erase_receipt(self.f.store, self.journal, OWNER, action, confirm=lambda *_: True),
                "unavailable",
            )
            self.assertEqual(self.methods(), [])
            self.assertEqual(self.f.store.task(action)["state"], "uncertain")
