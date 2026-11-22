"""Synthetic Bandwidth boundary tests; no provider account or SMS is used."""

import base64
from io import BytesIO
import json
from types import SimpleNamespace
import unittest

import requests

from imperium.pilot.bandwidth import (
    BandwidthAdapter,
    BandwidthClient,
    BandwidthWebhook,
    BUILD_URL,
    MAX_BYTES,
    MESSAGE_LOG_URL,
    TOKEN_URL,
    TRIAL_PREFIX,
)
from imperium.pilot.contracts import ProviderError


ACCOUNT = "1234567"
APP = "93de2206-9669-4e07-948d-329f4b722ee2"
OWNER, NUMBER = "+15555550101", "+15555550202"
OPERATION = "a" * 32
MESSAGE = "1760281200000xk4m2je7j7jklbn2"
PASSWORD = "synthetic-callback-password-not-a-secret"


def accepted(payload):
    return payload | {
        "id": MESSAGE,
        "owner": NUMBER,
        "direction": "out",
        "segmentCount": 1,
        "text": TRIAL_PREFIX + payload["text"],
    }


def callback(kind="message-received"):
    inbound = kind == "message-received"
    return {
        "type": kind,
        "to": NUMBER if inbound else OWNER,
        "message": {
            "id": MESSAGE,
            "owner": NUMBER,
            "applicationId": APP,
            "direction": "in" if inbound else "out",
            "from": OWNER if inbound else NUMBER,
            "to": [NUMBER if inbound else OWNER],
            "text": "Hello Vance" if inbound else "",
            "segmentCount": 1,
            **({"time": "1970-01-01T00:00:06.500Z"} if inbound else {"tag": OPERATION}),
        },
    }


def environ(events=None, *, raw=None):
    if raw is None:
        raw = json.dumps(events or [callback()]).encode()
    return {
        "PATH_INFO": "/sms/owner/bandwidth",
        "QUERY_STRING": "",
        "REQUEST_METHOD": "POST",
        "CONTENT_TYPE": "application/json",
        "CONTENT_LENGTH": str(len(raw)),
        "wsgi.input": BytesIO(raw),
        "HTTP_AUTHORIZATION": "Basic " + base64.b64encode(("owner:" + PASSWORD).encode()).decode(),
    }


