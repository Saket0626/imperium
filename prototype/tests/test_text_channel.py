import hashlib
import http.client
import json
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.local_user_memory import LocalUserMemory
from imperium.text_channel import TextChannel
from imperium.web import create_server


class TextChannelTests(unittest.TestCase):
    def test_evicted_sms_text_stays_excluded_on_replay_after_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "sms.sqlite"
            binding = dict(account="test", sender="+12025550101", destination="+12025550102")
            now = [1000]
            def open_channel():
                return TextChannel(database, **binding, verify=lambda event: event, clock=lambda: now[0])

            channel = open_channel()
            channel.set_consent(True)
            for index in range(31):
                self.assertEqual(channel.receive({**binding, "receipt": f"message-{index}",
                                                  "body": f"Synthetic message {index}"}), "accepted")
            self.assertEqual(channel.retention_summary(), {"status": "texting-retention", "message_bodies": 30})
            before = channel.inbox()["messages"]
            self.assertEqual([row["receipt"] for row in before],
                             [f"message-{index}" for index in range(30, 0, -1)])
            with closing(sqlite3.connect(database)) as connection:
                self.assertEqual(connection.execute("SELECT body FROM sms_inbox WHERE receipt=?",
                                                    ("message-0",)).fetchone(), (None,))

            now[0] += 365 * 24 * 60 * 60
            reopened = open_channel()
            self.assertEqual(reopened.receive({**binding, "receipt": "message-0", "body": "Replayed text"}),
                             "duplicate")
            self.assertEqual(reopened.inbox()["messages"], before)
            reopened.set_consent(False)
            self.assertEqual(reopened.retention_summary(), {"status": "texting-retention", "message_bodies": 0})

    def test_bound_inbox_with_desktop_session(self):
        for sandbox in (False, True):
            with self.subTest(sandbox=sandbox):
                self.check_desktop_session(sandbox)

    def check_desktop_session(self, sandbox):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            envelope = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            database = root / "sms.sqlite"
            def verify(request):
                event, authenticated = request
                return event if authenticated else None

            submitted = []
            def submit(**payload):
                submitted.append(payload)
                return "sandbox-reply"

            channel = TextChannel(database, **envelope, verify=verify, submit=submit, authorize=lambda **payload: True)
            def incoming(receipt, body, authenticated=True, **override):
                return channel.receive(({**envelope, "receipt": receipt, "body": body, **override}, authenticated))

            assert incoming("first", "Plan tomorrow") == "disabled"
            channel.set_consent(True)
            assert incoming("first", "Plan tomorrow", False) == "refused"
            assert incoming("first", "Plan tomorrow", destination="+12025550103") == "refused"
            assert incoming("first", "Plan tomorrow", sender="+12025550103") == "refused"
            assert incoming("first", "Plan tomorrow", account="other") == "refused"
            assert incoming("first", "\x00") == "refused"
            assert incoming("first", "Plan tomorrow") == "accepted"
            assert incoming("first", "Changed payload") == "duplicate"
            assert TextChannel(database, **envelope, verify=verify).inbox()["messages"] == [
                {"receipt": "first", "body": "Plan tomorrow"},
            ]
            assert TextChannel(database, **{**envelope, "account": "other"}, verify=verify).inbox() == {
                "status": "texting-disabled",
            }
            server = create_server(root / "state", texting_channel=channel, sandbox_text_replies=sandbox)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                def api(token, cmd="texting-inbox", **fields):
                    headers = {
                        "Origin": f"http://127.0.0.1:{server.bound_port}",
                        "Sec-Fetch-Site": "same-origin",
                        "Content-Type": "application/json",
                        "X-Imperium-Session": token,
                    }
                    connection = http.client.HTTPConnection("127.0.0.1", server.bound_port)
                    try:
                        connection.request("POST", "/api", json.dumps({"cmd": cmd, **fields}), headers)
                        response = connection.getresponse()
                        return response.status, json.loads(response.read())
                    finally:
                        connection.close()

                assert api("wrong")[0] == 403
                assert api("wrong", "texting-status")[0] == 403
                with patch.object(channel, "inbox", side_effect=AssertionError("status must not read inbox")):
                    assert api(server.token, "texting-status") == (200, {"status": "texting-enabled"})

                status, result = api(server.token)
                assert (status, result) == (200, {**channel.inbox(), "can_reply": sandbox}), (status, result)
                assert api("wrong", "texting-request-draft", inbound="first")[0] == 403
                assert api(server.token, "texting-request-draft", inbound="first") == (
                    200, {"status": "texting-chat-draft", "inbound": "first", "body": "Plan tomorrow"})
                assert api(server.token, "texting-request-draft", inbound="unknown") == (
                    200, {"status": "texting-refused"})
                assert submitted == []
                if not sandbox:
                    direct = api(server.token, "texting-reply-review", inbound="first", body="A reply")
                    assert direct == (200, {"status": "texting-native-approval-required"})
                    prepared = channel.review_reply("first", "A reply")
                    direct = api(server.token, "texting-reply-approve", inbound="first",
                                 approval=prepared["approval"], body="A reply")
                    assert direct == (200, {"status": "texting-native-approval-required"})
                    assert submitted == []
                    return
                status, review = api(server.token, "texting-reply-review", inbound="first", body="A reply")
                assert status == 200 and review["status"] == "texting-review"
                approval = {"inbound": "first", "approval": review["approval"], "body": "A reply"}
                assert api("wrong", "texting-reply-approve", **approval)[0] == 403
                assert submitted == []
                assert api(server.token, "texting-reply-approve", **approval) == (
                    200, {"status": "texting-provider-accepted", "provider_receipt": "sandbox-reply"})
                assert len(submitted) == 1
                assert api(server.token, "texting-request-draft", inbound="first") == (
                    200, {"status": "texting-chat-draft", "inbound": "first", "body": "Plan tomorrow",
                          "reply_status": "texting-provider-accepted"})
                assert incoming("stop", "STOP") == "opted-out"
                assert api(server.token, "texting-status") == (200, {"status": "texting-disabled"})
                assert api(server.token, "texting-request-draft", inbound="first") == (
                    200, {"status": "texting-disabled"})
                assert api(server.token) == (200, {"status": "texting-disabled"})
                assert incoming("later", "New request") == "disabled"
                channel.set_consent(True)
                assert incoming("stop", "STOP") == "duplicate"
                assert incoming("first", "Plan tomorrow") == "duplicate"
                assert api(server.token) == (200, {"status": "texting-inbox", "can_reply": True, "messages": []})
                assert incoming("later", "New request") == "accepted"
                channel.set_consent(False)
                assert api(server.token) == (200, {"status": "texting-disabled"})
            finally:
                server.shutdown()
                thread.join()
                server.server_close()

    def test_exact_reply_and_ambiguous_outcome_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "sms.sqlite"
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            submitted = []

            def submit(**payload):
                submitted.append(payload)
                if payload["body"] == "ambiguous":
                    raise TimeoutError()
                return "provider-receipt"

            def open_channel():
                return TextChannel(database, **binding, verify=lambda event: event, submit=submit,
                                   authorize=lambda **payload: payload["body"] != "Not authorized")

            channel = open_channel()
            channel.set_consent(True)
            for receipt in ("first", "second", "third"):
                self.assertEqual(channel.receive({**binding, "receipt": receipt, "body": "Question"}), "accepted")
            denied = channel.review_reply("first", "Not authorized")
            self.assertEqual(channel.approve_reply("first", denied["approval"], "Not authorized")["status"],
                             "texting-refused")
            review = channel.review_reply("first", "Exact reply")
            self.assertEqual((review["recipient"], review["sending_number"]), (binding["sender"], binding["destination"]))
            self.assertEqual(submitted, [])
            self.assertEqual(channel.approve_reply("first", review["approval"], "Changed")["status"], "texting-refused")
            self.assertEqual(channel.approve_reply("second", review["approval"], "Exact reply")["status"], "texting-refused")
            self.assertEqual(submitted, [])
            reopened = open_channel()
            result = reopened.approve_reply("first", review["approval"], "Exact reply")
            self.assertEqual(result, {"status": "texting-provider-accepted", "provider_receipt": "provider-receipt"})
            self.assertEqual(submitted, [dict(account="test", sender=binding["destination"],
                                             recipient=binding["sender"], body="Exact reply", operation=submitted[0]["operation"])])
            self.assertNotEqual(submitted[0]["operation"], review["approval"])
            self.assertEqual(open_channel().approve_reply("first", review["approval"], "Exact reply"), result)
            canceled = reopened.review_reply("second", "Cancel me")
            self.assertEqual(reopened.cancel_reply("second", canceled["approval"])["status"], "texting-canceled")
            self.assertEqual(reopened.approve_reply("second", canceled["approval"], "Cancel me")["status"], "texting-refused")
            uncertain = reopened.review_reply("second", "ambiguous")
            self.assertEqual(reopened.approve_reply("second", canceled["approval"], "Cancel me")["status"],
                             "texting-refused")
            self.assertEqual(len(submitted), 1)
            self.assertEqual(reopened.approve_reply("second", uncertain["approval"], "ambiguous")["status"],
                             "texting-outcome-unknown")
            self.assertEqual(open_channel().approve_reply("second", uncertain["approval"], "ambiguous")["status"],
                             "texting-outcome-unknown")
            stopped = reopened.review_reply("third", "Stop me")
            self.assertEqual(reopened.receive({**binding, "receipt": "stop", "body": "STOP"}), "opted-out")
            self.assertEqual(reopened.approve_reply("third", stopped["approval"], "Stop me")["status"], "texting-disabled")
            reopened.set_consent(True)
            self.assertEqual(reopened.approve_reply("third", stopped["approval"], "Stop me")["status"], "texting-refused")
            self.assertEqual(len(submitted), 2)


    def test_concurrent_approvals_submit_once(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "sms.sqlite"
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            submitting = threading.Event()
            finish = threading.Event()
            submitted = []

            def submit(**payload):
                submitted.append(payload)
                submitting.set()
                if not finish.wait(3):
                    raise TimeoutError()
                return "one-send"

            channel = TextChannel(database, **binding, verify=lambda event: event, submit=submit,
                                   authorize=lambda **payload: payload["body"] != "Not authorized")
            channel.set_consent(True)
            channel.receive({**binding, "receipt": "one", "body": "Message"})
            approval = channel.review_reply("one", "Reply")["approval"]
            results = []
            errors = []

            def approve():
                try:
                    results.append(channel.approve_reply("one", approval, "Reply"))
                except Exception as error:
                    errors.append(error)

            first = threading.Thread(target=approve)
            second = threading.Thread(target=approve)
            first.start()
            try:
                self.assertTrue(submitting.wait(3))
                second.start()
            finally:
                finish.set()
                first.join(4)
                if second.ident is not None:
                    second.join(4)
            self.assertEqual(errors, [])
            self.assertEqual(len(submitted), 1)
            self.assertEqual(results, [{"status": "texting-provider-accepted", "provider_receipt": "one-send"}] * 2)

    def test_crash_after_dispatch_remains_uncertain_after_opt_out(self):
        class SimulatedProcessExit(BaseException):
            pass

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "sms.sqlite"
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            submitted = []

            def submit(**payload):
                submitted.append(payload)
                raise SimulatedProcessExit()

            def open_channel():
                return TextChannel(database, **binding, verify=lambda event: event, submit=submit,
                                   authorize=lambda **payload: True)

            channel = open_channel()
            channel.set_consent(True)
            channel.receive({**binding, "receipt": "one", "body": "Message"})
            approval = channel.review_reply("one", "Reply")["approval"]
            with self.assertRaises(SimulatedProcessExit):
                channel.approve_reply("one", approval, "Reply")
            reopened = open_channel()
            self.assertEqual(reopened.inbox()["messages"][0]["reply_status"], "texting-outcome-unknown")
            reopened.set_consent(False)
            reopened.set_consent(True)
            self.assertEqual(reopened.approve_reply("one", approval, "Reply")["status"],
                             "texting-outcome-unknown")
            self.assertEqual(len(submitted), 1)

    def test_opt_out_and_reconsent_between_reservation_and_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "sms.sqlite"
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            submitted = []
            channel = TextChannel(database, **binding, verify=lambda event: event,
                                  submit=lambda **payload: submitted.append(payload),
                                  authorize=lambda **payload: True)
            channel.set_consent(True)
            channel.receive({**binding, "receipt": "one", "body": "Message"})
            approval = channel.review_reply("one", "Reply")["approval"]
            connect = sqlite3.connect
            opens = 0

            def interrupt(*args, **kwargs):
                nonlocal opens
                opens += 1
                if opens == 2:
                    channel.receive({**binding, "receipt": "stop", "body": "STOP"})
                    channel.set_consent(True)
                return connect(*args, **kwargs)

            with patch("imperium.text_channel.sqlite3.connect", side_effect=interrupt):
                self.assertEqual(channel.approve_reply("one", approval, "Reply")["status"],
                                 "texting-not-submitted")
            self.assertEqual(submitted, [])

    def test_authenticated_carrier_outcome_is_terminal_and_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            database = Path(directory) / "sms.sqlite"
            calls = []

            def submit(**payload):
                calls.append(payload)
                if payload["body"] == "Lost receipt":
                    raise TimeoutError()
                return "message-one"

            def open_channel():
                return TextChannel(database, **binding, verify=lambda event: event, submit=submit,
                                   authorize=lambda **payload: True,
                                   verify_delivery=lambda req: req[1] if req[0] else None)

            channel = open_channel()
            channel.set_consent(True)
            channel.receive({**binding, "receipt": "inbound-one", "body": "Question"})
            review = channel.review_reply("inbound-one", "Reply")
            accepted = channel.approve_reply("inbound-one", review["approval"], "Reply")
            self.assertEqual(accepted["status"], "texting-provider-accepted")
            event = {"account": "test", "sender": binding["destination"], "recipient": binding["sender"],
                     "receipt": "message-one", "status": "delivered"}
            self.assertEqual(channel.reconcile_delivery((False, event)), "refused")
            for override in ({"account": "wrong"}, {"sender": binding["sender"]}, {"receipt": "unknown"},
                             {"recipient": binding["destination"]}, {"status": "queued"}):
                self.assertEqual(channel.reconcile_delivery((True, {**event, **override})), "refused")
            self.assertEqual(channel.reconcile_delivery((True, event)), "reconciled")
            reopened = open_channel()
            self.assertEqual(reopened.inbox()["messages"][0]["reply_status"], "texting-delivered")
            self.assertEqual(reopened.reconcile_delivery((True, event)), "duplicate")
            self.assertEqual(reopened.reconcile_delivery((True, {**event, "status": "undelivered"})), "refused")
            self.assertEqual(reopened.approve_reply("inbound-one", review["approval"], "Reply")["status"],
                             "texting-delivered")
            self.assertEqual(len(calls), 1)
            reopened.receive({**binding, "receipt": "inbound-two", "body": "Another question"})
            ambiguous = reopened.review_reply("inbound-two", "Lost receipt")
            self.assertEqual(reopened.approve_reply("inbound-two", ambiguous["approval"], "Lost receipt")["status"],
                             "texting-outcome-unknown")
            failed = {**event, "receipt": "message-two", "status": "undelivered"}
            self.assertEqual(reopened.reconcile_delivery((True, failed)), "refused")
            self.assertEqual(reopened.reconcile_delivery((True, {**failed, "operation": ambiguous["approval"]})),
                             "refused")
            self.assertEqual(reopened.reconcile_delivery((True, {**failed, "operation": calls[0]["operation"]})),
                             "refused")
            self.assertEqual(reopened.reconcile_delivery((True, {**failed, "operation": calls[1]["operation"]})),
                             "reconciled")
            self.assertEqual(open_channel().inbox()["messages"][0]["reply_status"], "texting-undelivered")
            self.assertEqual(open_channel().reply_activity(), {
                "status": "texting-reply-activity", "accepted": 0, "delivered": 1,
                "undelivered": 1, "unconfirmed": 0,
            })
            reopened.receive({**binding, "receipt": "unconfirmed-review", "body": "Unsent"})
            self.assertEqual(reopened.review_reply("unconfirmed-review", "Draft only")["status"], "texting-review")
            self.assertEqual(reopened.reply_activity()["unconfirmed"], 0)
            reopened.receive({**binding, "receipt": "stop-activity", "body": "STOP"})
            self.assertEqual(reopened.reply_activity(), {"status": "texting-disabled"})
            self.assertEqual(len(calls), 2)

    def test_sms_only_owned_control_reviews_and_dispatches_exact_reply(self):
        from imperium.native_web import CanvasAuthControlClient, PairedApplication, _control_request

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            submitted = []

            def submit(**payload):
                submitted.append(payload)
                return "native-sandbox-receipt"

            channel = TextChannel(root / "sms.sqlite", **binding, verify=lambda event: event,
                                  submit=submit, authorize=lambda **payload: True, profile="phone-owner")
            epoch = "a" * 32
            owner, child = socket.socketpair()
            with owner, child:
                app = PairedApplication(str(root / "state"), 0, "a" * 32, str(root / "native"),
                                        auth_socket=child, auth_epoch=epoch, texting_channel=channel)
                client = CanvasAuthControlClient(owner, epoch, None, gmail_only=True)
                try:
                    self.assertFalse(app.server.sandbox_text_replies)
                    self.assertEqual(client.request("sms-link-status"), {"status": "texting-link-unavailable"})
                    self.assertEqual(client.request("sms-link-enable", human_confirmed=True, proof="0"*64),
                                     {"status": "texting-refused"})
                    challenge = client.request("sms-link-begin", human_confirmed=True)
                    self.assertEqual(challenge["status"], "texting-link-pending")
                    self.assertEqual(client.request("sms-link-status"), {"status": "texting-link-pending"})
                    self.assertEqual(channel.receive({**binding, "receipt": "proof", "body": challenge["message"]}),
                                     "link-proved")
                    review = client.request("sms-link-status")
                    proof = review.pop("proof")
                    self.assertRegex(proof, r"^[a-f0-9]{64}$")
                    self.assertEqual(review, {"status": "texting-link-proved",
                                     "sender": binding["sender"], "destination": binding["destination"]})
                    self.assertEqual(channel.inbox(), {"status": "texting-disabled"})
                    with self.assertRaises(ValueError):
                        _control_request({"profile": "canvas-auth-control-v2", "epoch": epoch, "id": 10,
                                          "op": "sms-link-enable", "human_confirmed": True}, epoch)
                    self.assertEqual(client.request("sms-link-enable", human_confirmed=True, proof="0"*64),
                                     {"status": "texting-refused"})
                    self.assertEqual(client.request("sms-link-enable", human_confirmed=True, proof=proof),
                                     {"status": "texting-enabled"})
                    self.assertEqual(client.request("sms-link-enable", human_confirmed=True, proof=proof),
                                     {"status": "texting-refused"})
                    channel.receive({**binding, "receipt": "inbound-one", "body": "Question"})
                    draft = {"inbound": "inbound-one", "body": "Native reply"}
                    first = client.request("sms-review", draft=draft)
                    self.assertEqual((first["recipient"], first["sending_number"], first["body"]),
                                     (binding["sender"], binding["destination"], draft["body"]))
                    self.assertEqual(submitted, [])
                    self.assertEqual(client.request("sms-cancel"), {"status": "texting-canceled"})
                    self.assertEqual(client.request("sms-send", review=first, human_confirmed=True),
                                     {"status": "texting-refused"})
                    review = client.request("sms-review", draft=draft)
                    with self.assertRaises(ValueError):
                        _control_request({"profile": "canvas-auth-control-v2", "epoch": epoch, "id": 10,
                                          "op": "sms-send", "review": review}, epoch)
                    for edited in ({**review, "body": "Changed"}, {**review, "recipient": "+12025550103"}, first):
                        self.assertEqual(client.request("sms-send", review=edited, human_confirmed=True),
                                         {"status": "texting-refused"})
                    self.assertEqual(submitted, [])
                    self.assertEqual(client.request("sms-send", review=review, human_confirmed=True),
                                     {"status": "texting-provider-accepted", "provider_receipt": "native-sandbox-receipt"})
                    self.assertEqual(client.request("sms-send", review=review, human_confirmed=True),
                                     {"status": "texting-refused"})
                    self.assertEqual(len(submitted), 1)
                    self.assertEqual(submitted[0]["body"], draft["body"])
                    self.assertEqual(client.request("sms-link-disable", human_confirmed=True),
                                     {"status": "texting-disabled"})
                    self.assertEqual(client.request("sms-link-enable", human_confirmed=True, proof="0"*64),
                                     {"status": "texting-refused"})
                    self.assertTrue(client.request("quiesce")["operation_finished"])
                finally:
                    client.close()
                    app.close()

    def test_owned_sms_child_launch_uses_private_handshake(self):
        from imperium import native_setup, source_release
        from tools.owned_runtime import OwnedRuntime

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            release = root / "release"
            source_release.build_source_release(release, root / "config", "https://example.instructure.com",
                                                native_setup.new_public_key())
            digest = hashlib.sha256((release / "release.json").read_bytes()).hexdigest()
            launcher = root / "sms-sandbox-launcher"
            import imperium.native_web
            source = Path(imperium.native_web.__file__).resolve().parents[1]
            prototype = Path(native_setup.__file__).resolve().parents[1]
            launcher.write_text(f"""#!{sys.executable}
import sys
sys.path.insert(0, {str(prototype)!r})
import imperium
imperium.__path__.insert(0, {str(source / "imperium")!r})
from imperium.native_web import main, owned_start_arguments
from imperium.text_channel import TextChannel

def sandbox_factory(state):
    binding = {{'account': 'sandbox', 'sender': '+12025550101', 'destination': '+12025550102'}}
    channel = TextChannel(state / 'sms-test.sqlite', **binding, verify=lambda event: event,
                          authorize=lambda **payload: True,
                          submit=lambda **payload: 'owned-sandbox-receipt')
    channel.set_consent(True)
    channel.receive(dict(binding, receipt='inbound-one', body='Synthetic inbound'))
    return channel

args = ['--state', sys.argv[1], '--extension-id', 'a' * 32, '--config-directory', {str(root / "native")!r}]
raise SystemExit(main(args + owned_start_arguments(sys.argv, True), texting_factory=sandbox_factory))
""")
            launcher.chmod(0o700)
            owner = OwnedRuntime(release, digest, root / "state", sms_enabled=True)
            try:
                with patch("tools.owned_runtime.verified_launcher", return_value=launcher):
                    status = owner.start()
                self.assertEqual(status["phase"], "running-reported")
                context = owner.canvas_auth_context()
                generation = context["owner_generation"]
                draft = {"inbound": "inbound-one", "body": "Synthetic reply"}
                with urllib.request.urlopen(status["url"], timeout=2) as response:
                    self.assertEqual(response.status, 200)
                review = owner.canvas_auth_request("sms-review", owner_generation=generation, draft=draft)
                self.assertEqual(review["body"], draft["body"])
                self.assertEqual(owner.canvas_auth_request("sms-send", owner_generation=generation, review=review,
                                                            human_confirmed=True),
                                 {"status": "texting-provider-accepted", "provider_receipt": "owned-sandbox-receipt"})
                self.assertEqual(owner.stop()["phase"], "stopped")
            finally:
                owner.close()

    def test_owned_sms_initialization_rejects_unpaired_configuration(self):
        from imperium.canvas_connection_setup import CanvasPublicClient
        from imperium.native_web import CanvasControlFault, _control_send, _read_auth_initialization

        epoch = "a" * 32
        sms = {"profile": "sms-owned-channel-init-v1", "epoch": epoch, "provider_init": None}
        cases = (
            (sms, False),
            ({"profile": "gmail-auth-channel-init-v1", "epoch": epoch, "gmail_client_id": "wrong"}, True),
            ({**sms, "epoch": "invalid"}, True),
            ({**sms, "provider_init": {"profile": "gmail-auth-channel-init-v1", "epoch": "b" * 32}}, True),
            ({**sms, "secret": "synthetic"}, True),
        )
        for envelope, enabled in cases:
            with self.subTest(envelope=envelope, enabled=enabled):
                parent, child = socket.socketpair()
                with parent, child:
                    _control_send(parent, threading.Event(), envelope)
                    with self.assertRaises(CanvasControlFault):
                        _read_auth_initialization(child, sms_enabled=enabled)

        client = {"origin": "https://example.instructure.com", "client_id": "1234",
                  "callback": "https://publisher.example.test/oauth/canvas",
                  "scopes": ["url:GET|/api/v1/courses"]}
        for nested, expected in (
                (None, None),
                ({"profile": "canvas-auth-channel-init-v1", "epoch": epoch, "client": client},
                 CanvasPublicClient(client["origin"], client["client_id"], client["callback"], tuple(client["scopes"])))):
            parent, child = socket.socketpair()
            with parent, child:
                _control_send(parent, threading.Event(), {**sms, "provider_init": nested})
                self.assertEqual(_read_auth_initialization(child, sms_enabled=True), (epoch, expected))

    def test_twilio_adapter_binds_signature_endpoint_and_submission(self):
        from types import SimpleNamespace
        from imperium.text_channel import TwilioTextAdapter

        account, inbound, outbound = "AC" + "a" * 32, "SM" + "b" * 32, "SM" + "c" * 32
        user, service = "+12025550101", "+12025550102"
        ingress, delivery = "https://relay.example.test/inbound", "https://relay.example.test/delivery"
        created, fetched, validated = [], [], []
        message = SimpleNamespace(account_sid=account, from_=service, to=user, direction="outbound-api", sid=outbound)

        def validate(url, fields, signature):
            validated.append((url, fields.copy()))
            return signature == "valid-test-signature"

        def create(**kwargs):
            created.append(kwargs)
            return message

        def fetch(sid):
            fetched.append(sid)
            return message

        adapter = TwilioTextAdapter(account=account, user_number=user, service_number=service,
                                    inbound_url=ingress, delivery_url=delivery, validate=validate,
                                    create=create, fetch=fetch)
        with tempfile.TemporaryDirectory() as directory:
            channel = adapter.channel(Path(directory) / "text.sqlite", profile="profile-one",
                                      authorize=lambda **payload: True)
            proof = channel.begin_phone_link()
            link = {"AccountSid": account, "From": user, "To": service, "MessageSid": "SM" + "e" * 32,
                    "NumMedia": "0", "Body": proof["message"]}
            self.assertEqual(channel.receive((ingress, link, "valid-test-signature")), "link-proved")
            channel.set_consent(True, proof=channel.phone_link_review()["proof"])
            validated.clear()
            fields = {"AccountSid": account, "From": user, "To": service, "MessageSid": inbound,
                      "NumMedia": "0", "Body": "Synthetic inbound", "UnknownFutureField": "preserved"}
            self.assertEqual(channel.receive(None), "refused")
            self.assertEqual(channel.receive((ingress + "/", fields, "valid-test-signature")), "refused")
            self.assertEqual(validated, [])
            self.assertEqual(channel.receive((ingress, fields, "invalid")), "refused")
            self.assertEqual(channel.receive((ingress, {**fields, "NumMedia": "1"}, "valid-test-signature")),
                             "refused")
            self.assertEqual(channel.receive((ingress, fields, "valid-test-signature")), "accepted")
            self.assertEqual(validated[-1], (ingress, fields))
            review = channel.review_reply(inbound, "Exact SMS")
            self.assertEqual(created, [])
            self.assertEqual(channel.approve_reply(inbound, review["approval"], "Exact SMS"),
                             {"status": "texting-provider-accepted", "provider_receipt": outbound})
            submission = created[0]
            self.assertEqual({key: submission[key] for key in ("to", "from_", "body")},
                             {"to": user, "from_": service, "body": "Exact SMS"})
            callback = submission["status_callback"]
            self.assertRegex(callback, r"^https://relay\.example\.test/delivery\?operation=[A-Za-z0-9_-]{32}$")
            self.assertNotIn(review["approval"], callback)
            status = {"AccountSid": account, "From": service, "MessageSid": outbound, "MessageStatus": "delivered"}
            self.assertEqual(channel.reconcile_delivery((callback, status, "invalid")), "refused")
            self.assertEqual(channel.reconcile_delivery((callback, {**status, "To": service}, "valid-test-signature")),
                             "refused")
            self.assertEqual(fetched, [])
            self.assertEqual(channel.reconcile_delivery((callback, status, "valid-test-signature")), "reconciled")
            self.assertEqual(fetched, [outbound])
            self.assertEqual(channel.inbox()["messages"][0]["reply_status"], "texting-delivered")
            stop = {**fields, "MessageSid": "SM" + "d" * 32, "OptOutType": "STOP",
                    "Body": "Localized keyword", "NumMedia": "1", "MediaUrl0": "https://media.example.test/unused"}
            self.assertEqual(channel.receive((ingress, stop, "invalid")), "refused")
            self.assertEqual(channel.receive((ingress, {**stop, "From": service}, "valid-test-signature")), "refused")
            self.assertEqual(channel.receive((ingress, stop, "valid-test-signature")), "opted-out")
            self.assertEqual(channel.receive((ingress, stop, "valid-test-signature")), "duplicate")
            self.assertEqual(channel.inbox(), {"status": "texting-disabled"})
            self.assertEqual(channel.retention_summary()["message_bodies"], 0)
            self.assertEqual(len(created), 1)

    def test_twilio_webhook_http_is_bounded_and_separate_from_desktop(self):
        from types import SimpleNamespace
        from urllib.parse import urlencode, urlsplit
        from wsgiref.simple_server import WSGIRequestHandler, make_server
        from imperium.text_channel import TwilioTextAdapter, TwilioWebhook

        class QuietHandler(WSGIRequestHandler):
            def log_message(self, *args):
                pass

        account, inbound, outbound = "AC" + "a" * 32, "SM" + "b" * 32, "SM" + "c" * 32
        user, service = "+12025550101", "+12025550102"
        ingress, delivery = "https://relay.example.test/sms/inbound", "https://relay.example.test/sms/delivery"
        validated, submitted = [], []
        provider_message = SimpleNamespace(account_sid=account, from_=service, to=user,
                                           direction="outbound-api", sid=outbound)

        def validate(url, fields, signature):
            validated.append((url, fields.copy()))
            return signature == "valid"

        def submit(**fields):
            submitted.append(fields)
            return provider_message

        def fetch(_):
            raise TimeoutError("synthetic provider error must stay private")

        adapter = TwilioTextAdapter(account=account, user_number=user, service_number=service,
                                    inbound_url=ingress, delivery_url=delivery, validate=validate,
                                    create=submit, fetch=fetch)
        with tempfile.TemporaryDirectory() as directory:
            channel = adapter.channel(Path(directory) / "sms.sqlite", profile="profile-one",
                                      authorize=lambda **payload: True)
            with make_server("127.0.0.1", 0, TwilioWebhook(adapter, channel), handler_class=QuietHandler) as server:
                worker = threading.Thread(target=server.serve_forever)
                worker.start()
                try:
                    def request(path, body="", *, method="POST", signature="valid",
                                content_type="application/x-www-form-urlencoded"):
                        with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as connection:
                            headers = {"Content-Type": content_type, "X-Twilio-Signature": signature,
                                       "X-Forwarded-Host": "untrusted.invalid", "X-Forwarded-Proto": "http"}
                            connection.request(method, path, body, headers)
                            response = connection.getresponse()
                            return response.status, response.read()

                    fields = dict(AccountSid=account, From=user, To=service, MessageSid=inbound, NumMedia="0",
                                  Body="Café & plan", FutureField="preserve+value")
                    body = urlencode(fields)
                    self.assertEqual(request("/api", body), (404, b""))
                    self.assertEqual(request("/sms/inbound", body, method="GET"), (405, b""))
                    self.assertEqual(request("/sms/inbound", body, content_type="application/json"), (415, b""))
                    self.assertEqual(request("/sms/inbound", body + "&Body=duplicate"), (400, b""))
                    self.assertEqual(request("/sms/inbound", "Body=%GG"), (400, b""))
                    self.assertEqual(request("/sms/inbound", "Body=%FF"), (400, b""))
                    self.assertEqual(request("/sms/inbound", "Body=" + "x" * 24576), (413, b""))
                    self.assertEqual(validated, [])
                    self.assertEqual(request("/sms/inbound", body, signature="wrong"), (403, b""))
                    self.assertEqual(request("/sms/inbound", body), (200, b"<Response/>"))
                    self.assertEqual(channel.inbox(), {"status": "texting-disabled"})
                    challenge = channel.begin_phone_link()
                    link = {**fields, "MessageSid": "SM" + "e" * 32, "Body": challenge["message"]}
                    self.assertEqual(request("/sms/inbound", urlencode(link)), (200, b"<Response/>"))
                    self.assertEqual(channel.phone_link_status(), "texting-link-proved")
                    self.assertEqual(channel.inbox(), {"status": "texting-disabled"})
                    channel.set_consent(True, proof=channel.phone_link_review()["proof"])
                    self.assertEqual(request("/sms/inbound", body), (200, b"<Response/>"))
                    self.assertEqual(channel.inbox()["messages"], [])
                    inbound = "SM" + "f" * 32
                    fields = {**fields, "MessageSid": inbound}
                    body = urlencode(fields)
                    self.assertEqual(request("/sms/inbound", body), (200, b"<Response/>"))
                    self.assertEqual(request("/sms/inbound", body), (200, b"<Response/>"))
                    self.assertEqual(validated[-1], (ingress, fields))
                    self.assertEqual(channel.inbox()["messages"], [{"receipt": inbound, "body": fields["Body"]}])
                    self.assertEqual(submitted, [])
                    review = channel.review_reply(inbound, "Exact outbound")
                    channel.approve_reply(inbound, review["approval"], "Exact outbound")
                    callback = submitted[0]["status_callback"]
                    target = urlsplit(callback).path + "?" + urlsplit(callback).query
                    status = dict(AccountSid=account, From=service, To=user, MessageSid=outbound, MessageStatus="sent")
                    self.assertEqual(request(target, urlencode(status)), (204, b""))
                    self.assertEqual(channel.inbox()["messages"][0]["reply_status"], "texting-provider-accepted")
                    incomplete = {key: value for key, value in status.items() if key != "To"}
                    self.assertEqual(request(target, urlencode({**incomplete, "MessageStatus": "delivered"})), (503, b""))
                    self.assertEqual(request(target + "&extra=1", urlencode(status)), (404, b""))
                    delivered = urlencode({**status, "MessageStatus": "delivered"})
                    self.assertEqual(request(target, delivered), (204, b""))
                    self.assertEqual(request(target, delivered), (204, b""))
                    self.assertEqual(validated[-1][0], callback)
                    self.assertEqual(channel.inbox()["messages"][0]["reply_status"], "texting-delivered")
                    pending_sid = "SM" + "1" * 32
                    pending = {**fields, "MessageSid": pending_sid, "Body": "Pending review"}
                    self.assertEqual(request("/sms/inbound", urlencode(pending)), (200, b"<Response/>"))
                    pending_review = channel.review_reply(pending_sid, "Never submitted")
                    self.assertEqual(pending_review["status"], "texting-review")

                    stop = {**fields, "MessageSid": "SM" + "d" * 32, "OptOutType": "STOP", "NumMedia": "1"}
                    self.assertEqual(request("/sms/inbound", urlencode(stop)), (200, b"<Response/>"))
                    self.assertEqual(channel.inbox(), {"status": "texting-disabled"})

                    reopened = adapter.channel(Path(directory) / "sms.sqlite", profile="profile-one",
                                               authorize=lambda **payload: True)
                    challenge = reopened.begin_phone_link()
                    fresh_link = {**link, "MessageSid": "SM" + "2" * 32, "Body": challenge["message"]}
                    self.assertEqual(request("/sms/inbound", urlencode(fresh_link)), (200, b"<Response/>"))
                    reopened.set_consent(True, proof=reopened.phone_link_review()["proof"])
                    self.assertEqual(request("/sms/inbound", urlencode(stop)), (200, b"<Response/>"))
                    self.assertEqual(reopened.consent_status(), "texting-enabled")
                    self.assertEqual(request("/sms/inbound", urlencode(pending)), (200, b"<Response/>"))
                    self.assertEqual(reopened.inbox()["messages"], [])
                    self.assertEqual(reopened.approve_reply(pending_sid, pending_review["approval"], "Never submitted"),
                                     {"status": "texting-refused"})

                    fresh = {**pending, "MessageSid": "SM" + "3" * 32}
                    self.assertEqual(request("/sms/inbound", urlencode(fresh)), (200, b"<Response/>"))
                    self.assertEqual(reopened.inbox()["messages"], [{"receipt": fresh["MessageSid"], "body": fresh["Body"]}])
                    self.assertEqual(request("/sms/inbound", urlencode({**stop, "MessageSid": "SM" + "4" * 32})),
                                     (200, b"<Response/>"))
                    self.assertEqual(reopened.inbox(), {"status": "texting-disabled"})
                    self.assertEqual(len(submitted), 1)
                finally:
                    server.shutdown()
                    worker.join(3)
                    self.assertFalse(worker.is_alive())

    def test_setup_status_projects_only_the_phone_verification_phase(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pair = dict(account='test', sender='+12025550101', destination='+12025550102')
            now = [1000]
            channel = TextChannel(root / 'sms.sqlite', **pair, profile='owner',
                                  verify=lambda event: event, clock=lambda: now[0])
            server = create_server(root / 'state', texting_channel=channel)
            worker = threading.Thread(target=server.serve_forever)
            worker.start()

            def status(token, command='texting-setup-status'):
                endpoint = f'127.0.0.1:{server.bound_port}'
                connection = http.client.HTTPConnection(endpoint, timeout=3)
                try:
                    connection.request('POST', '/api', json.dumps(dict(cmd=command)),
                        {'Content-Type': 'application/json', 'Origin': f'http://{endpoint}',
                         'Sec-Fetch-Site': 'same-origin', 'X-Imperium-Session': token})
                    response = connection.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    connection.close()

            try:
                self.assertEqual(status('wrong')[0], 403)
                self.assertEqual(status(server.token), (200, {'status': 'texting-disabled'}))
                challenge = channel.begin_phone_link()
                self.assertEqual(status(server.token), (200, {'status': 'texting-link-pending'}))
                self.assertEqual(channel.receive(dict(pair, receipt='verification', body=challenge['message'])),
                                 'link-proved')
                self.assertEqual(status(server.token), (200, {'status': 'texting-link-proved'}))
                self.assertEqual(status(server.token, 'texting-status'), (200, {'status': 'texting-disabled'}))
                now[0] += 300
                self.assertEqual(status(server.token), (200, {'status': 'texting-link-expired'}))
            finally:
                server.shutdown()
                worker.join(3)
                server.server_close()
                self.assertFalse(worker.is_alive())

    def test_profile_phone_possession_expires_and_does_not_grant_consent(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "sms.sqlite"
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            now = [1000]

            def verify(request):
                return request[1] if request[0] else None

            def open_channel(profile="owner", **override):
                return TextChannel(database, **{**binding, **override}, profile=profile, verify=verify,
                                   clock=lambda: now[0])

            legacy = open_channel(profile=None)
            legacy.set_consent(True)
            legacy.receive((True, {**binding, "receipt": "legacy", "body": "Legacy message"}))
            channel = open_channel()
            self.assertEqual(legacy.inbox(), {"status": "texting-disabled"})
            self.assertEqual(channel.inbox(), {"status": "texting-disabled"})
            with self.assertRaises(ValueError):
                open_channel(profile="other")
            with self.assertRaises(ValueError):
                open_channel(profile=None)
            with self.assertRaises(ValueError):
                channel.set_consent(True)
            first = channel.begin_phone_link()
            self.assertEqual(channel.begin_phone_link(), {"status": "texting-link-wait"})
            self.assertEqual((first["sender"], first["destination"], first["expires_in"]),
                             (binding["sender"], binding["destination"], 300))

            def incoming(receipt, body, authenticated=True, **override):
                return channel.receive((authenticated, {**binding, "receipt": receipt, "body": body, **override}))

            self.assertEqual(incoming("first", first["message"], authenticated=False), "refused")
            self.assertEqual(incoming("first", first["message"], destination="+12025550103"), "refused")
            self.assertEqual(incoming("first", first["message"], sender="+12025550103"), "refused")
            self.assertEqual(incoming("first", first["message"], account="wrong"), "refused")
            other_pair = open_channel(destination="+12025550103")
            with self.assertRaises(ValueError):
                other_pair.set_consent(True)
            now[0] += 300
            self.assertEqual(channel.phone_link_status(), "texting-link-expired")
            self.assertEqual(incoming("first", first["message"]), "link-ignored")
            proof = channel.begin_phone_link()
            self.assertEqual(incoming("second", proof["message"]), "link-proved")
            self.assertEqual(open_channel().phone_link_status(), "texting-link-proved")
            now[0] += 31
            self.assertEqual(open_channel().begin_phone_link(), {"status": "texting-link-wait"})
            self.assertEqual(channel.phone_link_status(), "texting-link-proved")
            self.assertEqual(channel.inbox(), {"status": "texting-disabled"})
            self.assertEqual(incoming("second", proof["message"]), "link-ignored")
            current_approval = channel.phone_link_review()["proof"]
            for invalid_approval in (None, "é", "0" * 64):
                with self.assertRaises(ValueError):
                    channel.set_consent(True, proof=invalid_approval)
                self.assertEqual(channel.inbox(), {"status": "texting-disabled"})
            channel.set_consent(True, proof=current_approval)
            with self.assertRaises(ValueError):
                channel.set_consent(True, proof=current_approval)
            self.assertEqual(channel.phone_link_status(), "texting-enabled")
            self.assertEqual(channel.inbox()["messages"], [])
            self.assertEqual(incoming("third", proof["message"]), "link-ignored")
            self.assertEqual(incoming("stop", "STOP"), "opted-out")
            with self.assertRaises(ValueError):
                channel.set_consent(True)
            another = channel.begin_phone_link()
            self.assertEqual(incoming("second", another["message"]), "duplicate")
            self.assertEqual(incoming("fourth", another["message"]), "link-proved")
            expiring_approval = channel.phone_link_review()["proof"]
            now[0] += 300
            with self.assertRaises(ValueError):
                channel.set_consent(True, proof=expiring_approval)
            self.assertEqual(channel.phone_link_status(), "texting-link-expired")

    def test_concurrent_profile_phone_enables_consume_one_proof(self):
        from concurrent.futures import ThreadPoolExecutor

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "sms.sqlite"
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            channels = [
                TextChannel(database, **binding, profile="owner", verify=lambda event: event)
                for _ in range(2)
            ]
            link = channels[0].begin_phone_link()
            self.assertEqual(channels[0].receive({**binding, "receipt": "proof", "body": link["message"]}),
                             "link-proved")
            proof = channels[0].phone_link_review()["proof"]
            start = threading.Barrier(2, timeout=5)

            def enable(channel):
                start.wait()
                try:
                    channel.set_consent(True, proof=proof)
                except ValueError as error:
                    return str(error)
                return "enabled"

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(list(pool.map(enable, channels)),
                                      ["enabled", "current phone approval required"])
            self.assertEqual(channels[1].phone_link_status(), "texting-enabled")
            channels[0].set_consent(False)
            with self.assertRaisesRegex(ValueError, "phone possession proof required"):
                channels[1].set_consent(True, proof=proof)
            self.assertEqual(channels[1].inbox(), {"status": "texting-disabled"})

    def test_reviewed_sms_pilot_shares_binding_with_owned_child_and_http_relay(self):
        import shutil
        from types import SimpleNamespace
        from urllib.parse import urlencode, urlsplit
        from wsgiref.simple_server import WSGIRequestHandler, make_server
        from imperium import native_setup, source_release
        from imperium.native_web import serve_sms_pilot_transport
        from imperium.text_channel import SmsPilotBinding
        from tools.owned_runtime import OwnedRuntime, verified_launcher

        class QuietHandler(WSGIRequestHandler):
            def log_message(self, *args):
                pass

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            profile = dict(format="imperium-twilio-pilot-v1", profile="test-profile",
                           account="AC" + "a" * 32, user_number="+12025550101", service_number="+12025550102",
                           inbound_url="https://pilot.example.test/inbound",
                           delivery_url="https://pilot.example.test/delivery")
            raw = json.dumps(profile, sort_keys=True).encode()
            pin = hashlib.sha256(raw).hexdigest()
            private_config = root / "sms-binding.json"
            private_config.write_bytes(raw)
            private_config.chmod(0o644)
            with self.assertRaises(ValueError):
                SmsPilotBinding.read_file(private_config, pin)
            private_config.chmod(0o600)
            binding = SmsPilotBinding.read_file(private_config, pin)
            link = root / "symlink.json"
            link.symlink_to(private_config)
            with self.assertRaises(OSError):
                SmsPilotBinding.read_file(link, pin)
            with self.assertRaises(ValueError):
                SmsPilotBinding.read(raw, "0" * 64)
            ambiguous = raw[:-1] + b', "profile":"different"}'
            with self.assertRaises(ValueError):
                SmsPilotBinding.read(ambiguous, hashlib.sha256(ambiguous).hexdigest())
            release = root / "release"
            import imperium.native_web
            base = Path(native_setup.__file__).resolve().parents[1]
            overlay = Path(imperium.native_web.__file__).resolve().parents[1]
            if overlay != base:
                staged_source = root / "staging" / "prototype"
                staged_source.mkdir(parents=True)
                for group in ("imperium", "ui", "fixtures", "chrome_extension"):
                    shutil.copytree(base / group, staged_source / group)
                for file in (overlay / "imperium").glob("*.py"):
                    shutil.copyfile(file, staged_source / "imperium" / file.name)
            else:
                staged_source = base
            with patch.object(native_setup, "PROTOTYPE", staged_source):
                source_release.build_source_release(release, root / "config", "https://example.instructure.com",
                                                    native_setup.new_public_key(), sms_pilot_sha256=pin)
            marker = (release / "bundle/sms-pilot.json").read_text()
            self.assertEqual(json.loads(marker), {"profile": "imperium-sms-pilot-release-v1", "binding_sha256": pin})
            self.assertNotIn(profile["user_number"], marker)
            digest = hashlib.sha256((release / "release.json").read_bytes()).hexdigest()
            self.assertEqual(verified_launcher(release, digest), release / "bundle/start-imperium")

            submitted, transports = [], []

            def create(**fields):
                submitted.append(fields)
                return SimpleNamespace(account_sid=binding.account, from_=fields["from_"], to=fields["to"],
                                       direction="outbound-api", sid="SM" + ("c" if len(submitted) == 1 else "e") * 32)

            drop_reply_receipt = False

            def relay_endpoint(state):
                owner_socket, child_socket = socket.socketpair()

                def create_on_relay(**fields):
                    receipt = create(**fields)
                    if drop_reply_receipt:
                        owner_socket.shutdown(socket.SHUT_RDWR)
                    return receipt

                worker = threading.Thread(target=serve_sms_pilot_transport, args=(owner_socket, raw, pin),
                                          kwargs={"create": create_on_relay})
                worker.start()
                transports.append(worker)
                return child_socket

            ordinary = OwnedRuntime(release, digest, root / "ordinary")
            try:
                ordinary_status = ordinary.start()
                self.assertEqual(ordinary_status["phase"], "running-reported")
                with urllib.request.urlopen(ordinary_status["url"], timeout=2) as page:
                    self.assertIn(b'name="imperium-setup-accounts" content=""', page.read())
                with self.assertRaises(Exception):
                    ordinary.canvas_auth_context()
                self.assertFalse((root / "ordinary" / "sms-pilot.sqlite3").exists())
                self.assertEqual(ordinary.stop()["phase"], "stopped")
            finally:
                ordinary.close()
            state = root / "state"
            from imperium.runtime import RuntimeFault
            for owner_pin, reason in (
                ("0" * 64, "owned-sms-pilot-release-pin"),
                (pin, "owned-sms-pilot-relay-missing"),
            ):
                unavailable_state = root / "unavailable"
                unavailable = OwnedRuntime(release, digest, unavailable_state,
                                           sms_enabled=True, sms_pilot_sha256=owner_pin)
                try:
                    with patch("tools.owned_runtime.subprocess.Popen") as spawn:
                        with self.assertRaisesRegex(RuntimeFault, "^" + reason + "$"):
                            unavailable.start()
                        spawn.assert_not_called()
                        self.assertFalse(unavailable_state.exists())
                        status = unavailable.status()
                        self.assertEqual(status["phase"], "stopped")
                        self.assertIsNone(status["url"])
                        self.assertFalse(status["owned_handle"])
                finally:
                    unavailable.close()
            foreign_raw = json.dumps({**profile, "profile": "different-profile"}, sort_keys=True).encode()
            foreign_pin = hashlib.sha256(foreign_raw).hexdigest()

            def foreign_relay(_state):
                relay_socket, child_socket = socket.socketpair()
                worker = threading.Thread(
                    target=serve_sms_pilot_transport, args=(relay_socket, foreign_raw, foreign_pin),
                    kwargs={"create": create},
                )
                worker.start()
                transports.append(worker)
                return child_socket

            mismatched_state = root / "mismatched-relay"
            mismatched = OwnedRuntime(release, digest, mismatched_state, sms_enabled=True,
                                      sms_pilot_sha256=pin, sms_socket_factory=foreign_relay)
            spawned = []
            real_popen = subprocess.Popen

            def record_child(*args, **kwargs):
                child = real_popen(*args, **kwargs)
                spawned.append(child)
                return child

            try:
                with patch("tools.owned_runtime.subprocess.Popen", side_effect=record_child):
                    with self.assertRaisesRegex(RuntimeFault, "^owned-runtime-start-unavailable$"):
                        mismatched.start()
                child, = spawned
                self.assertIsNotNone(child.returncode)
                self.assertTrue(child.stdin.closed)
                self.assertTrue(child.stdout.closed)
                status = mismatched.status()
                self.assertEqual(status["phase"], "cleanup-uncertain")
                self.assertIsNone(status["url"])
                self.assertFalse(status["child_alive"])
                self.assertFalse(status["owned_handle"])
                self.assertFalse((mismatched_state / "sms-pilot.sqlite3").exists())
                self.assertEqual(submitted, [])
            finally:
                mismatched.close()
            transports[-1].join(3)
            self.assertFalse(transports[-1].is_alive())

            owner = OwnedRuntime(release, digest, state, sms_enabled=True, sms_pilot_sha256=pin,
                                 sms_socket_factory=relay_endpoint)
            try:
                owner_status = owner.start()
                self.assertEqual(owner_status["phase"], "running-reported")
                with urllib.request.urlopen(owner_status["url"], timeout=2) as page:
                    html = page.read()
                    self.assertIn(b'name="imperium-setup-accounts" content="sms"', html)
                    self.assertNotIn(binding.user_number.encode(), html)
                    self.assertNotIn(binding.account.encode(), html)
                generation = owner.canvas_auth_context()["owner_generation"]

                def control(op, **fields):
                    return owner.canvas_auth_request(op, owner_generation=generation, **fields)

                def refusing_create(**fields):
                    self.fail("The relay must not submit a message")

                relay_channel, relay = binding.connect(state, validate=lambda url, fields, sig: sig == "test",
                                                       create=refusing_create, fetch=lambda sid: None,
                                                       authorize=lambda **fields: False)
                self.assertEqual((state / "sms-pilot.sqlite3").stat().st_mode & 0o777, 0o600)
                changed = json.dumps({**profile, "delivery_url": "https://other.example.test/delivery"}).encode()
                changed_binding = SmsPilotBinding.read(changed, hashlib.sha256(changed).hexdigest())
                with self.assertRaises(ValueError):
                    changed_binding.connect(state, validate=lambda *args: False, create=refusing_create,
                                            fetch=lambda sid: None, authorize=lambda **fields: False)
                with make_server("127.0.0.1", 0, relay, handler_class=QuietHandler) as server:
                    worker = threading.Thread(target=server.serve_forever)
                    worker.start()
                    try:
                        def webhook(path, fields, signature="test"):
                            with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as conn:
                                conn.request("POST", path, urlencode(fields), {
                                    "Content-Type": "application/x-www-form-urlencoded", "X-Twilio-Signature": signature})
                                response = conn.getresponse()
                                return response.status, response.read()

                        inbound = dict(AccountSid=binding.account, From=binding.user_number, To=binding.service_number,
                                       NumMedia="0", MessageSid="SM" + "a" * 32)
                        challenge = control("sms-link-begin", human_confirmed=True)
                        self.assertEqual(webhook("/inbound", {**inbound, "Body": challenge["message"]}),
                                         (200, b"<Response/>"))
                        reviewed = control("sms-link-status")
                        self.assertEqual(reviewed["status"], "texting-link-proved")
                        self.assertEqual(control("sms-link-enable", human_confirmed=True,
                                                 proof=reviewed["proof"])["status"], "texting-enabled")
                        inbound["MessageSid"] = "SM" + "b" * 32
                        self.assertEqual(webhook("/inbound", {**inbound, "Body": "Synthetic question"}),
                                         (200, b"<Response/>"))
                        review = control("sms-review", draft={"inbound": inbound["MessageSid"], "body": "Exact reply"})
                        outcome = control("sms-send", review=review, human_confirmed=True)
                        self.assertEqual(outcome["status"], "texting-provider-accepted")
                        self.assertEqual(len(submitted), 1)
                        callback = urlsplit(submitted[0]["status_callback"])
                        self.assertEqual(webhook(callback.path + "?" + callback.query,
                            dict(AccountSid=binding.account, From=binding.service_number, To=binding.user_number,
                                 MessageSid=outcome["provider_receipt"], MessageStatus="delivered")), (204, b""))
                        self.assertEqual(relay_channel.inbox()["messages"][0]["reply_status"], "texting-delivered")
                        uncertain_inbound = "SM" + "d" * 32
                        self.assertEqual(webhook("/inbound", {**inbound, "MessageSid": uncertain_inbound,
                                                            "Body": "Second synthetic question"}),
                                         (200, b"<Response/>"))
                        uncertain_draft = {"inbound": uncertain_inbound, "body": "Reply with lost receipt"}
                        uncertain_review = control("sms-review", draft=uncertain_draft)
                        drop_reply_receipt = True
                        uncertain = {"status": "texting-outcome-unknown"}
                        self.assertEqual(control("sms-send", review=uncertain_review, human_confirmed=True),
                                         uncertain)
                        self.assertEqual(len(submitted), 2)
                        self.assertEqual(control("sms-review", draft=uncertain_draft), uncertain)
                        self.assertEqual(control("sms-send", review=uncertain_review, human_confirmed=True),
                                         {"status": "texting-refused"})
                        self.assertEqual(len(submitted), 2)
                        self.assertEqual(owner.stop()["phase"], "stopped")
                        self.assertEqual(owner.start()["phase"], "running-reported")
                        generation = owner.canvas_auth_context()["owner_generation"]
                        self.assertEqual(control("sms-link-status"), {"status": "texting-enabled"})
                        self.assertEqual(control("sms-review", draft={"inbound": inbound["MessageSid"], "body": "Exact reply"}),
                                         {"status": "texting-delivered", "provider_receipt": outcome["provider_receipt"]})
                        self.assertEqual(control("sms-review", draft=uncertain_draft), uncertain)
                        import re
                        restart_url = owner.status()["url"].rstrip("/")
                        with urllib.request.urlopen(restart_url, timeout=3) as page:
                            token = re.search(rb'name="imperium-session" content="([^"]+)"', page.read())[1].decode()
                        inbox_request = urllib.request.Request(
                            restart_url + "/api", json.dumps({"cmd": "texting-inbox"}).encode(),
                            {"Origin": restart_url, "Sec-Fetch-Site": "same-origin",
                             "Content-Type": "application/json", "X-Imperium-Session": token},
                        )
                        with urllib.request.urlopen(inbox_request, timeout=3) as response:
                            old_inbox = json.load(response)
                        self.assertEqual(next(m["reply_status"] for m in old_inbox["messages"]
                                              if m["receipt"] == uncertain_inbound), "texting-outcome-unknown")
                        lost_callback = urlsplit(submitted[1]["status_callback"])
                        lost_path = lost_callback.path + "?" + lost_callback.query
                        terminal = dict(AccountSid=binding.account, From=binding.service_number,
                                        To=binding.user_number, MessageSid="SM" + "e" * 32,
                                        MessageStatus="delivered")
                        self.assertEqual(webhook(lost_path, terminal, signature="invalid")[0], 403)
                        self.assertEqual(control("sms-review", draft=uncertain_draft), uncertain)
                        for _ in range(2):
                            self.assertEqual(webhook(lost_path, terminal), (204, b""))
                        self.assertEqual(control("sms-review", draft=uncertain_draft),
                                         {"status": "texting-delivered", "provider_receipt": terminal["MessageSid"]})
                        self.check_reconciled_sms_inbox(restart_url, token, old_inbox, uncertain_inbound)
                        self.assertEqual(len(submitted), 2)
                    finally:
                        server.shutdown()
                        worker.join(3)
                        self.assertFalse(worker.is_alive())
                self.assertEqual(owner.stop()["phase"], "stopped")
                self.assertEqual(len(submitted), 2)
            finally:
                owner.close()
                for worker in transports:
                    worker.join(3)
                    self.assertFalse(worker.is_alive())

    def check_reconciled_sms_inbox(self, url, token, old_inbox, receipt):
        from tests.test_chat_start import _DRIVER

        driver = _DRIVER.split("(async()=>{")[0].replace(
            " setAttribute(){}", " get isConnected(){return !this.parent || this.parent.children.includes(this);}"
            "\n setAttribute(){}")
        driver += r"""
(async()=>{
 const assert=require("node:assert/strict");
 const fixture=JSON.parse(fs.readFileSync(0,"utf8"));
 const native=[];
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:q=>{native.push(q);}}}});
 const live=async packet=>{
   const response=await fetch(fixture.url+"/api",{
     method:"POST", headers:{"Origin":fixture.url,"Sec-Fetch-Site":"same-origin",
       "Content-Type":"application/json","X-Imperium-Session":fixture.token}, body:JSON.stringify(packet)
   });
   assert.equal(response.status,200);
   return response.json();
 };
 p.handlers["texting-inbox"]=()=>fixture.old_inbox;
 p.handlers["texting-request-draft"]=live;
 const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 const show=async()=>{
   p.get("chat-text").value="Show SMS inbox";
   await p.run("sendChat({preventDefault(){}})");
 };
 await show();
 const card=chat.children.find(node=>node.textContent.includes("Second synthetic question"));
 const check=walk(card).find(node=>node.textContent==="Check SMS delivery status");
 assert.ok(check);
 assert.match(card.textContent,/outcome is unknown/);
 await check.listeners.click();
 assert.match(card.textContent,/reported delivery/);
 assert.equal(check.isConnected,false);
 assert.equal(walk(card).some(node=>typeof node.listeners.submit==="function"),false);
 assert.deepEqual(p.calls.filter(q=>q.cmd==="texting-request-draft"),
   [{cmd:"texting-request-draft",inbound:fixture.receipt}]);
 p.handlers["texting-inbox"]=live;
 await show();
 const refreshed=chat.children.find(node=>node.textContent.includes("Second synthetic question"));
 assert.match(refreshed.textContent,/reported delivery/);
 assert.equal(walk(refreshed).some(node=>typeof node.listeners.submit==="function"),false);
 assert.deepEqual(native,[]);
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(
            ["node", "-e", driver, str(script)], text=True, capture_output=True, timeout=15,
            input=json.dumps(dict(url=url, token=token, old_inbox=old_inbox, receipt=receipt)),
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_relay_rejects_replay_and_keeps_provider_failure_uncertain(self):
        from imperium.native_web import _SmsRelayClient, owned_start_arguments, serve_sms_pilot_transport

        arguments = ["start", "state", "--owned-readiness", "--owned-auth-fd", "5",
                     "--owned-storage-fd", "6", "--owned-pdf-fd", "7", "--owned-sms-fd", "8"]
        self.assertEqual(owned_start_arguments(arguments, True, protected_enabled=True,
                                                pdf_enabled=True, sms_enabled=True), arguments[2:])
        for malformed, sms_enabled in ((arguments, False), (arguments[:-1] + ["5"], True),
                                       (arguments[:-2] + ["--other-fd", "8"], True)):
            with self.assertRaises(ValueError):
                owned_start_arguments(malformed, True, protected_enabled=True, pdf_enabled=True,
                                      sms_enabled=sms_enabled)

        profile = dict(format="imperium-twilio-pilot-v1", profile="test-profile",
                       account="AC" + "a" * 32, user_number="+12025550101", service_number="+12025550102",
                       inbound_url="https://pilot.example.test/inbound", delivery_url="https://pilot.example.test/delivery")
        raw = json.dumps(profile).encode()
        pin = hashlib.sha256(raw).hexdigest()
        requests = []

        def create(**fields):
            requests.append(fields)
            raise TimeoutError("synthetic uncertain provider response")

        relay_socket, desktop_socket = socket.socketpair()
        with relay_socket, desktop_socket:
            worker = threading.Thread(target=serve_sms_pilot_transport, args=(relay_socket, raw, pin),
                                      kwargs={"create": create})
            worker.start()
            try:
                client = _SmsRelayClient(desktop_socket, pin)
                fields = dict(account=profile["account"], sender=profile["service_number"],
                              recipient=profile["user_number"], body="Exact reply", operation="a" * 32)
                self.assertIsNone(client.submit(**fields))
                self.assertIsNone(client.submit(**fields))
                self.assertEqual(len(requests), 1)
            finally:
                desktop_socket.close()
                worker.join(3)
                self.assertFalse(worker.is_alive())

        relay_socket, desktop_socket = socket.socketpair()
        with relay_socket, desktop_socket:
            worker = threading.Thread(target=serve_sms_pilot_transport, args=(relay_socket, raw, pin),
                                      kwargs={"create": create})
            worker.start()
            try:
                with self.assertRaises(ValueError):
                    _SmsRelayClient(desktop_socket, "0" * 64)
            finally:
                desktop_socket.close()
                worker.join(3)
                self.assertFalse(worker.is_alive())
            self.assertEqual(len(requests), 1)

    def test_sms_answer_checks_exact_origin_before_inference_and_consent_before_publication(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            channel = TextChannel(root / "sms.sqlite", **binding, verify=lambda event: event)
            channel.set_consent(True)
            channel.receive({**binding, "receipt": "origin", "body": "Synthetic question"})
            server = create_server(root / "state", texting_channel=channel)
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            origin = f"http://127.0.0.1:{server.bound_port}"

            def answer(body):
                with closing(http.client.HTTPConnection("127.0.0.1", server.bound_port, timeout=4)) as conn:
                    conn.request("POST", "/api", json.dumps({
                        "cmd": "texting-answer", "inbound": "origin", "body": body, "text": "Edited question",
                    }), {"Content-Type": "application/json", "Origin": origin,
                         "Sec-Fetch-Site": "same-origin", "X-Imperium-Session": server.token})
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    return json.loads(response.read())

            def complete(_prompt):
                channel.set_consent(False)
                return SimpleNamespace(content='{"reply":"Suppressed after opt out"}', elapsed_seconds=0.01)

            try:
                with patch.object(server.companion.runtime, "complete", side_effect=complete) as inference:
                    self.assertEqual(answer("Altered origin"), {"status": "texting-refused"})
                    inference.assert_not_called()
                    self.assertEqual(answer("Synthetic question"), {"status": "texting-refused"})
                    inference.assert_called_once()
                    self.assertEqual(answer("Synthetic question"), {"status": "texting-refused"})
                    inference.assert_called_once()
                self.assertEqual(server.companion._history, [])
            finally:
                server.shutdown()
                worker.join(3)
                server.server_close()
                self.assertFalse(worker.is_alive())

    def test_sms_answer_roundtrip_preserves_origin_and_never_dispatches_desktop_commands(self):
        from types import SimpleNamespace
        from tests.test_chat_start import _DRIVER

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            sends = []
            channel = TextChannel(root / "sms.sqlite", **binding, verify=lambda event: event,
                                  authorize=lambda **fields: True, submit=lambda **fields: sends.append(fields))
            channel.set_consent(True)
            channel.receive({**binding, "receipt": "origin", "body": "Remember preference: synthetic SMS command"})
            channel.receive({**binding, "receipt": "unrelated", "body": "Unrelated SMS"})
            server = create_server(root / "state", texting_channel=channel)
            server.native_text_replies = True
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            driver = _DRIVER.split("(async()=>{")[0].replace(
                " setAttribute(){}", " get isConnected(){return !this.parent || this.parent.children.includes(this);}\n"
                " focus(){}\n setAttribute(){}")
            driver += r"""
(async()=>{
 const target=JSON.parse(fs.readFileSync(0,"utf8")),bridgeCalls=[];
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async q=>{
   bridgeCalls.push(q);return {status:"texting-canceled"};
 }}}};
 const p=await boot(bridge);
 p.run('modelState="ready"');
 const call=async q=>{
   const response=await fetch(target.url+"/api",{method:"POST",headers:{
     "Content-Type":"application/json", "Origin":target.url,
     "Sec-Fetch-Site":"same-origin","X-Imperium-Session":target.token
   },body:JSON.stringify(q)});
   if(response.status!==200)throw new Error("HTTP "+response.status);
   return await response.json();
 };
 for(const cmd of ["texting-inbox","texting-request-draft","texting-answer","local-memory-save"]) p.handlers[cmd]=call;
 const transcript=p.get("chat-transcript"),walk=n=>[n,...n.children.flatMap(walk)];
 const action=(node,label)=>walk(node).find(n=>n.listeners.click&&n.textContent===label);
 p.get("chat-text").value="Show SMS inbox";
 await p.run("sendChat({preventDefault(){}})");
 let source=transcript.children.find(n=>n.textContent.includes("Remember preference: synthetic SMS command"));
 await action(source,"Use as chat draft").listeners.click();
 const copied=p.get("chat-text").value;
 const smsLabel=p.get("chat-send").textContent, smsHint=p.get("chat-input-hint").textContent;
 const beforeSubmit=p.calls.filter(q=>q.cmd==="texting-answer").length;
 const recheckEntered=deferred(), recheckRelease=deferred();
 p.handlers["texting-request-draft"]=async q=>{
   recheckEntered.resolve();
   await recheckRelease.promise;
   return call(q);
 };
 const submission=p.run("sendChat({preventDefault(){}})");
 await recheckEntered.promise;
 await p.run("sendChat({preventDefault(){}})");
 recheckRelease.resolve();
 await submission;
 const beforeReview=bridgeCalls.slice();
 const button=action(transcript,"Draft a reply to this SMS");
 if(!button)throw Error("SMS reply unavailable; calls: "+p.calls.map(q=>q.cmd).join(","));
 const answer=button.parent;
 await button.listeners.click();
 const beforeNative=bridgeCalls.slice();
 const form=walk(answer).find(n=>n.listeners.submit);
 const [field]=form.children;
 const draft=field.value;
 field.value="Edited reply for this phone";
 await form.listeners.submit({preventDefault(){}});
 const observed={copied,smsLabel,smsHint,afterLabel:p.get("chat-send").textContent,
   beforeSubmit,beforeReview,beforeNative,draft,bridgeCalls:bridgeCalls.slice(),
   commands:p.calls.map(q=>q.cmd),reads:p.calls.filter(q=>q.cmd==="texting-request-draft"),chat:p.calls.filter(q=>q.cmd==="texting-answer")};
 if(target.checkMalformed){
   const assert=require("node:assert/strict");
   p.handlers["texting-request-draft"]=call;
   await action(source,"Use as chat draft").listeners.click();
   p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   const before=p.calls.length;
   await p.run("sendChat({preventDefault(){}})");
   assert.deepEqual(p.calls.slice(before).map(q=>q.cmd),["texting-request-draft"]);
   assert.equal(p.get("chat-text").value,"");
   assert.doesNotMatch(transcript.textContent,/Remember preference: synthetic SMS command/);
   await p.run("showSMSInbox()");
   source=transcript.children.find(n=>n.textContent.includes("Remember preference: synthetic SMS command"));
   assert.ok(source);
   p.handlers["texting-request-draft"]=call;
   await action(source,"Use as chat draft").listeners.click();
   for (const eligibility of [{}, {reply_status:"texting-provider-accepted"}]) {
     const description=Object.keys(eligibility).length ? "terminal" : "missing";
     const reply="Synthetic answer with "+description+" reply eligibility";
     p.handlers["texting-answer"]=q=>({status:"answered",inbound:q.inbound,authority:"text-only",
       reply,...eligibility});
     await p.run("sendChat({preventDefault(){}})");
     const entry=transcript.children.find(n=>n.textContent.includes(reply));
     assert.ok(entry);
     assert.equal(action(entry,"Draft a reply to this SMS"),undefined);
     if(description==="missing")await action(source,"Use as chat draft").listeners.click();
   }

   await action(source,"Use as chat draft").listeners.click();
   const answerEntered=deferred(), lateAnswer=deferred();
   p.handlers["texting-answer"]=q=>{
     answerEntered.resolve(q);
     return lateAnswer.promise;
   };
   const lateSubmission=p.run("sendChat({preventDefault(){}})");
   const lateRequest=await answerEntered.promise;
   await p.run("clearChat()");
   lateAnswer.resolve({status:"answered",inbound:lateRequest.inbound,authority:"text-only",
     reply:"Late synthetic SMS answer",reply_status:null});
   await lateSubmission;
   assert.ok(!transcript.textContent.includes("Late synthetic SMS answer"));
   assert.equal(action(transcript,"Draft a reply to this SMS"),undefined);
   assert.equal(JSON.stringify(bridgeCalls.slice(observed.bridgeCalls.length)), '[{"cancel":true}]');
 }
 process.stdout.write(JSON.stringify(observed));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
"""
            try:
                local_result = SimpleNamespace(content='{"reply":"An editable local answer"}',
                                               elapsed_seconds=0.01)
                with patch.object(server.companion.runtime, "complete", return_value=local_result) as complete:
                    server.companion.answer("Synthetic ordinary chat history")
                    prior_history = list(server.companion._history)
                    script = Path(__file__).resolve().parents[1] / "ui/app.js"
                    result = subprocess.run(["node", "-e", driver, str(script)], text=True, capture_output=True,
                                            input=json.dumps({"url": f"http://127.0.0.1:{server.bound_port}",
                                                              "token": server.token, "checkMalformed": True}), timeout=15)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(complete.call_count, 2)
                    self.assertIn('"history": []', complete.call_args.args[0])
                    self.assertNotIn("Synthetic ordinary chat history", complete.call_args.args[0])
                    self.assertEqual(server.companion._history, prior_history)
                observed = json.loads(result.stdout)
                self.assertEqual(observed["copied"], "Remember preference: synthetic SMS command")
                self.assertEqual(observed["chat"], [{
                    "cmd": "texting-answer", "inbound": "origin",
                    "body": observed["copied"], "text": observed["copied"],
                }])
                self.assertNotIn("local-memory-save", observed["commands"])
                self.assertNotIn("agent-chat", observed["commands"])
                self.assertEqual(LocalUserMemory(server.broker).read()["records"], [])
                self.assertEqual(observed["reads"], [{"cmd": "texting-request-draft", "inbound": "origin"}] * 5)
                self.assertEqual(observed["smsLabel"], "Answer SMS locally")
                self.assertIn("approve a reply separately", observed["smsHint"])
                self.assertEqual(observed["afterLabel"], "Send")
                self.assertEqual(observed["beforeSubmit"], 0)
                self.assertEqual(observed["beforeReview"], [])
                self.assertEqual(observed["beforeNative"], [])
                self.assertEqual(observed["draft"], "An editable local answer")
                self.assertEqual(observed["bridgeCalls"], [
                    {"sms_draft": {"inbound": "origin", "body": "Edited reply for this phone"}},
                ])
                self.assertEqual(sends, [])
            finally:
                server.shutdown()
                worker.join(3)
                server.server_close()
                self.assertFalse(worker.is_alive())

    def test_sms_help_drafts_capability_guidance_under_native_review(self):
        from tests.test_chat_start import _DRIVER

        driver = _DRIVER.split("(async()=>{")[0].replace(
            " setAttribute(){}", " get isConnected(){return !this.parent || this.parent.children.includes(this);}"
            "\n setAttribute(){}")
        driver += r"""
(async()=>{
 const assert=require("node:assert/strict");
 for(const mode of ["current","changed","no-native","terminal"]){
   const native=[];
   const bridge={messageHandlers:{canvasAssignment:{postMessage:async request=>{
     native.push(request);return {status:"texting-canceled"};
   }}}};
   const p=await boot(bridge,"sms canvas");
   let reads=0;
   p.handlers["texting-inbox"]=()=>({status:"texting-inbox",native_reply:mode!=="no-native",messages:[
     {receipt:"help",body:" HELP ",reply_status:mode==="terminal"?"texting-delivered":undefined},
     {receipt:"ordinary",body:"Please help me"}]});
   p.handlers["texting-request-draft"]=q=>{
     assert.equal(q.inbound,"help");
     reads++;
     return {status:"texting-chat-draft",inbound:"help",body:mode==="changed"&&reads===2?"Different wording":" HELP "};
   };
   p.get("chat-text").value="Show SMS inbox";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
   const controls=walk(chat).filter(node=>node.listeners.click&&node.textContent==="Draft SMS help reply");
   assert.equal(controls.length,mode==="no-native"||mode==="terminal"?0:1);
   assert.deepEqual(native,[]);
   if(!controls.length)continue;
   const control=controls[0];
   await control.listeners.click();
   const form=walk(control.parent).filter(node=>node.listeners.submit).at(-1);
   const editor=form.children[0];
   assert.match(editor.value,/daily briefing.*Who teaches my class.*Text STOP/s);
   assert.doesNotMatch(editor.value,/Google Calendar/);
   assert.deepEqual(native,[]);
   editor.value="Reviewed help wording";
   await form.listeners.submit({preventDefault(){}});
   assert.deepEqual(JSON.parse(JSON.stringify(native)),mode==="changed"?[]:[
     {sms_draft:{inbound:"help",body:"Reviewed help wording"}}]);
   assert.equal(reads,2);
   assert.ok(p.calls.every(q=>["model-status","texting-inbox","texting-request-draft"].includes(q.cmd)));
 }
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sms_inbox_refresh_reuses_current_cards_and_retires_changed_receipts(self):
        from tests.test_chat_start import _DRIVER

        driver = _DRIVER.split("(async()=>{")[0].replace(
            " setAttribute(){}", " get isConnected(){return !this.parent || this.parent.children.includes(this);}"
            "\n focus(){}\n setAttribute(){}")
        driver += r"""
(async()=>{
 const assert=require("node:assert/strict");
 const native=[], setupResult=deferred();
 const p=await boot({messageHandlers:{canvasAssignment:{postMessage:q=>{
   native.push({...q});
   return setupResult.promise;
 }}}},"sms");
 let messages=[{receipt:"original",body:"Original text"}];
 p.handlers["texting-inbox"]=()=>({status:"texting-inbox",native_reply:true,messages});
 const show=()=>p.run("showSMSInbox()");
 const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
 const cards=()=>chat.children.filter(node=>node.textContent.startsWith("Incoming SMS"));
 await show();
 const [card]=cards();
 const editor=walk(card).find(node=>node.listeners.submit).children[0];
 editor.value="Unsaved wording";
 messages=[{receipt:"new",body:"New text"},...messages];
 await show();
 await show();
 assert.equal(cards().length,2);
 assert.ok(cards().includes(card));
 assert.equal(editor.value,"Unsaved wording");
 const failed=deferred();
 p.handlers["texting-inbox"]=()=>failed.promise;
 const waiting=show();
 assert.match(p.get("chat-activity").textContent,/Reading the SMS inbox/);
 failed.resolve({status:"texting-inbox",messages:[{receipt:"new",body:null}]});
 await waiting;
 assert.equal(p.get("chat-activity").textContent,"");
 assert.match(chat.textContent,/could not be loaded.*retry/);
 assert.equal(cards().length,2);
 assert.ok(cards().includes(card));
 assert.equal(editor.value,"Unsaved wording");
 p.handlers["texting-inbox"]=()=>({status:"texting-inbox",native_reply:true,messages});
 messages=[{...messages[1],reply_status:"texting-delivered"}];
 await show();
 assert.equal(cards().length,1);
 assert.equal(card.isConnected,false);
 assert.match(cards()[0].textContent,/reported delivery/);
 assert.doesNotMatch(chat.textContent,/New text/);
 assert.ok(!walk(cards()[0]).some(node=>node.listeners.submit));
 messages=[{...messages[0],reply_status:"texting-provider-accepted"}];
 await show();
 const delivery=walk(cards()[0]).find(node=>node.textContent==="Check SMS delivery status");
 const stale=deferred();
 p.handlers["texting-inbox"]=()=>stale.promise;
 const refreshing=show();
 p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
 await delivery.listeners.click({});
 assert.equal(cards().length,0);
 const activityAfterDisable=p.get("chat-activity").textContent;
 stale.resolve({status:"texting-inbox",messages:[{receipt:"stale",body:"Revoked text"}]});
 await refreshing;
 assert.doesNotMatch(chat.textContent,/Revoked text/);
 assert.equal(activityAfterDisable,"");
 p.handlers["texting-inbox"]=()=>({status:"texting-inbox",messages});
 await show();
 const use=walk(cards()[0]).find(node=>node.textContent==="Use as chat draft");
 p.handlers["texting-request-draft"]=()=>({status:"texting-chat-draft",inbound:messages[0].receipt,body:messages[0].body});
 await use.listeners.click();
 assert.equal(p.get("chat-text").value,messages[0].body);
 p.handlers["texting-inbox"]=()=>({status:"texting-unavailable"});
 await show();
 assert.equal(cards().length,0);
 assert.equal(p.get("chat-text").value,"");
 assert.match(chat.textContent,/requires a configured phone connection/);
 p.handlers["texting-inbox"]=()=>({status:"texting-inbox",messages});
 await show();
 const useAfterReconnect=walk(cards()[0]).find(node=>node.textContent==="Use as chat draft");
 p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
 await useAfterReconnect.listeners.click();
 assert.equal(cards().length,0);
 assert.equal(p.get("chat-text").value,"");
 p.handlers["texting-inbox"]=()=>({status:"texting-inbox",native_setup:true,messages:[]});
 await show();
 await show();
 assert.equal(chat.children.filter(node=>node.textContent.includes("There are no SMS messages to review")).length,1);
 assert.match(chat.textContent,/Text HELP or Show my daily briefing/);
 assert.match(chat.textContent,/Text STOP/);
 const managers=()=>walk(chat).filter(node=>node.textContent==="Manage SMS"&&node.listeners.click);
 assert.equal(managers().length,1);
 const [manage]=managers();
 const reviewing=manage.listeners.click();
 assert.equal(manage.disabled,true);
 await show();
 assert.deepEqual(managers(),[manage]);
 await manage.listeners.click();
 assert.deepEqual(native,[{sms_setup:true}]);
 setupResult.resolve({status:"texting-canceled"});
 await reviewing;
 assert.equal(manage.disabled,false);
 assert.match(chat.textContent,/SMS setup closed/);
 p.handlers["texting-inbox"]=()=>({status:"texting-disabled",native_setup:true});
 await show();
 assert.deepEqual(managers(),[manage]);

 p.handlers["texting-inbox"]=()=>({status:"texting-inbox",messages});
 await show();
 assert.equal(cards().length,1);
 assert.doesNotMatch(chat.textContent,/There are no SMS messages to review/);
 assert.equal(managers().length,0);
 assert.ok(p.calls.every(q=>["model-status","texting-inbox","texting-request-draft"].includes(q.cmd)));
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_inbox_refreshes_one_sms_delivery_status_without_resending(self):
        from tests.test_chat_start import _DRIVER

        driver = _DRIVER.split("(async()=>{")[0].replace(
            " setAttribute(){}", " get isConnected(){return !this.parent || this.parent.children.includes(this);}"
            "\n setAttribute(){}")
        driver += r"""
(async()=>{
 const assert=require("node:assert/strict");
 for(const mode of ["delivered","changed","disabled"]){
   const p=await boot();
   p.handlers["texting-inbox"]=()=>({status:"texting-inbox",messages:[
     {receipt:"current",body:"Synthetic request",reply_status:"texting-provider-accepted"}]});
   p.handlers["texting-request-draft"]=()=>mode==="disabled"?{status:"texting-disabled"}:{
     status:"texting-chat-draft",inbound:"current",body:mode==="changed"?"Other wording":"Synthetic request",
     reply_status:"texting-delivered"};
   p.get("chat-text").value="Show SMS inbox";
   await p.run("sendChat({preventDefault(){}})");
   const chat=p.get("chat-transcript"), walk=node=>[node,...node.children.flatMap(walk)];
   const control=walk(chat).find(node=>node.textContent==="Check SMS delivery status");
   assert.ok(control);
   assert.match(chat.textContent,/Delivery is unconfirmed/);
   await control.listeners.click();
   assert.deepEqual(p.calls.filter(q=>q.cmd.startsWith("texting-")),
     [{cmd:"texting-inbox"},{cmd:"texting-request-draft",inbound:"current"}]);
   if(mode==="delivered"){
     assert.match(chat.textContent,/reported delivery/);
     assert.doesNotMatch(chat.textContent,/Delivery is unconfirmed/);
     assert.equal(control.isConnected,false);
   } else if(mode==="changed"){
     assert.match(chat.textContent,/could not be confirmed/);
     assert.doesNotMatch(chat.textContent,/reported delivery/);
   } else {
     assert.match(chat.textContent,/Texting is off/);
     assert.doesNotMatch(chat.textContent,/Synthetic request/);
   }
 }
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        script = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(script)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_sms_source_workflows_require_explicit_review_and_current_receipt(self):
        from tests.test_chat_start import _DRIVER

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binding = {"account": "test", "sender": "+12025550101", "destination": "+12025550102"}
            channel = TextChannel(root / "sms.sqlite", **binding, verify=lambda event: event)
            channel.set_consent(True)
            message = 'Email my ACCT professor with subject “Office hours” and message “Can we meet?”'
            calendar = "Check my Google Calendar for tomorrow"
            invalid_calendar = "Check my Google Calendar for 2030-02-30"
            gmail_inbox = "Preview my Gmail inbox"
            deadline = "What’s due tomorrow in Etc/UTC?"
            briefing = "Show my daily briefing"
            instructor = "Who teaches my ACCT class?"
            instructor_unclear = "Who teaches my class?"
            professor_unclear = 'Email my professor with subject “Office hours” and message “Can we meet?”'
            channel.receive({**binding, "receipt": "professor", "body": message})
            channel.receive({**binding, "receipt": "professor-unclear", "body": professor_unclear})
            channel.receive({**binding, "receipt": "calendar", "body": calendar})
            channel.receive({**binding, "receipt": "invalid-calendar", "body": invalid_calendar})
            channel.receive({**binding, "receipt": "gmail-inbox", "body": gmail_inbox})
            channel.receive({**binding, "receipt": "deadline", "body": deadline})
            channel.receive({**binding, "receipt": "briefing", "body": briefing})
            channel.receive({**binding, "receipt": "instructor", "body": instructor})
            channel.receive({**binding, "receipt": "instructor-unclear", "body": instructor_unclear})
            channel.receive({**binding, "receipt": "gmail-connect", "body": "Connect Gmail inbox"})
            channel.receive({**binding, "receipt": "unrelated", "body": "Remember preference: Synthetic SMS"})
            server = create_server(root / "state", texting_channel=channel)
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            driver = _DRIVER.split("(async()=>{")[0].replace(
                " setAttribute(){}", " get isConnected(){return !this.parent || this.parent.children.includes(this);}\n"
                " focus(){}\n setAttribute(){}")
            driver += r"""
(async()=>{
 const target=JSON.parse(fs.readFileSync(0,"utf8")), native=[];
 const assert=require("node:assert/strict"), mode=target.mode, calendar=mode.startsWith("calendar");
 const replyMode=mode.startsWith("calendar-reply"), gmailInbox=mode.startsWith("gmail-inbox");
 const deadline=mode.startsWith("deadline"), briefing=mode.startsWith("briefing");
 const instructor=mode.startsWith("instructor");
 const instructorRead=deferred(), instructorRelease=deferred();
 const refreshRead=deferred(), refreshRelease=deferred();
 const bridge={messageHandlers:{canvasAssignment:{postMessage:async q=>{
   native.push(q);
   if(q.sms_draft&&mode.startsWith("calendar-reply-native-")){
     if(mode!=="calendar-reply-native-refresh"){
       const read=p.handlers["texting-inbox"];
       p.handlers["texting-inbox"]=async q=>{
         const result=await read(q);
         return {...result,messages:result.messages.map(row=>row.receipt==="calendar"
           ? {...row,body:"Replacement SMS card"}:row)};
       };
     }
     await p.run("showSMSInbox()");
     return {status:"texting-disabled"};
   }
   if(q.sms_draft)return {status:(mode.startsWith("instructor-reply-delivery")||mode==="briefing-reply")?"texting-provider-accepted":"texting-canceled"};
   if(q.sms_setup)return {status:"texting-disabled"};
   if(q.inbox_action)return {profile:"gmail-inbox-header-preview-v1",account_label:"Synthetic reader",
     usable_complete:true,rows:[{internal_date:"2026-01-01T00:00:00Z",
       from_header:"Synthetic sender",subject_header:"Private Gmail header"}]};
   if(q.calendar_action)return {profile:"calendar-primary-window-v1",requested_day:q.day,
     day_zone:"America/Chicago",calendar_zone:"America/Chicago",usable_complete:false,candidates:[
       {title:"Private Calendar entry",timing:{kind:"all-day",start:q.day,end_exclusive:"2030-01-01",zone:"America/Chicago"},
        status:"confirmed",blocks_time:true}]};
   if((q.course_clue&&mode==="professor-result-courses")||
      (q.syllabus_course_id&&mode==="professor-result-syllabus")||
      (q.refresh_professor_ticket&&mode==="professor-result-refresh")){
     p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   }
   if(q.course_clue)return {profile:"canvas-discover-courses-v1",course_clue:q.course_clue,
     origin:"https://school.example.test",coverage_complete:false,matches:/^professor-(retry|browser)-/.test(mode)?[]:[{course_id:"82",code:"ACCT",name:"Accounting"}]};
   if(q.instructor_only&&mode==="instructor-choice-late"){
     instructorRead.resolve();
     await instructorRelease.promise;
   }
   if(q.instructor_only)return {profile:"canvas-instructor-names-v1",origin:"https://school.example.test",
     course_id:"82",resource_sha256:"a".repeat(64),teachers:[{name:"Professor",section_id:"3",matches_section:true}]};
   if(q.refresh_professor_ticket&&mode.endsWith("-inflight")){
     refreshRead.resolve();
     await refreshRelease.promise;
   }
   if(q.refresh_professor_ticket)return {profile:"canvas-discover-syllabus-v1",origin:"https://school.example.test",
     course_id:"82",draft_ticket:"e".repeat(32),contacts:[],student_sections:["3"],
     resource_sha256:"b".repeat(64),teachers:[{name:"Refreshed Professor",address:"fresh@example.test",section_id:"3"}]};
   if(q.calendar_day){
     if(mode==="professor-date-result-disabled"){
       p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
     }
     return {profile:"canvas-course-calendar-candidates-v1",origin:"https://school.example.test",
       course_id:"82",day:q.calendar_day,course_time_zone:"UTC",section_id:"3",coverage_complete:false,omitted_count:0,
       resource_sha256:"a".repeat(64),candidates:[{locator:"/0",event_id:"1",title:"Synthetic class meeting",
         start_at:q.calendar_day+"T16:00:00Z",end_at:q.calendar_day+"T17:00:00Z"}]};
   }
   if(q.file_ticket){
     if(mode==="professor-file-result-disabled"){
       p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
     }
     return {profile:"canvas-syllabus-file-metadata-v1",origin:"https://school.example.test",
       course_id:"82",file_id:"91",bytes_admitted:false,pdf_bytes_verified:false,
       display_name:"Synthetic linked syllabus",declared_mime:"application/pdf",
       declared_size:800,access:"visible"};
   }
   if(q.syllabus_course_id)return {profile:"canvas-discover-syllabus-v1",origin:"https://school.example.test",
     course_id:"82",draft_ticket:"d".repeat(32),contacts:[],course_time_zone:"UTC",student_sections:["3"],
     resource_sha256:"a".repeat(64),file_ticket:"f".repeat(32),file_references:["91"],teachers:[{name:"Professor",address:"teacher@example.test",section_id:"3"}]};
   if(q.gmail_action==="status"&&mode==="professor-sender-stop"){
     p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
     return {profile:"canvas-connection-message-v1",message:"Gmail connected as student@example.test"};
   }
   if(q.message_body)return {profile:"canvas-gmail-send-result-v1",status:mode.startsWith("professor-outcome-")?"outcome-unknown":mode.startsWith("professor-recover-")?"review-unavailable":"review-cleared"};
   return null;
 }}}};
 const configured=mode==="unconfigured"||mode==="instructor-unconfigured"?"":mode==="gmail-inbox-unconfigured"?"canvas gmail google-calendar":
   "canvas gmail google-calendar gmail-inbox sms";
 const p=await boot(bridge,configured);
 if(mode.startsWith("calendar-reply-native-")){
   p.handlers["texting-status"]=async ()=>{
     if(mode.endsWith("-superseded"))await p.run("showSMSInbox()");
     return {status:mode.endsWith("-enabled")||mode.endsWith("-refresh")?"texting-enabled":"texting-disabled"};
   };
 }
 const call=async q=>{
   const response=await fetch(target.url+"/api",{method:"POST",headers:{
     "Content-Type":"application/json","Origin":target.url,
     "Sec-Fetch-Site":"same-origin","X-Imperium-Session":target.token
   },body:JSON.stringify(q)});
   if(response.status!==200)throw Error("HTTP "+response.status);
   return response.json();
 };
 p.handlers["texting-inbox"]=async q=>({...await call(q), native_reply:replyMode||mode.startsWith("instructor-reply")||mode.startsWith("briefing-reply")||mode.startsWith("deadline-reply"), native_setup:mode==="retire-answer"});
 p.handlers["texting-request-draft"]=call;
 const say=async text=>{p.get("chat-text").value=text;await p.run("sendChat({preventDefault(){}})");};
 const transcript=p.get("chat-transcript"), walk=n=>[n,...n.children.flatMap(walk)];
 const action=(node,label)=>walk(node).find(n=>n.listeners.click&&n.textContent.startsWith(label));
 await say("Show SMS inbox");
 assert.equal(native.length,0);
 const source=transcript.children.find(n=>n.textContent.includes(target.message));
 const courseRequest={course_clue:"ACCT",sms_origin:{
   inbound:mode.startsWith("instructor-clarify")?"instructor-unclear":instructor?"instructor":
     mode.startsWith("professor-clarify")?"professor-unclear":"professor",body:target.message}};
 const unrelated=transcript.children.find(n=>n.textContent.includes("Remember preference:"));
 assert.equal(action(unrelated,"Review as professor email request"),undefined);
 if(gmailInbox){
   const connect=transcript.children.find(n=>n.textContent.includes("Connect Gmail inbox"));
   assert.ok(connect);
   assert.equal(action(connect,"Review as Gmail inbox request"),undefined);
 }
 const inspect=action(source,calendar?"Review as Calendar request":
   gmailInbox?"Review as Gmail inbox request":deadline?"Review as deadline request":briefing?"Review as briefing request":instructor?"Review as instructor lookup":"Review as professor email request");
 if(mode.startsWith("composer-")){
   const composer=p.get("chat-text");
   const use=action(source,"Use as chat draft");
   if(mode==="composer-open-changed"){
     p.handlers["texting-request-draft"]=async q=>({...await call(q),body:"Unreviewed replacement"});
     await use.listeners.click();
     assert.equal(composer.value,"");
     assert.equal(p.run("pendingSMSChatDraft"),null);
     return;
   }
   let checks=0;
   const staleRead=async q=>{
     if(++checks!==1)return call(q);
     await p.run("showSMSInbox()");
     return {status:"texting-disabled"};
   };
   if(mode==="composer-open-refresh")p.handlers["texting-request-draft"]=staleRead;
   await use.listeners.click();
   assert.equal(composer.value,target.message);
   if(mode==="composer-open-refresh"){
     assert.equal(checks,2);
     assert.equal(source.isConnected,true);
     return;
   }
   p.run('modelState="ready"');
   p.handlers["texting-request-draft"]=mode==="composer-submit-refresh"?staleRead:
     mode==="composer-submit-changed"?async q=>({...await call(q),body:"Replacement SMS"}):
       ()=>({status:"texting-disabled"});
   p.handlers["texting-answer"]=q=>({status:"answered",inbound:q.inbound,authority:"text-only",
     reply:"Synthetic composer answer",reply_status:null});
   await p.run("sendChat({preventDefault(){}})");
   if(mode==="composer-submit-refresh"){
     assert.equal(checks,3);
     assert.match(transcript.textContent,/Synthetic composer answer/);
     assert.equal(p.calls.filter(q=>q.cmd==="texting-answer").length,1);
   }else{
     assert.equal(source.isConnected,false);
     assert.equal(p.calls.filter(q=>q.cmd==="texting-answer").length,0);
   }
   assert.equal(composer.value,"");
   assert.equal(p.run("pendingSMSChatDraft"),null);
   return;
 }
 if(mode==="retire-answer"||mode==="refresh-answer"||mode==="receipt-changed-after-answer"){
   p.run('modelState="ready"');
   const use=action(source,"Use as chat draft");
   if(mode==="refresh-answer"){
     await use.listeners.click();
     p.handlers["texting-answer"]=q=>({status:"answered",inbound:q.inbound,authority:"text-only",
       reply:"CURRENT_SMS_ANSWER",reply_status:null});
     await p.run("sendChat({preventDefault(){}})");
     await p.run("showSMSInbox()");
     assert.match(transcript.textContent,/CURRENT_SMS_ANSWER/);
   }
   await use.listeners.click();
   const entered=deferred(), answer=deferred();
   p.handlers["texting-answer"]=q=>{entered.resolve(q);return answer.promise;};
   const sending=p.run("sendChat({preventDefault(){}})");
   const started=await Promise.race([entered.promise,sending.then(()=>{throw Error("SMS inference did not start");})]);
   assert.match(p.get("chat-activity").textContent,/Generating a local SMS reply/);
   if(mode==="refresh-answer"){
     p.handlers["texting-inbox"]=()=>({status:"texting-inbox",messages:[
       {receipt:"replacement",body:"Replacement SMS"}]});
     await p.run("showSMSInbox()");
     assert.match(transcript.textContent,/Replacement SMS/);
     assert.doesNotMatch(transcript.textContent,/CURRENT_SMS_ANSWER/);
     assert.doesNotMatch(transcript.textContent,/From SMS · Local text response/);
   }else if(mode==="receipt-changed-after-answer"){
     p.handlers["texting-request-draft"]=async q=>({...await call(q),body:"Replacement SMS"});
   }else await action(transcript,"Manage SMS").listeners.click();
   answer.resolve({status:"answered",inbound:started.inbound,authority:"text-only",
     reply:"LATE_SMS_ANSWER",reply_status:null});
   await sending;
   assert.doesNotMatch(p.get("chat-activity").textContent,/Generating a local SMS reply/);
   assert.equal(source.isConnected,false);
   assert.doesNotMatch(transcript.textContent,/LATE_SMS_ANSWER/);
   assert.equal(p.run("chatBusy"),false);
   return;
 }
 if(mode==="refresh-composer"){
   const composer=p.get("chat-text");
   await action(source,"Use as chat draft").listeners.click();
   assert.equal(composer.value,target.message);
   await p.run("showSMSInbox()");
   assert.equal(composer.value,target.message);
   p.handlers["texting-inbox"]=()=>({status:"texting-inbox",messages:[
     {receipt:p.run("pendingSMSChatDraft.inbound"),body:"Replacement SMS"}]});
   await p.run("showSMSInbox()");
   assert.equal(composer.value,"");
   assert.equal(p.run("pendingSMSChatDraft"),null);
   composer.value="Unrelated desktop draft";
   await p.run("showSMSInbox()");
   assert.equal(composer.value,"Unrelated desktop draft");
   return;
 }
 if(mode==="retire-inbox"){
   await action(source,"Use as chat draft").listeners.click();
   assert.equal(p.get("chat-text").value,target.message);
   p.run('addNote("Unrelated desktop transcript")');
   p.handlers["texting-inbox"]=()=>({status:"texting-disabled"});
   await p.run("showSMSInbox()");
   assert.equal(source.isConnected,false);
   assert.equal(p.get("chat-text").value,"");
   assert.match(transcript.textContent,/Texting is off for this phone/);
   assert.match(transcript.textContent,/Unrelated desktop transcript/);
   assert.deepEqual(native,[]);
   return;
 }
 if(mode==="retire-draft"||mode==="retire-desktop"){
   const composer=p.get("chat-text");
   if(mode==="retire-draft"){
     await action(source,"Use as chat draft").listeners.click();
     assert.equal(composer.value,target.message);
     composer.value+=" edited";
   } else composer.value="Unrelated desktop draft";
   p.run('addNote("Unrelated desktop transcript")');
   await p.get("setup-sms").listeners.click();
   assert.equal(source.isConnected,false);
   assert.equal(composer.value,mode==="retire-draft"?"":"Unrelated desktop draft");
   assert.match(transcript.textContent,/Unrelated desktop transcript/);
   return;
 }
 if(mode==="unconfigured"||mode==="gmail-inbox-unconfigured"||mode==="instructor-unconfigured"){
   assert.equal(inspect,undefined);
   return;
 }
 assert.ok(inspect);
 await inspect.listeners.click();
 await inspect.listeners.click();
 assert.equal(native.length,0);
 const start=action(source,calendar?"Start Calendar day review":
   gmailInbox?"Start Gmail inbox review":deadline?"Show reviewed deadlines":briefing?"Show daily briefing":instructor?"Start Canvas instructor lookup":"Start professor email review");
 if(mode==="calendar-invalid"){
   assert.equal(start,undefined);
   return;
 }
 assert.ok(start);
 if(mode.startsWith("professor-published-")){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   const course=action(transcript,"ACCT · Accounting");
   const draft=action(transcript,"Draft to Professor");
   assert.ok(course?.isConnected && draft?.isConnected);
   assert.match(transcript.textContent,/Syllabus addresses/);
   p.run('addNote("Unrelated desktop transcript")');
   if(mode.endsWith("-receipt")){
     p.handlers["texting-request-draft"]=()=>({status:"texting-chat-draft",inbound:courseRequest.sms_origin.inbound,body:"Changed SMS"});
     await draft.listeners.click();
   }else{
     p.handlers["texting-inbox"]=()=>mode.endsWith("-disabled") ? {status:"texting-disabled"} :
       {status:"texting-inbox",messages:mode.endsWith("-missing") ? [] : [{receipt:courseRequest.sms_origin.inbound,body:"Changed SMS"}]};
     await p.run("showSMSInbox()");
   }
   if(mode.endsWith("-changed"))assert.match(transcript.textContent,/Changed SMS/);
   assert.equal(action(transcript,"ACCT · Accounting"),undefined);
   assert.equal(action(transcript,"Draft to Professor"),undefined);
   assert.equal(p.run("pendingProfessorLookup"),null);
   await say("Choose Canvas instructor one.");
   assert.equal(action(transcript,"Draft to Professor"),undefined);
   assert.equal(native.filter(q=>q.message_body).length,0);
   assert.doesNotMatch(transcript.textContent,/Syllabus addresses|Canvas teacher records|Syllabus file references/);
   assert.match(transcript.textContent,/Unrelated desktop transcript/);
   assert.equal(native.filter(q=>q.syllabus_course_id).length,1);
   return;
 }
 if(mode==="professor-discovery-revoked"){
   let reads=0;
   p.handlers["texting-request-draft"]=q=>++reads===1 ? call(q) : {status:"texting-disabled"};
   await start.listeners.click();
   assert.deepEqual(native,[]);
   assert.equal(reads,2);
   assert.equal(p.run("pendingProfessorLookup"),null);
   assert.equal(p.run("chatBusy"),false);
   return;
 }
 if(mode.startsWith("professor-clarify")||mode==="professor-choice-disabled"){
   await start.listeners.click();
   if(mode.startsWith("professor-clarify")){
     assert.deepEqual(native,[]);
     assert.match(transcript.textContent,/Which course/);
     if(mode.endsWith("-disabled"))p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
     await say("Course: ACCT");
     if(mode.endsWith("-disabled")){
       assert.deepEqual(native,[]);
       assert.equal(p.run("pendingProfessorCourse"),null);
       return;
     }
     assert.equal(p.calls.filter(q=>q.cmd==="texting-request-draft"&&q.inbound==="professor-unclear").length,5);
   }
   assert.deepEqual(JSON.parse(JSON.stringify(native)),[courseRequest]);
   if(mode==="professor-choice-disabled")p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   await action(transcript,"ACCT · Accounting").listeners.click();
   assert.deepEqual(JSON.parse(JSON.stringify(native)),mode==="professor-choice-disabled"
     ? [courseRequest]:[courseRequest,{syllabus_course_id:"82",sms_origin:courseRequest.sms_origin}]);
   return;
 }
 if(mode.startsWith("professor-browser-")){
   await start.listeners.click();
   const fallback=action(transcript,"Review selected browser text instead");
   assert.ok(fallback);
   p.handlers["browser-selection-pending"]=()=>({status:"browser-selection-none"});
   if(mode.endsWith("-disabled"))p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   if(mode.endsWith("-edit")){
     const entered=deferred(), release=deferred();
     p.handlers["texting-request-draft"]=async q=>{
       entered.resolve();
       await release.promise;
       return call(q);
     };
     const opening=fallback.listeners.click();
     await entered.promise;
     const composer=p.get("chat-text");
     composer.value="Keep this desktop draft";
     composer.listeners.input();
     release.resolve();
     await opening;
     assert.equal(composer.value,"Keep this desktop draft");
     assert.match(transcript.textContent,/Your chat draft was kept/);
     assert.equal(p.calls.filter(q=>q.cmd==="browser-selection-pending").length,0);
     await fallback.listeners.click();
     assert.equal(p.calls.filter(q=>q.cmd==="browser-selection-pending").length,0);
     composer.value="";
     composer.listeners.input();
     p.handlers["texting-request-draft"]=call;
   }
   const unavailable=mode.endsWith("-disabled")||mode.endsWith("-stop");
   await fallback.listeners.click();
   assert.equal(p.calls.filter(q=>q.cmd==="browser-selection-pending").length,unavailable?0:1);
   if(unavailable)assert.match(transcript.textContent,/Texting is off for this phone/);
   else assert.match(transcript.textContent,/No browser selection is waiting/);
   assert.equal(native.filter(q=>q.course_clue||q.syllabus_course_id||q.message_body).length,1);
   return;
 }
 if(mode.startsWith("professor-retry-")){
   await start.listeners.click();
   const retry=action(transcript,"Try another course");
   assert.ok(retry);
   if(mode.endsWith("-disabled"))p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   await retry.listeners.click();
   if(mode.endsWith("-disabled")){
     assert.equal(p.run("pendingProfessorCourse"),null);
     assert.doesNotMatch(transcript.textContent,/Which course/);
   }else{
     assert.match(transcript.textContent,/Which course/);
     assert.ok(p.run("pendingProfessorCourse")?.smsOrigin);
   }
   assert.equal(native.filter(q=>q.course_clue||q.syllabus_course_id).length,1);
   return;
 }
 if(mode.startsWith("professor-result-")){
   await start.listeners.click();
   if(!mode.endsWith("-courses"))await action(transcript,"ACCT · Accounting").listeners.click();
   if(mode.endsWith("-refresh")){
     await action(transcript,"Draft to Professor").listeners.click();
     await action(transcript,"Refresh Canvas instructor records").listeners.click();
   }
   const unpublished=mode.endsWith("-courses")?"ACCT · Accounting":
     mode.endsWith("-syllabus")?"Draft to Professor":"Draft to Refreshed Professor";
   assert.equal(Boolean(action(transcript,unpublished)),false);
   assert.match(transcript.textContent,/Texting is off for this phone/);
   return;
 }
 if(mode.startsWith("professor-file-")){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   if(mode.endsWith("-before-disabled"))p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   await action(transcript,"Review file 91").listeners.click();
   assert.equal(native.filter(q=>q.file_ticket).length,mode.endsWith("-before-disabled")?0:1);
   assert.doesNotMatch(transcript.textContent,/Synthetic linked syllabus/);
   assert.match(transcript.textContent,/Texting is off for this phone/);
   return;
 }
 if(mode.startsWith("professor-date-")){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   await action(transcript,"Draft to Professor").listeners.click();
   if(mode.endsWith("-before-disabled"))p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   const date=walk(transcript).find(n=>n.type==="date");
   date.value=new Date().toISOString().slice(0,10);
   await action(transcript,"Check course calendar").listeners.click();
   assert.equal(native.filter(q=>q.calendar_day).length,mode.endsWith("-before-disabled")?0:1);
   assert.doesNotMatch(transcript.textContent,/Synthetic class meeting/);
   assert.match(transcript.textContent,/Texting is off for this phone/);
   return;
 }
 if(mode.startsWith("professor-set-aside-")){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   await action(transcript,"Draft to Professor").listeners.click();
   await action(transcript,"Set this professor draft aside").listeners.click();
   const resume=action(transcript,"Resume set-aside professor wording");
   assert.ok(resume);
   const disabled=()=>({status:"texting-disabled"});
   if(mode.endsWith("-inbox")||mode.endsWith("-refresh")){
     p.handlers["texting-inbox"]=mode.endsWith("-inbox")?disabled:
       ()=>({status:"texting-inbox",messages:[{receipt:"replacement",body:"Replacement SMS"}]});
     await p.run("showSMSInbox()");
     assert.equal(Boolean(action(transcript,"Resume set-aside professor wording")),false);
     await say("Resume set-aside professor wording");
     assert.equal(p.run("pendingProfessorCourse"),null);
   }else{
     if(mode.endsWith("-disabled"))p.handlers["texting-request-draft"]=disabled;
     await resume.listeners.click();
     if(mode.endsWith("-disabled")){
       assert.equal(p.run("pendingProfessorCourse"),null);
       assert.match(transcript.textContent,/Texting is off for this phone/);
     }else{
       assert.equal(p.run("pendingProfessorCourse?.smsOrigin?.inbound"),"professor");
       assert.equal(p.run("pendingProfessorCourse?.draftOnly"),true);
       assert.equal(p.run("pendingProfessorCourse?.wording"),"Can we meet?");
     }
   }
   assert.equal(native.filter(q=>q.course_clue).length,1);
   assert.equal(native.filter(q=>q.message_body).length,0);
   return;
 }
 if(mode.startsWith("professor-outcome-")){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   await action(transcript,"Draft to Professor").listeners.click();
   await action(transcript,"Review local draft").listeners.click();
   assert.match(transcript.textContent,/Check Sent before trying again/);
   const original=native.find(q=>q.message_body);
   assert.deepEqual(JSON.parse(JSON.stringify(original.sms_origin)),{inbound:"professor",body:target.message});
   await say("Recheck saved Gmail outcome");
   await say("Course: ACCT");
   const course=walk(transcript).filter(n=>n.listeners.click&&n.textContent.startsWith("ACCT · Accounting")).at(-1);
   await course.listeners.click();
   const recipient=walk(transcript).filter(n=>n.listeners.click&&n.textContent.includes("Professor")&&n.textContent.includes("teacher@example.test")).at(-1);
   assert.ok(recipient);
   await recipient.listeners.click();
   const review=action(transcript,"Review saved Gmail outcome");
   assert.ok(review);
   if(mode.endsWith("-disabled"))p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   await review.listeners.click();
   const drafts=native.filter(q=>q.message_body);
   assert.equal(drafts.length,mode.endsWith("-disabled")?1:2);
   if(drafts.length===2){
     assert.equal(drafts[1].draft_outcome_only,true);
     assert.equal(drafts[1].draft_local_only,undefined);
     for(const field of ["message_subject","message_body","sms_origin"]){
       assert.deepEqual(JSON.parse(JSON.stringify(drafts[1][field])),JSON.parse(JSON.stringify(original[field])));
     }
   }
   return;
 }
 if(mode.startsWith("professor-recover-")){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   await action(transcript,"Draft to Professor").listeners.click();
   await action(transcript,"Review local draft").listeners.click();
   const prepare=action(transcript,"Prepare this wording for Gmail review");
   assert.ok(prepare);
   if(mode.endsWith("-setup")){
     const setup=action(transcript,"Open Gmail sending setup");
     assert.ok(setup);
     await setup.listeners.click();
     assert.deepEqual(JSON.parse(JSON.stringify(native.filter(q=>q.gmail_action))),
       [{gmail_action:"connect",sms_origin:courseRequest.sms_origin}]);
     return;
   }
   if(mode.endsWith("-changed")||mode.endsWith("-edit")){
     const entered=deferred(), release=deferred();
     p.handlers["texting-request-draft"]=async q=>{
       entered.resolve();
       await release.promise;
       return {status:"texting-chat-draft",inbound:q.inbound,body:mode.endsWith("-edit")?target.message:"Changed SMS"};
     };
     const pending=prepare.listeners.click();
     await entered.promise;
     if(mode.endsWith("-edit")){
       const composer=p.get("chat-text");
       composer.value="Unrelated draft during recovery";
       composer.listeners.input();
     }
     release.resolve();
     await pending;
     if(mode.endsWith("-edit")){
       assert.equal(p.get("chat-text").value,"Unrelated draft during recovery");
       assert.equal(p.run("pendingProfessorCourse"),null);
       assert.ok(p.run("pendingProfessorRecovery!==null"));
       assert.equal(native.filter(q=>q.course_clue).length,1);
       return;
     }
     assert.equal(p.run("pendingProfessorRecovery"),null);
     assert.equal(p.run("pendingProfessorCourse"),null);
     assert.equal(action(transcript,"Prepare this wording for Gmail review"),undefined);
     assert.doesNotMatch(transcript.textContent,/Syllabus addresses/);
     assert.equal(native.filter(q=>q.course_clue).length,1);
     assert.equal(native.filter(q=>q.message_body).length,1);
     return;
   }
   await prepare.listeners.click();
   p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   await say("Course: ACCT");
   assert.equal(native.filter(q=>q.course_clue).length,1);
   assert.equal(native.filter(q=>q.message_body).length,1);
   assert.match(transcript.textContent,/Texting is off for this phone/);
   return;
 }
 if(mode.startsWith("professor-rebuild-")){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   await action(transcript,"Draft to Professor").listeners.click();
   const refresh=action(transcript,"Refresh Canvas instructor records");
   const change=action(transcript,"Choose another course and keep wording");
   const disabled=()=>({status:"texting-disabled"});
   if(mode.endsWith("-course")){
     await change.listeners.click();
     p.handlers["texting-request-draft"]=disabled;
     await say("Course: ACCT");
     assert.deepEqual(JSON.parse(JSON.stringify(native)),
       [courseRequest,{syllabus_course_id:"82",sms_origin:courseRequest.sms_origin},{cancel:true}]);
   }else{
     if(mode.endsWith("-before"))p.handlers["texting-request-draft"]=disabled;
     const pending=refresh.listeners.click();
     if(mode.endsWith("-inflight")){
       await Promise.race([refreshRead.promise,pending.then(()=>{throw Error("Missing instructor refresh");})]);
       p.handlers["texting-inbox"]=disabled;
       await p.run("showSMSInbox()");
       refreshRelease.resolve();
       await pending;
       assert.doesNotMatch(transcript.textContent,/Refreshed Professor|A fresh Canvas recipient was unavailable/);
       assert.equal(p.run("chatBusy"),false);
       return;
     }
     await pending;
     if(mode.endsWith("-before"))assert.equal(native.length,2);
     else{
       assert.equal(native.length,3);
       const recipient=action(transcript,"Draft to Refreshed Professor");
       assert.ok(recipient);
       p.handlers["texting-request-draft"]=disabled;
       await recipient.listeners.click();
       assert.equal(action(transcript,"Review local draft"),undefined);
     }
   }
   assert.match(transcript.textContent,/Texting is off for this phone/);
   return;
 }
 if(mode==="professor-sender-stop"){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   await action(transcript,"Draft to Professor").listeners.click();
   await action(transcript,"Check Gmail sending address").listeners.click();
   assert.equal(native.filter(q=>q.gmail_action==="status").length,1);
   assert.doesNotMatch(transcript.textContent,/student@example.test/);
   assert.match(transcript.textContent,/Texting is off for this phone/);
   assert.equal(native.filter(q=>q.message_body).length,0);
   return;
 }
 if(mode==="professor-recipient-edit"){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   const recipient=action(transcript,"Draft to Professor");
   const entered=deferred(), release=deferred();
   p.handlers["texting-request-draft"]=async q=>{
     entered.resolve();
     await release.promise;
     return call(q);
   };
   const choosing=recipient.listeners.click();
   await entered.promise;
   const composer=p.get("chat-text");
   composer.value="Keep this unrelated desktop message";
   composer.listeners.input();
   release.resolve();
   await choosing;
   assert.equal(composer.value,"Keep this unrelated desktop message");
   assert.equal(action(transcript,"Review local draft"),undefined);
   await recipient.listeners.click();
   assert.equal(action(transcript,"Review local draft"),undefined);
   composer.value="";
   composer.listeners.input();
   p.handlers["texting-request-draft"]=call;
   await recipient.listeners.click();
   assert.ok(action(transcript,"Review local draft"));
   assert.equal(native.filter(q=>q.message_body).length,0);
   return;
 }
 if(mode==="professor-recipient-disabled"||mode==="professor-draft-disabled"){
   await start.listeners.click();
   await action(transcript,"ACCT · Accounting").listeners.click();
   const choose=action(transcript,"Draft to Professor");
   assert.ok(choose);
   if(mode==="professor-recipient-disabled")p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   await choose.listeners.click();
   const review=action(transcript,"Review local draft");
   if(mode==="professor-recipient-disabled")assert.equal(review,undefined);
   else{
     assert.ok(review);
     p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
     await review.listeners.click();
     assert.equal(review.disabled,true);
     assert.equal(action(transcript,"Review local draft"),undefined);
   }
   assert.deepEqual(JSON.parse(JSON.stringify(native)),[courseRequest,{syllabus_course_id:"82",sms_origin:courseRequest.sms_origin}]);
   assert.match(transcript.textContent,/Texting is off for this phone/);
   return;
 }
 if(instructor){
   await start.listeners.click();
   if(mode.startsWith("instructor-clarify")){
     assert.deepEqual(native,[]);
     assert.match(transcript.textContent,/Which course\?/);
     if(mode==="instructor-clarify-cancel"){
       await say("Cancel my instructor lookup");
       await say("Course: ACCT");
       assert.ok(native.every(q=>q.cancel===true));
       return;
     }
     if(mode==="instructor-clarify-late"){
       const entered=deferred(), release=deferred();
       p.handlers["texting-request-draft"]=async q=>{
         const result=await call(q);
         entered.resolve();
         await release.promise;
         return result;
       };
       const pending=say("Course: ACCT");
       await Promise.race([entered.promise,pending.then(()=>{throw Error("Missing exact receipt recheck");})]);
       await p.run("clearChat()");
       await say("Who teaches my class?");
       release.resolve();
       await pending;
       assert.ok(native.every(q=>q.cancel===true));
       assert.equal(p.run("pendingProfessorCourse?.instructorOnly"),true);
       assert.equal(p.run("pendingProfessorCourse?.smsOrigin"),null);
       assert.equal(p.run("chatBusy"),false);
       return;
     }
     if(mode==="instructor-clarify-edit-disabled"){
       const entered=deferred(), release=deferred();
       p.handlers["texting-request-draft"]=async ()=>{
         entered.resolve();
         await release.promise;
         return {status:"texting-disabled"};
       };
       const pending=say("Course: ACCT");
       await Promise.race([entered.promise,pending.then(()=>{throw Error("Missing exact receipt recheck");})]);
       const composer=p.get("chat-text");
       composer.value="Unrelated desktop draft";
       composer.listeners.input();
       release.resolve();
       await pending;
       assert.deepEqual(native,[]);
       assert.equal(source.isConnected,false);
       assert.equal(p.run("pendingProfessorCourse"),null);
       assert.equal(composer.value,"Unrelated desktop draft");
       return;
     }
     if(mode==="instructor-clarify-changed")
       p.handlers["texting-request-draft"]=async q=>({...await call(q),body:"Changed request"});
     if(mode==="instructor-clarify-disabled"){
       p.handlers["texting-inbox"]=()=>({status:"texting-disabled"});
       await p.run("showSMSInbox()");
     }
     await say("Course: ACCT");
     if(mode==="instructor-clarify-changed"||mode==="instructor-clarify-disabled"){
       assert.deepEqual(native,[]);
       assert.equal(p.run("pendingProfessorCourse"),null);
       return;
     }
   }
   assert.deepEqual(JSON.parse(JSON.stringify(native)),[courseRequest]);
   if(mode==="instructor-choice-revoked")
     p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
   const picking=action(transcript,"ACCT · Accounting").listeners.click();
   if(mode==="instructor-choice-late"){
     await Promise.race([instructorRead.promise,picking.then(()=>{throw Error("No instructor read");})]);
     p.handlers["texting-inbox"]=()=>({status:"texting-disabled"});
     await p.run("showSMSInbox()");
     instructorRelease.resolve();
     await picking;
     assert.doesNotMatch(transcript.textContent,/Canvas instructor records.*Professor.*Section 3/s);
     assert.equal(p.run("chatBusy"),false);
     return;
   }
   await picking;
   if(mode==="instructor-choice-revoked"){
     assert.deepEqual(JSON.parse(JSON.stringify(native)),[courseRequest]);
     assert.equal(source.isConnected,false);
     assert.match(transcript.textContent,/Texting is off for this phone/);
     return;
   }
   assert.deepEqual(JSON.parse(JSON.stringify(native)),[courseRequest,{syllabus_course_id:"82",sms_origin:courseRequest.sms_origin,instructor_only:true}]);
   assert.match(transcript.textContent,/Canvas instructor records.*Professor.*Section 3/s);
   assert.doesNotMatch(transcript.textContent,/teacher@example.test|Review local draft/);
   if(mode.startsWith("instructor-reply")){
     const answer=transcript.children.find(node=>node.textContent.includes("Canvas instructor records"));
     const refreshInbox=async()=>{
       const read=p.handlers["texting-inbox"];
       p.handlers["texting-inbox"]=async q=>{
         const result=await read(q);
         return {...result,messages:[...result.messages,{receipt:"new-reply-inbox",body:"New reply inbox message"}]};
       };
       await p.run("showSMSInbox()");
     };
     if(mode==="instructor-reply-draft-refresh"){
       let checks=0;
       p.handlers["texting-request-draft"]=async q=>{
         if(++checks!==1)return call(q);
         await refreshInbox();
         return {status:"texting-unavailable"};
       };
       await action(answer,"Draft a reply to this SMS").listeners.click();
       assert.equal(checks,2);
       assert.match(transcript.textContent,/New reply inbox message/);
       assert.ok(walk(answer).find(n=>n.listeners.submit));
       return;
     }
     await action(answer,"Draft a reply to this SMS").listeners.click();
     const form=walk(answer).find(node=>node.listeners.submit);
     const editor=form.children[0];
     assert.match(editor.value,/Canvas instructor records may be incomplete.*Professor · Section 3/s);
     assert.doesNotMatch(editor.value,/example\.test/);
     assert.equal(native.length,2);
     editor.value="Reviewed instructor reply";
     if(mode==="instructor-reply-changed")
       p.handlers["texting-request-draft"]=async q=>({...await call(q),body:"Different text"});
     if(mode==="instructor-reply-terminal")
       p.handlers["texting-request-draft"]=async q=>({...await call(q),reply_status:"texting-provider-accepted"});
     await form.listeners.submit({preventDefault(){}});
     if(mode==="instructor-reply-changed"){
       assert.equal(native.length,2);
       assert.match(transcript.textContent,/incoming SMS is no longer available/);
     } else if(mode==="instructor-reply-terminal"){
       assert.equal(native.length,2);
       assert.equal(form.isConnected,false);
       assert.match(transcript.textContent,/SMS provider accepted/);
     } else {
       assert.deepEqual(JSON.parse(JSON.stringify(native.at(-1))),{sms_draft:{inbound:"instructor",body:"Reviewed instructor reply"}});
       if(mode.startsWith("instructor-reply-delivery")){
         assert.equal(form.isConnected,false);
         const status=action(answer,"Check SMS delivery status");
         assert.ok(status);
         assert.match(answer.textContent,/Delivery is unconfirmed/);
         let checks=0;
         p.handlers["texting-request-draft"]=async q=>{
           if(++checks===1&&mode==="instructor-reply-delivery-refresh"){
             await refreshInbox();
             return {status:"texting-disabled"};
           }
           return {...await call(q),reply_status:"texting-delivered"};
         };
         await status.listeners.click();
         assert.equal(native.length,3);
         if(mode.endsWith("-refresh")){
           assert.equal(checks,2);
           assert.match(transcript.textContent,/New reply inbox message/);
         }
         assert.match(answer.textContent,/SMS provider reported delivery/);
         assert.doesNotMatch(answer.textContent,/Delivery is unconfirmed/);
       }
     }
   }
   assert.ok(p.calls.every(q=>["model-status","texting-inbox","texting-request-draft"].includes(q.cmd)));
   return;
 }
 if(briefing){
   const entered=deferred(), release=deferred();
   p.handlers["reviewed-day-briefing"]=async q=>{
     const result=await call(q);
     entered.resolve();
     if(mode==="briefing-late"||mode==="briefing-clear")await release.promise;
     if(mode==="briefing-effects")return {...result,effects:[{type:"synthetic"}]};
     if(mode==="briefing-inner-effects")return {...result,data:{...result.data,effects:[{type:"synthetic"}]}};
     return result;
   };
   assert.ok(!p.calls.some(q=>q.cmd==="reviewed-day-briefing"));
   const viewing=start.listeners.click();
   await Promise.race([entered.promise,viewing.then(()=>{throw Error("Briefing did not start");})]);
   if(mode==="briefing-late"){
     p.handlers["texting-inbox"]=()=>({status:"texting-disabled"});
     await p.run("showSMSInbox()");
     release.resolve();
   } else if(mode==="briefing-clear"){
     await p.run("clearChat()");
     release.resolve();
   }
   await viewing;
   assert.deepEqual(p.calls.filter(q=>q.cmd==="reviewed-day-briefing"),[{cmd:"reviewed-day-briefing"}]);
   if(mode==="briefing"||mode==="briefing-refresh"||mode.startsWith("briefing-reply")){
     assert.match(transcript.textContent,/Daily briefing.*Current reviewed planning inputs only/s);
     assert.equal(action(transcript,"Refresh briefing"),undefined);
     const answer=transcript.children.find(node=>node.textContent.includes("Current reviewed planning inputs only"));
     if(mode==="briefing-refresh"){
       await p.run("showSMSInbox()");
       assert.equal(answer.isConnected,true);
       p.handlers["texting-inbox"]=()=>({status:"texting-inbox",messages:[{receipt:"replacement",body:"Replacement SMS"}]});
       await p.run("showSMSInbox()");
       assert.equal(answer.isConnected,false);
       assert.deepEqual(native,[]);
       return;
     }
     const draft=action(answer,"Draft a reply to this SMS");
     assert.equal(Boolean(draft),mode.startsWith("briefing-reply"));
     if(draft){
       assert.deepEqual(native,[]);
       await draft.listeners.click();
       const form=walk(answer).find(node=>node.listeners.submit);
       assert.match(form.children[0].value,/no current reviewed items/i);
       assert.deepEqual(native,[]);
       form.children[0].value="Exact reviewed briefing reply";
       if(mode==="briefing-reply-stop")p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
       await form.listeners.submit({preventDefault(){}});
       if(mode==="briefing-reply-stop"){
         assert.deepEqual(native,[]);
         assert.equal(answer.isConnected,false);
       }else{
         assert.deepEqual(JSON.parse(JSON.stringify(native)),[{sms_draft:{inbound:"briefing",body:"Exact reviewed briefing reply"}}]);
         assert.match(answer.textContent,/Delivery is unconfirmed/);
         const check=action(answer,"Check SMS delivery status");
         p.handlers["texting-request-draft"]=async q=>({...await call(q),reply_status:"texting-delivered"});
         await check.listeners.click();
         assert.equal(native.length,1);
         assert.match(answer.textContent,/SMS provider reported delivery/);
       }
     }
   } else {
     assert.doesNotMatch(transcript.textContent,/Daily briefing/);
   }
   assert.equal(p.run("chatBusy"),false);
   if(mode==="briefing-revoked"){
     assert.equal(source.isConnected,false);
     assert.match(transcript.textContent,/Texting is off for this phone/);
   }
   assert.ok(native.every(q=>mode==="briefing-clear"&&q.cancel===true||mode==="briefing-reply"&&q.sms_draft));
   return;
 }
 if(deadline){
   const day=p.run('reviewedDeadlineDay("tomorrow","Etc/UTC")');
   assert.ok(source.textContent.includes(day+" in Etc/UTC"));
   assert.ok(!p.calls.some(q=>q.cmd==="reviewed-deadlines-on-date"));
   const entered=deferred(), release=deferred();
   p.handlers["reviewed-deadlines-on-date"]=async q=>{
     const result=await call(q);
     entered.resolve(q);
     if(mode==="deadline-late")await release.promise;
     return result;
   };
   const viewing=start.listeners.click();
   await Promise.race([entered.promise,viewing.then(()=>{throw Error("Deadline review did not start");})]);
   if(mode==="deadline-late"){
     p.handlers["texting-inbox"]=()=>({status:"texting-disabled"});
     await p.run("showSMSInbox()");
     release.resolve();
   }
   await viewing;
   assert.deepEqual(p.calls.filter(q=>q.cmd==="reviewed-deadlines-on-date"),[
     {cmd:"reviewed-deadlines-on-date",day,zone:"Etc/UTC"}]);
   if(mode==="deadline-late"){
     assert.doesNotMatch(transcript.textContent,/Reviewed deadlines ·/);
     assert.equal(p.run("chatBusy"),false);
   } else {
     assert.match(transcript.textContent,/Reviewed deadlines ·/);
     assert.match(transcript.textContent,/No applicable dated item/);
     const answer=transcript.children.find(node=>node.textContent.includes("Reviewed deadlines ·"));
     if(mode==="deadline-refresh"){
       await p.run("showSMSInbox()");
       assert.equal(answer.isConnected,true);
       p.handlers["texting-inbox"]=()=>({status:"texting-inbox",messages:[{receipt:"replacement",body:"Replacement SMS"}]});
       await p.run("showSMSInbox()");
       assert.equal(answer.isConnected,false);
       assert.deepEqual(native,[]);
       return;
     }
     const draft=action(answer,"Draft a reply to this SMS");
     assert.equal(Boolean(draft),mode.startsWith("deadline-reply"));
     if(draft){
       await draft.listeners.click();
       const form=walk(answer).find(node=>node.listeners.submit);
       assert.match(form.children[0].value,new RegExp(day+".*Etc/UTC"));
       assert.match(form.children[0].value,/No applicable dated item/);
       assert.deepEqual(native,[]);
       form.children[0].value="Exact reviewed deadline reply";
       if(mode==="deadline-reply-stop")p.handlers["texting-request-draft"]=()=>({status:"texting-disabled"});
       await form.listeners.submit({preventDefault(){}});
       if(mode==="deadline-reply-stop"){
         assert.deepEqual(native,[]);
         assert.equal(answer.isConnected,false);
       }else{
         assert.deepEqual(JSON.parse(JSON.stringify(native)),[{sms_draft:{inbound:"deadline",body:"Exact reviewed deadline reply"}}]);
         return;
       }
     }
   }
   assert.deepEqual(native,[]);
   return;
 }
 const expectedDay=calendar ? p.run('resolveGoogleCalendarDay("tomorrow")') : null;
 if(mode==="overlap"){
   const other=transcript.children.find(n=>n.textContent.includes("Google Calendar for tomorrow"));
   await action(other,"Review as Calendar request").listeners.click();
   const calendarStart=action(other,"Start Calendar day review");
   const both=deferred(), release=deferred();
   let checks=0;
   p.handlers["texting-request-draft"]=async q=>{
     const result=await call(q);
     if(++checks===2)both.resolve();
     await release.promise;
     return result;
   };
   const pending=Promise.all([calendarStart.listeners.click(),start.listeners.click()]);
   await both.promise;
   release.resolve();
   await pending;
   assert.equal(native.length,1);
   return;
 }
 if(mode==="clear"||mode==="gmail-inbox-clear"||mode==="gmail-inbox-disable"){
   const entered=deferred(),release=deferred();
   p.handlers["texting-request-draft"]=async q=>{const result=await call(q);entered.resolve();await release.promise;return result;};
   const pending=start.listeners.click();
   await entered.promise;
   if(mode==="gmail-inbox-disable")await p.get("setup-sms").listeners.click();
   else await p.run("clearChat()");
   release.resolve();
   await pending;
   if(mode==="gmail-inbox-disable"){
     assert.deepEqual(JSON.parse(JSON.stringify(native)),[{sms_setup:true}]);
     assert.equal(source.isConnected,false);
   } else assert.ok(native.every(q=>q.cancel===true));
   return;
 }
 if(mode==="late-disabled-new-inbox"||mode==="late-unavailable-changed"||mode==="disabled-with-edited-composer"){
   const refresh=mode!=="disabled-with-edited-composer";
   let receiptChecks=0;
   const entered=deferred(), release=deferred();
   p.handlers["texting-request-draft"]=async q=>{
     if(++receiptChecks===1){
       entered.resolve();
       await release.promise;
       return {status:mode==="late-unavailable-changed"?"texting-unavailable":"texting-disabled"};
     }
     const result=await call(q);
     return mode==="late-unavailable-changed"?{...result,body:"Different receipt wording"}:result;
   };
   const pending=start.listeners.click();
   await entered.promise;
   if(refresh){
     const read=p.handlers["texting-inbox"];
     p.handlers["texting-inbox"]=async q=>{
       const result=await read(q);
       return {...result,messages:[...result.messages,{receipt:"newer",body:"New inbox message"}]};
     };
     await p.run("showSMSInbox()");
     assert.match(transcript.textContent,/New inbox message/);
   }else{
     p.get("chat-text").value="Unrelated desktop draft";
     p.get("chat-text").listeners.input();
   }
   release.resolve();
   await pending;
   assert.equal(native.length,mode==="late-disabled-new-inbox"?1:0);
   if(refresh){
     assert.equal(receiptChecks,mode==="late-disabled-new-inbox"?4:2);
     assert.match(transcript.textContent,/New inbox message/);
     assert.equal(source.isConnected,true);
     if(mode==="late-disabled-new-inbox")assert.doesNotMatch(transcript.textContent,/no longer available/);
     else{
       assert.match(transcript.textContent,/no longer available/);
       assert.equal(start.isConnected,false);
     }
   }else{
     assert.equal(source.isConnected,false);
     assert.equal(p.get("chat-text").value,"Unrelated desktop draft");
     assert.match(transcript.textContent,/Texting is off for this phone/);
   }
   return;
 }
 if(mode==="changed"){
   p.handlers["texting-request-draft"]=async q=>({...await call(q),body:"Changed receipt wording"});
 }
 await start.listeners.click();
 await start.listeners.click();
 if(mode==="revoked"||mode==="changed"){
   assert.equal(native.length,0);
   if(mode==="revoked"){
     assert.equal(source.isConnected,false);
     assert.match(transcript.textContent,/Texting is off for this phone/);
   }else assert.match(transcript.textContent,/no longer available/);
   return;
 }
 if(gmailInbox){
   assert.deepEqual(JSON.parse(JSON.stringify(native)),[{inbox_action:"read"}]);
   assert.match(transcript.textContent,/Private Gmail header/);
   assert.ok(p.calls.every(q=>["model-status","texting-inbox","texting-request-draft"].includes(q.cmd)));
   return;
 }
 if(calendar){
   assert.deepEqual(JSON.parse(JSON.stringify(native)),[{calendar_action:"read-day",day:expectedDay}]);
   assert.ok(transcript.textContent.includes("Google Calendar · "+expectedDay));
   if(replyMode){
     const form=walk(source).find(n=>n.listeners.submit);
     assert.ok(form);
     assert.match(transcript.textContent,/Private Calendar entry/);
     const editor=form.children[0];
     assert.equal(editor.value,"");
     const wording="Thanks, I will check the agenda in the app.";
     editor.value=wording;
     const entered=deferred(), release=deferred();
     let checks=0;
     p.handlers["texting-request-draft"]=async q=>{
       const result=await call(q);
       if(++checks===1){
         entered.resolve();
         await release.promise;
         if(mode==="calendar-reply-refresh")return {status:"texting-disabled"};
       }
       if(mode==="calendar-reply-changed")return {...result,body:"Different inbound text"};
       if(mode==="calendar-reply-terminal")return {...result,reply_status:"texting-provider-accepted"};
       return result;
     };
     const pending=form.listeners.submit({preventDefault(){}});
     await Promise.race([entered.promise,pending.then(()=>{throw Error("Reply did not recheck its source");})]);
     if(mode==="calendar-reply-clear")await p.run("clearChat()");
     if(mode==="calendar-reply-refresh")await p.run("showSMSInbox()");
     if(mode==="calendar-reply-edit")editor.value="Edited while checking";
     await form.listeners.submit({preventDefault(){}});
     release.resolve();
     await pending;
     if(mode==="calendar-reply-refresh"){
       assert.equal(checks,2);
       assert.equal(source.isConnected,true);
     }
     if(mode.startsWith("calendar-reply-native-")){
       assert.equal(p.calls.filter(q=>q.cmd==="texting-status").length,1);
       assert.equal(form.isConnected,false);
       if(mode==="calendar-reply-native-refresh")assert.equal(source.isConnected,true);
       else assert.equal(source.isConnected,false);
       if(mode.endsWith("-disabled")){
         assert.doesNotMatch(transcript.textContent,/Incoming SMS|Replacement SMS card/);
         assert.match(transcript.textContent,/Texting is off for this phone/);
       } else {
         if(mode!=="calendar-reply-native-refresh")assert.match(transcript.textContent,/Replacement SMS card/);
         assert.match(transcript.textContent,/review ended while the inbox changed/);
       }
     }
     if(mode==="calendar-reply-terminal")assert.equal(form.isConnected,false);
     if(mode==="calendar-reply-revoked"){
       assert.equal(source.isConnected,false);
       assert.match(transcript.textContent,/Texting is off for this phone/);
     }
     assert.deepEqual(JSON.parse(JSON.stringify(native.filter(q=>q.sms_draft))),
       ["calendar-reply","calendar-reply-refresh","calendar-reply-native-refresh","calendar-reply-native-replaced-enabled","calendar-reply-native-replaced-disabled","calendar-reply-native-replaced-superseded"].includes(mode)?[{sms_draft:{inbound:"calendar",body:wording}}]:[]);
     return;
   }
   assert.ok(p.calls.every(q=>["model-status","texting-inbox","texting-request-draft"].includes(q.cmd)));
   return;
 }
 assert.deepEqual(native.map(q=>JSON.stringify(q)),[JSON.stringify(courseRequest)]);
 await action(transcript,"ACCT · Accounting").listeners.click();
 await action(transcript,"Draft to Professor").listeners.click();
 const review=action(transcript,"Review local draft");
 await review.listeners.click();
 assert.deepEqual(JSON.parse(JSON.stringify(native)),[
   courseRequest,{syllabus_course_id:"82",sms_origin:courseRequest.sms_origin},
   {draft_ticket:"d".repeat(32),teacher_index:0,message_subject:"Office hours",message_body:"Can we meet?",
    sms_origin:{inbound:"professor",body:target.message}}
 ]);
 assert.ok(p.calls.every(q=>["model-status","texting-inbox","texting-request-draft"].includes(q.cmd)));
})().catch(error=>{process.stderr.write(String(error.stack));process.exitCode=1;});
"""
            try:
                original = channel.request_draft
                original_plan = server.agent.reviewed_plan

                def revoke_after_briefing(*args, **kwargs):
                    result = original_plan(*args, **kwargs)
                    channel.set_consent(False)
                    return result

                def revoke_before_action(inbound):
                    nonlocal reads
                    reads += 1
                    if reads == (3 if mode == "calendar-reply-revoked" else 2):
                        channel.set_consent(False)
                    return original(inbound)

                def stop_during_browser_check(inbound):
                    nonlocal reads
                    reads += 1
                    if reads == 5:
                        self.assertEqual(channel.receive({**binding, "receipt": "professor-browser-stop-event",
                                                          "body": "STOP"}), "opted-out")
                    return original(inbound)

                script = Path(__file__).resolve().parents[1] / "ui/app.js"
                for mode in ("instructor", "instructor-reply", "instructor-reply-changed", "instructor-reply-terminal", "instructor-reply-delivery", "instructor-reply-delivery-refresh", "instructor-reply-draft-refresh", "instructor-choice-revoked", "instructor-choice-late", "instructor-clarify", "instructor-clarify-cancel", "instructor-clarify-changed", "instructor-clarify-disabled", "instructor-clarify-edit-disabled", "instructor-clarify-late", "instructor-unconfigured", "unconfigured", "normal", "professor-discovery-revoked", "professor-published-disabled", "professor-published-receipt", "professor-published-changed", "professor-published-missing", "professor-clarify", "professor-clarify-disabled", "professor-choice-disabled", "professor-recipient-disabled", "professor-recipient-edit", "professor-sender-stop", "professor-draft-disabled", "professor-retry-live", "professor-retry-disabled", "professor-browser-live", "professor-browser-disabled", "professor-browser-edit", "professor-rebuild-course", "professor-rebuild-refresh-before", "professor-rebuild-refresh-after", "professor-rebuild-refresh-inflight", "professor-result-courses", "professor-result-syllabus", "professor-result-refresh", "professor-recover-disabled", "professor-recover-changed", "professor-recover-edit", "professor-recover-setup", "professor-outcome-live", "professor-outcome-disabled", "professor-set-aside-live", "professor-set-aside-disabled", "professor-set-aside-inbox", "professor-set-aside-refresh", "professor-date-before-disabled", "professor-date-result-disabled", "professor-file-before-disabled", "professor-file-result-disabled", "clear", "changed", "calendar", "calendar-invalid", "overlap", "calendar-reply", "calendar-reply-changed", "calendar-reply-clear",
                             "calendar-reply-edit", "calendar-reply-refresh", "calendar-reply-native-refresh", "calendar-reply-native-replaced-enabled", "calendar-reply-native-replaced-disabled", "calendar-reply-native-replaced-superseded", "calendar-reply-terminal", "gmail-inbox", "gmail-inbox-unconfigured",
                             "gmail-inbox-clear", "gmail-inbox-disable", "retire-draft", "retire-desktop", "retire-answer", "retire-inbox",
                             "composer-open-refresh", "composer-open-changed", "composer-submit-refresh", "composer-submit-disabled",
                             "composer-submit-changed", "refresh-answer", "refresh-composer", "receipt-changed-after-answer",
                             "deadline", "deadline-late", "deadline-reply", "deadline-reply-stop", "deadline-refresh", "briefing", "briefing-refresh", "briefing-reply", "briefing-reply-stop", "briefing-late", "briefing-clear", "briefing-effects", "briefing-inner-effects",
                             "late-disabled-new-inbox", "late-unavailable-changed", "disabled-with-edited-composer",
                             "professor-browser-stop", "briefing-revoked", "calendar-reply-revoked", "revoked"):
                    with self.subTest(mode=mode):
                        reads = 0
                        if mode == "professor-browser-stop":
                            channel.request_draft = stop_during_browser_check
                        if mode == "briefing-revoked":
                            server.agent.reviewed_plan = revoke_after_briefing
                        if mode in ("calendar-reply-revoked", "revoked"):
                            channel.request_draft = revoke_before_action
                        result = subprocess.run(["node", "-e", driver, str(script)], text=True, capture_output=True,
                                                input=json.dumps({"url": f"http://127.0.0.1:{server.bound_port}",
                                                                  "token": server.token, "mode": mode,
                                                                  "message": invalid_calendar if mode == "calendar-invalid" else
                                                                  calendar if mode.startswith("calendar") else
                                                                  gmail_inbox if mode.startswith("gmail-inbox") else
                                                                  deadline if mode.startswith("deadline") else
                                                                  briefing if mode.startswith("briefing") else
                                                                  instructor_unclear if mode.startswith("instructor-clarify") else
                                                                  instructor if mode.startswith("instructor") else
                                                                  professor_unclear if mode.startswith("professor-clarify") else message}),
                                                timeout=15)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        if mode == "professor-browser-stop":
                            self.assertEqual(reads, 5)
                        if mode in ("professor-browser-stop", "briefing-revoked", "calendar-reply-revoked"):
                            server.agent.reviewed_plan = original_plan
                            channel.request_draft = original
                            channel.set_consent(True)
                            channel.receive({**binding, "receipt": f"professor-{mode}", "body": message})
                            channel.receive({**binding, "receipt": f"unrelated-{mode}",
                                             "body": "Remember preference: Synthetic SMS"})
                            if mode == "professor-browser-stop":
                                channel.receive({**binding, "receipt": "briefing-relinked", "body": briefing})
                            if mode == "briefing-revoked":
                                channel.receive({**binding, "receipt": "calendar-relinked", "body": calendar})
                self.assertEqual(LocalUserMemory(server.broker).read()["records"], [])
                self.assertEqual(server.broker.effects(), [])
            finally:
                server.shutdown()
                worker.join(3)
                server.server_close()
                self.assertFalse(worker.is_alive())
