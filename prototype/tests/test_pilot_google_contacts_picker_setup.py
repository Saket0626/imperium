"""End-to-end owner-local picker admission with actual disposable HTTP and encrypted CAS."""

from contextlib import contextmanager, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

import requests
from cryptography.fernet import Fernet

from imperium.pilot import (
    google_contacts_provider as p,
    google_contacts_setup as setup,
    google_contacts_discovery as discovery,
)
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google_contacts_connection import GoogleContactsConnectionStore
from imperium.pilot.google_sheets_oauth import TokenCandidate
from test_pilot_google_contacts_setup import Journal
from test_pilot_google_contacts_discovery import (
    ACCOUNT,
    SUBJECT,
    EMAIL,
    QUERY,
    TOKEN,
    NOW,
    PATH,
    IDENTITY_PATH,
    FixtureServer,
    identity,
    person,
    provider,
    sequence,
)


PIN = p.ContactBinding("people/cFixture2", "source-2")
CONTACT_PATH = "/v1/" + PIN.resource_name


def metadata(**changes):
    return {
        key: value for key, value in person(2).items() if key in {"resourceName", "etag", "metadata"}
    } | changes


def admission_reads():
    return [identity(), provider(CONTACT_PATH, metadata()), identity()]


class LocalSession(requests.Session):
    def __init__(self, server):
        super().__init__()
        self.fixture = server

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.query
            or parsed.fragment
            or (parsed.netloc, parsed.path)
            not in {
                ("openidconnect.googleapis.com", IDENTITY_PATH),
                ("people.googleapis.com", PATH),
                ("people.googleapis.com", CONTACT_PATH),
            }
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected lookup or admission destination")
        assert (
            kwargs["allow_redirects"] is False
            and kwargs["stream"] is True
            and "data" not in kwargs
            and "json" not in kwargs
        )
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kwargs
        )


class PickerSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.journal = Journal(self.root)
        self.manager = GoogleContactsConnectionStore(
            self.root / "google-contacts",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.journal.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.journal.change,
            clock=self.journal.clock,
        )
        self.candidate = TokenCandidate(TOKEN, p.SCOPES, NOW + 300)
        self.events = []
        self.elapsed = 0.0

    def initial(self, review):
        self.events.append(("initial", review))
        return True

    def acquire(self, review):
        self.events.append(("consent", review))
        return self.candidate

    def search_review(self, review):
        self.events.append(("search", review))
        return True

    def select(self, review):
        self.events.append(("select", review))
        return (2,)

    def confirm(self, review):
        self.events.append(("admission", review))
        return True

    def wait(self, seconds):
        self.elapsed += seconds
        self.journal.now += seconds

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        try:
            with LocalSession(server) as session:
                yield session, server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for call in server.calls:
                self.assertEqual(call["authorization"], "Bearer " + TOKEN)
                self.assertEqual(call["method"], "GET")
                self.assertIsNone(call["cookie"])
                if call["path"] == CONTACT_PATH:
                    self.assertEqual(
                        call["params"], {"personFields": ["metadata"], "sources": [p.SOURCE_TYPE]}
                    )
        finally:
            server.close()

    def run_setup(self, session, *, contacts=(), **changes):
        return setup.setup_owner_contacts(
            self.journal,
            self.manager,
            ACCOUNT,
            contacts,
            EMAIL,
            **(
                {
                    "name_query": QUERY,
                    "confirm_initial": self.initial,
                    "acquire_candidate": self.acquire,
                    "confirm_search": self.search_review,
                    "select_candidates": self.select,
                    "confirm_admission": self.confirm,
                    "session": session,
                    "monotonic": lambda: self.elapsed,
                    "sleep": self.wait,
                }
                | changes
            ),
        )

    def refused(self, responses, code, **changes):
        with self.fixture(responses) as (session, server):
            with self.assertRaisesRegex(ProviderError, "^" + code + "$"):
                self.run_setup(session, **changes)
            return server.calls

    def test_one_consent_explicit_query_selection_and_exact_metadata_cas(self):
        replies = [identity()] + sequence(person(1, "Zoë One"), person(2, "Zoë Two")) + admission_reads() * 2
        with self.fixture(replies) as (session, server):
            result = self.run_setup(session)
            self.assertEqual(
                [row["path"] for row in server.calls],
                [
                    IDENTITY_PATH,
                    IDENTITY_PATH,
                    PATH,
                    PATH,
                    IDENTITY_PATH,
                    IDENTITY_PATH,
                    CONTACT_PATH,
                    IDENTITY_PATH,
                    IDENTITY_PATH,
                    CONTACT_PATH,
                    IDENTITY_PATH,
                ],
            )
            self.assertEqual(server.calls[2]["params"]["query"], [""])
            self.assertEqual(server.calls[3]["params"]["query"], [QUERY])
        self.assertEqual(
            [kind for kind, _ in self.events], ["initial", "consent", "search", "select", "admission"]
        )
        initial = self.events[0][1]
        self.assertEqual(initial.name_query, QUERY)
        self.assertEqual(initial.contacts, ())
        self.assertNotIn(QUERY, repr(initial))
        self.assertEqual(self.events[2][1].subject, SUBJECT)
        self.assertEqual(self.events[-1][1].contacts, (PIN,))
        self.assertEqual(self.manager.load(ACCOUNT).contacts, (PIN,))
        self.assertTrue(result["setup_picker_used"] and result["identity_and_contact_metadata_verified"])
        self.assertFalse(result["provider_contact_fields_read_verified"] or result["recipient_authorized"])
        self.assertEqual(result["contact_count"], 1)
        for value in (QUERY, "Zoë One", "Zoë Two", "zoe-private-2@example.test", "+15555550102", TOKEN):
            self.assertNotIn(value, repr(result))
            self.assertNotIn(value.encode(), self.manager.path.read_bytes())
            self.assertNotIn(value.encode(), self.journal.path.read_bytes())

    def test_no_selection_query_decline_and_invalid_modes_publish_nothing(self):
        self.refused([], "contacts-discovery-query-invalid", name_query="owner@example.test")
        self.refused([], "contacts-setup-arguments-invalid", contacts=(PIN,))
        self.refused([identity()], "contacts-discovery-cancelled", confirm_search=lambda _: False)
        self.refused([identity()] + sequence(), "contacts-setup-no-selection", select_candidates=lambda _: ())
        self.refused(
            [identity()] + sequence(person(2, "Zoë Two")),
            "contacts-setup-no-selection",
            select_candidates=lambda _: None,
        )
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertNotIn("admission", [event for event, _ in self.events])

    def test_changing_context_or_metadata_after_selection_never_publish(self):
        replies = [identity()] + sequence(person(1, "Zoë One"), person(2, "Zoë Two"))

        def revoke(_):
            self.journal.owner += 1
            return (2,)

        self.refused(replies, "contacts-discovery-context-changed", select_candidates=revoke)
        changed = metadata(metadata={"sources": [{"type": "CONTACT", "id": "new-source"}]})
        self.refused(replies + [identity(), provider(CONTACT_PATH, changed)], "contacts-source-mismatch")
        self.assertEqual(self.manager.revision(ACCOUNT), 0)
        self.assertNotIn("admission", [event for event, _ in self.events])

    def test_existing_connected_subject_is_pinned_before_any_search(self):
        self.manager.publish(
            ACCOUNT,
            expected_revision=0,
            expected_epoch=self.journal.admission,
            credentials={
                "subject": "previous-subject",
                "scopes": sorted(p.SCOPES),
                "contacts": [{"resource_name": PIN.resource_name, "source_id": PIN.source_id}],
                "access_token": TOKEN,
                "expires_at": NOW + 300,
            },
        )
        old = self.manager.load(ACCOUNT)
        self.refused([identity()], "contacts-discovery-identity-mismatch", replace_existing=True)
        self.assertEqual(self.manager.load(ACCOUNT), old)
        self.assertNotIn("search", [event for event, _ in self.events])


