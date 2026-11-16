"""Voice adapter transport contracts; fake SDK effects are not live phone evidence."""

from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from xml.etree import ElementTree as ET

from twilio.request_validator import RequestValidator

from imperium.pilot.contracts import ProviderError
from imperium.pilot.voice import TwilioVoiceAdapter


ACCOUNT = "AC" + "1" * 32
CALL = "CA" + "2" * 32
CALL2 = "CA" + "3" * 32
OWNER, SERVICE = "+13125550101", "+13125550102"
BASE = "https://voice.example.test"
OP = "a" * 32


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Path(self.directory.name) / "voice.db"
        self.now = 1000.0
        self.allowed = True
        self.calls = []
        self.turns = []
        self.pins = []
        self.validator = RequestValidator("synthetic-test-secret")
        self.call_result = SimpleNamespace(
            sid=CALL,
            account_sid=ACCOUNT,
            from_=SERVICE,
            to=OWNER,
            direction="outbound-api",
            status="queued",
            duration=None,
            price=None,
            price_unit=None,
        )
        self.handler = lambda text, event_id, current: "Remembered: " + text if current() else "Cancelled"
        self.adapter = self.make_adapter()
        self.addCleanup(self.adapter.close)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.call_result

    def handle(self, text, event_id, current):
        self.turns.append((text, event_id, current))
        return self.handler(text, event_id, current)

    def pin(self, sid, digits):
        self.pins.append((sid, digits))
        return digits == "123456"

    def make_adapter(self, **changes):
        config = dict(
            account_sid=ACCOUNT,
            owner_number=OWNER,
            service_number=SERVICE,
            public_base_url=BASE,
            validate=self.validator.validate,
            create=self.create,
            fetch=lambda sid: self.call_result,
            authorized=lambda sid, op: self.allowed,
            verify_pin=self.pin,
            handle_turn=self.handle,
            clock=lambda: self.now,
        )
        config.update(changes)
        return TwilioVoiceAdapter(self.database, **config)

    def invoke(self, method, path, *, sid=CALL, direction="inbound", **extra):
        params = dict(
            AccountSid=ACCOUNT,
            CallSid=sid,
            Direction=direction,
            From=OWNER if direction == "inbound" else SERVICE,
            To=SERVICE if direction == "inbound" else OWNER,
        )
        params.update(extra)
        url = BASE + path
        signature = self.validator.compute_signature(url, params)
        return getattr(self.adapter, method)(url, params, signature)

    def authenticate(self):
        prompt = self.invoke("inbound", "/voice/inbound")
        self.assertIn("call code", prompt)
        return self.invoke("authenticate", "/voice/auth?call=" + CALL, Digits="123456")

    def wait_ready(self):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            output = self.invoke("result", f"/voice/result?call={CALL}&turn=1")
            if "Redirect" not in output:
                return output
            time.sleep(0.005)
        self.fail("bounded voice worker did not finish")

    def test_signed_owner_call_authenticates_and_shares_turn_callback(self):
        self.authenticate()
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="my meeting")
        result = ET.fromstring(self.wait_ready())
        self.assertEqual(result.find("Gather/Say").text, "Remembered: my meeting")
        self.assertEqual(len(self.turns), 1)
        self.assertTrue(self.turns[0][1].startswith("voice:"))
        self.assertIn("turn=2", result.find("Gather").attrib["action"])

    def test_invalid_signature_and_sender_never_read_shared_state(self):
        with self.assertRaisesRegex(ProviderError, "signature"):
            self.adapter.inbound(
                BASE + "/voice/inbound",
                dict(AccountSid=ACCOUNT, CallSid=CALL, Direction="inbound", From=OWNER, To=SERVICE),
                "invalid",
            )
        with self.assertRaisesRegex(ProviderError, "route"):
            self.invoke("inbound", "/voice/inbound", From="+13125550999")
        self.assertEqual(self.turns, [])

    def test_no_transcript_access_without_pin_and_failed_pin_closes(self):
        self.invoke("inbound", "/voice/inbound")
        result = self.invoke("authenticate", "/voice/auth?call=" + CALL, Digits="999999")
        self.assertIn("Hangup", result)
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="private")
        self.assertEqual(self.turns, [])
        self.invoke("authenticate", "/voice/auth?call=" + CALL, Digits="123456")
        self.assertEqual(len(self.pins), 1)

    def test_authentication_redelivery_consumes_pin_once(self):
        first = self.authenticate()
        second = self.invoke("authenticate", "/voice/auth?call=" + CALL, Digits="123456")
        self.assertEqual(first, second)
        self.assertEqual(len(self.pins), 1)

    def test_duplicate_turn_is_not_reexecuted_and_conflicting_body_is_refused(self):
        self.authenticate()
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="hello")
        self.wait_ready()
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="hello")
        self.assertEqual(len(self.turns), 1)
        with self.assertRaisesRegex(ProviderError, "conflict"):
            self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="different")

    def test_revocation_stops_ready_reply(self):
        self.authenticate()
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="private")
        self.wait_ready()
        self.allowed = False
        result = self.invoke("result", f"/voice/result?call={CALL}&turn=1")
        self.assertNotIn("private", result)
        self.assertIn("Hangup", result)

    def test_interrupt_invalidates_running_turn_and_never_emits_late_reply(self):
        started, release, finished = threading.Event(), threading.Event(), threading.Event()

        def delayed(text, event_id, current):
            started.set()
            release.wait(2)
            self.assertFalse(current())
            finished.set()
            return "private stale result"

        self.handler = delayed
        self.authenticate()
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="delayed")
        self.assertTrue(started.wait(1))
        self.adapter.interrupt(CALL)
        release.set()
        self.assertTrue(finished.wait(1))
        result = self.invoke("result", f"/voice/result?call={CALL}&turn=1")
        self.assertNotIn("private stale result", result)
        self.assertIn("did not complete", result)

    def test_hangup_callback_invalidates_pending_shared_work(self):
        started, release = threading.Event(), threading.Event()

        def delayed(text, event_id, current):
            started.set()
            release.wait(2)
            return "late result" if current() else "cancelled"

        self.handler = delayed
        self.authenticate()
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="hello")
        self.assertTrue(started.wait(1))
        self.invoke("status", "/voice/status", CallStatus="completed")
        self.assertFalse(self.turns[0][2]())
        release.set()
        self.assertIn("Hangup", self.invoke("result", f"/voice/result?call={CALL}&turn=1"))

    def test_timeout_invalidates_current_and_reports_unknown_work(self):
        started, release = threading.Event(), threading.Event()

        def delayed(text, event_id, current):
            started.set()
            release.wait(2)
            return "late result"

        self.handler = delayed
        self.authenticate()
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="hello")
        self.assertTrue(started.wait(1))
        self.now += 46
        self.assertFalse(self.turns[0][2]())
        result = self.invoke("result", f"/voice/result?call={CALL}&turn=1")
        release.set()
        self.assertIn("Check activity", result)

    def test_restart_cannot_repeat_pending_shared_action(self):
        started, release = threading.Event(), threading.Event()

        def delayed(text, event_id, current):
            started.set()
            release.wait(2)
            return "late result"

        self.handler = delayed
        self.authenticate()
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="hello")
        self.assertTrue(started.wait(1))
        old = self.adapter
        self.adapter = self.make_adapter()
        self.addCleanup(self.adapter.close)
        result = self.invoke("result", f"/voice/result?call={CALL}&turn=1")
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="hello")
        self.assertEqual(len(self.turns), 1)
        self.assertIn("did not complete", result)
        self.assertFalse(self.turns[0][2]())
        release.set()
        old.close()

    def test_outbound_targets_only_owner_and_deduplicates_across_restart(self):
        evidence = self.adapter.outbound(OP)
        self.assertEqual(evidence.external_id, CALL)
        self.assertEqual(evidence.data["status"], "accepted")
        self.assertFalse(evidence.data["conversation_verified"])
        self.assertEqual(self.calls[0]["to"], OWNER)
        self.assertEqual(self.calls[0]["from_"], SERVICE)
        second = self.make_adapter()
        self.addCleanup(second.close)
        second.outbound(OP)
        self.assertEqual(len(self.calls), 1)

    def test_uncertain_create_is_not_redialed_and_callback_can_reconcile(self):
        def create(**kwargs):
            self.calls.append(kwargs)
            raise TimeoutError("secret provider details")

        self.adapter.create = create
        with self.assertRaises(ProviderError) as failure:
            self.adapter.outbound(OP)
        self.assertTrue(failure.exception.uncertain)
        self.assertNotIn("secret", str(failure.exception))
        with self.assertRaises(ProviderError):
            self.adapter.outbound(OP)
        self.assertEqual(len(self.calls), 1)
        self.invoke("status", "/voice/status?operation=" + OP, direction="outbound-api", CallStatus="ringing")
        evidence = self.adapter.outbound(OP)
        self.assertEqual(evidence.external_id, CALL)
        self.assertEqual(len(self.calls), 1)

    def test_early_status_callback_does_not_block_outbound_answer(self):
        self.adapter.outbound(OP)
        self.invoke(
            "status", "/voice/status?operation=" + OP, direction="outbound-api", CallStatus="in-progress"
        )
        prompt = self.invoke("inbound", "/voice/inbound?operation=" + OP, direction="outbound-api")
        self.assertIn("call code", prompt)

    def test_wrong_call_receipt_cannot_reconcile_an_operation(self):
        self.adapter.outbound(OP)
        with self.assertRaisesRegex(ProviderError, "unknown-dispatch"):
            self.invoke(
                "status",
                "/voice/status?operation=" + OP,
                sid=CALL2,
                direction="outbound-api",
                CallStatus="completed",
            )

    def test_terminal_status_cannot_be_reopened_by_late_callback(self):
        self.adapter.outbound(OP)
        self.invoke(
            "status", "/voice/status?operation=" + OP, direction="outbound-api", CallStatus="completed"
        )
        self.invoke("status", "/voice/status?operation=" + OP, direction="outbound-api", CallStatus="ringing")
        evidence = self.adapter.outbound(OP)
        self.assertEqual(evidence.data["status"], "completed")
        with self.assertRaises(ProviderError):
            self.invoke("inbound", "/voice/inbound?operation=" + OP, direction="outbound-api")

    def test_failed_callback_redelivery_is_acknowledged_without_redial(self):
        self.adapter.outbound(OP)
        first = self.invoke(
            "status", "/voice/status?operation=" + OP, direction="outbound-api", CallStatus="failed"
        )
        second = self.invoke(
            "status", "/voice/status?operation=" + OP, direction="outbound-api", CallStatus="failed"
        )
        self.assertEqual(first.as_dict(), second.as_dict())
        self.assertEqual(len(self.calls), 1)

    def test_dispatch_rechecks_authority_after_reserving_before_dial(self):
        checks = []

        def permitted(identity, operation):
            checks.append((identity, operation))
            return len(checks) == 1

        self.adapter.authorized = permitted
        with self.assertRaisesRegex(ProviderError, "permission-denied"):
            self.adapter.outbound(OP)
        self.assertEqual(self.calls, [])

    def test_rate_limit_retry_is_bounded_and_known_refusal_does_not_become_success(self):
        class RateLimit(Exception):
            status = 429

        def create(**kwargs):
            self.calls.append(kwargs)
            raise RateLimit()

        self.adapter.create = create
        for _ in range(3):
            with self.assertRaises(ProviderError) as failure:
                self.adapter.outbound(OP)
            self.assertTrue(failure.exception.retryable)
        with self.assertRaises(ProviderError) as failure:
            self.adapter.outbound(OP)
        self.assertFalse(failure.exception.retryable)
        self.assertEqual(len(self.calls), 3)

    def test_route_database_cannot_be_reused_for_another_owner(self):
        with self.assertRaisesRegex(ValueError, "different route"):
            self.make_adapter(owner_number="+13125550999")

    def test_xml_escapes_model_output_instead_of_executing_twiml(self):
        self.handler = lambda *_: "<Dial>+19005550101</Dial> & text"
        self.authenticate()
        self.invoke("turn", f"/voice/turn?call={CALL}&turn=1", SpeechResult="hello")
        tree = ET.fromstring(self.wait_ready())
        self.assertIsNone(tree.find(".//Dial"))
        self.assertIn("<Dial>", tree.find("Gather/Say").text)

    def test_verified_provider_fetch_reports_actual_cost_and_duration_without_claiming_conversation(self):
        self.adapter.outbound(OP)
        self.call_result.status = "completed"
        self.call_result.duration, self.call_result.price, self.call_result.price_unit = "12", "-0.01", "USD"
        evidence = self.adapter.reconcile(OP)
        self.assertEqual(evidence.data["duration_seconds"], "12")
        self.assertEqual(evidence.data["provider_price"], "-0.01")
        self.assertFalse(evidence.data["conversation_verified"])


if __name__ == "__main__":
    unittest.main()
