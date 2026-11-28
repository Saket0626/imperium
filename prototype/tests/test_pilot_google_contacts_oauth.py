"""Two closed OAuth profiles, real loopback callback and disposable token endpoint."""

from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from imperium.pilot import (
    google_contacts_provider as contacts,
    google_contacts_setup as setup,
    google_sheets_oauth as oauth,
    google_sheets_provider as sheets,
)
from imperium.pilot.contracts import ProviderError
from test_pilot_google_contacts_provider import ACCOUNT, RESOURCE, PIN, TOKEN, NOW


EMAIL = "fixture@example.test"
CLIENT = oauth.OAuthClient("fixture-id.apps.googleusercontent.com", "synthetic-client-secret")
CODE = "synthetic-auth-code"
CALLBACK = "/contacts/oauth/callback"
COMPLETE = "/contacts/oauth/complete"
REPLY = {
    "token_type": "Bearer",
    "access_token": TOKEN,
    "scope": " ".join(sorted(contacts.SCOPES)),
    "expires_in": 3600,
}


def proof(profile="contacts"):
    consent = oauth.ConsentSession(CLIENT, 43210, EMAIL, profile=profile)
    state = parse_qs(urlsplit(consent.url).query)["state"][0]
    path = CALLBACK if profile == "contacts" else oauth.CALLBACK
    assert consent.accept(path + "?" + urlencode({"code": CODE, "state": state}), consent.host)
    return consent.take()


