"""Real disposable create receipt plus conditional exact date correction HTTP."""

from contextlib import contextmanager
from dataclasses import asdict, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet

from imperium.pilot import google_tasks_reschedule_provider as p, google_tasks_provider as read
from imperium.pilot import google_tasks_reschedule_plan as plan
from imperium.pilot.google_tasks_reschedule_connection import GoogleTasksRescheduleConnectionStore
from imperium.pilot.google_tasks_reschedule_journal import TaskRescheduleJournal
from imperium.pilot.contracts import ProviderError
import test_pilot_google_tasks_create as fixture


ACCOUNT, SUBJECT, LIST, TASK = fixture.ACCOUNT, fixture.SUBJECT, fixture.LIST, fixture.TASK
TOKEN = "synthetic-reschedule-only-token"
ARGS = {"source_operation_id": fixture.OP, "new_due_date": "2027-02-05"}
OP, SESSION, REVIEW = "d" * 32, "e" * 32, "f" * 32
IDENTITY_PATH = "/userinfo"
LIST_PATH = "/tasks/v1/users/@me/lists/" + LIST
TASK_PATH = "/tasks/v1/lists/" + LIST + "/tasks/" + TASK


class RescheduleFixture(unittest.TestCase):
    def setUp(self):
        f = fixture.TasksCreateFixture()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.f = f
        with f.server():
            self.original = f.execute()
        self.assertEqual(f.created[TASK]["due"], fixture.ARGS["due_date"] + "T00:00:00.000Z")
        self.current = f.created[TASK]
        self.now = f.now
        self.grant = p.GoogleTasksRescheduleGrant(
            p.NAMESPACE, ACCOUNT, SUBJECT, 7, 9, p.SCOPES, (LIST,), TOKEN, self.now + 1800
        )
        self.key = Fernet.generate_key()
        self.journal = TaskRescheduleJournal(f.path / "reschedule", self.key)
        self.central, self.allowed = True, True
        self.calls = []
        self.effects = 0
        self.mode = "normal"
        self.patch_hook = None
        self.after_change = None
        self.error = None
        self.approval = None

    def source(self, owner=ACCOUNT, op=fixture.OP):
        return p.source_reference(
            self.f.journal,
            owner,
            op,
            central_current=lambda approval, state: (
                self.central
                and approval == self.f.approval
                and state["last_verified_at"] == self.original.retrieved_at
                and state["receipt_digest"] == p.create._digest(self.original.as_dict())
            ),
        )

    def connector(self, journal=None):
        return p.GoogleTasksRescheduleConnector(
            ACCOUNT,
            SUBJECT,
            7,
            9,
            lambda _: self.grant,
            self.source,
            journal or self.journal,
            clock=lambda: self.now,
        )

    def preview(self, args=ARGS, **kwargs):
        return self.connector().preview(
            args,
            lambda: self.allowed,
            **(
                {"task_epoch": 6, "session_id": SESSION, "review_id": REVIEW, "read_only_reviewed": True}
                | kwargs
            ),
        )

    def approve(self, preview, op=OP):
        self.approval = p.approve(
            self.grant, op, preview, review_digest=preview.digest, owner_confirmed=True, now=self.now
        )
        return self.approval

    def act(self, approval=None, connector=None, **kwargs):
        approval = approval or self.approval
        return (connector or self.connector()).execute(
            p.RESCHEDULE,
            approval.args,
            approval.operation_id,
            lambda: self.allowed,
            approval=approval,
            **({"before_patch": lambda: True} | kwargs),
        )

    def recover(self, approval=None, journal=None, reviewed=True):
        approval = approval or self.approval
        return self.connector(journal).reconcile(
            p.RESCHEDULE,
            approval.args,
            approval.operation_id,
            lambda: self.allowed,
            approval=approval,
            read_only_reviewed=reviewed,
        )

    def fail(self, code, fn, *, uncertain=None):
        with self.assertRaises(ProviderError) as error:
            fn()
        self.assertEqual(error.exception.code, code)
        if uncertain is not None:
            self.assertIs(error.exception.uncertain, uncertain)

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
                    assert parsed.path == TASK_PATH and params == {"fields": [p.create._FIELDS]}
                    if method == "GET":
                        assert match is None
                        result = dict(f.current)
                        if f.after_change is not None and f.effects:
                            result.update(f.after_change)
                        return self.response(200, result)
                    assert method == "PATCH" and f.approval is not None
                    assert f.journal.status(f.approval)["state"] == "issuing"
                    assert match == p._etag(f.approval.preview.expected_etag)
                    assert body == p.canonical_body(f.approval.args)
                    if f.mode == "conditional-conflict":
                        f.current["etag"] = "external-etag"
                    if match != p._etag(f.current["etag"]):
                        return self.response(412, {})
                    f.effects += 1
                    f.current.update(
                        {"due": body["due"], "etag": "rescheduled-etag", "updated": "2026-11-28T00:00:01Z"}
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
                patch.object(p, "API", base + "/tasks/v1"),
                patch.object(p, "USERINFO_URL", base + "/userinfo"),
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

    def test_durable_exact_conditional_date_only_readback_and_proven_receipt(self):
        original = dict(self.current)
        with self.server():
            preview = self.preview()
            self.assertEqual(self.methods(), ["GET"] * 5)
            self.assertEqual(preview.source.task_id, TASK)
            self.assertEqual(preview.expected_etag, original["etag"])
            self.assertIsNone(self.journal.status(self.approve(preview)))
            self.calls.clear()
            evidence = self.act(before_patch=lambda: self.journal.status(self.approval)["state"] == "issuing")
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"] + ["GET"] * 3)
            self.assertEqual(self.effects, 1)
            self.assertEqual(
                self.current,
                original
                | {
                    "due": p.canonical_body(ARGS)["due"],
                    "etag": "rescheduled-etag",
                    "updated": "2026-11-28T00:00:01Z",
                },
            )
            self.assertEqual(self.journal.status(self.approval)["state"], "verified")
            self.assertTrue(
                p.receipt_matches(self.grant, self.approval, evidence, self.journal, now=self.now)
            )
            self.assertIn(
                "accepted the date change",
                p.render_reschedule_receipt(self.grant, self.approval, evidence, self.journal, now=self.now),
            )
            self.assertNotIn(
                TASK,
                p.render_reschedule_receipt(self.grant, self.approval, evidence, self.journal, now=self.now),
            )
            count = len(self.calls)
            self.fail("tasks-reschedule-operation-already-recorded", self.act)
            self.assertEqual(len(self.calls), count)
        raw = self.journal.path.read_bytes()
        for private in (TOKEN, TASK, LIST, fixture.ARGS["title"], ARGS["new_due_date"], original["etag"]):
            self.assertNotIn(private.encode(), raw)
        forged = asdict(evidence)
        forged["data"]["provider_accepted"] = False
        self.assertFalse(p.receipt_matches(self.grant, self.approval, forged, self.journal, now=self.now))

    def test_uncertain_transport_actual_effect_recovered_read_only_not_attributed(self):
        with self.server():
            self.approve(self.preview())
            self.calls.clear()
            self.mode = "close"
            self.fail("tasks-reschedule-uncertain", self.act, uncertain=True)
            self.assertEqual(self.effects, 1)
            self.assertEqual(self.journal.status(self.approval)["state"], "uncertain")
            replacement = replace(self.approval.preview, review_id="1" * 32)
            second = p.approve(
                self.grant,
                "2" * 32,
                replacement,
                review_digest=replacement.digest,
                owner_confirmed=True,
                now=self.now,
            )
            before = len(self.calls)
            self.fail("tasks-reschedule-source-already-recorded", lambda: self.act(second), uncertain=True)
            self.assertEqual(len(self.calls), before)
            self.now += 121
            self.calls.clear()
            journal = TaskRescheduleJournal(self.f.path / "reschedule", self.key)
            approval = journal.recover(ACCOUNT, OP)
            self.assertEqual(approval, self.approval)
            self.fail(
                "tasks-reschedule-reconciliation-review-required",
                lambda: self.recover(approval, journal, False),
            )
            self.assertFalse(self.calls)
            evidence = self.recover(approval, journal)
            self.assertEqual(self.methods(), ["GET"] * 5)
            self.assertEqual(self.effects, 1)
            self.assertFalse(evidence.data["provider_accepted"])
            self.assertEqual(evidence.data["outcome"], "observed")
            self.assertIn(
                "couldn't verify whether",
                p.render_reschedule_receipt(self.grant, approval, evidence, journal, now=self.now),
            )
            self.assertEqual(journal.status(approval)["state"], "observed")

    def test_server_412_requires_fresh_review_no_effect_or_auto_retry(self):
        with self.server():
            self.approve(self.preview())
            self.calls.clear()
            self.mode = "conditional-conflict"
            self.fail("tasks-reschedule-precondition-failed", self.act, uncertain=False)
            self.assertEqual(self.effects, 0)
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"])
            self.assertEqual(self.journal.status(self.approval)["state"], "rejected")
            before = len(self.calls)
            self.fail("tasks-reschedule-reconciliation-unavailable", self.recover)
            self.assertEqual(len(self.calls), before)
            # New owner-supplied review of current ETag, never implicit reissue.
            self.mode = "normal"
            self.approve(self.preview(review_id="1" * 32), op="2" * 32)
            self.act()
            self.assertEqual(self.effects, 1)

    def test_stale_review_etag_or_changed_source_no_patch(self):
        with self.server():
            self.approve(self.preview())
            self.current["etag"] = "other-version"
            self.calls.clear()
            self.fail("tasks-reschedule-review-stale", self.act)
            self.assertEqual(self.methods(), ["GET"] * 3)
            self.assertEqual(self.effects, 0)
            self.assertEqual(self.journal.status(self.approval)["state"], "not-dispatched")
            self.approve(self.preview(review_id="1" * 32), op="2" * 32)
            self.central = False
            self.calls.clear()
            self.fail("tasks-reschedule-source-unavailable", self.act)
            self.assertFalse(self.calls)

    def test_no_preview_authority_wrong_grant_hidden_assigned_or_same_date(self):
        with self.server():
            self.fail(
                "tasks-reschedule-preview-review-required", lambda: self.preview(read_only_reviewed=False)
            )
            self.fail(
                "tasks-reschedule-date-unchanged",
                lambda: self.preview(ARGS | {"new_due_date": fixture.ARGS["due_date"]}),
            )
            self.fail("invalid-arguments", lambda: self.preview(ARGS | {"new_due_date": "2027-02-30"}))
            previous = self.grant
            self.grant = self.f.grant
            self.fail("tasks-reschedule-grant-unavailable", self.preview)
            self.grant = previous
            self.assertFalse(self.calls)
            for mutation in (
                {"assignmentInfo": {"surface": "do not touch"}},
                {"hidden": True},
                {"status": "completed"},
                {"parent": "parent-id"},
                {"title": "Renamed"},
                {"etag": 'W/"weak"'},
            ):
                original = dict(self.current)
                self.current.update(mutation)
                self.fail("tasks-reschedule-task-changed", self.preview)
                self.current.clear()
                self.current.update(original)
            self.assertNotIn("PATCH", self.methods())

    def test_acceptance_after_revocation_can_recover_only_under_fresh_current_read(self):
        with self.server():
            self.approve(self.preview())
            self.calls.clear()
            self.patch_hook = lambda: setattr(self, "allowed", False)
            self.fail("tasks-reschedule-accepted-unverified", self.act, uncertain=True)
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"])
            self.assertEqual(self.effects, 1)
            self.assertEqual(self.journal.status(self.approval)["state"], "accepted")
            self.calls.clear()
            self.fail("permission-revoked", self.recover)
            self.assertEqual(self.calls, [])
            self.allowed = True
            self.now += 121
            evidence = self.recover()
            self.assertEqual(self.methods(), ["GET"] * 5)
            self.assertTrue(evidence.data["provider_accepted"])
            self.assertEqual(self.effects, 1)

    def test_crash_after_durable_acceptance_restarts_without_reissuing(self):
        with self.server():
            self.approve(self.preview())
            self.calls.clear()
            accepted = self.journal.accepted

            def crash(*args):
                accepted(*args)
                raise fixture.Crash()

            with patch.object(self.journal, "accepted", side_effect=crash), self.assertRaises(fixture.Crash):
                self.act()
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"])
            self.assertEqual(self.effects, 1)
            reopened = TaskRescheduleJournal(self.f.path / "reschedule", self.key)
            prior = reopened.recover(ACCOUNT, OP)
            self.assertEqual(reopened.status(prior)["state"], "accepted")
            self.now += 121
            self.calls.clear()
            evidence = self.recover(prior, reopened)
            self.assertTrue(evidence.data["provider_accepted"])
            self.assertEqual(self.methods(), ["GET"] * 5)
            self.assertEqual(self.effects, 1)

    def test_missing_central_dispatch_proof_never_contacts_provider(self):
        with self.server():
            self.approve(self.preview())
            self.calls.clear()
            self.fail("tasks-reschedule-central-dispatch-required", lambda: self.act(before_patch=None))
            self.assertEqual(self.calls, [])
            self.assertEqual(self.effects, 0)
            self.assertIsNone(self.journal.status(self.approval))

    def test_host_declines_before_patch_no_external_mutation(self):
        with self.server():
            self.approve(self.preview())
            self.calls.clear()
            self.fail("permission-revoked", lambda: self.act(before_patch=lambda: False))
            self.assertEqual(self.methods(), ["GET"] * 3)
            self.assertEqual(self.journal.status(self.approval)["state"], "not-dispatched")
            self.assertEqual(self.effects, 0)

    def test_malformed_response_or_wrong_post_payload_never_invent_acceptance(self):
        with self.server():
            self.approve(self.preview())
            self.mode = "mismatch"
            self.calls.clear()
            self.fail("tasks-reschedule-uncertain", self.act, uncertain=True)
            self.assertEqual(self.methods(), ["GET"] * 3 + ["PATCH"])
            self.assertEqual(self.effects, 1)
            self.assertEqual(self.journal.status(self.approval)["state"], "uncertain")
            self.after_change = {"title": "External correction"}
            self.calls.clear()
            self.fail("tasks-reschedule-uncertain", self.recover, uncertain=True)
            self.assertEqual(self.methods(), ["GET"] * 3)
            self.assertEqual(self.effects, 1)

    def test_source_erasure_and_invalid_review_prevent_mutation(self):
        with self.server():
            preview = self.preview()
            self.calls.clear()
            self.fail(
                "tasks-reschedule-exact-review-required",
                lambda: p.approve(
                    self.grant, OP, preview, review_digest="0" * 64, owner_confirmed=True, now=self.now
                ),
            )
            self.approve(preview)
            self.assertTrue(self.f.journal.erase(self.f.approval))
            self.fail("tasks-reschedule-source-unavailable", self.act)
            self.assertEqual(self.calls, [])
            self.assertIsNone(self.journal.status(self.approval))

    def test_exact_literal_plan_and_review_projection_no_provider_identifier(self):
        text = f'Reschedule verified Google Tasks action "{ARGS["source_operation_id"]}" to {ARGS["new_due_date"]}'
        self.assertEqual(plan.exact_arguments(text, p.RESCHEDULE), ARGS)
        self.assertNotIn(ARGS["source_operation_id"], plan.mask_literals(text))
        for bad in (
            text + " and delete",
            text.replace(ARGS["new_due_date"], "Friday"),
            text.replace(ARGS["source_operation_id"], "my homework"),
        ):
            self.assertIsNone(plan.exact_arguments(bad, p.RESCHEDULE))
        with self.server():
            view = plan.review_view(self.preview())
        self.assertEqual(view["title"], fixture.ARGS["title"])
        self.assertEqual(view["previous_scheduled_date"], fixture.ARGS["due_date"])
        self.assertEqual(view["new_scheduled_date"], ARGS["new_due_date"])
        for private in (TASK, LIST, self.current["etag"], SUBJECT, TOKEN):
            self.assertNotIn(private, json.dumps(view))

    def test_missing_effect_after_uncertain_issuing_never_replay_or_claim_success(self):
        with self.server():
            self.approve(self.preview())
            self.journal.prepare(self.approval)
            self.journal.issuing(self.approval)
            self.calls.clear()
            self.fail("tasks-reschedule-uncertain", self.recover, uncertain=True)
            self.assertEqual(self.methods(), ["GET"] * 3)
            self.assertEqual(self.effects, 0)
            self.assertEqual(self.journal.status(self.approval)["state"], "issuing")
            before = len(self.calls)
            self.fail("tasks-reschedule-operation-already-recorded", self.act, uncertain=True)
            self.assertEqual(len(self.calls), before)

    def test_independent_protected_grant_roundtrip_and_revocation(self):
        epoch = [0]
        manager = GoogleTasksRescheduleConnectionStore(
            self.f.path / "separate-grant",
            Fernet.generate_key(),
            current_epoch=lambda owner: epoch[0] if owner == ACCOUNT else None,
            on_change=lambda namespace, owner, prior, revision, event: (
                epoch.__setitem__(0, epoch[0] + 1) or epoch[0]
            ),
            clock=lambda: self.now,
        )
        creds = {
            "subject": SUBJECT,
            "scopes": sorted(p.SCOPES),
            "tasklist_ids": [LIST],
            "access_token": TOKEN,
            "expires_at": self.now + 600,
        }
        self.assertEqual(
            manager.publish(ACCOUNT, expected_revision=0, expected_epoch=0, credentials=creds), 1
        )
        grant = manager.load(ACCOUNT)
        self.assertIs(type(grant), p.GoogleTasksRescheduleGrant)
        self.assertEqual(grant.namespace, p.NAMESPACE)
        self.assertNotIn(TOKEN.encode(), manager.path.read_bytes())
        self.assertEqual(manager.revoke(ACCOUNT, expected_revision=1, expected_epoch=1), 2)
        self.assertIsNone(manager.load(ACCOUNT))
        self.assertEqual(self.f.journal.status(self.f.approval)["state"], "verified")


if __name__ == "__main__":
    unittest.main()
