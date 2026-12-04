"""Exact owner-literal read compilation; existing review/authority remain."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from imperium.pilot import local_review
from imperium.pilot.contracts import ProviderError
from imperium.pilot.engine import EXACT_OWNER_READ_OPERATIONS
from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_offline_owner import LocalModel
import test_pilot_google_contacts_provider as contacts
import test_pilot_google_sheets_provider as sheets
import test_pilot_google_sheets_workflow as sheets_workflow
import test_pilot_google_tasks_provider as tasks
import test_pilot_outlook_mail_provider as outlook
import test_pilot_discord_provider as discord
import test_pilot_discord_workflow as discord_workflow
import test_pilot_dropbox_provider as dropbox
import test_pilot_dropbox_workflow as fixture


CASES = (
    (f"Read Google Tasks metadata for list ID {tasks.LIST}", "tasks.tasklist.get", tasks.META_ARGS),
    (
        f"Read 10 tasks from Google Tasks list ID {tasks.LIST}",
        "tasks.tasks.list",
        {"tasklist_id": tasks.LIST, "max_results": 10},
    ),
    (f"Read Google Contacts resource {contacts.RESOURCE}", "people.contact.get", contacts.ARGS),
    (f"Read Google Sheets metadata for spreadsheet ID {sheets.FILE}", "sheets.metadata.get", sheets.META),
    (sheets_workflow.EXACT, "sheets.range.read", sheets.ARGS),
    (
        f'Read Outlook Mail metadata for folder ID "{outlook.FOLDER}"',
        "outlook.folder.get",
        outlook.FOLDER_ARGS,
    ),
    (
        f'Read 5 Outlook Mail messages from folder ID "{outlook.FOLDER}"',
        "outlook.messages.list",
        {"folder_id": outlook.FOLDER, "max_results": 5},
    ),
    (discord_workflow.META, "discord.channel.get", discord.META_ARGS),
    (discord_workflow.COUNT_FIRST, "discord.messages.list", discord.PAGE_ARGS),
    (fixture.META, "dropbox.metadata.get", dropbox.META_ARGS),
    (fixture.COUNT_FIRST, "dropbox.folder.list", dropbox.FOLDER_ARGS),
)


class NoReadyModel:
    def __init__(self):
        self.calls = 0

    def ready(self):
        return False

    def respond(self, **_context):
        self.calls += 1
        raise AssertionError("exact host read must not call the model")


class ExactOwnerReadsTests(unittest.TestCase):
    def setUp(self):
        self.case = fixture.DropboxWorkflowTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.f = self.case.f
        self.pilot, self.store, self.account = self.f.pilot, self.f.store, self.f.account
        self.model = NoReadyModel()
        self.pilot.reasoner = self.model
        self.pilot.daily_model_calls = 0

    def latest_action(self):
        with self.store.read_db() as db:
            row = db.execute(
                "SELECT id FROM tasks WHERE account_id=? AND kind='action' ORDER BY rowid DESC LIMIT 1",
                (self.account,),
            ).fetchone()
        return self.store.task(row[0]) if row else None

    def no_model_usage(self):
        self.assertEqual(self.model.calls, 0)
        self.assertFalse(self.f.reasoning.calls)
        with self.store.read_db() as db:
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) FROM usage WHERE provider IN ('reasoning','reasoning-tokens')"
                ).fetchone()[0],
                0,
            )

    def voice(self):
        self.pilot.sms_adapter = None
        session = LocalVoiceSession(self.pilot, self.account)
        session.local_review_enabled = True
        return session

    def test_all_eleven_signed_exact_reads_no_model_or_reserve(self):
        self.assertEqual(
            {operation for _, operation, _ in CASES}
            | {
                "slides.presentation.get",
                "slides.page.read",
                "outlook-calendar.calendar.get",
                "outlook-calendar.events.list",
                "linear.project.get",
                "linear.issues.list",
                "asana.project.get",
                "asana.tasks.list",
                "onedrive.item.get",
                "onedrive.folder.list",
                "classroom.course.get",
                "classroom.coursework.list",
                "onenote.notebook.get",
                "onenote.section.get",
                "onenote.pages.list",
                "trello.board.get",
                "trello.card.get",
                "gitlab.project.get",
                "gitlab.issues.list",
                "forms.form.get",
                "chat.space.get",
                "outlook-contacts.contact.get",
                "microsoft-teams.channel.get",
                "airtable.records.list",
                "todoist.tasks.list",
                "figma.file.get",
                "hubspot.company.get",
                "jira.issue.get",
                "calendly.event_type.get",
                "miro.board.get",
                "monday.board.get",
                "box.file.get",
                "mastodon.list.get",
                "vimeo.video.get",
                "smartsheet.cell.get",
                "zotero.item.get",
                "wrike.schedule.get",
                "microsoft-lists.list.get",
                "microsoft-lists.item.get",
                "sentry.organization.get",
                "sentry.error_count.get",
                "shifts.shift.get",
                "planner.plan.get",
                "youtube.video.get",
                "search-console.property.get",
                "search-console.performance.get",
                "analytics.property.get",
                "analytics.active_users.get",
                "confluence.page.get",
                "zoom.meetings.list",
            },
            EXACT_OWNER_READ_OPERATIONS,
        )
        self.assertEqual(self.f.ingest(CASES[0][0], signed=False), "refused")
        self.assertEqual(self.f.ingest(CASES[0][0], sender="+15555550999"), "refused")
        self.assertEqual(self.case.action_count(), 0)
        with patch.object(
            self.store, "reserve_reasoning", side_effect=AssertionError("model reservation forbidden")
        ):
            for text, operation, arguments in CASES:
                with self.subTest(operation=operation):
                    self.assertEqual(self.f.ingest(text), "accepted")
                    self.assertTrue(self.pilot.run_once())
                    action = self.latest_action()
                    self.assertIsNotNone(action)
                    self.assertEqual(action["state"], "proposed")
                    self.assertEqual(
                        (action["args"]["name"], action["args"]["arguments"]), (operation, arguments)
                    )
                    self.assertIsNone(action["approved_until"])
                    self.f.drain()
                    self.assertEqual(self.f.ingest("CANCEL " + action["id"]), "accepted")
                    self.f.drain()
                    self.assertEqual(self.store.task(action["id"])["state"], "cancelled")
            self.assertEqual(self.case.action_count(), len(CASES))
            self.assertFalse(self.f.google_http.calls)
            self.no_model_usage()

    def test_all_eleven_actual_studio_turns_exact_review_and_host_timing(self):
        with patch.object(
            self.store, "reserve_reasoning", side_effect=AssertionError("model reservation forbidden")
        ):
            for text, operation, arguments in CASES:
                with self.subTest(operation=operation):
                    session = self.voice()
                    try:
                        reply = session.generate(text, *session.begin(text))
                        action = self.store.task(reply["action_id"])
                        review = local_review.prepare(session, action["id"])
                        self.assertEqual(action["state"], "proposed")
                        self.assertEqual((review["operation"], review["arguments"]), (operation, arguments))
                        self.assertIsNone(action["approved_until"])
                        self.assertEqual(reply["timing"]["model_ms"], 0.0)
                        self.assertGreaterEqual(reply["timing"]["host_planning_ms"], 0)
                        self.assertTrue(reply["timing"]["planning_path"].endswith("-exact-owner-read-review"))
                        self.assertEqual(reply["timing"]["tool_state"], "not-dispatched")
                    finally:
                        session.close()
            self.assertEqual(self.case.action_count(), len(CASES))
            self.no_model_usage()

    def test_existing_standing_sms_permission_is_preserved_exactly(self):
        text, operation, arguments = CASES[0]
        # The old active policy explicitly permits this already admitted
        # payload. Host compilation must not add review or dispatch itself.
        self.store.grant(self.account, operation, arguments, self.f.now + 600)
        with self.case.peer.peer.peer.server(tasks.metadata_reads()) as http:
            self.assertEqual(self.f.ingest(text), "accepted")
            self.assertTrue(self.pilot.run_once())
            action = self.latest_action()
            self.assertEqual(action["state"], "waiting")
            self.assertEqual(action["args"]["arguments"], arguments)
            self.assertFalse(http.calls)
            self.f.drain()
            self.assertEqual(self.store.task(action["id"])["state"], "verified")
            self.assertEqual(len(http.calls), 3)
        self.no_model_usage()

    def test_reviewed_exact_read_no_provider_before_independent_approval(self):
        text, operation, arguments = CASES[0]
        session = self.voice()
        self.addCleanup(session.close)
        with self.case.peer.peer.peer.server(tasks.metadata_reads()) as http:
            reply = session.generate(text, *session.begin(text))
            review = local_review.prepare(session, reply["action_id"])
            self.assertEqual((review["operation"], review["arguments"]), (operation, arguments))
            self.assertFalse(http.calls)
            self.assertEqual(local_review.approve(session, reply["action_id"], review["digest"]), "approved")
            self.assertTrue(local_review.run_approved(self.pilot, self.account, reply["action_id"]))
            self.assertTrue(local_review.status(session, reply["action_id"])["verified"])
            self.assertEqual(len(http.calls), 3)
            self.assertFalse(local_review.run_approved(self.pilot, self.account, reply["action_id"]))
        self.no_model_usage()

    def test_discord_metadata_only_scope_does_not_compile_a_message_page(self):
        peer = self.case.peer
        peer.manager.publish(
            self.account,
            expected_revision=peer.manager.revision(self.account),
            expected_epoch=peer.epoch(),
            credentials=peer.credentials(scopes=discord.p.METADATA_SCOPES),
        )
        session = self.voice()
        self.addCleanup(session.close)
        text = discord_workflow.COUNT_FIRST
        reply = session.generate(text, *session.begin(text))
        self.assertIsNone(reply["action_id"])
        self.assertEqual(self.case.action_count(), 0)
        self.no_model_usage()
        text = discord_workflow.META
        reply = session.generate(text, *session.begin(text))
        self.assertEqual(
            local_review.prepare(session, reply["action_id"])["operation"], "discord.channel.get"
        )
        self.no_model_usage()

    def test_wrong_owner_and_changed_schema_or_scope_fail_closed(self):
        text, operation, _ = CASES[-1]
        selected = self.pilot.external_selection(self.store.account(self.account), text)
        self.assertTrue(self.pilot.exact_owner_read_binding_current(selected, self.account))
        with self.assertRaisesRegex(ProviderError, "external-read-proposal-unverified"):
            self.pilot.exact_owner_read_action(selected, "another-owner", text)
        self.assertFalse(self.pilot.exact_owner_read_binding_current(selected, "another-owner"))
        self.assertFalse(
            self.pilot.exact_owner_read_binding_current(
                replace(selected, operation=replace(selected.operation, scopes=frozenset())), self.account
            )
        )
        original = self.pilot.dropbox_capabilities[operation]
        try:
            self.pilot.dropbox_capabilities[operation] = original | {"mutation": True}
            self.assertFalse(self.pilot.exact_owner_read_binding_current(selected, self.account))
        finally:
            self.pilot.dropbox_capabilities[operation] = original
        manager = self.case.manager
        grant = manager.load(self.account)
        with patch.object(manager, "load", return_value=replace(grant, scopes=frozenset())):
            self.assertFalse(self.pilot.exact_owner_read_binding_current(selected, self.account))
        self.assertEqual(self.case.action_count(), 0)

    def test_sms_revoke_after_exact_check_cannot_persist_action(self):
        text, _, _ = CASES[-1]
        check = self.pilot.check_external_action

        def revoke_after(*args, **kwargs):
            result = check(*args, **kwargs)
            self.case.revoke()
            return result

        with patch.object(self.pilot, "check_external_action", side_effect=revoke_after):
            self.assertEqual(self.f.ingest(text), "accepted")
            self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.case.action_count(), 0)
        self.no_model_usage()

    def test_sms_compiler_cannot_substitute_another_literal_for_saved_owner_text(self):
        actual, _, _ = CASES[1]
        changed = actual.replace("Read 10", "Read 1")
        self.assertEqual(self.f.ingest(actual), "accepted")
        task = self.store.claim()
        self.assertEqual(task["kind"], "conversation")
        self.assertTrue(
            self.pilot.exact_owner_read_source_current(self.account, task["args"]["event_id"], actual)
        )
        self.assertFalse(
            self.pilot.exact_owner_read_source_current(self.account, task["args"]["event_id"], changed)
        )
        account = self.store.account(self.account)
        selected = self.pilot.external_selection(account, changed)
        with self.assertRaisesRegex(ProviderError, "tasks-connection-changed"):
            self.pilot._external_conversation(task, account, changed, selected, lambda: True)
        self.assertEqual(self.case.action_count(), 0)
        self.no_model_usage()

    def test_voice_generation_with_different_text_than_persisted_turn_refuses(self):
        actual, _, _ = CASES[1]
        changed = actual.replace("Read 10", "Read 1")
        session = self.voice()
        self.addCleanup(session.close)
        generation, event, signal = session.begin(actual)
        with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
            session.generate(changed, generation, event, signal)
        self.assertEqual(self.case.action_count(), 0)
        self.no_model_usage()

    def test_grant_revocation_in_proposal_transaction_boundary_cannot_persist_action(self):
        text, _, _ = CASES[-1]
        propose = self.store.propose

        def revoke_before(*args, **kwargs):
            self.case.revoke()
            return propose(*args, **kwargs)

        with patch.object(self.store, "propose", side_effect=revoke_before):
            self.assertEqual(self.f.ingest(text), "accepted")
            self.assertTrue(self.pilot.run_once())
        self.assertEqual(self.case.action_count(), 0)
        self.no_model_usage()

    def test_voice_cancel_or_revoke_after_exact_check_cannot_persist_action(self):
        text, _, _ = CASES[-1]
        session = self.voice()
        self.addCleanup(session.close)
        generation, event, signal = session.begin(text)
        signal.cancel()
        with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
            session.generate(text, generation, event, signal)
        self.assertEqual(self.case.action_count(), 0)
        check = self.pilot.check_external_action

        def revoke_after(*args, **kwargs):
            result = check(*args, **kwargs)
            self.case.revoke()
            return result

        with patch.object(self.pilot, "check_external_action", side_effect=revoke_after):
            with self.assertRaisesRegex(ProviderError, "voice-turn-interrupted"):
                session.generate(text, *session.begin(text))
        self.assertEqual(self.case.action_count(), 0)
        self.no_model_usage()

    def test_ambiguous_wrong_compound_quoted_and_ordinary_model_paths(self):
        model = LocalModel()
        model.plan = {
            "action": None,
            "reply": "A quiet weekend could include time outdoors and one easy activity.",
        }
        self.pilot.reasoner = model
        self.pilot.daily_model_calls = 30
        session = self.voice()
        self.addCleanup(session.close)
        for text in (
            CASES[0][0].replace(tasks.LIST, tasks.OTHER),
            CASES[1][0] + " and email Joe",
            "Read Google Contacts for Sam",
            CASES[3][0] + " and Google Tasks",
            CASES[5][0].replace(outlook.FOLDER, "Inbox"),
            fixture.COUNT_FIRST.replace(dropbox.FOLDER, dropbox.FILE),
            discord_workflow.COUNT_FIRST + " and send a message",
            'The note says "' + CASES[-1][0] + '". Explain it.',
        ):
            with self.subTest(text=text):
                reply = session.generate(text, *session.begin(text))
                self.assertIsNone(reply["action_id"])
                self.assertFalse(
                    (reply["timing"].get("planning_path") or "").endswith("-exact-owner-read-review")
                )
        before = len(model.calls)
        text = "Help me think through a quiet weekend plan."
        reply = session.generate(text, *session.begin(text))
        self.assertEqual(len(model.calls), before + 1)
        self.assertEqual(reply["text"], model.plan["reply"])
        self.assertEqual(self.case.action_count(), 0)


if __name__ == "__main__":
    unittest.main()
