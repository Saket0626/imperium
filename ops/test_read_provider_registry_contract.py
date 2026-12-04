"""Cross-layer invariant checks for additions to the closed read registry.

This deliberately catches missing wiring such as a provider added to host and
chooser presentation but not the browser's separate transport allowlist.
No provider is connected by this audit.
"""

from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from imperium.pilot import connection_directory, studio_read_targets
from imperium.pilot.engine import EXACT_OWNER_READ_OPERATIONS, Pilot
from imperium.pilot.integration_catalog import default_catalog
from imperium.pilot.read_providers import (
    BY_NAMESPACE,
    BY_OPERATION,
    BY_PROVIDER,
    READ_OPERATIONS,
    READ_PROVIDERS,
    read_target,
)
from imperium.pilot.store import Store


ROOT = Path(__file__).resolve().parents[1]
CATALOG_FLAGS = {
    "canvas": "canvas",
    "google-workspace-read": "workspace",
    "github-read": "github",
    "notion-read": "notion",
    "microsoft-todo-read": "microsoft_todo",
    "slack-read": "slack",
    "google-sheets-read": "sheets",
    "google-contacts-read": "contacts",
    "google-tasks-read": "tasks",
    "outlook-mail-read": "outlook_mail",
    "discord-read": "discord",
    "dropbox-read": "dropbox",
    "google-slides-read": "slides",
    "outlook-calendar-read": "outlook_calendar",
    "linear-read": "linear",
    "asana-read": "asana",
    "onedrive-read": "onedrive",
    "google-classroom-read": "classroom",
    "microsoft-onenote-read": "onenote",
    "trello-read": "trello",
    "gitlab-read": "gitlab",
    "google-forms-read": "forms",
    "outlook-contacts-read": "outlook_contacts",
    "microsoft-teams-read": "microsoft_teams",
    "google-chat-read": "chat",
    "airtable-read": "airtable",
    "todoist-read": "todoist",
    "figma-read": "figma",
    "zoom-read": "zoom",
    "hubspot-read": "hubspot",
    "jira-read": "jira",
    "calendly-read": "calendly",
    "miro-read": "miro",
    "monday-read": "monday",
    "box-read": "box",
    "mastodon-read": "mastodon",
    "vimeo-read": "vimeo",
    "smartsheet-read": "smartsheet",
    "zotero-read": "zotero",
    "wrike-read": "wrike",
    "microsoft-lists-read": "microsoft_lists",
    "sentry-read": "sentry",
    "microsoft-shifts-read": "shifts",
    "microsoft-planner-read": "planner",
    "youtube-read": "youtube",
    "google-search-console-read": "search_console",
    "google-analytics-read": "analytics",
    "confluence-read": "confluence",
}