class BandwidthAdapterTests(unittest.TestCase):
    def setUp(self):
        self.sent, self.received = [], []

        def send(payload):
            self.sent.append(payload)
            return accepted(payload)

        self.client = SimpleNamespace(send=send)
        self.adapter = BandwidthAdapter(ACCOUNT, APP, OWNER, NUMBER, "owner", PASSWORD, self.client)

        def ingest(account, events):
            self.received.append((account, events))
            return ["accepted"] * len(events)

        self.webhook = BandwidthWebhook(
            self.adapter, SimpleNamespace(ingest_bandwidth_events=ingest), "owner"
        )

    def dispatch(self, env):
        statuses = []
        body = self.webhook(env, lambda status, headers: statuses.append(status))
        self.assertEqual(body, [])
        return statuses[0]

    def submit(self, **changes):
        values = dict(account=ACCOUNT, sender=NUMBER, recipient=OWNER, body="Test", operation=OPERATION)
        return self.adapter.submit(**(values | changes))

    def test_acceptance_matches_exact_message_without_claiming_delivery(self):
        self.assertEqual(self.submit(), MESSAGE)
        self.assertEqual(
            self.sent,
            [
                {
                    "applicationId": APP,
                    "from": NUMBER,
                    "to": [OWNER],
                    "text": "Test",
                    "tag": OPERATION,
                }
            ],
        )
        self.assertFalse(self.adapter.billing_audit_available)
        for field, bad in (("tag", "b" * 32), ("text", "wrong"), ("from", OWNER), ("segmentCount", 2)):
            with self.subTest(field=field):
                self.client.send = lambda payload: accepted(payload) | {field: bad}
                with self.assertRaises(ProviderError) as caught:
                    self.submit()
                self.assertTrue(caught.exception.uncertain)

    def test_invalid_submissions_have_no_external_effect(self):
        for changes in (
            {"body": "x" * 130},
            {"body": "x" * 128 + "["},
            {"body": "x" + chr(96)},
            {"body": "x\t"},
            {"body": "Emoji 🙂"},
            {"body": "\x00"},
            {"body": " "},
            {"recipient": NUMBER},
            {"account": "999"},
            {"operation": "invalid"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProviderError) as caught:
                self.submit(**changes)
            self.assertFalse(caught.exception.uncertain)
        self.assertEqual(self.sent, [])
        self.assertEqual(self.submit(body="x" * 129), MESSAGE)
        self.assertEqual(self.submit(body="x" * 127 + "["), MESSAGE)

    def test_provider_callback_password_length_is_enforced_before_any_network_call(self):
        for length in (31, 64, 256):
            with self.subTest(length=length), self.assertRaises(ValueError):
                BandwidthAdapter(ACCOUNT, APP, OWNER, NUMBER, "owner", "x" * length, self.client)
        for length in (32, 48, 63):
            BandwidthAdapter(ACCOUNT, APP, OWNER, NUMBER, "owner", "x" * length, self.client)
        self.assertEqual(self.sent, [])

    def test_authenticated_batch_is_normalized_before_persistence(self):
        events = [
            callback(),
            callback("message-sent"),
            callback("message-delivered"),
            callback("message-failed"),
        ]
        self.assertEqual(self.dispatch(environ(events)), "200 OK")
        self.assertEqual(len(self.received), 1)
        account, values = self.received[0]
        self.assertEqual(account, "owner")
        self.assertEqual(
            values[0], {"kind": "inbound", "receipt": MESSAGE, "body": "Hello Vance", "created_at": 6.5}
        )
        self.assertEqual([e["state"] for e in values[1:]], ["sent", "delivered", "failed"])
        self.assertTrue(all(e["operation"] == OPERATION for e in values[1:]))

    def test_authentication_rejects_before_body_read(self):
        class ForbiddenRead:
            def read(self, *_):
                raise AssertionError("unauthenticated body read")

        for auth in (None, "", "Basic !!!", "Bearer token", "Basic " + "x" * 2000):
            env = environ()
            env.update(HTTP_AUTHORIZATION=auth, **{"wsgi.input": ForbiddenRead()})
            self.assertEqual(self.dispatch(env), "403 Forbidden")
        self.assertEqual(self.received, [])

    def test_wrong_route_in_any_event_prevents_whole_batch_effect(self):
        for location, field, bad in (
            ("message", "applicationId", "different"),
            ("message", "owner", OWNER),
            ("message", "from", NUMBER),
            ("message", "to", [NUMBER, OWNER]),
            ("message", "direction", "out"),
            ("message", "accountId", "999"),
            ("message", "media", ["https://evil.invalid/media"]),
            ("event", "to", OWNER),
            ("event", "accountId", "999"),
        ):
            bad_event = callback()
            target = bad_event["message"] if location == "message" else bad_event
            target[field] = bad
            self.assertEqual(self.dispatch(environ([callback(), bad_event])), "400 Bad Request")
        invalid_delivery = callback("message-delivered")
        invalid_delivery["message"]["tag"] = "wrong"
        self.assertEqual(self.dispatch(environ([callback(), invalid_delivery])), "400 Bad Request")
        self.assertEqual(self.received, [])

    def test_malformed_or_excessive_bodies_have_no_effect(self):
        raw_cases = (
            b'[{"type":"message-received","type":"message-delivered"}]',
            b'[{"message":NaN}]',
            b"{}",
            b"[]",
            b'"string"',
            b"\xff",
            b"[" * 1200 + b"]" * 1200,
            json.dumps([callback()] * 101).encode(),
            b" " * (MAX_BYTES + 1),
        )
        for raw in raw_cases:
            with self.subTest(length=len(raw)):
                self.assertEqual(self.dispatch(environ(raw=raw)), "400 Bad Request")
        env = environ()
        env["CONTENT_LENGTH"] = str(int(env["CONTENT_LENGTH"]) + 1)
        self.assertEqual(self.dispatch(env), "400 Bad Request")
        env = environ()
        env["HTTP_TRANSFER_ENCODING"] = "chunked"
        self.assertEqual(self.dispatch(env), "400 Bad Request")
        self.assertEqual(self.received, [])

    def test_handler_limits_routes_and_does_not_ack_storage_failure(self):
        for patch, expected in (
            ({"PATH_INFO": "/sms/other/bandwidth"}, "404 Not Found"),
            ({"QUERY_STRING": "redirect=yes"}, "404 Not Found"),
            ({"REQUEST_METHOD": "GET"}, "405 Method Not Allowed"),
            ({"CONTENT_TYPE": "text/plain"}, "415 Unsupported Media Type"),
        ):
            self.assertEqual(self.dispatch(environ() | patch), expected)
        self.assertEqual(self.received, [])

        def fail(*_):
            raise OSError("private database path")

        self.webhook.pilot.ingest_bandwidth_events = fail
        self.assertEqual(self.dispatch(environ()), "503 Service Unavailable")
        self.webhook.pilot.ingest_bandwidth_events = lambda *_: None
        self.assertEqual(self.dispatch(environ()), "503 Service Unavailable")
        self.webhook.pilot.ingest_bandwidth_events = lambda *_: ["refused"]
        self.assertEqual(self.dispatch(environ()), "403 Forbidden")


class Response:
    def __init__(self, status, value):
        self.status_code = status
        self.raw = json.dumps(value).encode() if not isinstance(value, bytes) else value
        self.closed = False
        self.headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def iter_content(self, chunk_size):
        for i in range(0, len(self.raw), chunk_size):
            yield self.raw[i : i + chunk_size]

    def close(self):
        self.closed = True


class Session:
    def __init__(self, responses):
        self.responses, self.calls, self.closed = list(responses), [], False
        self.reads = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self._response()

    def get(self, url, **kwargs):
        self.reads.append((url, kwargs))
        return self._response()

    def _response(self):
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self.closed = True


def token():
    return Response(200, {"access_token": "synthetic.token", "token_type": "Bearer", "expires_in": 3600})


class BandwidthTransportTests(unittest.TestCase):
    def test_sms_callback_comparison_checks_the_complete_route_without_echoing_urls(self):
        expected = "https://private-route.example.test/sms/owner/bandwidth"
        accepted = "https://PRIVATE-ROUTE.example.test:443/sms/owner/bandwidth"
        for observed, matching in (
            (accepted, True),
            (None, None),
            ("https://unrelated.example.test/sms/owner/bandwidth", False),
            (expected.replace("/owner/", "/different/"), False),
            (expected.replace(".test/", ".test:8443/"), False),
            (expected.replace(".test/", ".test:/"), False),
            (expected.replace("https://", "https://private-user@"), False),
            (expected + "?private-query", False),
            (expected + "#private-fragment", False),
        ):
            with self.subTest(matching=matching):
                session = Session(
                    [
                        token(),
                        Response(
                            200,
                            {
                                "applicationId": APP,
                                "serviceType": "Messaging-V2",
                                "inboundCallbackUrl": observed,
                                "outboundCallbackUrl": accepted,
                            },
                        ),
                        Response(403, {}),
                    ]
                )
                report = BandwidthClient(ACCOUNT, "client", "secret", session=session).inspect_sms_access(
                    APP, expected_callback=expected
                )
                self.assertIs(report["application"]["inbound_callback_matches_route"], matching)
                self.assertIs(report["application"]["outbound_callback_matches_route"], True)
                self.assertNotIn("example.test", json.dumps(report))
                self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
                self.assertEqual(len(session.reads), 2)

    def test_voice_callback_comparison_requires_the_configured_application_and_post_routes(self):
        base = "https://private-voice.example.test/voice/bandwidth/"
        callbacks = base + "initiate", base + "disconnect"
        app = {
            "applicationId": APP,
            "serviceType": "Voice-V2",
            "callInitiatedCallbackUrl": callbacks[0],
            "callStatusCallbackUrl": callbacks[1],
        }
        for configured, snapshot, outcome in (
            (APP, app, (True, True, True, True)),
            (APP, app | {"callStatusCallbackUrl": callbacks[0]}, (True, True, False, True)),
            (APP, app | {"callStatusMethod": "GET"}, (True, True, True, False)),
            (APP, app | {"callStatusCallbackUrl": None}, (True, True, None, None)),
            ("11111111-1111-4111-8111-111111111111", app, (False, None, None, None)),
        ):
            with self.subTest(outcome=outcome):
                record = {
                    "phoneNumber": NUMBER,
                    "voiceConfigurationPackage": {"accountId": ACCOUNT, "httpVoiceV2ApplicationId": APP},
                }
                session = Session([token(), Response(200, {"data": record}), Response(200, snapshot)])
                report = BandwidthClient(ACCOUNT, "client", "secret", session=session).inspect_voice(
                    NUMBER, expected_application=configured, expected_callbacks=callbacks
                )
                self.assertEqual(
                    tuple(
                        report.get(field)
                        for field in (
                            "configured_voice_application_matches",
                            "initiate_callback_matches_route",
                            "disconnect_callback_matches_route",
                            "callbacks_use_post",
                        )
                    ),
                    outcome,
                )
                self.assertNotIn("example.test", json.dumps(report))
                self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
                self.assertEqual(len(session.reads), 2)

    def test_sms_access_uses_one_oauth_exchange_and_two_read_only_endpoints(self):
        claims = {"accounts": [ACCOUNT], "roles": ["HTTP Application Management"], "express": True}
        encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        bearer = token()
        bearer.raw = json.dumps(
            {"access_token": f"header.{encoded}.signature", "token_type": "Bearer", "expires_in": 3600}
        ).encode()
        app = Response(
            200,
            {
                "applicationId": APP,
                "serviceType": "Messaging-V2",
                "inboundCallbackUrl": "https://private-callback.example.test/sms",
                "outboundCallbackUrl": "http://private-callback.example.test/status",
            },
        )
        denied = Response(403, b"private denial")
        denied.headers["X-Request-Id"] = "fixture-denial"
        session = Session([bearer, app, denied])
        result = BandwidthClient(ACCOUNT, "client", "secret", session=session).inspect_sms_access(APP)
        self.assertEqual(
            result,
            {
                "credential_hints": {
                    "build_account": True,
                    "account_listed": True,
                    "application_role_hint": True,
                    "sms_role_hint": False,
                },
                "application": {
                    "http_status": 200,
                    "matching_sms_application": True,
                    "inbound_callback_uses_https": True,
                    "outbound_callback_uses_https": False,
                },
                "messaging_settings": {"http_status": 403, "request_id": "fixture-denial"},
            },
        )
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        origin = f"https://api.bandwidth.com/api/v2/accounts/{ACCOUNT}"
        self.assertEqual(
            [(url, options["headers"]["Accept"]) for url, options in session.reads],
            [
                (f"{origin}/applications/{APP}", "application/json"),
                (f"{origin}/products/messaging/settings", "application/xml"),
            ],
        )
        self.assertTrue(all(not options["allow_redirects"] for _, options in session.reads))
        self.assertTrue(bearer.closed and app.closed and denied.closed)

    def test_sms_access_distinguishes_reported_product_status_from_unknown(self):
        for content, expected in (
            (b"<Enabled>true</Enabled>", {"product_enabled": True}),
            (b"<Enabled>false</Enabled>", {"product_enabled": False}),
            (b"<Enabled> 1 </Enabled>", {"product_enabled": True}),
            (b"<Enabled>true</Enabled><Enabled>false</Enabled>", {"evidence": "response-unavailable"}),
            (b"<Enabled>unknown</Enabled>", {"evidence": "response-unavailable"}),
        ):
            with self.subTest(content=content):
                body = (
                    b"<MessagingSettingsResponse><MessagingSettings>"
                    + content
                    + (b"</MessagingSettings></MessagingSettingsResponse>")
                )
                session = Session(
                    [
                        token(),
                        Response(200, {"applicationId": "wrong-id", "serviceType": "Messaging-V2"}),
                        Response(200, body),
                    ]
                )
                result = BandwidthClient(ACCOUNT, "client", "secret", session=session).inspect_sms_access(APP)
                self.assertTrue(all(value is None for value in result["credential_hints"].values()))
                self.assertEqual(
                    result["application"], {"http_status": 200, "matching_sms_application": False}
                )
                self.assertEqual(result["messaging_settings"], {"http_status": 200} | expected)

    def test_sms_access_summarizes_only_documented_catalog_fields(self):
        for status, body, expected in (
            (
                200,
                {"products": [{"name": "MESSAGING", "features": ["SMS", "httpv2", "private-feature"]}]},
                {"messaging_listed": True, "sms_feature_listed": True, "http_v2_feature_listed": True},
            ),
            (
                200,
                {"products": [{"name": "MESSAGING", "features": ["MMS"]}]},
                {"messaging_listed": True, "sms_feature_listed": False, "http_v2_feature_listed": False},
            ),
            (200, {"products": [{"name": "MESSAGING"}]}, {"messaging_listed": True}),
            (
                200,
                {"products": []},
                {"messaging_listed": False, "sms_feature_listed": False, "http_v2_feature_listed": False},
            ),
            (
                200,
                {"products": [{"name": "MESSAGING", "features": "SMS"}]},
                {"evidence": "response-unavailable"},
            ),
            (
                200,
                {"products": [{"name": "Messaging"}, {"name": "MESSAGING"}]},
                {"evidence": "response-unavailable"},
            ),
            (403, b"private denial", {}),
        ):
            with self.subTest(status=status, body=body):
                catalog = Response(status, body)
                catalog.headers["X-Request-Id"] = "catalog-fixture"
                session = Session([token(), Response(403, {}), Response(403, {}), catalog])
                result = BandwidthClient(ACCOUNT, "client", "secret", session=session).inspect_sms_access(
                    APP, read_products=True
                )
                self.assertEqual(
                    result["account_products"],
                    {"http_status": status, "request_id": "catalog-fixture"} | expected,
                )
                self.assertEqual(result["messaging_settings"], {"http_status": 403})
                self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
                url, options = session.reads[-1]
                self.assertEqual(url, f"https://api.bandwidth.com/api/v2/accounts/{ACCOUNT}/products")
                self.assertEqual(options["headers"]["Accept"], "application/json")
                self.assertFalse(options["allow_redirects"])
                self.assertTrue(catalog.closed)

    def test_sms_access_reads_account_http_feature_without_disclosing_proxy_id(self):
        def feature(contents):
            return (
                b"<AccountHttpFeatureResponse><AccountHttpFeature>"
                + contents
                + b"</AccountHttpFeature></AccountHttpFeatureResponse>"
            )

        for status, body, expected in (
            (
                200,
                feature(b"<DefaultProxyPeerId>998877</DefaultProxyPeerId>"),
                {"default_proxy_id_reported": True},
            ),
            (200, feature(b""), {"default_proxy_id_reported": False}),
            (
                200,
                feature(
                    b"<DefaultProxyPeerId>998877</DefaultProxyPeerId><DefaultProxyPeerId>879654</DefaultProxyPeerId>"
                ),
                {"evidence": "response-unavailable"},
            ),
            (
                200,
                feature(b"<DefaultProxyPeerId>invalid</DefaultProxyPeerId>"),
                {"evidence": "response-unavailable"},
            ),
            (403, b"private denial", {}),
        ):
            with self.subTest(status=status, expected=expected):
                feature_response = Response(status, body)
                feature_response.headers["X-Request-Id"] = "feature-fixture"
                session = Session([token(), Response(403, {}), Response(403, {}), feature_response])
                result = BandwidthClient(ACCOUNT, "client", "secret", session=session).inspect_sms_access(
                    APP, read_http_feature=True
                )
                self.assertEqual(
                    result["account_http_feature"],
                    {"http_status": status, "request_id": "feature-fixture"} | expected,
                )
                self.assertEqual(result["messaging_settings"], {"http_status": 403})
                self.assertNotIn("account_products", result)
                self.assertNotIn("998877", json.dumps(result))
                self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
                self.assertEqual(len(session.reads), 3)
                url, options = session.reads[-1]
                self.assertEqual(
                    url,
                    f"https://api.bandwidth.com/api/v2/accounts/{ACCOUNT}/products/messaging/features/http",
                )
                self.assertEqual(options["headers"]["Accept"], "application/xml")
                self.assertFalse(options["allow_redirects"])
                self.assertTrue(feature_response.closed)

    def test_sms_access_matches_the_number_account_and_exact_application_location(self):
        for label, account, peers_status, peers, expected_number, expected_link in (
            ("linked", ACCOUNT, 200, [("25", "36"), ("98", "76")], True, True),
            ("wrong site", ACCOUNT, 200, [("25", "76"), ("98", "36")], True, False),
            ("empty list", ACCOUNT, 200, [], True, False),
            ("other account", "2345678", 200, [("25", "36")], False, None),
            ("denied list", ACCOUNT, 403, [], True, None),
            ("invalid list", ACCOUNT, 200, [("25", "invalid")], True, None),
        ):
            with self.subTest(label=label):
                detail = {
                    "phoneNumber": NUMBER,
                    "accountId": int(account),
                    "status": "Inservice",
                    "subAccount": {"id": 25},
                    "location": {"locationId": 36},
                    "messagingSettings": {"smsEnabled": "true", "campaignFullyProvisioned": False},
                }
                entries = "".join(
                    f"<AssociatedSipPeer><SiteId>{site}</SiteId><PeerId>{peer}</PeerId></AssociatedSipPeer>"
                    for site, peer in peers
                )
                locations = f"""<AssociatedSipPeersResponse><AssociatedSipPeers>
                    {entries}</AssociatedSipPeers></AssociatedSipPeersResponse>""".encode()
                responses = [
                    token(),
                    Response(200, {"applicationId": APP, "serviceType": "Messaging-V2"}),
                    Response(403, b"private denial"),
                    Response(200, detail),
                    Response(peers_status, locations),
                ]
                if expected_link:
                    responses.append(Response(403, {}))
                session = Session(responses)
                report = BandwidthClient(ACCOUNT, "client", "secret", session=session).inspect_sms_access(
                    APP, number=NUMBER
                )
                self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
                self.assertEqual(
                    [url for url, _ in session.reads][2:4],
                    [
                        f"https://api.bandwidth.com/api/v2/tns/%2B{NUMBER[1:]}/tndetails",
                        f"https://api.bandwidth.com/api/v2/accounts/{ACCOUNT}/applications/{APP}/associatedsippeers",
                    ],
                )
                expected = {"number_account_match": expected_number, "http_status": 200}
                if expected_number:
                    expected.update(in_service=True, sms_enabled=True, campaign_fully_provisioned=False)
                self.assertEqual(report["number_details"], expected)
                linked = {"http_status": peers_status}
                if expected_link is not None:
                    linked["number_location_linked"] = expected_link
                if label == "invalid list":
                    linked["evidence"] = "response-unavailable"
                elif peers_status == 200:
                    linked["locations_present"] = bool(peers)
                self.assertEqual(report["application_locations"], linked)
                self.assertEqual(
                    report.get("location_sms_feature"), {"http_status": 403} if expected_link else None
                )
                for private in (NUMBER, NUMBER[2:], ACCOUNT, APP):
                    self.assertNotIn(private, json.dumps(report))

    def test_sms_access_checks_an_exact_number_inside_one_linked_location(self):
        peer = "<AssociatedSipPeer><SiteId>25</SiteId><PeerId>{}</PeerId></AssociatedSipPeer>"
        for label, peers, response, expected in (
            (
                "exact",
                ["36"],
                Response(200, {"phoneNumber": NUMBER, "messagingSettings": {"smsEnabled": True}}),
                {"number_match": True, "sms_enabled": True, "http_status": 200},
            ),
            (
                "different number",
                ["36"],
                Response(200, {"phoneNumber": OWNER}),
                {"number_match": False, "http_status": 200},
            ),
            ("forbidden", ["36"], Response(403, {}), {"http_status": 403}),
            ("multiple", ["36", "37"], None, None),
        ):
            with self.subTest(label=label):
                table = "".join(peer.format(item) for item in peers)
                locations = (
                    f"<AssociatedSipPeersResponse><AssociatedSipPeers>{table}"
                    "</AssociatedSipPeers></AssociatedSipPeersResponse>"
                ).encode()
                replies = [
                    token(),
                    Response(200, {"applicationId": APP, "serviceType": "Messaging-V2"}),
                    Response(403, {}),
                    Response(403, {}),
                    Response(200, locations),
                ]
                if response is not None:
                    replies.append(response)
                if label == "exact":
                    replies.append(
                        Response(
                            200,
                            b"<SipPeerSmsFeatureResponse><SipPeerSmsFeature><SipPeerSmsFeatureSettings>"
                            b"<Protocol>HTTP</Protocol><Zone1>false</Zone1>"
                            b"</SipPeerSmsFeatureSettings></SipPeerSmsFeature></SipPeerSmsFeatureResponse>",
                        )
                    )
                session = Session(replies)
                report = BandwidthClient(ACCOUNT, "client", "secret", session=session).inspect_sms_access(
                    APP, number=NUMBER
                )
                self.assertEqual(report.get("location_number"), expected)
                reads = 4 + (response is not None) + (label == "exact")
                self.assertEqual(len(session.reads), reads)
                self.assertEqual(len(session.calls), 1)
                if response is not None:
                    self.assertEqual(
                        session.reads[4][0],
                        f"https://api.bandwidth.com/api/v2/accounts/{ACCOUNT}/sites/25/sippeers/36/tns/%2B{NUMBER[1:]}",
                    )
                self.assertIs(
                    report["application_locations"].get("number_location_linked"),
                    True if label == "exact" else None,
                )
                if label == "exact":
                    self.assertTrue(
                        session.reads[5][0].endswith("/sites/25/sippeers/36/products/messaging/features/sms")
                    )
                    self.assertEqual(
                        report["location_sms_feature"],
                        {"http_status": 200, "http_protocol": True, "zone1_enabled": False},
                    )

    def test_exact_message_log_does_not_imply_handset_delivery(self):
        record = {
            "messageId": MESSAGE,
            "accountId": ACCOUNT,
            "sourceTn": NUMBER,
            "destinationTn": OWNER,
            "messageDirection": "OUTBOUND",
            "messageType": "sms",
            "messageStatus": "DELIVERED",
            "segmentCount": 1,
            "text": "private content",
        }
        for status, data, expected in (
            (200, {"messages": [record], "pageInfo": {}, "totalCount": 1}, "matched-provider-log"),
            (200, {"messages": [], "pageInfo": {}, "totalCount": 0}, "log-empty"),
            (
                200,
                {"messages": [record], "pageInfo": {"nextPage": "https://example.test"}, "totalCount": 1},
                "log-unmatched",
            ),
            (200, {"messages": [record, record], "pageInfo": {}, "totalCount": 2}, "log-unmatched"),
            (403, b"private error", "log-unavailable"),
        ):
            with self.subTest(status=status, evidence=expected):
                response = Response(status, data)
                response.headers = {"X-Request-Id": "sanitized-request"}
                session = Session([token(), response])
                client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
                report = client.inspect_message(MESSAGE, NUMBER, OWNER, direction="OUTBOUND")
                self.assertEqual(report["evidence"], expected)
                self.assertFalse(report["handset_verified"])
                self.assertEqual(report["request_id"], "sanitized-request")
                self.assertEqual(
                    report.get("provider_status"), "DELIVERED" if expected == "matched-provider-log" else None
                )
                self.assertNotIn("private", json.dumps(report))
                self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
                [(url, options)] = session.reads
                self.assertEqual(url, MESSAGE_LOG_URL.format(account=ACCOUNT))
                self.assertEqual(options["params"], {"messageId": MESSAGE})
                self.assertFalse(options["allow_redirects"])
                self.assertTrue(response.closed)
        for boundary, wrong in (
            ("messageId", "another-id"),
            ("accountId", "531"),
            ("sourceTn", OWNER),
            ("destinationTn", NUMBER),
            ("messageDirection", "INBOUND"),
            ("messageType", "mms"),
            ("messageStatus", ["DELIVERED"]),
            ("segmentCount", 2),
        ):
            with self.subTest(boundary=boundary):
                session = Session(
                    [
                        token(),
                        Response(
                            200, {"messages": [record | {boundary: wrong}], "pageInfo": {}, "totalCount": 1}
                        ),
                    ]
                )
                client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
                self.assertEqual(
                    client.inspect_message(MESSAGE, NUMBER, OWNER, direction="OUTBOUND")["evidence"],
                    "log-unmatched",
                )

    def test_probe_window_returns_only_sanitized_candidate_metadata(self):
        record = {
            "messageId": MESSAGE,
            "accountId": ACCOUNT,
            "sourceTn": NUMBER,
            "destinationTn": OWNER,
            "messageDirection": "OUTBOUND",
            "messageType": "sms",
            "messageStatus": "DELIVERED",
            "segmentCount": 1,
            "receiveTime": "2025-10-12T14:59:55.123Z",
            "text": "private provider content",
        }
        cases = [
            (200, {"messages": [], "pageInfo": {}, "totalCount": 0}, "log-empty"),
            (200, {"messages": [record], "pageInfo": {}, "totalCount": 1}, "probe-log-candidate"),
            (200, {"messages": [record, record], "pageInfo": {}, "totalCount": 2}, "probe-log-ambiguous"),
            (
                200,
                {"messages": [], "pageInfo": {"nextPage": "private page"}, "totalCount": 0},
                "probe-log-incomplete",
            ),
            (200, {"messages": [record], "pageInfo": {}, "totalCount": 2}, "probe-log-incomplete"),
            (403, b"private error", "log-unavailable"),
        ]
        for field, wrong in (
            ("sourceTn", OWNER),
            ("destinationTn", NUMBER),
            ("accountId", "531"),
            ("messageDirection", "INBOUND"),
            ("messageType", "mms"),
            ("messageId", ""),
            ("segmentCount", 2),
            ("receiveTime", "2025-10-12T14:59:55.122Z"),
            ("receiveTime", "2025-10-12T15:01:00.124Z"),
        ):
            cases.append(
                (
                    200,
                    {"messages": [record | {field: wrong}], "pageInfo": {}, "totalCount": 1},
                    "log-unmatched",
                )
            )
        for status, data, evidence in cases:
            with self.subTest(status=status, evidence=evidence):
                response = Response(status, data)
                response.headers = {"X-Request-Id": "sanitized-request"}
                session = Session([token(), response])
                client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
                report = client.inspect_probe_window(NUMBER, OWNER, "2025-10-12T10:00:00.123987-05:00")
                self.assertEqual(report["evidence"], evidence)
                self.assertIs(report["handset_verified"], False)
                self.assertIs(report["acceptance_verified"], False)
                self.assertEqual(report["request_id"], "sanitized-request")
                self.assertEqual(
                    report.get("candidate_status"), "DELIVERED" if evidence == "probe-log-candidate" else None
                )
                self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
                [(url, options)] = session.reads
                self.assertEqual(url, MESSAGE_LOG_URL.format(account=ACCOUNT))
                self.assertEqual(
                    options["params"],
                    {
                        "sourceTn": NUMBER,
                        "destinationTn": OWNER,
                        "messageDirection": "OUTBOUND",
                        "messageType": "sms",
                        "limit": 10,
                        "fromDateTime": "2025-10-12T14:59:55.123Z",
                        "toDateTime": "2025-10-12T15:01:00.123Z",
                    },
                )
                self.assertFalse(options["allow_redirects"])
                for private in (NUMBER, OWNER, ACCOUNT, MESSAGE, "private"):
                    self.assertNotIn(private, json.dumps(report))

    def test_probe_window_refuses_invalid_route_or_time_before_oauth(self):
        session = Session([])
        client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
        for sender, recipient, observed in (
            (NUMBER, OWNER, "2025-10-12T15:00:00"),
            (NUMBER, OWNER, "9999-12-31T23:59:59Z"),
            (NUMBER, OWNER, None),
            (NUMBER, NUMBER, "2025-10-12T15:00:00Z"),
            ("invalid", OWNER, "2025-10-12T15:00:00Z"),
        ):
            with self.subTest(sender=sender, recipient=recipient, observed=observed):
                with self.assertRaisesRegex(ValueError, "invalid-bandwidth-probe-window"):
                    client.inspect_probe_window(sender, recipient, observed)
        self.assertEqual(session.calls, [])
        self.assertEqual(session.reads, [])

    def test_voice_inventory_links_the_number_to_the_exact_voice_application(self):
        phone = {
            "phoneNumber": NUMBER,
            "inboundActivated": True,
            "outboundNationalActivated": False,
            "voiceConfigurationPackage": {"accountId": int(ACCOUNT), "httpVoiceV2ApplicationId": APP},
        }
        detail = Response(404, {"description": "private number"})
        detail.headers = {"X-Request-Id": "request-404", "X-Bandwidth-Request-Id": "private\ninjected"}
        inventory = Response(200, {"data": [{"phoneNumber": OWNER}, phone]})
        app = Response(
            200,
            {
                "applicationId": APP,
                "serviceType": "Voice-V2",
                "callInitiatedCallbackUrl": "https://private.example.test/number",
                "callbackCredentials": "sensitive",
            },
        )
        session = Session([token(), detail, inventory, app])
        client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
        report = client.inspect_voice(NUMBER)
        self.assertEqual(
            report,
            {
                "number_detail": {"http_status": 404, "request_id": "request-404"},
                "number_inventory": {"http_status": 200},
                "number_match": True,
                "voice_application_attached": True,
                "inbound_active": True,
                "national_outbound_active": False,
                "application_detail": {"http_status": 200},
                "matching_voice_application": True,
                "callback_uses_https": True,
            },
        )
        self.assertEqual([url for url, _ in session.calls], [TOKEN_URL])
        self.assertEqual(
            [url for url, _ in session.reads],
            [
                f"https://api.bandwidth.com/v2/accounts/{ACCOUNT}/phoneNumbers/%2B15555550202/voice",
                f"https://api.bandwidth.com/v2/accounts/{ACCOUNT}/phoneNumbers/voice?limit=100",
                f"https://api.bandwidth.com/api/v2/accounts/{ACCOUNT}/applications/{APP}",
            ],
        )
        self.assertTrue(all(options["allow_redirects"] is False for _, options in session.reads))
        self.assertTrue(all(response.closed for response in (detail, inventory, app)))

    def test_voice_inventory_does_not_follow_unrelated_or_unavailable_application_data(self):
        for value in (
            {"data": {"phoneNumber": OWNER}},
            {"data": {"phoneNumber": NUMBER, "voiceConfigurationPackage": {"accountId": 1}}},
            {
                "data": {
                    "phoneNumber": NUMBER,
                    "voiceConfigurationPackage": {
                        "accountId": int(ACCOUNT),
                        "httpVoiceV2ApplicationId": "other/path",
                    },
                }
            },
            b"sensitive" * MAX_BYTES,
        ):
            with self.subTest(kind=type(value).__name__):
                response = Response(200, value)
                session = Session([token(), response])
                client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
                report = client.inspect_voice(NUMBER)
                self.assertIsNone(report["voice_application_attached"])
                self.assertNotIn("application_detail", report)
                self.assertTrue(response.closed)
                self.assertEqual(len(session.reads), 1)
                self.assertNotIn("sensitive", json.dumps(report))

    def test_voice_application_access_denial_leaves_application_details_unverified(self):
        rows = [
            token(),
            Response(
                200,
                {
                    "data": {
                        "phoneNumber": NUMBER,
                        "voiceConfigurationPackage": {
                            "accountId": int(ACCOUNT),
                            "httpVoiceV2ApplicationId": APP,
                        },
                    }
                },
            ),
            Response(403, b"private raw refusal"),
        ]
        session = Session(rows)
        client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
        report = client.inspect_voice(NUMBER)
        self.assertTrue(report["voice_application_attached"])
        self.assertEqual(report["application_detail"], {"http_status": 403})
        self.assertNotIn("matching_voice_application", report)
        self.assertNotIn("private", json.dumps(report))

    def test_sanitized_status_survives_invalid_body_before_adapter_validation(self):
        observations = []
        response = Response(202, b"not-json-containing-private-data")
        response.headers = {
            "X-Request-Id": "request-123",
            "Authorization": "private-token",
            "X-Correlation-Id": "bad\r\nprivate",
        }
        session = Session([token(), response])
        client = BandwidthClient(
            ACCOUNT,
            "client",
            "secret",
            session=session,
            submission_observer=lambda operation, record: observations.append((operation, record)),
        )
        with self.assertRaises(ProviderError) as caught:
            client.send({"tag": OPERATION, "text": "private-message"})
        self.assertTrue(caught.exception.uncertain)
        self.assertEqual(
            observations,
            [
                (
                    OPERATION,
                    {
                        "phase": "http-response",
                        "status": 202,
                        "correlations": {"x-request-id": "request-123"},
                    },
                )
            ],
        )
        self.assertNotIn("private", json.dumps(observations))
        self.assertEqual(len(session.calls), 2)

    def test_candidate_native_id_is_observed_without_claiming_acceptance(self):
        observations = []
        response = Response(202, {"id": MESSAGE, "segmentCount": 1, "text": "private-message"})
        client = BandwidthClient(
            ACCOUNT,
            "client",
            "secret",
            session=Session([token(), response]),
            submission_observer=lambda operation, record: observations.append(record),
        )
        adapter = BandwidthAdapter(ACCOUNT, APP, OWNER, NUMBER, "owner", PASSWORD, client)
        with self.assertRaises(ProviderError) as caught:
            adapter.submit(account=ACCOUNT, sender=NUMBER, recipient=OWNER, body="Test", operation=OPERATION)
        self.assertTrue(caught.exception.uncertain)
        self.assertEqual(
            observations[-1],
            {"phase": "response-object", "status": 202, "external_id": MESSAGE, "segments": 1},
        )
        self.assertNotIn("private", json.dumps(observations))

    def test_rejection_status_is_recorded_and_observer_failure_never_replays(self):
        observations = []
        session = Session([token(), Response(402, {"message": "private"})])
        client = BandwidthClient(
            ACCOUNT,
            "client",
            "secret",
            session=session,
            submission_observer=lambda operation, record: observations.append(record),
        )
        with self.assertRaises(ProviderError) as caught:
            client.send({"tag": OPERATION})
        self.assertEqual(caught.exception.code, "bandwidth-credit-exhausted")
        self.assertEqual(observations[0]["status"], 402)
        self.assertEqual(len(session.calls), 2)

        def failed_journal(*_):
            raise OSError("private-journal-path")

        session = Session([token(), Response(202, {"id": MESSAGE})])
        client = BandwidthClient(
            ACCOUNT, "client", "secret", session=session, submission_observer=failed_journal
        )
        with self.assertRaises(ProviderError) as caught:
            client.send({"tag": OPERATION})
        self.assertTrue(caught.exception.uncertain)
        self.assertFalse(caught.exception.retryable)
        self.assertEqual(len(session.calls), 2)

    def test_documented_submission_error_type_is_sanitized_and_keeps_rejection(self):
        for status, reason in (
            (400, "request-validation"),
            (401, "unauthorized"),
            (403, "forbidden"),
            (415, "unsupported-content-type"),
        ):
            with self.subTest(status=status):
                response = Response(status, {"type": reason, "description": "private response text"})
                response.headers = {
                    "Content-Type": "application/json; charset=utf-8",
                    "X-Request-Id": "request",
                }
                observations = []
                session = Session([token(), response])
                client = BandwidthClient(
                    ACCOUNT,
                    "fixture",
                    "secret",
                    session=session,
                    submission_observer=lambda _, record: observations.append(record),
                )
                with self.assertRaises(ProviderError) as caught:
                    client.send({"tag": OPERATION})
                self.assertEqual(caught.exception.code, "bandwidth-rejected")
                self.assertFalse(caught.exception.uncertain or caught.exception.retryable)
                self.assertEqual(
                    observations,
                    [
                        {
                            "phase": "http-response",
                            "status": status,
                            "correlations": {"x-request-id": "request"},
                        },
                        {"phase": "submission-error-type", "status": status, "error_type": reason},
                    ],
                )
                self.assertEqual(len(session.calls), 2)
                self.assertTrue(response.closed)

    def test_missing_invalid_or_unavailable_submission_error_type_does_not_demote_http(self):
        for scenario, value in (
            ("wrong-status", {"type": "unauthorized"}),
            ("unknown-type", {"type": "private-identifier"}),
            ("wrong-type", {"type": ["forbidden"]}),
            ("duplicate-field", b'{"type":"forbidden","type":"forbidden"}'),
            ("oversize", {"type": "forbidden", "description": "x" * 4096}),
            ("content-type", {"type": "forbidden"}),
            ("timeout", None),
            ("journal-failed", {"type": "forbidden"}),
        ):
            with self.subTest(scenario=scenario):
                response = Response(403, value)
                response.headers = {
                    "Content-Type": "text/plain" if scenario == "content-type" else "application/json"
                }
                if scenario == "timeout":

                    def timed_out(chunk_size):
                        raise requests.Timeout("private response details")

                    response.iter_content = timed_out
                observations = []

                def observe(_, record):
                    if scenario == "journal-failed" and record["phase"] == "submission-error-type":
                        raise OSError("private journal path")
                    observations.append(record)

                session = Session([token(), response])
                client = BandwidthClient(
                    ACCOUNT, "fixture", "secret", session=session, submission_observer=observe
                )
                with self.assertRaises(ProviderError) as caught:
                    client.send({"tag": OPERATION})
                self.assertEqual(caught.exception.code, "bandwidth-rejected")
                self.assertFalse(caught.exception.uncertain or caught.exception.retryable)
                self.assertEqual(
                    observations, [{"phase": "http-response", "status": 403, "correlations": {}}]
                )
                self.assertEqual(len(session.calls), 2)

    def test_invalid_oauth_response_never_reaches_message_endpoint(self):
        for changes in (
            {"token_type": None},
            {"access_token": "token\r\nHeader: value"},
            {"expires_in": True},
            {"expires_in": 0},
        ):
            value = {"access_token": "synthetic.token", "token_type": "Bearer", "expires_in": 3600}
            session = Session([Response(200, value | changes)])
            client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
            with self.assertRaises(ProviderError) as caught:
                client.send({})
            self.assertEqual(caught.exception.code, "bandwidth-token-invalid")
            self.assertFalse(caught.exception.uncertain)
            self.assertEqual(len(session.calls), 1)

    def test_oauth_cache_expiry_fixed_hosts_and_no_redirects(self):
        now = [100.0]
        replies = [
            token(),
            Response(202, {"id": "first"}),
            Response(202, {"id": "second"}),
            token(),
            Response(202, {"id": "third"}),
        ]
        session = Session(replies)
        client = BandwidthClient(ACCOUNT, "client", "secret", session=session, clock=lambda: now[0])
        self.assertEqual(client.send({})["id"], "first")
        self.assertEqual(client.send({})["id"], "second")
        now[0] += 3600
        self.assertEqual(client.send({})["id"], "third")
        self.assertEqual(
            [u for u, _ in session.calls],
            [
                TOKEN_URL,
                BUILD_URL.format(account=ACCOUNT),
                BUILD_URL.format(account=ACCOUNT),
                TOKEN_URL,
                BUILD_URL.format(account=ACCOUNT),
            ],
        )
        self.assertTrue(
            all(
                k["allow_redirects"] is False and k["stream"] is True and k["timeout"] == (5, 15)
                for _, k in session.calls
            )
        )
        self.assertFalse(session.trust_env)
        self.assertTrue(all(r.closed for r in replies))
        client.close()
        self.assertTrue(session.closed)
        self.assertIsNone(client._token)

    def test_ambiguous_send_is_never_retried_or_refreshed(self):
        for response in (
            Response(500, {}),
            Response(302, {}),
            Response(408, {}),
            Response(202, b"broken"),
            Response(202, b" " * (MAX_BYTES + 1)),
            requests.Timeout("private request details"),
        ):
            session = Session([token(), response])
            client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
            with self.assertRaises(ProviderError) as caught:
                client.send({"text": "private"})
            self.assertTrue(caught.exception.uncertain)
            self.assertFalse(caught.exception.retryable)
            self.assertEqual(str(caught.exception), "bandwidth-submission-uncertain")
            self.assertEqual(len(session.calls), 2)

    def test_rejections_and_token_failure_are_distinct_from_uncertain_send(self):
        for status, code, retryable in (
            (429, "bandwidth-rate-limited", True),
            (402, "bandwidth-credit-exhausted", False),
            (401, "bandwidth-rejected", False),
        ):
            session = Session([token(), Response(status, {})])
            client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
            with self.assertRaises(ProviderError) as caught:
                client.send({})
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(caught.exception.retryable, retryable)
            self.assertFalse(caught.exception.uncertain)
            self.assertEqual(len(session.calls), 2)
        session = Session([requests.Timeout("token timeout")])
        client = BandwidthClient(ACCOUNT, "client", "secret", session=session)
        with self.assertRaises(ProviderError) as caught:
            client.send({})
        self.assertFalse(caught.exception.uncertain)
        self.assertTrue(caught.exception.retryable)
        self.assertEqual(len(session.calls), 1)


if __name__ == "__main__":
    unittest.main()
