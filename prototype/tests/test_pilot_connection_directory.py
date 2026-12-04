"""Projection never invents reachability or exposes grant/private identifiers."""

import json
import unittest

from imperium.pilot import connection_directory as directory
from imperium.pilot.read_providers import READ_PROVIDERS


class ConnectionDirectoryTests(unittest.TestCase):
    def test_scope_visibility_and_unknown_scope_fail_closed(self):
        raw = {"state": "connected", "private": "PRIVATE"}
        for visibility in ("offline", "private", "unavailable", "invalid", []):
            result = directory.project(
                raw,
                {"notion-read": raw},
                [{"namespace": "notion-read"}],
                visibility=visibility,
                guided_setup=True,
            )
            self.assertEqual(result["entries"], [])
            self.assertEqual(result["groups"], [])
            self.assertNotIn("PRIVATE", json.dumps(result))

    def test_real_registry_only_exact_states_and_shared_workspace_card(self):
        raw = {
            "google-workspace-read": {
                "state": "connected",
                "apps": {"drive": "connected", "docs": "disconnected"},
                "subject": "private-subject",
                "access_token": "secret-fixture",
            },
            "github-read": {"state": "disconnected", "apps": {"github": "disconnected"}},
            "canvas": {"state": "connected"},
            "notion-read": None,
            "unknown-app": {"state": "connected"},
        }
        removable = [
            {"namespace": "google-workspace-read"},
            {"namespace": "github-read"},
            {"namespace": "unknown-app"},
        ]
        result = directory.project(
            {"state": "unavailable"}, raw, removable, visibility="normal", guided_setup=True
        )
        entries = {entry["namespace"]: entry for entry in result["entries"]}
        self.assertEqual(set(entries), {"google", *(spec.namespace for spec in READ_PROVIDERS)})
        self.assertTrue(entries["google-workspace-read"]["removable"])
        self.assertFalse(entries["github-read"]["removable"])
        self.assertFalse(entries["google"]["removable"])
        self.assertEqual(
            entries["google-workspace-read"]["apps"],
            [
                {"id": "drive", "label": "Google Drive", "authorization": "connected"},
                {"id": "docs", "label": "Google Docs", "authorization": "disconnected"},
            ],
        )
        self.assertEqual(entries["notion-read"]["authorization"], "not-configured")
        self.assertEqual(entries["notion-read"]["setup_guide"], "notion")
        self.assertEqual(entries["microsoft-todo-read"]["setup_guide"], "microsoft-todo")
        self.assertEqual(entries["slack-read"]["authorization"], "not-configured")
        self.assertIsNone(entries["slack-read"]["setup_guide"])
        self.assertIn("HTTPS setup host required", entries["slack-read"]["summary"])
        self.assertTrue(all(entry["reachability"] == "not-checked" for entry in entries.values()))
        for private in ("private-subject", "secret-fixture", "unknown-app"):
            self.assertNotIn(private, json.dumps(result))

    def test_locked_saved_grant_is_verification_unavailable_not_disconnected(self):
        from types import SimpleNamespace
        from imperium.pilot.studio_state import _independent_connection
        from imperium.pilot.read_providers import NOTION

        manager = SimpleNamespace(
            status=lambda owner: {"connected": False, "reason": "read-grant-store-locked"}
        )
        pilot = SimpleNamespace(notion_manager=manager, notion_capabilities=NOTION.contract().CAPABILITIES)
        session = SimpleNamespace(pilot=pilot, crew_profile=False, account_id="owner")
        info = _independent_connection(session, NOTION)
        self.assertEqual(info["state"], "unavailable")
        self.assertEqual(info["apps"], {"notion": "unavailable"})
        result = directory.project(None, {NOTION.namespace: info}, [], visibility="normal", guided_setup=True)
        notion = next(row for row in result["entries"] if row["namespace"] == NOTION.namespace)
        self.assertEqual(notion["authorization"], "unavailable")
        self.assertFalse(notion["removable"])
        self.assertNotIn("read-grant-store-locked", json.dumps(result))

    def test_no_guides_without_explicit_owner_local_setup_surface(self):
        result = directory.project({}, {}, [], visibility="normal", guided_setup=False)
        self.assertTrue(all(entry["setup_guide"] is None for entry in result["entries"]))
        self.assertEqual(result["entries"][0]["authorization"], "unavailable")
        self.assertTrue(all(entry["authorization"] == "not-configured" for entry in result["entries"][1:]))

    def test_setup_dependency_independent_from_saved_authorization_and_live_reachability(self):
        raw = {
            "trello-read": {"state": "connected", "setup_dependency": "private-secret"},
            "microsoft-onenote-read": {"state": "unavailable"},
            "google-classroom-read": {"state": "disconnected"},
            "discord-read": {"state": "not-configured"},
            "notion-read": {"state": "connected", "setup_dependency": "provider-policy-and-admission"},
        }
        result = directory.project(
            {}, raw, [{"namespace": "trello-read"}], visibility="normal", guided_setup=True
        )
        rows = {entry["namespace"]: entry for entry in result["entries"]}
        self.assertEqual(
            {
                key: entry["setup_dependency"]
                for key, entry in rows.items()
                if entry["setup_dependency"] is not None
            },
            {
                "trello-read": "provider-policy-and-admission",
                "gitlab-read": "provider-policy-and-admission",
                "google-forms-read": "provider-policy-and-admission",
                "outlook-contacts-read": "provider-policy-and-admission",
                "microsoft-teams-read": "provider-policy-and-admission",
                "airtable-read": "provider-policy-and-admission",
                "todoist-read": "provider-policy-and-admission",
                "figma-read": "provider-policy-and-admission",
                "zoom-read": "provider-policy-and-admission",
                "hubspot-read": "provider-policy-and-admission",
                "jira-read": "provider-policy-and-admission",
                "calendly-read": "provider-policy-and-admission",
                "miro-read": "provider-policy-and-admission",
                "monday-read": "provider-policy-and-admission",
                "box-read": "provider-policy-and-admission",
                "mastodon-read": "provider-policy-and-admission",
                "vimeo-read": "provider-policy-and-admission",
                "smartsheet-read": "provider-policy-and-admission",
                "zotero-read": "provider-policy-and-admission",
                "wrike-read": "provider-policy-and-admission",
                "microsoft-lists-read": "provider-policy-and-admission",
                "sentry-read": "provider-policy-and-admission",
                "microsoft-shifts-read": "provider-policy-and-admission",
                "microsoft-planner-read": "provider-policy-and-admission",
                "youtube-read": "provider-policy-and-admission",
                "google-search-console-read": "provider-policy-and-admission",
                "google-analytics-read": "provider-policy-and-admission",
                "confluence-read": "provider-policy-and-admission",
                "google-chat-read": "provider-policy-and-admission",
                "microsoft-onenote-read": "provider-policy-and-admission",
                "google-classroom-read": "provider-policy-and-admission",
                "discord-read": "signed-interaction-relay",
                "slack-read": "private-https-redirect",
            },
        )
        self.assertEqual(rows["trello-read"]["authorization"], "connected")
        self.assertTrue(rows["trello-read"]["removable"])
        self.assertEqual(rows["microsoft-onenote-read"]["authorization"], "unavailable")
        self.assertEqual(rows["google-classroom-read"]["authorization"], "disconnected")
        self.assertTrue(all(entry["reachability"] == "not-checked" for entry in rows.values()))
        self.assertNotIn("private-secret", json.dumps(result))
