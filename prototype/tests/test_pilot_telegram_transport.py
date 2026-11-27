from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest

import requests

from imperium.pilot.contracts import ProviderError
from imperium.pilot.telegram_transport import API, OwnerRoute, TelegramBotTransport


NOW = 1_800_000_000
ROUTE = OwnerRoute(123456, 234567, 234567, 1, NOW - 180, NOW + 3600)
TOKEN_FIXTURE = "123456:" + "a" * 32
BODY = "Review this exact message."


def chat(identity=ROUTE.chat_id, kind="private"):
    return {"id": identity, "type": kind}


def sender(identity=ROUTE.user_id, bot=False):
    return {"id": identity, "is_bot": bot}


def message(message_id=7, text=BODY, **changes):
    return {
        "message_id": message_id,
        "chat": chat(),
        "from": sender(),
        "text": text,
        "date": NOW - 1,
    } | changes


def update(update_id, **changes):
    return {"update_id": update_id, "message": message(**changes)}


def accepted(text=BODY, message_id=9, **changes):
    return message(message_id, text, **{"from": sender(ROUTE.bot_id, True), "date": NOW} | changes)


def success(result):
    return 200, {"ok": True, "result": result}


@contextmanager
def fixture(responses):
    calls = []
    queue = list(responses)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            method = self.path.removeprefix("/bot" + TOKEN_FIXTURE + "/")
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((method, payload))
            assert queue, "unexpected request"
            expected, status, response = queue.pop(0)
            if method != expected:
                self.send_error(500)
                return
            data = json.dumps(response(payload) if callable(response) else response).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    class LocalSession(requests.Session):
        def post(self, url, **kwargs):
            assert url.startswith(API + "/bot" + TOKEN_FIXTURE + "/")
            assert kwargs["allow_redirects"] is False and kwargs["stream"] is True
            return super().post(f"http://127.0.0.1:{server.server_port}" + url.removeprefix(API), **kwargs)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, LocalSession() as http:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            client = TelegramBotTransport(ROUTE, TOKEN_FIXTURE, session=http, clock=lambda: NOW)
            yield client, calls, queue
        finally:
            server.shutdown()
            worker.join()


IDENTITY = ("getMe", *success(sender(ROUTE.bot_id, True)))
NO_WEBHOOK = ("getWebhookInfo", *success({"url": "", "pending_update_count": 0}))


