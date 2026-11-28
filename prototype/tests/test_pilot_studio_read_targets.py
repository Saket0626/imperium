"""Exact local target suggestions never grant permission or read remotely."""

import json
import unittest
from unittest.mock import patch

from imperium.pilot import google_tasks_provider as tasks, google_contacts_provider as contacts
from imperium.pilot import google_sheets_provider as sheets, studio_read_targets
from imperium.pilot.local_voice import LocalVoiceSession
import test_pilot_google_tasks_workflow as fixture


class StudioReadTargetsTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.TasksWorkflowTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.f = self.fixture.f
        self.session = LocalVoiceSession(self.f.pilot, self.f.account)
        self.addCleanup(self.session.close)

    def project(self, namespace=tasks.NAMESPACE, scope=None, generation=None):
        return studio_read_targets.project(
            self.session,
            namespace,
            self.session.context_generation() if scope is None else scope,
            self.session.generation if generation is None else generation,
        )

    def test_existing_three_grants_exact_commands_no_effect_or_credential(self):
        original = self.fixture.peers()
        for namespace, expected in ((tasks.NAMESPACE, 2), (contacts.NAMESPACE, 1), (sheets.NAMESPACE, 1)):
            with self.subTest(namespace=namespace):
                result = self.project(namespace)
                self.assertIsNotNone(result)
                self.assertEqual(result["namespace"], namespace)
                self.assertEqual(len(result["targets"][0]["commands"]), expected)
                self.assertEqual(set(result), {"namespace", "scope", "generation", "targets"})
                for row in result["targets"]:
                    self.assertEqual(set(row), {"label", "commands"})
                    for command in row["commands"]:
                        self.assertEqual(set(command), {"label", "text"})
                        self.assertTrue(command["text"].startswith("Read "))
                encoded = json.dumps(result)
                self.assertNotIn(fixture.fixture.TOKEN, encoded)
                self.assertNotIn(fixture.fixture.SUBJECT, encoded)
                self.assertNotIn("access_token", encoded)
        self.assertEqual(self.fixture.peers(), original)
        self.assertEqual(self.fixture.action_count(), 0)
        self.assertEqual(self.f.sent, [])
        self.assertEqual(self.f.google_http.calls, [])

    def test_only_configured_operations_and_no_other_target(self):
        self.f.pilot.google_tasks_capabilities = {tasks.METADATA: tasks.CAPABILITIES[tasks.METADATA]}
        available = self.project()
        self.assertEqual(available["targets"][0]["commands"][0]["text"], fixture.META)
        self.assertEqual(len(available["targets"][0]["commands"]), 1)
        self.f.pilot.google_tasks_capabilities = {}
        self.assertIsNone(self.project())
        self.assertIsNone(self.project("google"))

    def test_busy_capture_wrong_types_and_no_contact_source_pin(self):
        # Source ID is an independent admission pin, never a selectable or
        # model-visible contact identity. This projection must not reveal it.
        bound = self.fixture.peer.manager.load(self.f.account).contacts[0]
        result = self.project(contacts.NAMESPACE)
        self.assertNotIn(bound.source_id, json.dumps(result))
        self.assertIn(bound.resource_name, json.dumps(result))
        self.assertIsNone(studio_read_targets.project(self.session, tasks.NAMESPACE, True, 0))
        self.assertIsNone(studio_read_targets.project(self.session, tasks.NAMESPACE, 0, True))
        with patch.object(self.session, "busy", True):
            self.assertIsNone(self.project())
        with patch.object(self.session, "listening_context", {"synthetic": True}):
            self.assertIsNone(self.project())

    def test_stale_generation_scope_private_offline_closed(self):
        scope, generation = self.session.context_generation(), self.session.generation
        self.assertIsNotNone(self.project())
        self.session.interrupt()
        self.assertIsNone(self.project(generation=generation))
        self.session.owner_offline = True
        self.assertIsNone(self.project())
        self.session.owner_offline = False
        self.f.store.receive(self.f.account, "private-target-test", "Company on personal")
        self.assertIsNone(self.project(scope=scope))
        self.assertIsNone(self.project())
        self.session.close()
        self.assertIsNone(self.project())

    def test_revoke_and_changed_admission_during_materialization(self):
        self.assertIsNotNone(self.project())
        load = self.fixture.manager.load

        def delayed(owner):
            grant = load(owner)
            self.fixture.revoke()
            return grant

        with patch.object(self.fixture.manager, "load", side_effect=delayed):
            self.assertIsNone(self.project())
        self.assertIsNone(self.project())
        # A changed saved admission retires the old browser epoch. Peer
        # authorization must remain usable only in a fresh owner session.
        self.session.close()
        self.session = LocalVoiceSession(self.f.pilot, self.f.account)
        self.addCleanup(self.session.close)
        self.assertIsNotNone(self.project(contacts.NAMESPACE))
        self.assertEqual(self.fixture.action_count(), 0)


if __name__ == "__main__":
    unittest.main()
