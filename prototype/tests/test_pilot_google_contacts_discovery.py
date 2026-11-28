"""Actual disposable HTTP and virtual warmup clock; no real OAuth or Contacts access."""

from contextlib import contextmanager
from dataclasses import replace
import unittest
from urllib.parse import urlsplit

import requests

from imperium.pilot import google_contacts_discovery as d, google_contacts_provider as p
from imperium.pilot.contracts import ProviderError
from imperium.pilot.google_sheets_oauth import TokenCandidate
from test_pilot_google_contacts_provider import (
    ACCOUNT,
    SUBJECT,
    TOKEN,
    NOW,
    verified_identity,
    provider,
    FixtureServer,
    IDENTITY_PATH,
)


EMAIL = "owner@example.test"
QUERY = "Zoë"
PATH = "/v1/people:searchContacts"


def identity(**changes):
    return verified_identity(**({"email": EMAIL} | changes))


def person(index=1, name="Zoë Chen", **changes):
    source = {"type": "CONTACT", "id": f"source-{index}"}
    metadata = {"source": source, "primary": True, "verified": True}
    return {
        "resourceName": f"people/cFixture{index}",
        "etag": f"person-etag-{index}",
        "metadata": {
            "sources": [source | {"etag": f"source-etag-{index}", "updateTime": "2026-11-26T12:00:00Z"}]
        },
        "names": [{"metadata": metadata, "displayName": name}],
        "emailAddresses": [
            {"metadata": metadata, "value": f"zoe-private-{index}@example.test", "type": "work"}
        ],
        "phoneNumbers": [
            {
                "metadata": metadata,
                "value": f"+1 (555) 555-010{index}",
                "canonicalForm": f"+1555555010{index}",
            }
        ],
    } | changes


def search(*persons):
    return {"results": [{"person": item} for item in persons]}


def warmup_person():
    return {
        key: value
        for key, value in person(99, "Warmup must not be shown").items()
        if key in {"resourceName", "etag", "metadata"}
    }


def sequence(*persons):
    return [identity(), provider(PATH, search(warmup_person())), provider(PATH, search(*persons)), identity()]