class PickerCliTests(unittest.TestCase):
    def test_picker_flag_uses_private_input_not_arguments(self):
        from imperium.pilot import config

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pilot.sqlite3").touch()
            profile = {
                "enabled": True,
                "operations": [p.CONTACT_GET],
                "encryption_key_env": "VANCE_GOOGLE_CONTACTS_FIXTURE_ENCRYPTION_KEY",
                "client_secrets_file": str(root / "contacts-client.json"),
            }
            configuration = {"google_contacts": profile, "state_directory": str(root)}
            args = [
                "--config",
                str(root / "owner.json"),
                "--account",
                ACCOUNT,
                "--expected-email",
                EMAIL,
                "--pick-contact",
            ]
            with (
                patch.object(config, "read_config", return_value=configuration),
                patch.object(
                    config,
                    "build_contacts_services",
                    return_value=(Mock(), None, [p.CONTACT_GET]),
                    create=True,
                ),
                patch.object(setup, "Store", return_value=Mock()),
                patch.object(setup.sys.stdin, "isatty", return_value=True),
                patch.object(setup.sys.stdout, "isatty", return_value=True),
                patch("builtins.input", return_value=QUERY) as typed,
                patch.object(
                    setup,
                    "setup_owner_contacts",
                    return_value={"contact_count": 1, "setup_picker_used": True},
                ) as call,
            ):
                self.assertEqual(setup.main(args), 0)
                typed.assert_called_once()
                self.assertEqual(call.call_args.args[3], ())
                self.assertEqual(call.call_args.kwargs["name_query"], QUERY)
                self.assertIs(call.call_args.kwargs["confirm_search"], setup._confirm_search)
                self.assertIs(call.call_args.kwargs["select_candidates"], setup._select_candidates)
                self.assertNotIn(QUERY, args)
            with self.assertRaises(SystemExit):
                setup.main(args + ["--contact-binding", PIN.resource_name + "=" + PIN.source_id])

    def test_literal_local_selection_never_shows_full_addresses_or_auto_selects(self):
        review = discovery._selection_review({"results": [{"person": person(2, "Zoë Two")}]}, QUERY)
        stream = StringIO()
        with redirect_stdout(stream), patch("builtins.input", return_value=""):
            self.assertEqual(setup._select_candidates(review), ())
        out = stream.getvalue()
        self.assertIn("Zoë Two", out)
        self.assertIn("z…@example.test", out)
        self.assertIn("…0102", out)
        self.assertNotIn("zoe-private-2@example.test", out)
        self.assertNotIn("+15555550102", out)
        with redirect_stdout(StringIO()), patch("builtins.input", return_value="1"):
            self.assertEqual(setup._select_candidates(review), (1,))
        with redirect_stdout(StringIO()), patch("builtins.input", return_value="auto"):
            with self.assertRaisesRegex(ProviderError, "selection-invalid"):
                setup._select_candidates(review)


if __name__ == "__main__":
    unittest.main()