class TelegramTransportTests(unittest.TestCase):
    def test_exact_owner_poll_and_reply_proof_only(self):
        valid_reply = message(2, BODY, **{"from": sender(ROUTE.bot_id, True), "date": NOW - 10})
        updates = [
            update(100, text="Yes", reply_to_message=valid_reply),
            update(101, text="wrong chat private data", chat=chat(345678)),
            update(102, text="wrong sender", **{"from": sender(345678)}),
            update(103, text="group", chat=chat(kind="group")),
            update(104, text="forwarded", forward_origin={}),
            update(105, text="old", date=NOW - 181),
            update(106, text="ignored reply relation", reply_to_message=message(2, BODY)),
        ]
        with fixture([IDENTITY, NO_WEBHOOK, ("getUpdates", *success(updates))]) as (client, calls, queue):
            actual = client.poll(100, current=lambda: True, wait=1)
            self.assertEqual([item.update_id for item in actual], list(range(100, 107)))
            self.assertEqual(actual[0].incoming.text, "Yes")
            self.assertEqual(actual[0].incoming.reply_message_id, 2)
            self.assertEqual(actual[0].incoming.reply_text_sha256, sha256(BODY.encode()).hexdigest())
            self.assertTrue(all(item.incoming is None for item in actual[1:6]))
            self.assertIsNone(actual[6].incoming.reply_message_id)
            self.assertNotIn("wrong chat private data", repr(actual))
            self.assertEqual(
                calls[-1],
                ("getUpdates", {"timeout": 1, "limit": 20, "allowed_updates": ["message"], "offset": 100}),
            )
            self.assertFalse(queue)

    def test_poll_refuses_existing_webhook_and_wrong_bot(self):
        with fixture([IDENTITY, ("getWebhookInfo", *success({"url": "https://example.invalid/hook"}))]) as (
            client,
            calls,
            _,
        ):
            with self.assertRaisesRegex(ProviderError, "telegram-polling-unavailable"):
                client.poll(None, current=lambda: True)
            self.assertEqual([call[0] for call in calls], ["getMe", "getWebhookInfo"])
        with fixture([("getMe", *success(sender(987654, True)))]) as (client, calls, _):
            with self.assertRaisesRegex(ProviderError, "telegram-bot-identity-mismatch"):
                client.poll(None, current=lambda: True)
            self.assertEqual(len(calls), 1)

    def test_malformed_or_reordered_batch_not_partially_admitted(self):
        for updates in (
            [update(100), update(99)],
            [update(99)],
            [update(100), {"update_id": True}],
            [update(100), update(100)],
        ):
            with (
                self.subTest(updates=updates),
                fixture([IDENTITY, NO_WEBHOOK, ("getUpdates", *success(updates))]) as (client, _, _),
            ):
                with self.assertRaises(ProviderError):
                    client.poll(100, current=lambda: True)

    def test_send_requires_authorize_and_acceptance_is_not_delivery(self):
        with fixture([IDENTITY, ("sendMessage", *success(accepted()))]) as (client, calls, queue):
            authorized = []

            def authorize():
                self.assertEqual(len(calls), 1)
                authorized.append(True)
                return True

            response = client.send(BODY, current=lambda: True, authorize=authorize)
            self.assertEqual(authorized, [True])
            self.assertEqual(response.message_id, 9)
            self.assertEqual(response.delivery, "unknown")
            self.assertEqual(response.body_sha256, sha256(BODY.encode()).hexdigest())
            self.assertEqual(
                calls[-1],
                (
                    "sendMessage",
                    {
                        "chat_id": ROUTE.chat_id,
                        "text": BODY,
                        "allow_paid_broadcast": False,
                        "link_preview_options": {"is_disabled": True},
                    },
                ),
            )
            self.assertFalse(queue)
        with fixture([IDENTITY]) as (client, calls, _):
            with self.assertRaisesRegex(ProviderError, "telegram-dispatch-not-authorized"):
                client.send(BODY, current=lambda: True, authorize=lambda: False)
            self.assertEqual(len(calls), 1)

    def test_send_mismatch_and_server_failure_uncertain_but_rejection_distinct(self):
        for response, uncertain in (
            (success(accepted(chat=chat(999999))), True),
            (success(accepted("wrong payload")), True),
            ((500, {"ok": False, "error_code": 500}), True),
            ((403, {"ok": False, "error_code": 403}), False),
        ):
            with (
                self.subTest(response=response),
                fixture([IDENTITY, ("sendMessage", *response)]) as (client, calls, _),
            ):
                with self.assertRaises(ProviderError) as error:
                    client.send(BODY, current=lambda: True, authorize=lambda: True)
                self.assertEqual(error.exception.uncertain, uncertain)
                self.assertNotIn(TOKEN_FIXTURE, str(error.exception))
                self.assertEqual(len(calls), 2)  # Never automatic retry.

    def test_revocation_before_post_and_credential_mismatch(self):
        with self.assertRaisesRegex(ValueError, "telegram-bot-credential-invalid"):
            TelegramBotTransport(ROUTE, "999999:" + "b" * 32)
        with fixture([IDENTITY]) as (client, calls, _):
            revoked = False

            def authorize():
                nonlocal revoked
                revoked = True
                return True

            with self.assertRaisesRegex(ProviderError, "telegram-dispatch-not-authorized"):
                client.send(BODY, current=lambda: not revoked, authorize=authorize)
            self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
