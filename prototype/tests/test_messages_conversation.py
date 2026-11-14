from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from imperium.companion import Companion
from imperium.runtime import RuntimeFault
from imperium.messages_conversation import MessagesConversation, MessagesDelivery, MessagesEvent, MessagesRoute


class MessagesConversationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name).resolve() / "receipts.sqlite"
        self.route = MessagesRoute("imperium", "thread-a", "person-a")
        self.allowed = self.accepted = True
        self.authorization_error = False
        self.grant = "grant-1"
        self.prompts = []
        self.submissions = []
        self.dispatch_hook = lambda: None
        self.complete_hook = lambda: None
        self.runtime = SimpleNamespace(complete=self.complete)
        self.worker = self.make_worker()

    def complete(self, prompt):
        self.prompts.append(json.loads(prompt.split("\n", 1)[1]))
        self.complete_hook()
        return SimpleNamespace(content='{"reply":"A local answer"}', elapsed_seconds=0.01)

    def submit(self, route, grant, event, text, authorize):
        self.dispatch_hook()
        if not authorize():
            return False
        self.assertEqual(grant, self.grant)
        self.submissions.append((route, event, text))
        return self.accepted

    def make_worker(self):
        return MessagesConversation(self.db, self.route, self.runtime,
                                    verify=lambda event: event, authorized=self.authorized,
                                    submit=self.submit)

    def authorized(self, route):
        if self.authorization_error:
            raise OSError("synthetic authorization unavailable")
        return self.grant if self.allowed and route == self.route else None

    def test_transport_does_not_read_body_for_retired_grant(self):
        from unittest.mock import Mock
        from imperium.messages_conversation import MessagesIngressProof, messages_ingress_verifier

        read = Mock(return_value="STOP")
        proof = MessagesIngressProof(self.route, "same-route", "incoming", "iMessage", True, "retired", read)
        verify = messages_ingress_verifier(self.route, lambda _: proof, authorized=self.authorized)
        self.assertIsNone(verify(object()))
        read.assert_not_called()

    def test_transport_does_not_read_body_for_a_non_string_authorization(self):
        from unittest.mock import Mock
        from imperium.messages_conversation import MessagesIngressProof, messages_ingress_verifier

        class InvalidGrant(str):
            pass

        read = Mock(return_value="STOP")
        proof = MessagesIngressProof(self.route, "same-route", "incoming", "iMessage", True, self.grant, read)
        verify = messages_ingress_verifier(
            self.route, lambda _: proof, authorized=lambda _: InvalidGrant(self.grant),
        )
        self.assertIsNone(verify(object()))
        read.assert_not_called()

    def test_ingress_verifier_rejects_invalid_bodies_and_keeps_byte_boundary(self):
        from imperium.messages_conversation import MessagesIngressProof, messages_ingress_verifier

        invalid_bodies = {
            "missing": None, "binary": b"STOP", "blank": " \t",
            "invalid-utf8": "\ud800", "oversized-utf8": "é" * 513,
        }
        for reason, text in invalid_bodies.items():
            with self.subTest(reason=reason):
                proof = MessagesIngressProof(self.route, "event", "incoming", "iMessage",
                                             True, self.grant, lambda: text)
                verify = messages_ingress_verifier(self.route, lambda _: proof, authorized=self.authorized)
                self.assertIsNone(verify(object()))

        text = "é" * 512
        proof = MessagesIngressProof(self.route, "event", "incoming", "iMessage", True, self.grant, lambda: text)
        verify = messages_ingress_verifier(self.route, lambda _: proof, authorized=self.authorized)
        self.assertEqual(verify(object()), MessagesEvent(self.route, "event", text, self.grant))

    def test_ingress_verifier_withholds_body_if_grant_changes_during_read(self):
        from unittest.mock import Mock
        from imperium.messages_conversation import MessagesIngressProof, messages_ingress_verifier

        for text in ("Show my calendar", "STOP"):
            for replacement in ("grant-2", None):
                with self.subTest(text=text, replacement=replacement):
                    self.grant = "grant-1"
                    self.allowed = True

                    def read():
                        self.grant = replacement
                        self.allowed = replacement is not None
                        return text

                    reader = Mock(side_effect=read)
                    proof = MessagesIngressProof(self.route, "event", "incoming", "iMessage",
                                                 True, self.grant, reader)
                    verify = messages_ingress_verifier(self.route, lambda _: proof, authorized=self.authorized)
                    self.assertIsNone(verify(object()))
                    reader.assert_called_once_with()

    def test_transport_refuses_foreign_routes_before_reading_and_rechecks_grant_after_reading(self):
        from unittest.mock import Mock
        from imperium.messages_conversation import MessagesIngressProof, messages_ingress_verifier

        def read_after_replacement():
            self.grant = "grant-2"
            return "What happened overnight?"

        foreign_read = Mock(return_value="STOP")
        proofs = {
            "foreign": MessagesIngressProof(
                MessagesRoute(self.route.assistant, self.route.conversation, "person-b"),
                "foreign", "incoming", "iMessage", True, self.grant, foreign_read,
            ),
            "replacement": MessagesIngressProof(
                self.route, "replacement", "incoming", "iMessage", True, self.grant,
                read_after_replacement,
            ),
        }
        worker = MessagesConversation(
            self.db, self.route, self.runtime,
            verify=messages_ingress_verifier(self.route, proofs.get, authorized=self.authorized),
            authorized=self.authorized, submit=self.submit,
        )
        self.addCleanup(worker.close)

        for ingress in proofs:
            with self.subTest(ingress=ingress):
                result = worker.receive_from_transport(ingress)
                self.assertEqual(result.disposition, "refused")
                self.assertFalse(result.retry_later)
        foreign_read.assert_not_called()
        self.assertEqual(self.grant, "grant-2")
        self.assertEqual(self.prompts, [])
        self.assertEqual(self.submissions, [])
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages_receipts").fetchone(), (0,))

    def test_refused_inbound_turn_retires_pending_calendar_reply(self):
        event = MessagesEvent(self.route, "calendar", "Show my Google Calendar tomorrow")
        self.assertEqual(self.worker.receive(event), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        review = self.worker.prepare_calendar_reply(token, "Previously approved window", lambda: True)
        self.assertIsNotNone(review)
        self.allowed = False
        event = MessagesEvent(self.route, "refused", "What happened overnight?")
        self.assertEqual(self.worker.receive(event), "refused")
        self.allowed = True
        self.assertEqual(self.worker.confirm_calendar_reply(review, human_confirmed=True), "refused")
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(len(self.submissions), 1)

    def test_calendar_preparation_retires_request_when_grant_is_unavailable(self):
        event = MessagesEvent(self.route, "calendar", "Show my Google Calendar tomorrow")
        self.assertEqual(self.worker.receive(event), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        previous = self.worker.prepare_calendar_reply(token, "Previously reviewed window", lambda: True)
        self.assertIsNotNone(previous)

        self.allowed = False
        self.assertIsNone(self.worker.prepare_calendar_reply(token, "Another review", lambda: True))
        self.allowed = True
        self.assertEqual(self.worker.confirm_calendar_reply(previous, human_confirmed=True), "refused")
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(len(self.submissions), 1)

    def test_calendar_confirmation_retires_request_when_grant_is_unavailable(self):
        event = MessagesEvent(self.route, "calendar", "Show my Google Calendar tomorrow")
        self.assertEqual(self.worker.receive(event), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        review = self.worker.prepare_calendar_reply(token, "Reviewed window", lambda: True)
        self.assertIsNotNone(review)

        self.allowed = False
        self.assertEqual(self.worker.confirm_calendar_reply(review, human_confirmed=True), "refused")
        self.allowed = True
        self.assertIsNone(self.worker.prepare_calendar_reply(token, "Another review", lambda: True))
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(len(self.submissions), 1)

    def test_dispatch_refusal_retires_pending_calendar_reply(self):
        event = MessagesEvent(self.route, "calendar", "Show my Google Calendar tomorrow")
        self.assertEqual(self.worker.receive(event), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        review = self.worker.prepare_calendar_reply(token, "Previously approved window", lambda: True)
        self.assertIsNotNone(review)

        self.dispatch_hook = lambda: setattr(self, "allowed", False)
        event = MessagesEvent(self.route, "dispatch-refused", "What happened overnight?")
        self.assertEqual(self.worker.receive(event), "refused")
        self.dispatch_hook = lambda: None
        self.allowed = True
        self.assertEqual(self.worker.confirm_calendar_reply(review, human_confirmed=True), "refused")
        self.assertEqual(len(self.submissions), 1)

    def test_overnight_briefing_reports_missing_coverage_without_inference(self):
        event = MessagesEvent(self.route, "overnight", "Hey Vance, can you tell me what happened overnight?")
        self.assertEqual(self.worker.receive(event), "accepted")
        self.assertEqual(self.worker.receive(event), "duplicate-accepted")
        self.assertEqual(self.prompts, [])
        self.assertEqual(len(self.submissions), 1)
        route, identifier, reply = self.submissions[0]
        self.assertEqual(route, self.route)
        self.assertRegex(identifier, r"^reply:[0-9a-f]{64}$")
        self.assertIn("haven’t checked overnight news, markets, business records or completed work", reply)

    def test_calendar_date_correction_requires_a_current_request_and_retires_its_review(self):
        def receive(identifier, text):
            return self.worker.receive(MessagesEvent(self.route, identifier, text))

        self.assertEqual(receive("orphan", "Tomorrow instead."), "accepted")
        self.assertIn("Ask for Google Calendar first", self.submissions[-1][2])
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(receive("initial", "Show my Google Calendar on 2030-12-31"), "accepted")
        previous = self.worker.pending_calendar_request()
        self.assertEqual(previous["day"], "2030-12-31")
        self.assertEqual(self.submissions[-1][2],
                         "Open VANCE to review Google Calendar for 2030-12-31. Calendar details stay in the local review.")
        review = self.worker.prepare_calendar_reply(previous["token"], "Old review", lambda: True)
        self.assertEqual(receive("invalid", "2030-02-30 instead"), "accepted")
        self.assertEqual(self.worker.pending_calendar_request(), previous)
        with patch("imperium.messages_conversation.date", wraps=date) as local_date:
            local_date.today.return_value = date(2030, 12, 31)
            self.assertEqual(receive("correction", "Tomorrow instead."), "accepted")
            corrected = self.worker.pending_calendar_request()
            self.assertEqual(corrected["day"], "2031-01-01")
            self.assertNotEqual(corrected["token"], previous["token"])
            self.assertIn("2031-01-01", self.submissions[-1][2])
            self.assertEqual(receive("correction", "Tomorrow instead."), "duplicate-accepted")
        self.assertIsNone(self.worker.prepare_calendar_reply(previous["token"], "Old review", lambda: True))
        self.assertEqual(self.worker.confirm_calendar_reply(review, human_confirmed=True), "refused")
        self.assertEqual(self.worker.pending_calendar_request(), corrected)
        self.assertEqual(len(self.submissions), 4)
        self.assertEqual(self.prompts, [])

    def test_invalid_calendar_request_explains_error_without_inference(self):
        initial = MessagesEvent(self.route, "initial", "Show my Google Calendar on 2030-12-31")
        invalid = MessagesEvent(self.route, "invalid", "Show my Google Calendar on 2030-02-30")
        self.assertEqual(self.worker.receive(initial), "accepted")
        pending = self.worker.pending_calendar_request()
        self.assertEqual(self.worker.receive(invalid), "accepted")
        self.assertIn("That date is invalid", self.submissions[-1][2])
        self.assertEqual(self.worker.pending_calendar_request(), pending)
        self.assertEqual(self.worker.receive(invalid), "duplicate-accepted")
        self.assertEqual(len(self.submissions), 2)
        self.assertEqual(self.prompts, [])

    def test_calendar_date_without_a_representable_end_can_be_corrected(self):
        event = MessagesEvent(self.route, "last-date", "Show my Google Calendar on 9999-12-31")
        self.assertEqual(self.worker.receive(event), "accepted")
        self.assertIn("That date is invalid", self.submissions[-1][2])
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        revised = MessagesEvent(self.route, "valid-date", "9999-12-30")
        self.assertEqual(self.worker.receive(revised), "accepted")
        self.assertEqual(self.worker.pending_calendar_request()["day"], "9999-12-30")
        self.assertEqual(self.prompts, [])

    def test_relative_calendar_date_requires_a_representable_end(self):
        for wording, local_day in (("tomorrow", date(9999, 12, 30)),
                                   ("today", date(9999, 12, 31)),
                                   ("tomorrow", date(9999, 12, 31))):
            with self.subTest(wording=wording, local_day=local_day):
                with patch("imperium.messages_conversation.date", wraps=date) as local_date:
                    local_date.today.return_value = local_day
                    request = MessagesEvent(self.route, f"{wording}-{local_day}",
                                            f"Show my Google Calendar {wording}.")
                    self.assertEqual(self.worker.receive(request), "accepted")
                    self.assertIn("That date is invalid", self.submissions[-1][2])
                    self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})

    def test_calendar_can_recover_from_invalid_first_date_without_a_model(self):
        def unavailable():
            raise RuntimeFault("model-not-ready")

        self.complete_hook = unavailable
        invalid = MessagesEvent(self.route, "invalid-first", "Check my Google Calendar for 2030-02-29.")
        self.assertEqual(self.worker.receive(invalid), "accepted")
        self.assertEqual(self.submissions[-1][2], "That date is invalid. Send a valid date in YYYY-MM-DD format.")
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        valid = MessagesEvent(self.route, "valid-next", "2032-02-29.")
        self.assertEqual(self.worker.receive(valid), "accepted")
        self.assertEqual(self.worker.pending_calendar_request()["day"], "2032-02-29")
        self.assertEqual(len(self.submissions), 2)
        self.assertEqual(self.prompts, [])

    def test_calendar_clarification_accepts_a_conversational_correction(self):
        invalid = MessagesEvent(self.route, "bad-date-for-correction", "Show my Google Calendar on 2030-02-30")
        corrected = MessagesEvent(self.route, "date-correction", "2030-03-01 instead.")
        self.assertEqual(self.worker.receive(invalid), "accepted")
        self.assertEqual(self.worker.receive(corrected), "accepted")
        self.assertEqual(self.worker.pending_calendar_request().get("day"), "2030-03-01")
        self.assertIn("2030-03-01", self.submissions[-1][2])
        self.assertEqual(self.prompts, [])

    def test_cancel_calendar_retires_date_clarification(self):
        def receive(identifier, text):
            return self.worker.receive(MessagesEvent(self.route, identifier, text))

        self.assertEqual(receive("invalid-date", "Show my Google Calendar on 2030-02-30"), "accepted")
        self.assertEqual(receive("cancel-date", "Cancel my Google Calendar request."), "accepted")
        self.assertEqual(self.submissions[-1][2], "The pending Calendar request was canceled.")
        self.assertEqual(receive("date", "2030-03-01"), "accepted")
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(len(self.prompts), 1)

    def test_calendar_date_reply_expires_after_an_unrelated_turn(self):
        invalid = MessagesEvent(self.route, "invalid-first", "Check my Google Calendar for 2030-02-29.")
        self.assertEqual(self.worker.receive(invalid), "accepted")
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "other", "Hello")), "accepted")
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "date", "2032-02-29")), "accepted")
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(len(self.prompts), 2)

    def test_calendar_date_prompt_cannot_cross_stop_and_resumption(self):
        def receive(identifier, text):
            return self.worker.receive_from_transport(MessagesEvent(self.route, identifier, text)).disposition

        self.assertEqual(receive("invalid", "Show my Google Calendar on 2030-02-29"), "accepted")
        self.assertEqual(receive("stop", "STOP"), "opted-out")
        self.assertEqual(receive("paused", "2032-02-29"), "refused")
        self.assertEqual(len(self.submissions), 1)
        self.grant = "replacement-grant"
        self.assertTrue(self.worker.resume_after_opt_out(human_confirmed=True))
        self.assertEqual(receive("bare", "2032-02-29"), "accepted")
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(self.submissions[-1][-1], "A local answer")
        self.assertEqual(receive("new", "Show my Google Calendar on 2032-02-29"), "accepted")
        self.assertEqual(self.worker.pending_calendar_request()["day"], "2032-02-29")
        self.assertEqual(len(self.prompts), 1)

    def test_cancel_professor_email_retires_claim_without_pausing_messages(self):
        def receive(identifier, text):
            return self.worker.receive(MessagesEvent(self.route, identifier, text))

        self.assertEqual(receive("calendar", "Show my Google Calendar"), "accepted")
        calendar = self.worker.pending_calendar_request()
        self.assertEqual(receive("professor", "Email my professor."), "accepted")
        review = self.worker.claim_pending_professor_review()
        self.assertTrue(review.source_current())
        self.assertEqual(receive("cancel-professor", "Could you please cancel my professor email request?"), "accepted")
        self.assertIn("was canceled", self.submissions[-1][2])
        self.assertFalse(review.source_current())
        self.assertIsNone(self.worker.claim_pending_professor_review())
        self.assertEqual(self.worker.publish_professor_outcome(review.token, "gmail-accepted"), "refused")
        self.assertEqual(self.worker.pending_calendar_request(), calendar)
        self.assertEqual(self.worker.route_status()["phase"], "enabled")
        self.assertEqual(receive("cancel-professor", "Could you please cancel my professor email request?"), "duplicate-accepted")
        self.assertEqual(receive("new-professor", "Email my professor."), "accepted")
        self.assertEqual(self.worker.claim_pending_professor_review().event.identifier, "new-professor")
        self.assertEqual(len(self.submissions), 4)

    def test_cancel_professor_email_blocks_preparing_status_reply(self):
        from concurrent.futures import ThreadPoolExecutor

        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "professor", "Email my professor.")), "accepted")
        review = self.worker.claim_pending_professor_review()
        entered, release = Event(), Event()
        original = self.worker._submit

        def submit(route, grant, identifier, text, authorize):
            if identifier.startswith("professor-outcome:"):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("synthetic reply did not resume")
            return original(route, grant, identifier, text, authorize)

        self.worker._submit = submit
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcome = pool.submit(self.worker.publish_professor_outcome, review.token, "gmail-accepted")
            try:
                self.assertTrue(entered.wait(3))
                cancel = MessagesEvent(self.route, "cancel-professor", "Cancel my professor email.")
                self.assertEqual(pool.submit(self.worker.receive, cancel).result(timeout=2), "accepted")
                fresh = MessagesEvent(self.route, "replacement", "Email my professor about office hours.")
                self.assertEqual(pool.submit(self.worker.receive, fresh).result(timeout=2), "accepted")
                replacement = self.worker.claim_pending_professor_review()
            finally:
                release.set()
            self.assertEqual(outcome.result(timeout=3), "refused")
        self.assertTrue(replacement.source_current())
        self.assertEqual(replacement.event.identifier, "replacement")
        self.assertEqual(len(self.submissions), 3)
        self.assertTrue(all(not entry[1].startswith("professor-outcome:") for entry in self.submissions))

    def test_calendar_confirmation_does_not_call_adapter_after_pause_in_source_check(self):
        self.assertEqual(self.worker.receive(MessagesEvent(
            self.route, "calendar", "Show my Google Calendar")), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        observer = self.make_worker()
        confirming = False

        def source_current():
            if confirming:
                self.assertTrue(observer.pause_route(human_confirmed=True))
            return True

        review = self.worker.prepare_calendar_reply(token, "Calendar preview", source_current)
        self.assertIsNotNone(review)
        confirming = True
        with patch.object(self.worker, "_submit") as submit:
            self.assertEqual(self.worker.confirm_calendar_reply(review, human_confirmed=True), "refused")
            submit.assert_not_called()
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})

    def test_calendar_dispatch_rechecks_route_after_source_check(self):
        event = MessagesEvent(self.route, "calendar", "Show my Google Calendar")
        self.assertEqual(self.worker.receive(event), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        observer = self.make_worker()
        dispatching = False

        def at_dispatch():
            nonlocal dispatching
            dispatching = True

        def source_current():
            if dispatching:
                self.assertTrue(observer.pause_route(human_confirmed=True))
            return True

        review = self.worker.prepare_calendar_reply(token, "Calendar preview", source_current)
        self.assertIsNotNone(review)
        self.dispatch_hook = at_dispatch
        self.assertEqual(self.worker.confirm_calendar_reply(review, human_confirmed=True), "refused")
        self.assertEqual(len(self.submissions), 1)

    def test_calendar_dispatch_rechecks_request_after_source_check(self):
        event = MessagesEvent(self.route, "calendar", "Show my Google Calendar")
        self.assertEqual(self.worker.receive(event), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        dispatching = False

        def at_dispatch():
            nonlocal dispatching
            dispatching = True
            self.dispatch_hook = lambda: None

        def source_current():
            if dispatching:
                correction = MessagesEvent(self.route, "calendar-correction", "Show my Google Calendar for tomorrow")
                self.assertEqual(self.worker.receive(correction), "accepted")
            return True

        review = self.worker.prepare_calendar_reply(token, "Old Calendar preview", source_current)
        self.assertIsNotNone(review)
        self.dispatch_hook = at_dispatch
        self.assertEqual(self.worker.confirm_calendar_reply(review, human_confirmed=True), "refused")
        self.assertEqual(len(self.submissions), 2)
        self.assertNotEqual(self.worker.pending_calendar_request()["token"], token)

    def test_calendar_review_refuses_if_route_is_paused_during_source_check(self):
        event = MessagesEvent(self.route, "calendar", "Show my Google Calendar")
        self.assertEqual(self.worker.receive(event), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        observer = self.make_worker()

        def source_current():
            self.assertTrue(observer.pause_route(human_confirmed=True))
            return True

        self.assertIsNone(self.worker.prepare_calendar_reply(token, "Calendar preview", source_current))
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(len(self.submissions), 1)

    def test_cancel_calendar_request_retires_only_that_workflow(self):
        def receive(identifier, text):
            return self.worker.receive(MessagesEvent(self.route, identifier, text))

        self.assertEqual(receive("calendar", "Show my Google Calendar"), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        review = self.worker.prepare_calendar_reply(token, "Old review", lambda: True)
        self.assertEqual(receive("professor", "Email my professor."), "accepted")
        self.assertEqual(receive("cancel", "Cancel my Calendar request."), "accepted")
        self.assertIn("was canceled", self.submissions[-1][2])
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(self.worker.confirm_calendar_reply(review, human_confirmed=True), "refused")
        self.assertEqual(self.worker.claim_pending_professor_review().event.identifier, "professor")
        self.assertEqual(self.worker.route_status()["phase"], "enabled")
        self.assertEqual(receive("cancel", "Cancel my Calendar request."), "duplicate-accepted")
        self.assertEqual(len(self.submissions), 3)

    def test_historical_calendar_receipt_is_read_only_and_requires_current_route_grant(self):
        event = MessagesEvent(self.route, "calendar-receipt", "Show my Google Calendar")
        self.assertEqual(self.worker.receive(event), "accepted")
        token = self.worker.pending_calendar_request()["token"]
        review = self.worker.prepare_calendar_reply(token, "Reviewed availability", lambda: True)
        self.assertEqual(self.worker.confirm_calendar_reply(review, human_confirmed=True), "accepted")
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "calendar-new", "Show my Google Calendar")),
                         "accepted")
        new_token = self.worker.pending_calendar_request()["token"]
        receipt = {"submission": "accepted", "delivery": "unconfirmed"}
        unavailable = {"status": "unavailable"}
        replacement_worker = self.make_worker()
        self.assertEqual(replacement_worker.calendar_reply_outcome(token), receipt)
        self.assertEqual(replacement_worker.calendar_reply_outcome(new_token), unavailable)
        lookup = replacement_worker._calendar_reply_receipt

        def change_grant_during_lookup(db, grant, requested):
            result = lookup(db, grant, requested)
            self.grant = "grant-2"
            return result

        with patch.object(replacement_worker, "_calendar_reply_receipt", side_effect=change_grant_during_lookup):
            self.assertEqual(replacement_worker.calendar_reply_outcome(token), unavailable)
        self.assertEqual(replacement_worker.calendar_reply_outcome(token), unavailable)
        self.assertEqual(len(self.submissions), 3)
        self.assertEqual(self.prompts, [])

    def test_addressed_calendar_requests_and_cancel_use_the_exact_review(self):
        def receive(identifier, text):
            return self.worker.receive(MessagesEvent(self.route, identifier, text))

        self.assertEqual(receive("addressed-calendar",
                                 "Hey VANCE, could you check my Google Calendar tomorrow?"), "accepted")
        request = self.worker.pending_calendar_request()
        self.assertEqual(request["status"], "review-available")
        reply = self.worker.prepare_calendar_reply(request["token"], "Reviewed availability", lambda: True)
        self.assertIsNotNone(reply)
        self.assertEqual(receive("addressed-cancel",
                                 "Hey VANCE, could you please cancel my Calendar request?"), "accepted")
        self.assertEqual(self.submissions[-1][2], "The pending Calendar request was canceled.")
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(self.worker.confirm_calendar_reply(reply, human_confirmed=True), "refused")
        self.assertEqual(self.prompts, [])
        self.assertEqual(len(self.submissions), 2)

    def test_polite_calendar_requests_use_deterministic_review(self):
        for sequence, wording in enumerate((
                "Could you show my Google Calendar tomorrow?",
                "Please show tomorrow on my Google Calendar.",
                "Can you please check my Google Calendar tomorrow?",
        )):
            with self.subTest(wording=wording):
                with patch("imperium.messages_conversation.date", wraps=date) as local_date:
                    local_date.today.return_value = date(2030, 12, 2)
                    event = MessagesEvent(self.route, f"polite-{sequence}", wording)
                    self.assertEqual(self.worker.receive(event), "accepted")
                self.assertEqual(self.worker.pending_calendar_request().get("day"), "2030-12-03")
                self.assertIn("2030-12-03", self.submissions[-1][2])
        self.assertEqual(self.prompts, [])

    def test_calendar_accepts_day_first_requests_without_inference(self):
        for word, expected in (("today", "2030-12-31"), ("tomorrow", "2031-01-01")):
            with self.subTest(day=word):
                event = MessagesEvent(self.route, f"day-first-{word}", f"Show {word} on my Google Calendar.")
                with patch("imperium.messages_conversation.date", wraps=date) as local_date:
                    local_date.today.return_value = date(2030, 12, 31)
                    self.assertEqual(self.worker.receive(event), "accepted")
                self.assertEqual(self.worker.pending_calendar_request().get("day"), expected)
                self.assertIn(expected, self.submissions[-1][2])
        self.assertEqual(self.prompts, [])

    def test_relative_calendar_request_resolves_to_a_fixed_local_date(self):
        first = MessagesEvent(self.route, "tomorrow", "What’s on my Google Calendar tomorrow?")
        second = MessagesEvent(self.route, "today", "Check my Google Calendar today.")
        with patch("imperium.messages_conversation.date", wraps=date) as local_date:
            local_date.today.return_value = date(2030, 12, 31)
            self.assertEqual(self.worker.receive(first), "accepted")
            pending = self.worker.pending_calendar_request()
            self.assertEqual(pending["day"], "2031-01-01")
            self.assertIn("2031-01-01", self.submissions[-1][2])
            local_date.today.return_value = date(2031, 1, 2)
            self.assertEqual(self.worker.receive(first), "duplicate-accepted")
            self.assertEqual(self.worker.pending_calendar_request(), pending)
            self.assertEqual(self.worker.receive(second), "accepted")
            self.assertEqual(self.worker.pending_calendar_request()["day"], "2031-01-02")
            self.assertIn("2031-01-02", self.submissions[-1][2])
        self.assertEqual(len(self.submissions), 2)
        self.assertEqual(self.prompts, [])

    def test_same_thread_followup_and_restart_deduplication(self):
        first = MessagesEvent(self.route, "a", "What is twelve?")
        second = MessagesEvent(self.route, "b", "What did I just ask?")
        self.assertEqual(self.worker.receive(first), "accepted")
        self.assertEqual(self.worker.receive(second), "accepted")
        self.assertEqual(self.prompts[1]["history"][0]["content"], first.text)
        self.assertEqual(self.submissions, [
            (self.route, "reply:" + self.worker._digest([self.worker._route_key, "a"]), "A local answer"),
            (self.route, "reply:" + self.worker._digest([self.worker._route_key, "b"]), "A local answer"),
        ])
        restarted = self.make_worker()
        self.assertEqual(restarted.receive(first), "duplicate-accepted")
        self.assertEqual(restarted.receive(MessagesEvent(self.route, "a", "Changed")), "event-conflict")
        self.assertEqual(len(self.prompts), 2)

    def test_wrong_route_and_revoked_consent_have_no_submission(self):
        foreign = MessagesRoute("imperium", "thread-a", "person-b")
        self.assertEqual(self.worker.receive(MessagesEvent(foreign, "a", "Hello")), "refused")
        self.assertEqual(self.prompts, [])
        self.complete_hook = lambda: setattr(self, "allowed", False)
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "a", "Hello")), "refused")
        self.assertEqual(self.submissions, [])
        self.allowed = True
        self.complete_hook = lambda: None
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "b", "Next")), "accepted")
        self.assertEqual(self.prompts[-1]["history"], [])

    def test_uncertain_submission_never_replays(self):
        self.accepted = False
        event = MessagesEvent(self.route, "a", "Hello")
        self.assertEqual(self.worker.receive(event), "outcome-unknown")
        self.assertEqual(self.make_worker().receive(event), "duplicate-outcome-unknown")
        self.assertEqual(len(self.submissions), 1)
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "b", "Next")), "outcome-unknown")
        self.assertEqual(self.prompts[-1]["history"], [])

    def test_replaced_grant_retires_in_flight_answer_and_context(self):
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "a", "First")), "accepted")
        self.complete_hook = lambda: setattr(self, "grant", "grant-2")
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "b", "Old grant")), "refused")
        self.assertEqual(len(self.submissions), 1)
        self.complete_hook = lambda: None
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "c", "New grant")), "accepted")
        self.assertEqual(self.prompts[-1]["history"], [])

    def test_public_database_refused(self):
        self.db.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "must be private"):
            self.make_worker()

    def test_pause_and_stop_discard_pending_professor_wording(self):
        for operation in ("pause", "stop"):
            with self.subTest(operation=operation):
                worker = self.make_worker()
                self.addCleanup(worker.close)
                event = MessagesEvent(self.route, operation, "Email my ACCT professor.")
                self.assertEqual(worker.receive(event), "accepted")
                review = worker.claim_professor_review(self.route, event.identifier)
                self.assertIsNotNone(review)
                if operation == "pause":
                    self.assertTrue(worker.pause_route(human_confirmed=True))
                else:
                    self.assertEqual(worker.receive(MessagesEvent(self.route, "stop-request", "STOP")),
                                     "opted-out")
                self.assertIsNone(worker._professor_review)
                self.assertIsNone(worker._professor_token)
                self.assertFalse(review.source_current())
                self.grant += "-fresh"
                self.assertTrue(worker.resume_after_opt_out(human_confirmed=True))
                self.assertIsNone(worker.claim_pending_professor_review())

    def test_close_retires_pending_professor_review(self):
        event = MessagesEvent(self.route, "professor", "Email my ACCT professor.")
        self.assertEqual(self.worker.receive(event), "accepted")
        review = self.worker.claim_professor_review(self.route, event.identifier)
        self.assertIsNotNone(review)
        self.worker.close()
        self.assertIsNone(self.worker._professor_review)
        self.assertIsNone(self.worker._professor_token)
        self.assertFalse(review.source_current())
        self.assertEqual(self.worker.publish_professor_outcome(review.token, "gmail-accepted"), "refused")
        self.assertEqual(len(self.submissions), 1)

    def test_professor_reply_finishing_during_close_does_not_restore_review(self):
        event = MessagesEvent(self.route, "closing-professor", "Email my ACCT professor.")
        finish = self.worker._finish

        def finish_during_close(*args, **kwargs):
            disposition = finish(*args, **kwargs)
            self.worker.close()
            return disposition

        with patch.object(self.worker, "_finish", side_effect=finish_during_close):
            self.assertEqual(self.worker.receive(event), "accepted")
        self.assertIsNone(self.worker._professor_review)
        self.assertIsNone(self.worker.claim_pending_professor_review())
        self.assertEqual(self.make_worker().receive(event), "duplicate-accepted")
        self.assertEqual(len(self.submissions), 1)

    def test_professor_acknowledgment_does_not_restore_review_after_grant_change(self):
        event = MessagesEvent(self.route, "grant-replaced", "Email my ACCT professor.")
        finish = self.worker._finish

        def finish_during_grant_change(*args, **kwargs):
            disposition = finish(*args, **kwargs)
            self.grant = "grant-2"
            return disposition

        with patch.object(self.worker, "_finish", side_effect=finish_during_grant_change):
            self.assertEqual(self.worker.receive(event), "accepted")
        self.assertIsNone(self.worker._professor_review)
        self.assertIsNone(self.worker.claim_pending_professor_review())
        self.assertEqual(self.make_worker().receive(event), "duplicate-accepted")
        self.assertEqual(len(self.submissions), 1)

    def test_calendar_acknowledgment_does_not_restore_review_after_stop(self):
        event = MessagesEvent(self.route, "calendar-stopped", "Show my Google Calendar tomorrow")
        finish = self.worker._finish
        observer = self.make_worker()
        self.addCleanup(observer.close)

        def finish_during_stop(*args, **kwargs):
            disposition = finish(*args, **kwargs)
            self.assertTrue(observer.pause_route(human_confirmed=True))
            return disposition

        with patch.object(self.worker, "_finish", side_effect=finish_during_stop):
            self.assertEqual(self.worker.receive(event), "accepted")
        self.assertIsNone(self.worker._calendar_request)
        self.assertEqual(self.worker.pending_calendar_request(), {"status": "unavailable"})
        self.assertEqual(len(self.submissions), 1)

    def test_professor_request_preserves_exact_wording_for_one_local_claim(self):
        event = MessagesEvent(self.route, "professor", "Could you email my ACCT professor that I cannot attend?")
        self.assertEqual(self.worker.receive(event), "accepted")
        self.assertEqual(self.prompts, [])
        self.assertIn("separate approval", self.submissions[-1][2])
        foreign = MessagesRoute(self.route.assistant, "other-thread", self.route.participant)
        self.assertIsNone(self.worker.claim_professor_review(foreign, event.identifier))
        review = self.worker.claim_professor_review(self.route, event.identifier)
        self.assertEqual(review.event, event)
        self.assertTrue(review.source_current())
        self.assertIsNone(self.worker.claim_professor_review(self.route, event.identifier))
        self.grant = "grant-2"
        self.assertFalse(review.source_current())
        self.grant = "grant-1"
        self.assertFalse(review.source_current())
        self.assertIsNone(self.make_worker().claim_professor_review(self.route, event.identifier))
        fresh = MessagesEvent(self.route, "new-professor", event.text)
        self.assertEqual(self.worker.receive(fresh), "accepted")
        new_review = self.worker.claim_professor_review(self.route, fresh.identifier)
        self.assertFalse(self.worker.professor_origin_current(review.token))
        self.assertTrue(self.worker.professor_origin_current(new_review.token))

    def test_conversational_professor_draft_requests_preserve_exact_wording(self):
        requests = (
            "Help me draft an email to my ACCT professor that I cannot attend.",
            "I need to email my ACCT professor about office hours.",
            "Please let my ACCT professor know that I cannot attend.",
            "Tell my ACCT professor: Could we meet Tuesday?",
            "Hey VANCE, could you draft an email to my ACCT professor about office hours?",
            "Can you help me write an email to my ACCT professor about office hours?",
        )
        for index, text in enumerate(requests):
            with self.subTest(text=text):
                event = MessagesEvent(self.route, f"draft-{index}", text)
                self.assertEqual(self.worker.receive(event), "accepted")
                review = self.worker.claim_professor_review(self.route, event.identifier)
                self.assertIsNotNone(review)
                self.assertEqual(review.event.text, text)
        self.assertEqual(self.prompts, [])
        for index, text in enumerate(("Tell my professor", "Can I email my professor?",
                                      "Let my professor know")):
            with self.subTest(text=text):
                event = MessagesEvent(self.route, f"ordinary-{index}", text)
                self.assertEqual(self.worker.receive(event), "accepted")
                self.assertIsNone(self.worker.claim_professor_review(self.route, event.identifier))
        self.assertEqual(len(self.prompts), 3)

    def test_stop_during_inference_blocks_dispatch_and_persists_across_restart(self):
        stop = MessagesEvent(self.route, "stop", " STOP ")
        self.complete_hook = lambda: self.assertEqual(self.worker.receive(stop), "opted-out")
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "first", "Hello")), "refused")
        self.assertEqual(self.submissions, [])
        restarted = self.make_worker()
        self.assertEqual(restarted.receive(stop), "duplicate-opted-out")
        self.assertFalse(restarted.resume_after_opt_out(human_confirmed=True))
        self.grant = "grant-2"
        self.assertEqual(restarted.receive(MessagesEvent(self.route, "next", "Hello")), "refused")
        self.assertFalse(restarted.resume_after_opt_out(human_confirmed=False))
        self.assertTrue(restarted.resume_after_opt_out(human_confirmed=True))
        self.assertEqual(restarted.receive(stop), "duplicate-opted-out")
        self.complete_hook = lambda: None
        self.assertEqual(restarted.receive(MessagesEvent(self.route, "new", "Hello")), "accepted")
        self.assertEqual(self.prompts[-1]["history"], [])

    def test_stop_revokes_claim_without_affecting_other_route(self):
        event = MessagesEvent(self.route, "professor", "Email my professor.")
        self.assertEqual(self.worker.receive(event), "accepted")
        review = self.worker.claim_professor_review(self.route, event.identifier)
        other_route = MessagesRoute("imperium", "thread-b", "person-b")
        other = MessagesConversation(self.db, other_route, self.runtime,
                                     verify=lambda event: event, authorized=lambda _: self.grant, submit=self.submit)
        self.assertEqual(other.receive(MessagesEvent(self.route, "stop", "STOP")), "refused")
        self.assertTrue(review.source_current())
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, event.identifier, "STOP")), "event-conflict")
        self.assertTrue(review.source_current())
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "stop", "STOP")), "opted-out")
        self.assertFalse(review.source_current())
        self.assertEqual(self.worker.publish_professor_outcome(review.token, "gmail-accepted"), "refused")
        self.assertEqual(other.receive(MessagesEvent(other_route, "other", "Hello")), "accepted")

    def test_local_pause_blocks_pending_inference_and_persists_for_exact_route(self):
        other = self.make_worker()
        self.assertFalse(other.pause_route(human_confirmed=False))
        self.assertEqual(other.route_status(), {"phase": "enabled"})
        self.complete_hook = lambda: self.assertTrue(other.pause_route(human_confirmed=True))
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "inflight", "Hello")), "refused")
        self.assertEqual(self.submissions, [])
        self.assertEqual(self.make_worker().route_status(), {"phase": "opted-out"})
        self.assertFalse(other.resume_after_opt_out(human_confirmed=True))

    def test_legacy_opt_out_stays_paused_and_can_be_reviewed_with_fresh_grant(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TABLE messages_opt_out")
            db.execute("CREATE TABLE messages_opt_out (route TEXT PRIMARY KEY, grant_digest TEXT)")
            db.execute("INSERT INTO messages_opt_out VALUES (?, ?)", (
                self.worker._route_key, self.worker._digest(self.grant),
            ))
        restarted = self.make_worker()
        self.assertEqual(restarted.route_status(), {"phase": "opted-out"})
        self.grant = "fresh-grant"
        review = restarted.route_status()
        self.assertEqual(review["phase"], "opted-out")
        self.assertTrue(restarted.resume_after_opt_out(human_confirmed=True, resume_ticket=review["resume_ticket"]))
        self.assertEqual(restarted.route_status(), {"phase": "enabled"})

    def test_resume_does_not_clear_pause_when_stop_storage_fails_during_review(self):
        self.assertTrue(self.worker.pause_route(human_confirmed=True))
        self.grant = "fresh-grant"
        ticket = self.worker.route_status()["resume_ticket"]
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TRIGGER fail_stop BEFORE INSERT ON messages_opt_out "
                       "BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END")

        def stop_during_lookup(route):
            with patch.object(self.worker, "_authorized", self.authorized):
                self.assertEqual(self.worker.receive(MessagesEvent(route, "stop", "STOP")),
                                 "receipt-unavailable")
            return self.grant

        first_lookup = True

        def lookup(route):
            nonlocal first_lookup
            if first_lookup:
                first_lookup = False
                return stop_during_lookup(route)
            return self.authorized(route)

        with patch.object(self.worker, "_authorized", side_effect=lookup):
            self.assertFalse(self.worker.resume_after_opt_out(human_confirmed=True, resume_ticket=ticket))
        self.assertEqual(self.make_worker().route_status()["phase"], "opted-out")

    def test_failed_stop_storage_suspends_worker_until_durable_retry(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TRIGGER fail_stop BEFORE INSERT ON messages_opt_out "
                       "BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END")
        stop = MessagesEvent(self.route, "stop", "STOP")
        foreign = MessagesRoute("imperium", "other-thread", "person-a")
        refused = self.worker.receive_from_transport(MessagesEvent(foreign, "stop", "STOP"))
        self.assertEqual((refused.disposition, refused.retry_later), ("refused", False))
        self.assertEqual(self.worker.route_status(), {"phase": "enabled"})
        deferred = self.worker.receive_from_transport(stop)
        self.assertEqual((deferred.disposition, deferred.retry_later), ("receipt-unavailable", True))
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "blocked", "Hello")), "refused")
        self.assertFalse(self.worker.resume_after_opt_out(human_confirmed=True))
        self.assertEqual(self.submissions, [])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TRIGGER fail_stop")
        self.worker.close()
        replacement = self.make_worker()
        self.addCleanup(replacement.close)
        recovered = replacement.receive_from_transport(stop)
        self.assertEqual((recovered.disposition, recovered.retry_later), ("opted-out", False))
        self.assertEqual(replacement.receive_from_transport(stop).disposition, "duplicate-opted-out")
        replacement.close()
        restarted = self.make_worker()
        self.addCleanup(restarted.close)
        self.assertEqual(restarted.receive(MessagesEvent(self.route, "restart", "Hello")), "refused")
        self.assertFalse(restarted.resume_after_opt_out(human_confirmed=True))
        self.grant = "fresh-grant"
        ticket = restarted.route_status()["resume_ticket"]
        self.assertTrue(restarted.resume_after_opt_out(human_confirmed=True, resume_ticket=ticket))
        self.assertEqual(restarted.receive_from_transport(stop).disposition, "duplicate-opted-out")
        self.assertEqual(restarted.route_status(), {"phase": "enabled"})
        self.assertEqual(restarted.receive(MessagesEvent(self.route, "after-resume", "Hello")), "accepted")
        self.assertEqual(len(self.submissions), 1)

    def test_professor_outcome_uses_exact_route_and_never_replays_uncertain_reply(self):
        event = MessagesEvent(self.route, "professor-outcome", "Email my professor.")
        self.assertEqual(self.worker.receive(event), "accepted")
        review = self.worker.claim_professor_review(self.route, event.identifier)
        self.assertEqual(self.worker.publish_professor_outcome("wrong", "gmail-accepted"), "refused")
        self.assertEqual(self.worker.publish_professor_outcome(review.token, "delivered"), "refused")
        self.accepted = False
        self.assertEqual(self.worker.publish_professor_outcome(review.token, "gmail-accepted"), "outcome-unknown")
        self.assertEqual(self.worker.publish_professor_outcome(review.token, "gmail-accepted"), "duplicate")
        self.assertEqual(self.make_worker().publish_professor_outcome(review.token, "gmail-accepted"), "refused")
        self.assertEqual(len(self.submissions), 2)
        route, dispatch, wording = self.submissions[-1]
        self.assertEqual(route, self.route)
        self.assertNotEqual(dispatch, event.identifier)
        self.assertEqual(wording, "Gmail accepted the approved email. Delivery has not been confirmed.")

    def test_new_professor_request_retires_prior_claim_even_if_reply_is_uncertain(self):
        first = MessagesEvent(self.route, "first", "Draft an email to my professor.")
        self.assertEqual(self.worker.receive(first), "accepted")
        claimed = self.worker.claim_professor_review(self.route, first.identifier)
        self.accepted = False
        second = MessagesEvent(self.route, "second", "Write my instructor an email about class.")
        self.assertEqual(self.worker.receive(second), "outcome-unknown")
        self.assertFalse(claimed.source_current())
        self.assertIsNone(self.worker.claim_professor_review(self.route, second.identifier))
        self.assertEqual(self.worker.receive(second), "duplicate-outcome-unknown")
        self.assertEqual(len(self.submissions), 2)

    def test_authorization_error_retires_generated_but_unsent_context(self):
        self.complete_hook = lambda: setattr(self, "authorization_error", True)
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "a", "Unsent")), "refused")
        self.assertEqual(self.submissions, [])
        self.authorization_error = False
        self.complete_hook = lambda: None
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "b", "Next")), "accepted")
        self.assertEqual(self.prompts[-1]["history"], [])

    def test_legacy_receipt_is_ambiguous_after_migration(self):
        self.db.unlink()
        self.db.touch(mode=0o600)
        event = MessagesEvent(self.route, "old", "Previously processed")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE messages_receipts (route TEXT NOT NULL, event TEXT NOT NULL, "
                       "body TEXT NOT NULL, PRIMARY KEY (route, event))")
            db.execute("INSERT INTO messages_receipts VALUES (?, ?, ?)", (
                self.worker._route_key, event.identifier, self.worker._digest(event.text),
            ))
        self.assertEqual(self.make_worker().receive(event), "duplicate-outcome-unknown")
        self.assertEqual(self.submissions, [])

    def test_second_worker_cannot_repeat_an_in_flight_submission(self):
        observer = self.make_worker()
        event = MessagesEvent(self.route, "a", "Hello")
        self.complete_hook = lambda: self.assertEqual(
            observer.receive(event), "duplicate-outcome-unknown",
        )
        self.assertEqual(self.worker.receive(event), "accepted")
        self.assertEqual(observer.receive(event), "duplicate-accepted")
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(len(self.submissions), 1)

    def test_receipt_write_failure_keeps_submission_ambiguous(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TRIGGER fail_update BEFORE UPDATE ON messages_receipts "
                       "BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END")
        event = MessagesEvent(self.route, "a", "Hello")
        self.assertEqual(self.worker.receive(event), "outcome-unknown")
        self.assertEqual(self.make_worker().receive(event), "duplicate-outcome-unknown")
        self.assertEqual(len(self.submissions), 1)

    def test_failed_reservation_never_starts_inference(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON messages_receipts "
                       "BEGIN SELECT RAISE(ABORT, 'synthetic reservation failure'); END")
        legacy = self.worker.receive_from_transport(MessagesEvent(self.route, "a", "Hello"))
        self.assertEqual((legacy.disposition, legacy.retry_later), ("receipt-unavailable", False))
        event = MessagesEvent(self.route, "a", "Hello", grant=self.grant)
        failed = self.worker.receive_from_transport(event)
        self.assertEqual((failed.disposition, failed.retry_later), ("receipt-unavailable", True))
        self.assertEqual(self.prompts, [])
        self.assertEqual(self.submissions, [])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TRIGGER fail_insert")
        retry = self.worker.receive_from_transport(event)
        self.assertEqual((retry.disposition, retry.retry_later), ("accepted", False))
        self.assertEqual(self.make_worker().receive_from_transport(event).disposition, "duplicate-accepted")
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(len(self.submissions), 1)

    def test_delayed_stop_from_retired_grant_cannot_pause_resumed_route(self):
        stale = MessagesEvent(self.route, "delayed-stop", "STOP", grant=self.grant)
        self.assertTrue(self.worker.pause_route(human_confirmed=True))
        self.grant = "fresh-grant"
        self.assertTrue(self.worker.resume_after_opt_out(human_confirmed=True))
        result = self.worker.receive_from_transport(stale)
        self.assertEqual((result.disposition, result.retry_later), ("refused", False))
        self.assertEqual(self.worker.route_status(), {"phase": "enabled"})
        current = MessagesEvent(self.route, "fresh-stop", "STOP", grant=self.grant)
        self.assertEqual(self.worker.receive(current), "opted-out")
        self.assertEqual(self.submissions, [])

    def test_stop_rechecks_grant_after_acquiring_write_transaction(self):
        stop = MessagesEvent(self.route, "blocked-stop", "STOP", grant=self.grant)
        connect = sqlite3.connect

        def connect_with_grant_change(*args, **kwargs):
            db = connect(*args, **kwargs)

            def on_write(sql):
                if sql == "BEGIN IMMEDIATE":
                    self.grant = "fresh-grant"

            db.set_trace_callback(on_write)
            return db

        with patch.object(sqlite3, "connect", side_effect=connect_with_grant_change):
            result = self.worker.receive_from_transport(stop)
        self.assertEqual((result.disposition, result.retry_later), ("refused", False))
        self.assertEqual(self.worker.route_status(), {"phase": "enabled"})
        with closing(connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages_receipts").fetchone(), (0,))

    def test_grant_change_at_admission_preserves_newer_deferred_request(self):
        old_grant = self.grant
        newer = MessagesEvent(self.route, "newer", "Newer request", grant="fresh-grant")
        stale = MessagesEvent(self.route, "stale", "Old request", grant=old_grant)
        peer = self.make_worker()
        self.addCleanup(peer.close)
        connect = sqlite3.connect

        def defer():
            raise RuntimeFault("model-busy")

        observed = []

        def connect_at_admission(*args, **kwargs):
            db = connect(*args, **kwargs)

            def before_write(sql):
                if not observed and (sql == "BEGIN IMMEDIATE" or sql.startswith("INSERT OR IGNORE")):
                    observed.append(True)
                    self.grant = "fresh-grant"
                    self.complete_hook = defer
                    observed.append(peer.receive(newer))

            db.set_trace_callback(before_write)
            return db

        with patch.object(sqlite3, "connect", side_effect=connect_at_admission):
            self.assertEqual(self.worker.receive(stale), "refused")
        self.assertEqual(observed, [True, "model-retry"])
        with closing(connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT event, disposition FROM messages_receipts").fetchall(),
                             [("newer", "model-retry")])
        self.complete_hook = lambda: None
        self.assertEqual(peer.receive(newer), "accepted")
        self.assertEqual(len(self.submissions), 1)

    def test_native_pause_at_admission_refuses_request_across_resume(self):
        queued = MessagesEvent(self.route, "queued-at-pause", "Hello", grant=self.grant)
        peer = self.make_worker()
        self.addCleanup(peer.close)
        connect = sqlite3.connect
        pauses = []

        def connect_at_admission(*args, **kwargs):
            db = connect(*args, **kwargs)

            def before_write(sql):
                if not pauses and sql == "BEGIN IMMEDIATE":
                    pauses.append(None)
                    pauses[0] = peer.pause_route(human_confirmed=True)

            db.set_trace_callback(before_write)
            return db

        with patch.object(sqlite3, "connect", side_effect=connect_at_admission):
            self.assertEqual(self.worker.receive(queued), "refused")
        self.assertEqual(pauses, [True])
        self.assertEqual(self.worker.route_status(), {"phase": "opted-out"})
        self.assertEqual(self.prompts, [])
        self.assertEqual(self.submissions, [])
        with closing(connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages_receipts").fetchone(), (0,))
        self.assertFalse(peer.resume_after_opt_out(human_confirmed=True))
        self.grant = "fresh-grant"
        ticket = peer.route_status()["resume_ticket"]
        self.assertTrue(peer.resume_after_opt_out(human_confirmed=True, resume_ticket=ticket))
        self.assertEqual(self.worker.receive(queued), "refused")
        fresh = MessagesEvent(self.route, "fresh-after-pause", "Hello", grant=self.grant)
        self.assertEqual(self.worker.receive(fresh), "accepted")
        self.assertEqual(len(self.submissions), 1)

    def test_pause_at_deferral_write_refuses_retry(self):
        event = MessagesEvent(self.route, "deferral-at-pause", "Hello", grant=self.grant)
        peer = self.make_worker()
        self.addCleanup(peer.close)
        connect = sqlite3.connect
        pauses = []
        model_called = False

        def defer():
            nonlocal model_called
            model_called = True
            raise RuntimeFault("model-busy")

        def connect_at_finish(*args, **kwargs):
            db = connect(*args, **kwargs)

            def before_write(sql):
                if model_called and not pauses and sql == "BEGIN IMMEDIATE":
                    pauses.append(None)
                    pauses[0] = peer.pause_route(human_confirmed=True)

            db.set_trace_callback(before_write)
            return db

        self.complete_hook = defer
        with patch.object(sqlite3, "connect", side_effect=connect_at_finish):
            result = self.worker.receive_from_transport(event)
        self.assertEqual(pauses, [True])
        self.assertEqual((result.disposition, result.retry_later), ("refused", False))
        self.assertEqual(self.submissions, [])
        with closing(connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT disposition, retry_grant FROM messages_receipts").fetchone(),
                             ("refused", None))

    def test_stop_blocks_redelivery_of_unreserved_request_after_restart(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TRIGGER fail_ordinary BEFORE INSERT ON messages_receipts "
                       "WHEN NEW.disposition = 'outcome-unknown' "
                       "BEGIN SELECT RAISE(ABORT, 'synthetic reservation failure'); END")
        ordinary = MessagesEvent(self.route, "ordinary-before-stop", "Hello", grant=self.grant)
        stop = MessagesEvent(self.route, "stop-during-retry", "STOP")
        deferred = self.worker.receive_from_transport(ordinary)
        self.assertEqual((deferred.disposition, deferred.retry_later), ("receipt-unavailable", True))
        stopped = self.worker.receive_from_transport(stop)
        self.assertEqual((stopped.disposition, stopped.retry_later), ("opted-out", False))
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TRIGGER fail_ordinary")

        self.worker.close()
        replacement = self.make_worker()
        self.addCleanup(replacement.close)
        refused = replacement.receive_from_transport(ordinary)
        self.assertEqual((refused.disposition, refused.retry_later), ("refused", False))
        self.assertEqual(replacement.receive_from_transport(stop).disposition, "duplicate-opted-out")
        self.grant = "fresh-after-stop"
        ticket = replacement.route_status()["resume_ticket"]
        self.assertTrue(replacement.resume_after_opt_out(human_confirmed=True, resume_ticket=ticket))
        refused = replacement.receive_from_transport(ordinary)
        self.assertEqual((refused.disposition, refused.retry_later), ("refused", False))
        self.assertEqual(self.prompts, [])
        self.assertEqual(self.submissions, [])
        fresh = MessagesEvent(self.route, "ordinary-after-resume", "Hello", grant=self.grant)
        self.assertEqual(replacement.receive_from_transport(fresh).disposition, "accepted")
        self.assertEqual(len(self.submissions), 1)

    def test_failed_inference_sends_one_fixed_recovery_notice(self):
        def fail():
            raise RuntimeError("synthetic model failure")

        self.complete_hook = fail
        event = MessagesEvent(self.route, "a", "Private request wording")
        self.assertEqual(self.worker.receive(event), "accepted")
        self.assertEqual(self.make_worker().receive(event), "duplicate-accepted")
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(len(self.submissions), 1)
        self.assertEqual(self.submissions[0][-1],
                         "My local assistant could not answer. Send your request again to try a new turn.")
        self.complete_hook = None
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "b", event.text)), "accepted")
        self.assertEqual(len(self.submissions), 2)

    def test_failed_inference_notice_cannot_cross_grant_change_at_dispatch(self):
        def fail():
            raise RuntimeError("synthetic model failure")

        self.complete_hook = fail
        self.dispatch_hook = lambda: setattr(self, "grant", "replacement-grant")
        event = MessagesEvent(self.route, "failed", "Hello")
        self.assertEqual(self.worker.receive(event), "refused")
        self.assertEqual(self.make_worker().receive(event), "duplicate-refused")
        self.assertEqual(self.submissions, [])
        self.assertEqual(len(self.prompts), 1)

        self.dispatch_hook = lambda: None
        calendar = MessagesEvent(self.route, "calendar", "Show my Google Calendar")
        self.assertEqual(self.worker.receive(calendar), "accepted")
        self.assertEqual(self.worker.pending_calendar_request()["status"], "review-available")
        self.assertIn("review this Google Calendar read", self.submissions[0][-1])
        self.assertEqual(len(self.submissions), 1)
        self.assertEqual(len(self.prompts), 1)

    def test_distinct_routes_and_desktop_keep_separate_context(self):
        other_route = MessagesRoute("imperium", "thread-b", "person-b")
        other_submissions = []

        def submit(route, grant, event, reply, authorize):
            if not authorize():
                return False
            other_submissions.append((route, event))
            return True

        other = MessagesConversation(
            self.db, other_route, self.runtime, verify=lambda event: event, authorized=lambda _: self.grant,
            submit=submit,
        )
        desktop = Companion(self.runtime)
        desktop.answer("Desktop only")
        self.assertEqual(self.worker.receive(MessagesEvent(self.route, "same", "First thread")), "accepted")
        self.assertEqual(other.receive(MessagesEvent(other_route, "same", "Second thread")), "accepted")
        self.assertEqual(self.prompts[1]["history"], [])
        self.assertEqual(self.prompts[2]["history"], [])
        self.assertEqual(len(other_submissions), 1)
        self.assertEqual(other_submissions[0][0], other_route)
        self.assertNotEqual(other_submissions[0][1], self.submissions[-1][1])
        desktop.answer("Desktop follow-up")
        self.assertEqual(self.prompts[-1]["history"][0]["content"], "Desktop only")

    def test_stop_after_reply_preparation_refuses_dispatch_and_replay(self):
        observer = self.make_worker()
        self.dispatch_hook = lambda: self.assertTrue(observer.pause_route(human_confirmed=True))
        event = MessagesEvent(self.route, "prepared", "Hello")
        self.assertEqual(self.worker.receive(event), "refused")
        self.assertEqual(self.submissions, [])
        self.grant = "fresh-grant"
        self.assertTrue(observer.resume_after_opt_out(human_confirmed=True))
        self.assertEqual(self.worker.receive(event), "duplicate-refused")
        self.assertEqual(self.submissions, [])

    def test_outbound_adapter_requires_exact_imessage_endpoint_before_authorizing(self):
        from dataclasses import replace
        from unittest.mock import Mock
        from imperium.messages_conversation import MessagesOutboundRoute, messages_outbound_submitter

        send = Mock(return_value=None)
        authorize = Mock(return_value=True)
        endpoint = MessagesOutboundRoute(self.route, "iMessage", True, False, send)
        prepare = Mock()
        submit = messages_outbound_submitter(self.route, prepare)
        foreign = MessagesRoute(self.route.assistant, "other-thread", self.route.participant)
        for candidate in (None, replace(endpoint, route=foreign), replace(endpoint, transport="SMS"),
                          replace(endpoint, one_to_one=False), replace(endpoint, allows_fallback=True)):
            with self.subTest(endpoint=candidate):
                prepare.return_value = candidate
                self.assertIs(submit(self.route, self.grant, "id", "reply", authorize), False)
        authorize.assert_not_called()
        send.assert_not_called()
        prepare.reset_mock()
        for grant, identifier, reply, check in (
                ("bad grant", "id", "reply", authorize),
                (self.grant, "x" * 161, "reply", authorize),
                (self.grant, "id", " ", authorize),
                (self.grant, "id", chr(0xD800), authorize),
                (self.grant, "id", "é" * 1025, authorize),
                (self.grant, "id", "reply", None)):
            with self.subTest(grant=grant, identifier=identifier, reply_length=len(reply)):
                self.assertIs(submit(self.route, grant, identifier, reply, check), False)
        prepare.assert_not_called()
        authorize.assert_not_called()
        prepare.return_value = endpoint
        authorize.return_value = False
        self.assertIs(submit(self.route, self.grant, "id", "reply", authorize), False)
        send.assert_not_called()
        authorize.return_value = True
        reply = "é" * 1024
        self.assertIsNone(submit(self.route, self.grant, "id", reply, authorize))
        send.assert_called_once_with("id", reply)

    def test_outbound_adapter_delivers_exact_reply_boundary_once_through_worker(self):
        from unittest.mock import Mock
        from imperium.messages_conversation import MessagesOutboundRoute, messages_outbound_submitter

        reply = "é" * 1024
        runtime = SimpleNamespace(complete=lambda _: SimpleNamespace(
            content=json.dumps({"reply": reply}), elapsed_seconds=0.01))
        send = Mock(return_value=True)
        endpoint = MessagesOutboundRoute(self.route, "iMessage", True, False, send)
        prepare = Mock(return_value=endpoint)
        worker = MessagesConversation(
            self.db, self.route, runtime, verify=lambda event: event, authorized=self.authorized,
            submit=messages_outbound_submitter(self.route, prepare),
        )
        self.addCleanup(worker.close)
        event = MessagesEvent(self.route, "reply-boundary", "Hello", self.grant)

        self.assertEqual(worker.receive(event), "accepted")
        self.assertEqual(worker.receive(event), "duplicate-accepted")
        prepare.assert_called_once_with(self.route, self.grant)
        self.assertEqual(send.call_count, 1)
        dispatch_id, payload = send.call_args.args
        self.assertTrue(dispatch_id)
        self.assertEqual(payload, reply)

    def test_transport_cannot_claim_acceptance_without_using_dispatch_check(self):
        callbacks = []

        def submit(route, grant, event, text, authorize):
            callbacks.append(authorize)
            return True

        worker = MessagesConversation(self.db, self.route, self.runtime,
                                      verify=lambda event: event, authorized=self.authorized, submit=submit)
        event = MessagesEvent(self.route, "unfenced", "Hello")
        self.assertEqual(worker.receive(event), "outcome-unknown")
        self.assertFalse(callbacks[0]())
        self.assertEqual(worker.receive(event), "duplicate-outcome-unknown")

    def test_dispatch_authorization_is_consumed_once(self):
        checks = []

        def submit(route, grant, event, text, authorize):
            checks.extend((authorize(), authorize()))
            return checks[0]

        worker = MessagesConversation(self.db, self.route, self.runtime,
                                      verify=lambda event: event, authorized=self.authorized, submit=submit)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "one-use", "Hello")), "accepted")
        self.assertEqual(checks, [True, False])

    def test_transport_deduplication_distinguishes_reply_and_outcome_ids(self):
        submitted = {}

        def submit(route, grant, dispatch_id, reply, authorize):
            if not authorize() or dispatch_id in submitted:
                return False
            submitted[dispatch_id] = (route, reply)
            return True

        worker = MessagesConversation(self.db, self.route, self.runtime,
                                      verify=lambda event: event, authorized=self.authorized, submit=submit)
        event = MessagesEvent(self.route, "professor", "Email my professor.")
        self.assertEqual(worker.receive(event), "accepted")
        review = worker.claim_professor_review(self.route, event.identifier)
        self.assertIsNotNone(review)
        collision = "professor-outcome:" + worker._digest([worker._route_key, event.identifier])
        ordinary = MessagesEvent(self.route, collision, "What did I ask?")
        self.assertEqual(worker.receive(ordinary), "accepted")
        self.assertEqual(worker.publish_professor_outcome(review.token, "gmail-accepted"), "accepted")
        self.assertEqual(worker.publish_professor_outcome(review.token, "gmail-accepted"), "duplicate")
        self.assertEqual(worker.receive(ordinary), "duplicate-accepted")
        self.assertEqual(len(submitted), 3)
        self.assertEqual(submitted[collision], (
            self.route, "Gmail accepted the approved email. Delivery has not been confirmed.",
        ))

    def test_delivery_reconciles_before_submission_returns_and_survives_restart(self):
        receipts = {}
        observations = []

        def submit(route, grant, dispatch, reply, authorize):
            receipts["callback"] = MessagesDelivery(route, dispatch, "delivered", transport="iMessage")
            observations.append(worker.reconcile_delivery("callback"))
            if not authorize():
                return False
            observations.append(worker.reconcile_delivery("callback"))
            return None

        def new_worker():
            return MessagesConversation(self.db, self.route, self.runtime,
                                        verify=lambda event: event, authorized=self.authorized, submit=submit,
                                        verify_delivery=receipts.get)

        worker = new_worker()
        event = MessagesEvent(self.route, "early-delivery", "Hello")
        self.assertEqual(worker.receive(event), "outcome-unknown")
        self.assertEqual(observations, ["refused", "delivered"])
        restarted = new_worker()
        self.assertEqual(restarted.reconcile_delivery("callback"), "duplicate-delivered")
        self.assertEqual(restarted.route_status()["latest_reply"],
                         {"submission": "outcome-unknown", "delivery": "delivered"})
        self.assertEqual(restarted.receive(event), "duplicate-outcome-unknown")
        valid = receipts["callback"]
        receipts["callback"] = MessagesDelivery(self.route, valid.dispatch_id, "undelivered", transport="iMessage")
        self.assertEqual(restarted.reconcile_delivery("callback"), "delivery-conflict")
        receipts["callback"] = MessagesDelivery(
            MessagesRoute(self.route.assistant, self.route.conversation, "other-participant"),
            valid.dispatch_id, "delivered", transport="iMessage",
        )
        self.assertEqual(restarted.reconcile_delivery("callback"), "refused")
        self.assertEqual(restarted.reconcile_delivery("unverified"), "refused")

    def test_closed_worker_cannot_pause_replacement_route(self):
        self.worker.close()
        replacement = self.make_worker()
        self.addCleanup(replacement.close)
        self.assertFalse(self.worker.pause_route(human_confirmed=True))
        self.assertEqual(replacement.route_status(), {"phase": "enabled"})
        self.assertTrue(replacement.pause_route(human_confirmed=True))
        self.assertEqual(self.worker.route_status(), {"phase": "unavailable"})
        self.assertEqual(replacement.route_status()["phase"], "opted-out")

    def test_stop_refuses_if_worker_closes_during_grant_lookup(self):
        def close_during_lookup(route):
            worker.close()
            return self.authorized(route)

        worker = MessagesConversation(self.db, self.route, self.runtime,
                                      verify=lambda event: event, authorized=close_during_lookup,
                                      submit=self.submit)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "stop", "STOP")), "refused")
        self.assertEqual(self.worker.route_status(), {"phase": "enabled"})

    def test_closed_worker_leaves_delivery_reconciliation_to_replacement(self):
        receipts = {}
        options = dict(verify=lambda event: event, authorized=self.authorized,
                       submit=self.submit, verify_delivery=receipts.get)
        worker = MessagesConversation(self.db, self.route, self.runtime, **options)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "pending", "Hello")), "accepted")
        receipts["late"] = MessagesDelivery(self.route, self.submissions[0][1], "delivered", transport="iMessage")
        worker.close()
        self.assertEqual(worker.reconcile_delivery("late"), "refused")

        replacement = MessagesConversation(self.db, self.route, self.runtime, **options)
        self.addCleanup(replacement.close)
        self.assertEqual(replacement.route_status()["latest_reply"]["delivery"], "unconfirmed")
        self.assertEqual(replacement.reconcile_delivery("late"), "delivered")
        self.assertEqual(len(self.submissions), 1)

    def test_close_during_delivery_lookup_leaves_receipt_for_replacement_worker(self):
        receipts = {}
        options = dict(verify=lambda event: event, authorized=self.authorized,
                       submit=self.submit, verify_delivery=receipts.get)
        worker = MessagesConversation(self.db, self.route, self.runtime, **options)
        self.addCleanup(worker.close)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "before-close", "Hello")), "accepted")
        receipts["delivery"] = MessagesDelivery(self.route, self.submissions[0][1], "delivered", transport="iMessage")
        connect = sqlite3.connect

        def connect_and_close_during_lookup(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_trace_callback(lambda sql: worker.close() if sql.startswith("SELECT outcome, outcome_transport ") else None)
            return db

        with patch.object(sqlite3, "connect", side_effect=connect_and_close_during_lookup):
            self.assertEqual(worker.reconcile_delivery("delivery"), "refused")
        replacement = MessagesConversation(self.db, self.route, self.runtime, **options)
        self.addCleanup(replacement.close)
        self.assertEqual(replacement.route_status()["latest_reply"]["delivery"], "unconfirmed")
        self.assertEqual(replacement.reconcile_delivery("delivery"), "delivered")
        self.assertEqual(len(self.submissions), 1)

    def test_transport_acceptance_is_separate_from_a_delivery_receipt(self):
        receipts = {}
        worker = MessagesConversation(self.db, self.route, self.runtime,
                                      verify=lambda event: event, authorized=self.authorized, submit=self.submit,
                                      verify_delivery=receipts.get)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "accepted", "Hello")), "accepted")
        self.assertEqual(worker.route_status()["latest_reply"],
                         {"submission": "accepted", "delivery": "unconfirmed"})
        dispatch = self.submissions[0][1]
        foreign = MessagesRoute(self.route.assistant, "other-thread", self.route.participant)
        for result in (MessagesDelivery(self.route, dispatch, "delivered"),
                       MessagesDelivery(self.route, dispatch, "delivered", transport="SMS"),
                       MessagesDelivery(foreign, dispatch, "delivered", transport="iMessage")):
            receipts["rejected"] = result
            self.assertEqual(worker.reconcile_delivery("rejected"), "refused")
            self.assertEqual(worker.route_status()["latest_reply"]["delivery"], "unconfirmed")
        receipts["failed"] = MessagesDelivery(self.route, dispatch, "undelivered", transport="iMessage")
        self.assertEqual(worker.reconcile_delivery("failed"), "undelivered")
        self.assertEqual(worker.reconcile_delivery("failed"), "duplicate-undelivered")
        self.assertEqual(worker.route_status()["latest_reply"],
                         {"submission": "accepted", "delivery": "undelivered"})
        self.allowed = False
        self.assertEqual(worker.route_status(), {"phase": "unavailable"})
        self.assertEqual(len(self.submissions), 1)

    def test_legacy_reply_outcome_requires_new_transport_proof_after_restart(self):
        receipts = {}
        options = dict(verify=lambda event: event, authorized=self.authorized, submit=self.submit,
                       verify_delivery=receipts.get)
        worker = MessagesConversation(self.db, self.route, self.runtime, **options)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "legacy", "Hello")), "accepted")
        dispatch = self.submissions[0][1]
        worker.close()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("ALTER TABLE messages_delivery DROP COLUMN outcome_transport")
            db.execute("UPDATE messages_delivery SET outcome = 'undelivered'")

        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        ready = Barrier(3)

        def reopen():
            ready.wait(timeout=5)
            return MessagesConversation(self.db, self.route, self.runtime, **options)

        with ThreadPoolExecutor(max_workers=3) as pool:
            workers = [pool.submit(reopen) for _ in range(3)]
            resumed, *peers = [future.result(timeout=10) for future in workers]
        for reopened in (resumed, *peers):
            self.addCleanup(reopened.close)
        self.assertEqual(resumed.route_status()["latest_reply"],
                         {"submission": "accepted", "delivery": "unconfirmed"})
        receipts["delivery"] = MessagesDelivery(self.route, dispatch, "delivered", transport="iMessage")
        self.assertEqual(resumed.reconcile_delivery("delivery"), "delivered")
        for peer in peers:
            self.assertEqual(peer.reconcile_delivery("delivery"), "duplicate-delivered")
            self.assertEqual(peer.route_status()["latest_reply"]["delivery"], "delivered")
        self.assertEqual(resumed.route_status()["latest_reply"]["delivery"], "delivered")
        self.assertEqual(len(self.submissions), 1)

    def test_resumed_grant_only_sees_its_own_reply_diagnostics(self):
        receipts = {}
        worker = MessagesConversation(self.db, self.route, self.runtime,
                                      verify=lambda event: event, authorized=self.authorized, submit=self.submit,
                                      verify_delivery=receipts.get)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "old-grant", "Hello")), "accepted")
        old_dispatch = self.submissions[-1][1]
        self.assertTrue(worker.pause_route(human_confirmed=True))
        self.grant = "replacement-grant"
        self.assertTrue(worker.resume_after_opt_out(human_confirmed=True))
        self.assertEqual(worker.route_status(), {"phase": "enabled"})
        receipts["late"] = MessagesDelivery(self.route, old_dispatch, "delivered", transport="iMessage")
        self.assertEqual(worker.reconcile_delivery("late"), "delivered")
        self.assertEqual(worker.route_status(), {"phase": "enabled"})
        self.assertEqual(worker.receive(MessagesEvent(self.route, "new-grant", "Hi")), "accepted")
        self.assertEqual(worker.route_status()["latest_reply"],
                         {"submission": "accepted", "delivery": "unconfirmed"})

    def test_status_withholds_snapshot_when_stop_arrives_during_lookup(self):
        worker = MessagesConversation(self.db, self.route, self.runtime,
                                      verify=lambda event: event, authorized=self.authorized,
                                      submit=self.submit, verify_delivery={}.get)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "before-stop", "Hello")), "accepted")
        lookup = worker._calendar_reply_receipt
        observer = self.make_worker()

        def stop_during_lookup(db, grant):
            self.assertEqual(observer.receive(MessagesEvent(self.route, "stop", "STOP")), "opted-out")
            return lookup(db, grant)

        with patch.object(worker, "_calendar_reply_receipt", side_effect=stop_during_lookup):
            self.assertEqual(worker.route_status(), {"phase": "unavailable"})
        self.assertEqual(worker.route_status(), {
            "phase": "opted-out",
            "latest_reply": {"submission": "accepted", "delivery": "unconfirmed"},
        })
        self.assertEqual(len(self.submissions), 1)

    def test_status_withholds_snapshot_when_final_grant_check_pauses_route(self):
        observer = self.make_worker()
        calls = 0

        def authorize(route):
            nonlocal calls
            calls += 1
            if calls == 2:
                self.assertTrue(observer.pause_route(human_confirmed=True))
            return self.authorized(route)

        with patch.object(self.worker, "_authorized", side_effect=authorize):
            self.assertEqual(self.worker.route_status(), {"phase": "unavailable"})
        self.assertEqual(self.worker.route_status(), {"phase": "opted-out"})

    def test_closed_worker_refuses_grant_after_opt_out_lookup(self):
        class Lookup:
            def execute(inner_self, query, parameters):
                return inner_self

            def fetchone(inner_self):
                self.worker.close()
                return None

            def close(inner_self):
                pass

        with patch("imperium.messages_conversation.sqlite3.connect", return_value=Lookup()):
            self.assertIsNone(self.worker._current_grant())

    def test_status_hides_reply_when_grant_changes_during_lookup(self):
        worker = MessagesConversation(self.db, self.route, self.runtime,
                                      verify=lambda event: event, authorized=self.authorized,
                                      submit=self.submit, verify_delivery={}.get)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "old", "Hello")), "accepted")
        self.assertIn("latest_reply", worker.route_status())
        lookup = worker._calendar_reply_receipt

        def change_grant(db, grant):
            self.grant = "replacement-grant"
            return lookup(db, grant)

        with patch.object(worker, "_calendar_reply_receipt", side_effect=change_grant):
            self.assertNotIn("latest_reply", worker.route_status())
        self.assertEqual(worker.route_status(), {"phase": "enabled"})

    def test_configured_verifier_gates_replies_and_stop(self):
        verified = {
            "foreign": MessagesEvent(MessagesRoute("imperium", "thread-a", "other"), "f", "Hello"),
            "proof": MessagesEvent(self.route, "admitted", "Hello"),
        }
        worker = MessagesConversation(self.db, self.route, self.runtime, verify=verified.get,
                                      authorized=self.authorized, submit=self.submit)
        self.assertEqual(worker.receive(MessagesEvent(self.route, "raw-stop", "STOP")), "refused")
        self.assertEqual(worker.receive("foreign"), "refused")
        self.assertEqual(worker.receive([]), "refused")
        self.assertEqual(worker.route_status(), {"phase": "enabled"})
        self.assertEqual(self.prompts, [])
        self.assertEqual(self.submissions, [])
        self.assertEqual(worker.receive("proof"), "accepted")
        self.assertEqual(worker.receive("proof"), "duplicate-accepted")
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(len(self.submissions), 1)

    def test_shutdown_during_dispatch_refuses_reply_without_persisting_pause(self):
        self.dispatch_hook = self.worker.close
        event = MessagesEvent(self.route, "shutdown", "Hello")
        self.assertEqual(self.worker.receive(event), "refused")
        self.assertEqual(self.submissions, [])
        self.assertEqual(self.worker.route_status(), {"phase": "unavailable"})
        restarted = self.make_worker()
        self.assertEqual(restarted.route_status(), {"phase": "enabled"})
        self.assertEqual(restarted.receive(event), "duplicate-refused")

    def test_replacement_routes_isolate_retries_and_delivery_diagnostics(self):
        other_route = MessagesRoute("imperium", "thread-b", "person-b")
        receipts = {}

        def make_route_worker(route):
            worker = MessagesConversation(
                self.db, route, self.runtime, verify=lambda event: event,
                authorized=lambda _: self.grant, submit=self.submit, verify_delivery=receipts.get,
            )
            self.addCleanup(worker.close)
            return worker

        def not_ready():
            raise RuntimeFault("model-not-ready")

        first = make_route_worker(self.route)
        first_event = MessagesEvent(self.route, "same-id", "First route", grant=self.grant)
        self.complete_hook = not_ready
        self.assertTrue(first.receive_from_transport(first_event).retry_later)
        first.close()
        self.complete_hook = lambda: None

        other = make_route_worker(other_route)
        self.assertEqual(other.receive_from_transport(first_event).disposition, "refused")
        self.assertEqual(other.route_status(), {"phase": "enabled"})
        other_event = MessagesEvent(other_route, "same-id", "Second route", grant=self.grant)
        self.assertEqual(other.receive_from_transport(other_event).disposition, "accepted")
        _, other_dispatch, _ = self.submissions[-1]
        receipts["other-receipt"] = MessagesDelivery(other_route, other_dispatch, "delivered", transport="iMessage")
        self.assertEqual(other.reconcile_delivery("other-receipt"), "delivered")
        other.close()

        replacement = make_route_worker(self.route)
        self.assertEqual(replacement.route_status(), {"phase": "enabled"})
        self.assertEqual(replacement.reconcile_delivery("other-receipt"), "refused")
        self.assertEqual(replacement.receive_from_transport(first_event).disposition, "accepted")
        self.assertEqual(replacement.receive_from_transport(first_event).disposition, "duplicate-accepted")
        self.assertEqual(replacement.route_status()["latest_reply"],
                         {"submission": "accepted", "delivery": "unconfirmed"})
        self.assertEqual([route for route, _, _ in self.submissions], [other_route, self.route])

    def test_retry_preserves_event_identity_and_allows_one_worker_after_restart(self):
        event = MessagesEvent(self.route, "waiting-model", "Hello")

        def not_ready():
            raise RuntimeFault("model-not-ready")

        self.complete_hook = not_ready
        self.assertEqual(self.worker.receive(event), "model-retry")
        self.assertEqual(self.submissions, [])
        self.assertEqual(self.make_worker().receive(MessagesEvent(self.route, event.identifier, "Changed")),
                         "event-conflict")
        entered, release = Event(), Event()

        def hold():
            entered.set()
            self.assertTrue(release.wait(5))

        self.complete_hook = hold
        owner, observer = self.make_worker(), self.make_worker()
        outcomes = []
        thread = Thread(target=lambda: outcomes.append(owner.receive(event)))
        thread.start()
        try:
            self.assertTrue(entered.wait(5))
            self.assertEqual(observer.receive(event), "duplicate-outcome-unknown")
        finally:
            release.set()
            thread.join(5)
        self.assertEqual(outcomes, ["accepted"])
        self.assertEqual(observer.receive(event), "duplicate-accepted")
        self.assertEqual(len(self.submissions), 1)

    def test_retry_cannot_cross_grant_replacement(self):
        def busy():
            raise RuntimeFault("model-busy")

        self.complete_hook = busy
        event = MessagesEvent(self.route, "busy-model", "Hello")
        self.assertEqual(self.worker.receive(event), "model-retry")
        self.grant = "fresh-grant"
        self.assertEqual(self.make_worker().receive(event), "refused")
        self.assertEqual(self.make_worker().receive(event), "duplicate-refused")
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(self.submissions, [])

    def test_new_turn_supersedes_a_deferred_turn_across_restart(self):
        earlier = MessagesEvent(self.route, "deferred", "An earlier question")
        later = MessagesEvent(self.route, "followup", "A newer question")

        def unavailable():
            raise RuntimeFault("model-not-ready")

        self.complete_hook = unavailable
        self.assertEqual(self.worker.receive(earlier), "model-retry")
        self.complete_hook = lambda: None
        restarted = self.make_worker()
        self.assertEqual(restarted.receive(later), "accepted")
        self.assertEqual(restarted.receive(earlier), "duplicate-superseded")
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(self.prompts[-1]["history"], [])
        self.assertEqual(len(self.submissions), 1)

    def test_late_deferral_cannot_reopen_an_event_behind_newer_admission(self):
        earlier = MessagesEvent(self.route, "deferred", "An earlier question")
        later = MessagesEvent(self.route, "followup", "A newer question")
        observer = self.make_worker()

        def concurrent_admission():
            self.complete_hook = lambda: None
            self.assertEqual(observer.receive(later), "accepted")
            raise RuntimeFault("model-busy")

        self.complete_hook = concurrent_admission
        self.assertEqual(self.worker.receive(earlier), "superseded")
        self.assertEqual(self.worker.receive(earlier), "duplicate-superseded")
        self.assertEqual(len(self.submissions), 1)

    def test_newer_admission_blocks_a_reclaimed_reply_at_dispatch(self):
        earlier = MessagesEvent(self.route, "deferred", "An earlier question")
        later = MessagesEvent(self.route, "followup", "A newer question")

        def unavailable():
            raise RuntimeFault("model-not-ready")

        self.complete_hook = unavailable
        self.assertEqual(self.worker.receive(earlier), "model-retry")
        observer = self.make_worker()

        def admit_newer():
            self.dispatch_hook = lambda: None
            self.assertEqual(observer.receive(later), "accepted")

        self.complete_hook = lambda: None
        self.dispatch_hook = admit_newer
        self.assertEqual(self.worker.receive(earlier), "refused")
        self.assertEqual(self.worker.receive(earlier), "duplicate-refused")
        self.assertEqual(len(self.submissions), 1)

    def test_transport_distinguishes_identical_messages_from_redelivery_after_restart(self):
        first = MessagesEvent(self.route, "first-identical", "Hello")
        second = MessagesEvent(self.route, "second-identical", "Hello")
        self.assertEqual(self.worker.receive_from_transport(first).disposition, "accepted")
        self.worker.close()

        restarted = self.make_worker()
        self.addCleanup(restarted.close)
        self.assertEqual(restarted.receive_from_transport(first).disposition, "duplicate-accepted")
        self.assertEqual(restarted.receive_from_transport(second).disposition, "accepted")
        self.assertEqual(restarted.receive_from_transport(second).disposition, "duplicate-accepted")
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(len(self.submissions), 2)
        self.assertEqual({route for route, _, _ in self.submissions}, {self.route})
        self.assertEqual(len({identifier for _, identifier, _ in self.submissions}), 2)

    def test_transport_retries_deferral_but_never_ambiguous_submission(self):
        def busy():
            raise RuntimeFault("model-busy")

        self.complete_hook = busy
        event = MessagesEvent(self.route, "transport-retry", "Hello")
        deferred = self.worker.receive_from_transport(event)
        self.assertEqual((deferred.disposition, deferred.retry_later), ("model-retry", True))
        self.assertEqual(self.submissions, [])
        self.complete_hook = lambda: None
        self.accepted = None
        uncertain = self.worker.receive_from_transport(event)
        self.assertEqual((uncertain.disposition, uncertain.retry_later), ("outcome-unknown", False))
        duplicate = self.make_worker().receive_from_transport(event)
        self.assertEqual((duplicate.disposition, duplicate.retry_later), ("duplicate-outcome-unknown", False))
        self.assertEqual(len(self.submissions), 1)