class ReadProviderRegistryContractTests(unittest.TestCase):
    def test_one_configured_catalog_flag_never_promotes_peer_reads(self):
        for configured in READ_PROVIDERS:
            with self.subTest(namespace=configured.namespace):
                catalog = default_catalog(**{configured.catalog_enable_key: True})
                active = {
                    operation.name for operation in catalog.operations if operation.implementation == "pilot"
                }
                self.assertEqual(active & READ_OPERATIONS, configured.operations)

    def test_every_closed_operation_has_one_adapter_catalog_and_runtime_owner(self):
        self.assertEqual(set(CATALOG_FLAGS), set(BY_NAMESPACE))
        self.assertEqual(
            {spec.namespace: spec.catalog_enable_key for spec in READ_PROVIDERS},
            {namespace: flag + "_enabled" for namespace, flag in CATALOG_FLAGS.items()},
        )
        self.assertEqual(len({spec.catalog_enable_key for spec in READ_PROVIDERS}), len(READ_PROVIDERS))
        self.assertEqual(len(BY_NAMESPACE), len(READ_PROVIDERS))
        self.assertEqual(len(BY_PROVIDER), len(READ_PROVIDERS))
        self.assertEqual(len(BY_OPERATION), sum(len(spec.operations) for spec in READ_PROVIDERS))
        self.assertTrue(EXACT_OWNER_READ_OPERATIONS <= READ_OPERATIONS)
        catalog = default_catalog(**{flag + "_enabled": True for flag in CATALOG_FLAGS.values()})
        by_operation = {operation.name: operation for operation in catalog.operations}
        apps = {app.app_id: app for app in catalog.apps}
        with TemporaryDirectory(prefix="vance-read-registry-contract-") as directory:
            pilot = Pilot(Store(Path(directory) / "pilot.sqlite3"), reasoner=None, sms_adapter=None)
            self.addCleanup(pilot.close)
            for spec in READ_PROVIDERS:
                with self.subTest(provider=spec.namespace):
                    self.assertIs(read_target(spec.namespace), spec)
                    self.assertEqual(set(spec.contract().CAPABILITIES), set(spec.operations))
                    self.assertTrue(callable(spec.connection_store()))
                    self.assertTrue(callable(getattr(spec.contract(), spec.connector)))
                    self.assertIsNone(getattr(pilot, spec.runtime + "_manager"))
                    self.assertIsNone(getattr(pilot, spec.runtime + "_connector"))
                    self.assertEqual(getattr(pilot, spec.runtime + "_capabilities"), {})
                    for app_id, label in spec.apps:
                        self.assertEqual((apps[app_id].provider, apps[app_id].label), (spec.provider, label))
                    for name in spec.operations:
                        operation = by_operation[name]
                        self.assertIs(BY_OPERATION[name], spec)
                        self.assertIs(read_target(name), spec)
                        self.assertEqual(
                            (operation.provider, operation.permission, operation.implementation),
                            (spec.provider, "read", "pilot"),
                        )
                        offered = spec.contract().CAPABILITIES[name]
                        # Scopes are a set, unlike argument fields and schema.
                        self.assertEqual(
                            operation.capability() | {"scopes": frozenset(operation.scopes)},
                            offered | {"scopes": frozenset(offered.get("scopes", ()))},
                        )
                        if name in EXACT_OWNER_READ_OPERATIONS:
                            self.assertTrue(callable(spec.plan().exact_arguments))
                            self.assertTrue(callable(spec.plan().matches_admitted))

    def test_directory_and_both_chooser_allowlists_match_host_exactly(self):
        self.assertEqual(set(connection_directory._CARDS), set(BY_NAMESPACE))
        self.assertTrue(set(connection_directory._SETUP_GUIDES) <= set(BY_NAMESPACE))
        self.assertTrue(studio_read_targets.SUPPORTED <= set(BY_NAMESPACE))
        source = ROOT / "prototype" / "imperium" / "pilot" / "voice_lab"
        studio = (source / "studio.js").read_text(encoding="utf-8")
        voice = (source / "voice.js").read_text(encoding="utf-8")
        # Explicit independent presentation/transport checks remain, but an
        # addition cannot silently be absent on either side of the wire.
        parsed = re.search(r"const readTargetNamespaces=new Set\(\[(.*?)\]\);", voice, re.S)
        self.assertIsNotNone(parsed)
        transport = set(re.findall(r"'([a-z-]+)'", parsed[1]))
        presentation_block = studio.split("const readTargetSpecs=Object.freeze({", 1)[1].split(
            "function targetRowAllowed", 1
        )[0]
        presentation = set(re.findall(r"^\s*'([a-z-]+)':\{title:", presentation_block, re.M))
        self.assertEqual(transport, studio_read_targets.SUPPORTED)
        self.assertEqual(presentation, studio_read_targets.SUPPORTED)
        legacy_block = studio.split("function legacyDirectory(studio){", 1)[1].split(
            "function directoryProjection", 1
        )[0]
        legacy_names = set(re.findall(r"\badd\('([a-z-]+)'", legacy_block))
        self.assertEqual(legacy_names, set(BY_NAMESPACE) | {"google"})
        operation_label_source = studio.split("function operationLabel(", 1)[1].split(
            "function stateLabel(", 1
        )[0]
        self.assertTrue(all(f"'{operation}'" in operation_label_source for operation in READ_OPERATIONS))
        for namespace, guide in connection_directory._SETUP_GUIDES.items():
            with self.subTest(namespace=namespace):
                self.assertIn(f"raw.namespace==='{namespace}'&&raw.setup_guide==='{guide}'", studio)
        launcher = (ROOT / "ops" / "vance-owner-studio.ps1").read_text(encoding="utf-8")
        for spec in READ_PROVIDERS:
            with self.subTest(provider=spec.namespace):
                self.assertIn(f"['{spec.config_key}']", launcher)


if __name__ == "__main__":
    unittest.main()