class LocalOnlySession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.query
            or parsed.fragment
            or (parsed.netloc, parsed.path)
            not in {("openidconnect.googleapis.com", IDENTITY_PATH), ("people.googleapis.com", PATH)}
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected discovery destination")
        assert kwargs["allow_redirects"] is False and kwargs["stream"] is True
        assert (
            "data" not in kwargs
            and "json" not in kwargs
            and 0 < kwargs["timeout"][0] <= 5
            and 0 < kwargs["timeout"][1] <= 15
        )
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}{parsed.path}", **kwargs
        )


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.candidate = TokenCandidate(TOKEN, p.SCOPES, NOW + 300)
        self.now = NOW
        self.elapsed = 0.0
        self.allowed = True
        self.reviews = []
        self.results = []
        self.selected = (1,)

    def confirm(self, review):
        self.reviews.append(review)
        return True

    def select(self, review):
        self.results.append(review)
        return self.selected

    def wait(self, seconds):
        self.elapsed += seconds
        self.now += seconds

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        server.thread.start()
        try:
            with LocalOnlySession(server) as session:
                yield session, server
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            for call in server.calls:
                self.assertEqual(call["method"], "GET")
                self.assertEqual(call["authorization"], "Bearer " + TOKEN)
                self.assertEqual(call["encoding"], "identity")
                self.assertIsNone(call["cookie"])
        finally:
            server.close()

    def run_picker(self, session, *, query=QUERY, candidate=None, **changes):
        return d.pick_owner_contacts(
            self.candidate if candidate is None else candidate,
            ACCOUNT,
            EMAIL,
            SUBJECT,
            query,
            **(
                {
                    "confirm_search": self.confirm,
                    "select_candidates": self.select,
                    "current": lambda: self.allowed,
                    "session": session,
                    "clock": lambda: self.now,
                    "monotonic": lambda: self.elapsed,
                    "sleep": self.wait,
                }
                | changes
            ),
        )

    def refused(self, responses, code, **changes):
        with self.fixture(responses) as (session, server):
            with self.assertRaisesRegex(ProviderError, "^" + code + "$"):
                self.run_picker(session, **changes)
            return list(server.calls)

    def test_reviewed_exact_query_warmup_identity_and_masked_candidates(self):
        self.selected = (2,)
        with self.fixture(
            sequence(person(1, "Zoë Chen"), person(2, "Zoë Rivera"), person(3, "Chris Unrelated"))
        ) as (session, server):
            bindings = self.run_picker(session)
            self.assertEqual(bindings, (p.ContactBinding("people/cFixture2", "source-2"),))
            self.assertEqual(
                [call["path"] for call in server.calls], [IDENTITY_PATH, PATH, PATH, IDENTITY_PATH]
            )
            self.assertEqual(server.calls[0]["params"], {})
            self.assertEqual(server.calls[-1]["params"], {})
            self.assertEqual(
                server.calls[1]["params"],
                {"query": [""], "pageSize": ["1"], "readMask": ["metadata"], "sources": [p.SOURCE_TYPE]},
            )
            self.assertEqual(
                server.calls[2]["params"],
                {
                    "query": [QUERY],
                    "pageSize": [str(d.MAX_CANDIDATES)],
                    "readMask": [p.FIELDS],
                    "sources": [p.SOURCE_TYPE],
                },
            )
            self.assertGreaterEqual(self.elapsed, d.WARMUP_SECONDS)
        self.assertEqual(len(self.reviews), 1)
        initial = self.reviews[0]
        self.assertEqual(initial.query, QUERY)
        self.assertEqual(set(initial.scopes), p.SCOPES)
        self.assertEqual(initial.expected_email, EMAIL)
        self.assertEqual(initial.subject, SUBJECT)
        self.assertEqual(initial.result_limit, d.MAX_CANDIDATES)
        self.assertNotIn(QUERY, repr(initial))
        result = self.results[0]
        self.assertEqual(
            (
                result.returned_count,
                result.excluded_non_name_count,
                result.possibly_capped,
                result.exhaustive,
                result.recipient_authorized,
            ),
            (3, 1, False, False, False),
        )
        self.assertEqual([row.display_name for row in result.candidates], ["Zoë Chen", "Zoë Rivera"])
        self.assertEqual(result.candidates[1].email_hints, ("z…@example.test",))
        self.assertEqual(result.candidates[1].phone_hints, ("…0102",))
        for private in (
            QUERY,
            TOKEN,
            "zoe-private-2@example.test",
            "+15555550102",
            "people/cFixture99",
            "Chris Unrelated",
        ):
            self.assertNotIn(private, repr(result))
        self.assertNotIn("zoe-private-2@example.test", str(result.candidates[1].email_hints))
        self.assertNotIn("+15555550102", str(result.candidates[1].phone_hints))

    def test_literal_query_scope_consent_and_identity_inputs_before_http(self):
        for query in (
            "A",
            "",
            "  Zoë",
            "Zoë ",
            "Sam@example.test",
            "+15555550101",
            "https://example.test/Sam",
            "Sam\nJones",
            "Sam\u202eJones",
            "Z" * 81,
            "123",
            "Sam*",
            None,
        ):
            with self.subTest(query=query):
                self.assertEqual(self.refused([], "contacts-discovery-query-invalid", query=query), [])
        self.assertEqual(d.literal_name_query("李小龍"), "李小龍")
        self.assertEqual(d.literal_name_query("O’Neill"), "O’Neill")
        self.assertEqual(d.literal_name_query("E\u0301lodie"), "E\u0301lodie")
        for candidate in (
            replace(self.candidate, scopes=p.SCOPES | {"https://www.googleapis.com/auth/contacts"}),
            replace(self.candidate, scopes=p.SCOPES - {p.CONTACTS_READ_SCOPE}),
            replace(self.candidate, expires_at=NOW),
            replace(self.candidate, access_token="bad\ntoken"),
        ):
            self.refused([], "contacts-discovery-token-unavailable", candidate=candidate)
        self.refused([], "contacts-discovery-cancelled", confirm_search=lambda _: False)
        self.allowed = False
        self.refused([], "contacts-discovery-context-changed")
        self.assertEqual(self.reviews, [])
        self.assertEqual(self.results, [])

    def test_no_implicit_selection_even_single_hit_and_invalid_row_numbers(self):
        for value in (None, ()):
            self.selected = value
            with self.fixture(sequence(person())) as (session, _):
                self.assertEqual(self.run_picker(session), ())
        for value in ((True,), (0,), (2,), (1, 1), [1], "1", (1.0,)):
            self.selected = value
            self.refused(sequence(person()), "contacts-discovery-selection-invalid")
        self.selected = ()
        with self.fixture(sequence()) as (session, _):
            self.assertEqual(self.run_picker(session), ())
        self.assertEqual(self.results[-1].candidates, ())

    def test_exact_limit_not_exhaustive_and_over_limit_rejected(self):
        self.selected = (10,)
        with self.fixture(sequence(*(person(index, "Zoë Candidate") for index in range(1, 11)))) as (
            session,
            _,
        ):
            self.assertEqual(self.run_picker(session), (p.ContactBinding("people/cFixture10", "source-10"),))
        self.assertTrue(self.results[-1].possibly_capped)
        self.assertFalse(self.results[-1].exhaustive)
        self.refused(
            [
                identity(),
                provider(PATH, {}),
                provider(PATH, search(*(person(index) for index in range(1, 12)))),
            ],
            "contacts-discovery-response-limit",
        )

    def test_non_contact_merged_field_or_duplicate_binding_never_partial(self):
        cases = [
            (
                person(2, metadata={"sources": [{"type": "PROFILE", "id": "source-2"}]}),
                "contacts-discovery-source-ambiguous",
            ),
            (
                person(
                    2,
                    metadata={
                        "sources": [{"type": "CONTACT", "id": "source-2"}, {"type": "CONTACT", "id": "other"}]
                    },
                ),
                "contacts-discovery-source-ambiguous",
            ),
            (
                person(
                    2,
                    metadata={
                        "sources": [{"type": "CONTACT", "id": "source-2"}],
                        "linkedPeopleResourceNames": ["people/cOther"],
                    },
                ),
                "contacts-source-mismatch",
            ),
            (
                person(2, metadata={"sources": [{"type": "CONTACT", "id": "source-2"}], "deleted": True}),
                "contacts-source-mismatch",
            ),
            (
                person(
                    2,
                    emailAddresses=[
                        {
                            "metadata": {"source": {"type": "PROFILE", "id": "source-2"}},
                            "value": "other@example.test",
                        }
                    ],
                ),
                "contacts-source-mismatch",
            ),
            (person(1, "Duplicate binding"), "contacts-admission-invalid"),
            (person(2, addresses=[{"city": "Private"}]), "contacts-result-mismatch"),
        ]
        for invalid, code in cases:
            self.refused([identity(), provider(PATH, {}), provider(PATH, search(person(), invalid))], code)
        self.assertEqual(self.results, [])
        self.refused(
            [identity(), provider(PATH, search(person()))], "contacts-result-mismatch"
        )  # warmup unexpectedly contains private fields
        self.refused(
            [identity(), provider(PATH, search(warmup_person(), warmup_person()))],
            "contacts-discovery-response-limit",
        )

    def test_identity_before_and_after_mismatch_prevents_candidate_review(self):
        for bad in (
            identity(subject="wrong"),
            identity(email="wrong@example.test"),
            identity(email_verified=False),
        ):
            self.refused([bad], "contacts-discovery-identity-mismatch")
            self.refused(
                [identity(), provider(PATH, {}), provider(PATH, search(person())), bad],
                "contacts-discovery-identity-mismatch",
            )
        self.assertEqual(self.results, [])

    def test_revocation_expiry_and_warmup_clock_prevent_later_reads(self):
        def stop_wait(seconds):
            self.wait(seconds)
            self.allowed = False

        self.assertEqual(
            len(
                self.refused(
                    [identity(), provider(PATH, {})], "contacts-discovery-context-changed", sleep=stop_wait
                )
            ),
            2,
        )
        self.allowed = True

        def revoke():
            self.allowed = False

        self.assertEqual(
            len(
                self.refused(
                    [identity(), provider(PATH, {}), provider(PATH, search(person()), hook=revoke)],
                    "contacts-discovery-context-changed",
                )
            ),
            3,
        )
        self.allowed = True
        self.refused(
            [identity(), provider(PATH, {})], "contacts-discovery-warmup-incomplete", sleep=lambda _: None
        )
        expires = replace(self.candidate, expires_at=self.now + 1)
        self.refused(
            [identity(), provider(PATH, {})], "contacts-discovery-token-unavailable", candidate=expires
        )
        self.assertEqual(self.results, [])

    def test_selection_expiry_or_context_change_discards_bindings(self):
        def late(review):
            self.results.append(review)
            self.elapsed += d.REVIEW_SECONDS + 1
            return (1,)

        self.refused(sequence(person()), "contacts-discovery-deadline", select_candidates=late)

        def revoke(review):
            self.results.append(review)
            self.allowed = False
            return (1,)

        self.refused(sequence(person()), "contacts-discovery-context-changed", select_candidates=revoke)

    def test_invalid_response_no_redirect_retry_or_unexpected_pagination(self):
        for response, code in (
            (provider(PATH, {}, status=429), "contacts-discovery-rate-limited"),
            (
                provider(PATH, {}, status=302, headers={"Location": "https://invalid.example.test"}),
                "contacts-discovery-http-error",
            ),
            (provider(PATH, b'{"results":[],"results":[]}'), "contacts-discovery-response-invalid"),
            (provider(PATH, b"x" * (p.MAX_RESPONSE + 1)), "contacts-discovery-response-limit"),
            (
                provider(PATH, {"results": [], "nextPageToken": "private"}),
                "contacts-discovery-response-invalid",
            ),
            (
                provider(PATH, {}, headers={"Content-Type": "text/html"}),
                "contacts-discovery-response-invalid",
            ),
        ):
            self.assertEqual(len(self.refused([identity(), provider(PATH, {}), response], code)), 3)
        self.assertEqual(self.results, [])


if __name__ == "__main__":
    unittest.main()
