"""Actual disposable OneNote desktop OAuth and transient exact grant review."""

from contextlib import contextmanager, redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import time
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from imperium.pilot import (
    microsoft_onenote_provider as p,
    microsoft_onenote_setup as setup,
    microsoft_todo_setup as shared,
)
from imperium.pilot.contracts import ProviderError
from imperium.pilot.microsoft_onenote_connection import OneNoteConnectionStore
from imperium.pilot.supervision import RuntimeLock
from test_pilot_microsoft_todo_setup import OAuthFixture
from test_pilot_google_tasks_setup import Journal as BaseJournal
from test_pilot_microsoft_onenote_provider import (
    ACCOUNT,
    SUBJECT,
    TENANT,
    TOKEN,
    NOTEBOOK,
    SECTION,
    SECOND_NOTEBOOK,
    PRIVATE_NOTEBOOK,
    PRIVATE_SECTION,
    ME_PATH,
    ORG_PATH,
    NOTEBOOK_PATH,
    SECTION_PATH,
    meta,
    section_meta,
    notebook,
    section,
)

CLIENT = "e1e1e1e1-2345-8765-2345-abcdefabcdea"
OTHER_CLIENT = "e2e2e2e2-2345-8765-2345-abcdefabcdea"
KEY_REF = "VANCE_MICROSOFT_ONENOTE_FIXTURE_ENCRYPTION_KEY"


class Journal(BaseJournal):
    def read_admission_epoch(self, namespace, owner):
        return self.admission if namespace == p.NAMESPACE and owner == ACCOUNT and self.eligible else None


class SetupOneNoteTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Exercise the exact closed production profile against synthetic endpoints only.
        self.assertEqual(shared._PROFILES["onenote"], setup.PROFILE_DEFINITION)
        self.assertEqual(set(shared._PROFILES["onenote"][3]), {"User.Read", "Notes.Read"})
        self.store = Journal(self.root)
        self.now = time.time()
        self.store.now = self.now
        self.monotonic_offset = 0
        self.manager = OneNoteConnectionStore(
            self.root / "microsoft-onenote",
            Fernet.generate_key(),
            current_epoch=lambda owner: self.store.read_admission_epoch(p.NAMESPACE, owner),
            on_change=self.store.change,
            clock=self.store.clock,
        )
        self.host = True
        self.policy = True

    def config(self, client, **changes):
        return {
            "microsoft_onenote": {
                "enabled": True,
                "metadata_retention": "transient-only",
                "client_id": client.client_id,
                "tenant_id": client.tenant_id,
                "expected_subject": SUBJECT,
                "operations": list(p.CAPABILITIES),
                "encryption_key_env": KEY_REF,
            }
            | changes
        }

    @contextmanager
    def fixture(self, tenant=TENANT, **kwargs):
        fixture = OAuthFixture(
            self,
            tenant=tenant,
            client=shared.PublicClient(CLIENT, tenant, profile="onenote"),
            access_token=TOKEN,
            **kwargs,
        )
        try:
            yield fixture
            self.assertFalse(fixture.failed)
            self.assertEqual(fixture.pending, [])
            self.assertTrue(
                all(
                    not path.startswith("/v1.0/") or path in {ME_PATH, ORG_PATH, NOTEBOOK_PATH, SECTION_PATH}
                    for _, path in fixture.calls
                )
            )
        finally:
            fixture.close()

    def pending(self, fixture, **changes):
        kwargs = {
            "config": self.config(fixture.client),
            "notebooks": (NOTEBOOK,),
            "sections": (p.SectionBinding(NOTEBOOK, SECTION),),
            "transient_host_ready": lambda: self.host,
            "policy_ready": lambda: self.policy,
            "session": fixture.session,
            "clock": lambda: self.now,
            "monotonic": lambda: time.monotonic() + self.monotonic_offset,
            "launch_browser": fixture.launch,
        }
        return setup.OneNoteSetup(self.store, self.manager, ACCOUNT, fixture.client, **(kwargs | changes))

    def sign_in(self, fixture, pending):
        first = pending.initial()
        self.assertTrue(first["scope_covers_page_body"])
        self.assertFalse(first["setup_reads_page_body"])
        self.assertEqual(fixture.calls, [])
        fixture.pending.extend(fixture.identity())
        account = pending.start(first["digest"])
        self.assertEqual(account["subject"], SUBJECT)
        self.assertFalse(any(path in (NOTEBOOK_PATH, SECTION_PATH) for _, path in fixture.calls))
        fixture.pending.extend(fixture.identity())
        self.assertTrue(pending.confirm_account(account["digest"])["account_confirmed"])

    def exact(self, fixture, nb=None, sec=None):
        fixture.pending.extend(
            fixture.identity()
            + [meta(nb), section_meta(sec), section_meta(sec), meta(nb)]
            + fixture.identity()
        )

    def complete(self, fixture, pending):
        self.sign_in(fixture, pending)
        self.exact(fixture)
        review = pending.prepare()
        self.assertEqual(review["notebooks"][0]["name"]["text"], PRIVATE_NOTEBOOK)
        self.assertEqual(review["sections"][0]["name"]["text"], PRIVATE_SECTION)
        self.assertFalse(review["pages_retrieved"])
        self.exact(fixture)
        result = pending.confirm(review["digest"])
        return result

    def test_signed_pkce_three_reviews_and_exact_metadata_no_page_data(self):
        with self.fixture(mode="bad-then-ok") as fixture:
            with self.pending(fixture) as pending:
                receipt = self.complete(fixture, pending)
                self.assertEqual(fixture.callback_status, [400, 400, 400, 200])
                self.assertEqual(
                    set(fixture.auth["scope"][0].split()),
                    {
                        "openid",
                        "profile",
                        "https://graph.microsoft.com/Notes.Read",
                        "https://graph.microsoft.com/User.Read",
                    },
                )
                self.assertTrue(fixture.auth["redirect_uri"][0].endswith("/vance-microsoft-onenote"))
                self.assertNotIn("offline_access", fixture.auth["scope"][0])
                self.assertIsNone(pending._credential)
                self.assertIsNone(pending._review)
                with self.assertRaisesRegex(ProviderError, "closed"):
                    pending.confirm("replay")
        self.assertTrue(receipt["connected"])
        self.assertFalse(receipt["provider_metadata_persisted"])
        self.assertFalse(receipt["provider_page_read_verified"])
        current = self.manager.load(ACCOUNT)
        self.assertEqual(
            (current.subject, current.tenant_id, current.notebooks, current.sections),
            (SUBJECT, TENANT, (NOTEBOOK,), (p.SectionBinding(NOTEBOOK, SECTION),)),
        )
        for private in (PRIVATE_NOTEBOOK, PRIVATE_SECTION, TOKEN):
            self.assertNotIn(private, repr(receipt))
            self.assertNotIn(private.encode(), self.manager.path.read_bytes())
            self.assertNotIn(private.encode(), self.store.path.read_bytes())
        lock = RuntimeLock(self.root / "runtime/worker.lock")
        try:
            self.assertTrue(lock.claim())
        finally:
            lock.close()

    def test_personal_tenant_and_expected_subject(self):
        with self.fixture(tenant=p.PERSONAL_TENANT) as fixture:
            with self.pending(fixture) as pending:
                self.complete(fixture, pending)
            self.assertFalse(any(path == ORG_PATH for _, path in fixture.calls))
        self.assertEqual(self.manager.load(ACCOUNT).tenant_id, p.PERSONAL_TENANT)

    def test_missing_host_policy_and_wrong_initial_no_browser(self):
        with self.fixture() as fixture:
            self.host = False
            with self.assertRaisesRegex(ProviderError, "transient-host-policy-required"):
                self.pending(fixture)
            self.host = True
            self.policy = False
            with self.assertRaisesRegex(ProviderError, "transient-host-policy-required"):
                self.pending(fixture)
            self.policy = True
            with self.pending(fixture) as pending:
                pending.initial()
                with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                    pending.start("wrong")
            self.assertEqual(fixture.calls, [])
            self.assertIsNone(fixture.auth)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_signed_scope_claims_and_body_read_refused(self):
        for changes in (
            {"token_change": {"scope": "User.Read Notes.ReadWrite openid profile"}},
            {"claims_change": {"aud": OTHER_CLIENT}},
            {"token_change": {"refresh_token": "unexpected"}},
        ):
            with self.fixture(**changes) as fixture:
                with self.pending(fixture) as pending:
                    initial = pending.initial()
                    with self.assertRaises(ProviderError):
                        pending.start(initial["digest"])
                self.assertFalse(any(path.startswith("/v1.0/") for _, path in fixture.calls))
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                before = len(fixture.calls)
                with self.assertRaisesRegex(ProviderError, "unsupported-setup-read"):
                    pending.discover_owned_lists()
                self.assertEqual(len(fixture.calls), before)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_owner_role_membership_and_clipped_metadata_changes(self):
        for response, error in (
            (meta(notebook(isShared=True)), "notebook-owner-mismatch"),
            (meta(notebook(userRole="Reader")), "notebook-owner-mismatch"),
        ):
            with self.fixture() as fixture:
                with self.pending(fixture) as pending:
                    self.sign_in(fixture, pending)
                    fixture.pending.extend(fixture.identity() + [response])
                    with self.assertRaisesRegex(ProviderError, error):
                        pending.prepare()
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                fixture.pending.extend(
                    fixture.identity()
                    + [meta(), section_meta(section(parentNotebook={"id": SECOND_NOTEBOOK}))]
                )
                with self.assertRaisesRegex(ProviderError, "membership-mismatch"):
                    pending.prepare()
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                self.sign_in(fixture, pending)
                self.exact(fixture, sec=section(displayName="x" * 600 + "A"))
                review = pending.prepare()
                self.exact(fixture, sec=section(displayName="x" * 600 + "B"))
                with self.assertRaisesRegex(ProviderError, "selected-metadata-changed"):
                    pending.confirm(review["digest"])
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_expired_policy_revoked_and_worker_fence(self):
        with self.fixture() as fixture:
            lock = RuntimeLock(self.root / "runtime/worker.lock")
            try:
                self.assertTrue(lock.claim())
                with self.assertRaisesRegex(ProviderError, "owner-worker-active"):
                    self.pending(fixture)
            finally:
                lock.close()
        for change, error in (
            (
                lambda: setattr(self, "monotonic_offset", shared.MAX_REVIEW_SECONDS + 5),
                "review-changed-or-expired",
            ),
            (lambda: setattr(self, "policy", False), "transient-host-policy-required"),
            (lambda: setattr(self.store, "owner", self.store.owner + 1), "owner-or-grant-changed"),
        ):
            self.monotonic_offset = 0
            self.policy = True
            with self.fixture() as fixture:
                with self.pending(fixture) as pending:
                    self.sign_in(fixture, pending)
                    self.exact(fixture)
                    review = pending.prepare()
                    change()
                    before = len(fixture.calls)
                    with self.assertRaisesRegex(ProviderError, error):
                        pending.confirm(review["digest"])
                    self.assertEqual(len(fixture.calls), before)
        self.assertIsNone(self.manager.load(ACCOUNT))

    def test_peer_profile_independence_and_hard_gated_cli(self):
        client = shared.PublicClient(CLIENT, TENANT, profile="onenote")
        config = self.config(client)
        for name in ("microsoft_todo", "outlook_mail", "outlook_calendar", "onedrive"):
            for peer in ({"enabled": True, "client_id": CLIENT}, {"enabled": True}):
                with self.assertRaisesRegex(ProviderError, "client-configuration"):
                    setup._client_config(config | {name: peer}, client)
            with self.assertRaisesRegex(ProviderError, "key-configuration"):
                setup._client_config(
                    config | {name: {"client_id": OTHER_CLIENT, "encryption_key_env": KEY_REF.lower()}},
                    client,
                )
            peer_ref = "VANCE_OTHER_SYNTHETIC_ENCRYPTION_KEY"
            with patch.dict(os.environ, {KEY_REF: "synthetic-identical", peer_ref: "synthetic-identical"}):
                with self.assertRaisesRegex(ProviderError, "key-configuration"):
                    setup._client_config(
                        config | {name: {"client_id": OTHER_CLIENT, "encryption_key_env": peer_ref}}, client
                    )
        self.assertEqual(setup._client_config(config, client)[0], SUBJECT)
        with redirect_stderr(StringIO()) as output:
            self.assertEqual(setup.main(["--bad-fixture"]), 1)
        self.assertIn("verified transient host", output.getvalue())

    def test_replace_existing_explicit_same_account_and_no_stale_digest(self):
        with self.fixture() as fixture:
            with self.pending(fixture) as pending:
                self.complete(fixture, pending)
        prior = self.manager.load(ACCOUNT)
        with self.fixture() as fixture:
            with self.assertRaisesRegex(ProviderError, "explicit-replacement-required"):
                self.pending(fixture)
            with self.assertRaisesRegex(ProviderError, "prior-identity-mismatch"):
                self.pending(
                    fixture,
                    replace_existing=True,
                    config=self.config(fixture.client, expected_subject=OTHER_CLIENT),
                )
            self.assertEqual(fixture.calls, [])
        self.assertEqual(self.manager.load(ACCOUNT), prior)
        with self.fixture() as fixture:
            with self.pending(fixture, replace_existing=True) as pending:
                self.sign_in(fixture, pending)
                self.exact(fixture)
                review = pending.prepare()
                with self.assertRaisesRegex(ProviderError, "review-changed-or-expired"):
                    pending.confirm(review["digest"][:-1] + ("a" if review["digest"][-1] != "a" else "b"))
        self.assertEqual(self.manager.load(ACCOUNT), prior)

    def test_peer_reverse_independence_under_closed_profile(self):
        original = shared.PublicClient(CLIENT, TENANT, profile="onenote")
        own = self.config(original)
        for profile, name in (
            ("todo", "microsoft_todo"),
            ("outlook-mail", "outlook_mail"),
            ("outlook-calendar", "outlook_calendar"),
            ("onedrive", "onedrive"),
        ):
            peer = shared.PublicClient(CLIENT, TENANT, profile=profile)
            with self.assertRaisesRegex(ProviderError, "client-configuration"):
                shared._independent_setup_config(own | {name: {"client_id": CLIENT}}, peer, profile)
            distinct = shared.PublicClient(OTHER_CLIENT, TENANT, profile=profile)
            with self.assertRaisesRegex(ProviderError, "key-configuration"):
                shared._independent_setup_config(
                    own | {name: {"client_id": OTHER_CLIENT, "encryption_key_env": KEY_REF.lower()}},
                    distinct,
                    profile,
                )

    def test_pair_length_boundary_before_any_setup_or_provider_call(self):
        nb = "N" * 450
        section = "S" * 450
        self.assertEqual(p.admitted_targets((nb,), (p.SectionBinding(nb, section),))[1][section], nb)
        self.assertEqual(
            p.canonical_arguments(p.SECTION_GET, {"notebook_id": nb, "section_id": section})["section_id"],
            section,
        )
        longer = section + "S"
        with self.assertRaisesRegex(ProviderError, "admission-invalid"):
            p.admitted_targets((nb,), (p.SectionBinding(nb, longer),))
        with self.assertRaisesRegex(ProviderError, "invalid-arguments"):
            p.canonical_arguments(p.PAGES_LIST, {"notebook_id": nb, "section_id": longer})
        with self.fixture() as fixture:
            with self.assertRaisesRegex(ProviderError, "admission-invalid"):
                self.pending(fixture, notebooks=(nb,), sections=(p.SectionBinding(nb, longer),))
            self.assertEqual(fixture.calls, [])