class OAuthProfilesTests(unittest.TestCase):
    def test_actual_contacts_callback_profile_path_pkce_and_no_scope_expansion(self):
        observations = {}
        threads = []

        def opener(url):
            parsed = urlsplit(url)
            query = parse_qs(parsed.query)
            observations["query"] = query
            observations["endpoint"] = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

            def simulate():
                with requests.Session() as http:
                    http.trust_env = False
                    callback = query["redirect_uri"][0]
                    args = {"state": query["state"][0], "code": CODE}
                    observations["wrong_profile"] = http.get(
                        callback.replace(CALLBACK, oauth.CALLBACK), params=args, timeout=3
                    ).status_code
                    observations["wrong_state"] = http.get(
                        callback, params=args | {"state": "wrong"}, timeout=3
                    ).status_code
                    reply = http.get(callback, params=args | {"scope": "untrusted-callback-claim"}, timeout=3)
                    observations.update(
                        status=reply.status_code,
                        clean=reply.url,
                        body=reply.text,
                        cache=reply.headers["Cache-Control"],
                    )

            thread = threading.Thread(target=simulate, daemon=True)
            threads.append(thread)
            thread.start()
            return True

        result = oauth.await_consent(CLIENT, EMAIL, profile="contacts", opener=opener, seconds=5)
        for thread in threads:
            thread.join(5)
        query = observations["query"]
        self.assertEqual(observations["endpoint"], oauth.AUTHORIZE_URL)
        self.assertEqual(set(query["scope"][0].split()), contacts.SCOPES)
        self.assertNotIn(sheets.SHEETS_READ_SCOPE, query["scope"][0])
        self.assertEqual(query["access_type"], ["online"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertNotIn("include_granted_scopes", query)
        self.assertEqual(observations["wrong_profile"], 400)
        self.assertEqual(observations["wrong_state"], 400)
        self.assertEqual(observations["status"], 200)
        self.assertTrue(observations["clean"].endswith(COMPLETE))
        self.assertIn("Google Contacts consent returned", observations["body"])
        self.assertNotIn(CODE, observations["body"])
        self.assertEqual(observations["cache"], "no-store")
        self.assertEqual(result.profile, "contacts")
        got, verifier = result.take()
        self.assertEqual(got, CODE)
        self.assertEqual(
            urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="),
            query["code_challenge"][0],
        )
        self.assertNotIn(CODE, repr(result))

    def test_cross_profile_and_arbitrary_scope_never_exchange_and_proof_one_use(self):
        for original, wrong in (("contacts", "sheets"), ("sheets", "contacts")):
            got = proof(original)
            fail = Mock()
            with self.assertRaisesRegex(ProviderError, "oauth-code-invalid$"):
                oauth.exchange(CLIENT, got, session=fail, profile=wrong)
            fail.request.assert_not_called()
            with self.assertRaises(FrozenInstanceError):
                got.profile = wrong

            # Exactly one caller consumes the original proof, even concurrently.
            def take():
                try:
                    return got.take()[0]
                except ProviderError:
                    return "expired"

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(pool.map(lambda _: take(), range(2)), [CODE, "expired"])
        for invalid in ("gmail", "calendar", "contacts.readonly", list(contacts.SCOPES), None):
            opener = Mock()
            with self.assertRaisesRegex(ProviderError, "google-oauth-profile-invalid$"):
                oauth.await_consent(CLIENT, EMAIL, profile=invalid, opener=opener)
            opener.assert_not_called()

    def test_contacts_exchange_fixed_post_exact_scope_and_response(self):
        for value, code in (
            (REPLY, None),
            (REPLY | {"scope": "openid"}, "scopes-unverified"),
            (REPLY | {"scope": " ".join(sorted(sheets.SCOPES))}, "scopes-unverified"),
            (
                REPLY | {"scope": REPLY["scope"] + " https://www.googleapis.com/auth/contacts"},
                "scopes-unverified",
            ),
            (REPLY | {"scope": REPLY["scope"] + " openid"}, "scopes-unverified"),
            (REPLY | {"refresh_token": "unexpected"}, "token-invalid"),
        ):
            with self.subTest(code=code, value=value):
                calls = []

                class Handler(BaseHTTPRequestHandler):
                    def log_message(self, *_):
                        pass

                    def do_POST(self):
                        calls.append(
                            (
                                self.path,
                                parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()),
                            )
                        )
                        payload = json.dumps(value).encode()
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(payload)))
                        self.end_headers()
                        self.wfile.write(payload)

                server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
                thread = threading.Thread(
                    target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
                )
                thread.start()

                class Session(requests.Session):
                    def request(self, method, url, **kwargs):
                        assert (
                            method == "POST"
                            and url == oauth.TOKEN_URL
                            and kwargs["allow_redirects"] is False
                            and kwargs["stream"] is True
                        )
                        return super().request(
                            method, f"http://127.0.0.1:{server.server_port}/token", **kwargs
                        )

                try:
                    original = proof()
                    with Session() as http:
                        if code:
                            with self.assertRaisesRegex(ProviderError, "contacts-oauth-" + code):
                                oauth.exchange(
                                    CLIENT, original, session=http, clock=lambda: NOW, profile="contacts"
                                )
                        else:
                            candidate = oauth.exchange(
                                CLIENT, original, session=http, clock=lambda: NOW, profile="contacts"
                            )
                            self.assertEqual(candidate.scopes, contacts.SCOPES)
                            self.assertEqual(candidate.expires_at, NOW + 3600)
                            self.assertNotIn(TOKEN, repr(candidate))
                        with self.assertRaisesRegex(ProviderError, "session-expired"):
                            oauth.exchange(
                                CLIENT, original, session=http, clock=lambda: NOW, profile="contacts"
                            )
                    self.assertEqual(len(calls), 1)
                    path, body = calls[0]
                    self.assertEqual(path, "/token")
                    self.assertEqual(body["code"], [CODE])
                    self.assertEqual(body["redirect_uri"], ["http://127.0.0.1:43210" + CALLBACK])
                    self.assertEqual(len(body["code_verifier"][0]), 86)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(2)


