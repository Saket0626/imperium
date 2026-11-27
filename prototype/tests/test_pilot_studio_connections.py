"""Exact local-only owner connection removal; all credentials disposable."""

import unittest
from unittest.mock import patch

from imperium.pilot import studio_connections
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.github_provider import NAMESPACE
import test_pilot_github_workflow as fixture


class StudioConnectionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.GitHubWorkflowTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.f = self.fixture.f
        self.session = LocalVoiceSession(self.f.pilot, self.f.account)
        self.addCleanup(self.session.close)

    def preview(self, namespace=NAMESPACE):
        return studio_connections.prepare(self.session, namespace, self.session.context_generation())

    def test_exact_review_removes_only_selected_local_grant(self):
        preview = self.preview()
        self.assertEqual(preview["label"], "GitHub")
        self.assertNotIn("token", str(preview).lower())
        peers = (
            self.f.store.canvas_owner_epoch(self.f.account),
            self.f.store.workspace_owner_epoch(self.f.account),
        )
        self.assertEqual(
            studio_connections.confirm(self.session, NAMESPACE, preview["scope"], "f" * 64), "changed"
        )
        self.assertTrue(self.fixture.manager.status(self.f.account)["connected"])
        self.assertEqual(
            studio_connections.confirm(self.session, NAMESPACE, preview["scope"], preview["digest"]),
            "removed-local",
        )
        self.assertFalse(self.fixture.manager.status(self.f.account)["connected"])
        self.assertEqual(self.fixture.manager.status(self.f.account)["reason"], "revoked")
        self.assertEqual(
            peers,
            (
                self.f.store.canvas_owner_epoch(self.f.account),
                self.f.store.workspace_owner_epoch(self.f.account),
            ),
        )
        self.assertTrue(self.fixture.canvas.status(self.f.account)["connected"])
        self.assertTrue(self.f.manager.status(self.f.account)["connected"])
        self.assertIsNone(self.preview())
        self.assertEqual(
            studio_connections.confirm(self.session, NAMESPACE, preview["scope"], preview["digest"]),
            "unavailable",
        )
        self.assertEqual(self.f.google_http.calls, [])
        self.assertEqual(self.f.sent, [])

    def test_other_session_scope_and_private_context_cannot_confirm(self):
        preview = self.preview()
        other = LocalVoiceSession(self.f.pilot, self.f.account)
        self.addCleanup(other.close)
        self.assertEqual(
            studio_connections.confirm(other, NAMESPACE, preview["scope"], preview["digest"]), "changed"
        )
        self.assertEqual(
            studio_connections.confirm(self.session, "canvas", preview["scope"], preview["digest"]), "changed"
        )
        self.f.store.receive(self.f.account, "private-switch", "Company on personal")
        self.assertIsNone(self.preview())
        self.assertEqual(
            studio_connections.confirm(self.session, NAMESPACE, preview["scope"], preview["digest"]),
            "unavailable",
        )
        self.assertTrue(self.fixture.manager.status(self.f.account)["connected"])

    def test_replaced_grant_cannot_be_removed_by_previous_preview(self):
        preview = self.preview()
        self.fixture.publish()
        self.assertEqual(
            studio_connections.confirm(self.session, NAMESPACE, preview["scope"], preview["digest"]),
            "unavailable",
        )
        self.assertTrue(self.fixture.manager.status(self.f.account)["connected"])

    def test_new_turn_and_offline_retire_old_preview(self):
        preview = self.preview()
        self.session.interrupt()
        self.assertEqual(
            studio_connections.confirm(self.session, NAMESPACE, preview["scope"], preview["digest"]),
            "changed",
        )
        self.session.owner_offline = True
        self.assertIsNone(self.preview())
        self.assertEqual(
            studio_connections.confirm(self.session, NAMESPACE, preview["scope"], preview["digest"]),
            "unavailable",
        )
        self.assertTrue(self.fixture.manager.status(self.f.account)["connected"])

    def test_pending_local_revocation_is_not_reported_as_completed(self):
        preview = self.preview()
        with patch.object(self.fixture.manager, "_on_change", return_value=None):
            result = studio_connections.confirm(self.session, NAMESPACE, preview["scope"], preview["digest"])
        self.assertEqual(result, "uncertain")
        self.assertEqual(self.fixture.manager.status(self.f.account)["reason"], "pending-revoke")
        self.assertIsNone(self.preview())