class CliTests(unittest.TestCase):
    def test_private_cli_uses_only_contacts_profile_and_exact_binding(self):
        from imperium.pilot import config

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = root / "pilot.sqlite3"
            journal.touch()
            client = root / "contacts-client.json"
            profile = {
                "enabled": True,
                "operations": [contacts.CONTACT_GET],
                "encryption_key_env": "VANCE_GOOGLE_CONTACTS_FIXTURE_ENCRYPTION_KEY",
                "client_secrets_file": str(client),
            }
            configuration = {"google_contacts": profile, "state_directory": str(root)}
            manager = Mock()
            store = Mock()
            store.clock = lambda: NOW
            args = [
                "--config",
                str(root / "config.json"),
                "--account",
                ACCOUNT,
                "--contact-binding",
                RESOURCE + "=" + PIN,
                "--expected-email",
                EMAIL,
                "--replace-existing",
            ]
            with (
                patch.object(config, "read_config", return_value=configuration),
                patch.object(
                    config,
                    "build_contacts_services",
                    return_value=(manager, None, [contacts.CONTACT_GET]),
                    create=True,
                ),
                patch.object(setup, "Store", return_value=store),
                patch.object(setup.sys.stdin, "isatty", return_value=True),
                patch.object(setup.sys.stdout, "isatty", return_value=True),
                patch.object(setup, "load_client", return_value=CLIENT) as load,
                patch.object(setup, "await_consent", return_value="fixture-proof") as consent,
                patch.object(
                    setup, "exchange", return_value=oauth.TokenCandidate(TOKEN, contacts.SCOPES, NOW + 300)
                ) as exchange,
            ):

                def admission(store_arg, manager_arg, account, bindings, email, **kwargs):
                    self.assertIs(store_arg, store)
                    self.assertIs(manager_arg, manager)
                    self.assertEqual(
                        (account, bindings, email),
                        (ACCOUNT, (contacts.ContactBinding(RESOURCE, PIN),), EMAIL),
                    )
                    self.assertTrue(kwargs["replace_existing"])
                    self.assertEqual(
                        kwargs["acquire_candidate"](
                            setup.InitialReview(
                                account,
                                email,
                                bindings,
                                tuple(sorted(contacts.SCOPES)),
                                contacts.CONTACT_GET,
                                True,
                            )
                        ).scopes,
                        contacts.SCOPES,
                    )
                    return {"contact_count": 1}

                with patch.object(setup, "setup_owner_contacts", side_effect=admission):
                    self.assertEqual(setup.main(args), 0)
                load.assert_called_once_with(client, profile="contacts")
                consent.assert_called_once_with(CLIENT, EMAIL, profile="contacts")
                exchange.assert_called_once_with(
                    CLIENT, "fixture-proof", clock=store.clock, profile="contacts"
                )
                configuration["google_sheets"] = {"client_secrets_file": str(client)}
                with patch.object(setup, "setup_owner_contacts") as no_admission:
                    self.assertEqual(setup.main(args), 1)
                    no_admission.assert_not_called()
                self.assertEqual(consent.call_count, 1)

    def test_invalid_binding_and_noninteractive_before_consent(self):
        for value in (
            "https://example.test/c42=x",
            "people/me=source",
            "people/c42",
            "people/c42=source/invalid",
        ):
            with self.assertRaises(SystemExit):
                setup.main(
                    [
                        "--config",
                        "fixture.json",
                        "--account",
                        ACCOUNT,
                        "--expected-email",
                        EMAIL,
                        "--contact-binding",
                        value,
                    ]
                )
        with (
            patch.object(setup.sys.stdin, "isatty", return_value=False),
            patch.object(setup, "await_consent") as consent,
        ):
            self.assertEqual(
                setup.main(
                    [
                        "--config",
                        "fixture.json",
                        "--account",
                        ACCOUNT,
                        "--expected-email",
                        EMAIL,
                        "--contact-binding",
                        RESOURCE + "=" + PIN,
                    ]
                ),
                1,
            )
            consent.assert_not_called()


if __name__ == "__main__":
    unittest.main()
