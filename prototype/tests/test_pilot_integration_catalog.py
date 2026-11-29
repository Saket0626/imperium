"""Operation catalog boundary tests: actual serialized planner request, no providers."""

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from imperium.pilot.contracts import ProviderError
from imperium.pilot.canvas_provider import CAPABILITIES as CANVAS_CAPABILITIES
from imperium.pilot.google import CAPABILITIES, SCOPES
from imperium.pilot.integration_catalog import (
    AccountAccess,
    AppContract,
    CANVAS_ASSIGNMENTS,
    CANVAS_COURSES,
    IntegrationCatalog,
    OperationContract,
    ReceiptContract,
    SelectionContext,
    default_catalog,
)
from imperium.pilot.reasoning import ChatReasoner
from test_pilot_reasoning import Response, Session


class IntegrationCatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = default_catalog()
        self.owner = "fixture-owner"
        self.names = frozenset(item.name for item in self.catalog.operations)
        self.google = AccountAccess(
            self.owner,
            "google",
            "source-id-disposable",
            "Personal Google",
            ("personal",),
            frozenset(SCOPES),
            frozenset(CAPABILITIES),
            True,
            7,
        )
        self.context = SelectionContext(self.owner, (self.google,), self.names)

    def test_google_registration_reuses_exact_closed_schemas_and_operation_receipts(self):
        contracts = {item.name: item for item in self.catalog.operations}
        self.assertEqual({item.app_id for item in self.catalog.apps}, {"gmail", "calendar", "canvas"})
        for name, capability in CAPABILITIES.items():
            with self.subTest(name=name):
                operation = contracts[name]
                self.assertEqual(operation.provider, "google")
                self.assertEqual(operation.capability(), capability)
                self.assertEqual(operation.permission, "exact-review" if capability["mutation"] else "read")
                self.assertTrue(operation.receipt.data_fields)
                self.assertTrue(operation.receipt.verification)
                self.assertEqual(self.catalog.availability(name, self.context).state, "available")
                # Copies never mutate registered immutable schemas.
                operation.capability()["parameters"]["properties"].clear()
                self.assertEqual(operation.capability(), capability)

    def test_google_chat_registered_closed_candidate_and_active_contract(self):
        from imperium.pilot.read_providers import CHAT, BY_OPERATION, BY_NAMESPACE, read_target
        from imperium.pilot import google_chat_provider as chat

        self.assertNotIn(chat.SPACE_GET, self.names)
        self.assertIs(BY_NAMESPACE[chat.NAMESPACE], CHAT)
        self.assertIs(BY_OPERATION[chat.SPACE_GET], CHAT)
        self.assertIs(read_target("chat.messages.list"), CHAT)
        self.assertEqual(CHAT.operations, frozenset({chat.SPACE_GET}))
        self.assertEqual(CHAT.metadata_retention, "transient-only")
        for arguments, implementation in (
            ({"include_chat": True}, "candidate"),
            ({"chat_enabled": True}, "pilot"),
        ):
            catalog = default_catalog(**arguments)
            operation = next(item for item in catalog.operations if item.name == chat.SPACE_GET)
            self.assertEqual(operation.implementation, implementation)
            self.assertEqual(operation.capability(), chat.CAPABILITIES[chat.SPACE_GET])
            self.assertEqual(operation.provider, chat.PROVIDER)
            self.assertTrue(
                {"space_id", "space", "google_subject", "metadata_retention", "user_membership_verified"}
                <= set(operation.receipt.data_fields)
            )

    def test_canvas_exists_as_candidate_not_connected_or_supported(self):
        canvas = AccountAccess(
            self.owner,
            "canvas",
            "canvas-school",
            "School Canvas",
            ("school",),
            CANVAS_COURSES.scopes,
            frozenset({CANVAS_COURSES.name}),
            True,
            2,
        )
        context = replace(self.context, accounts=(self.google, canvas))
        availability = self.catalog.availability(CANVAS_COURSES.name, context)
        self.assertEqual(availability.implementation, "candidate")
        self.assertEqual(availability.state, "not-implemented")
        self.assertEqual(availability.account_refs, ())
        result = self.catalog.select("List my Canvas courses", context)
        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "operation-not-implemented")
        self.assertEqual(result.model_context(), {"capabilities": {}, "catalog_capabilities": {}})

        self.assertEqual(CANVAS_COURSES.permission, "read")
        self.assertEqual(CANVAS_COURSES.capability()["parameters"]["properties"], {})
        self.assertIn("coverage_complete", CANVAS_COURSES.receipt.data_fields)
        self.assertIn("url:GET|/api/v1/courses", CANVAS_COURSES.scopes)
        self.assertEqual(CANVAS_COURSES.capability(), CANVAS_CAPABILITIES[CANVAS_COURSES.name])
        self.assertEqual(CANVAS_ASSIGNMENTS.capability(), CANVAS_CAPABILITIES[CANVAS_ASSIGNMENTS.name])
        self.assertEqual(
            self.catalog.select("List Canvas homework", context).reason, "operation-not-implemented"
        )
        self.assertEqual(self.catalog.availability(CANVAS_ASSIGNMENTS.name, context).state, "not-implemented")

    def test_quoted_outgoing_mail_contents_do_not_select_canvas(self):
        result = self.catalog.select(
            'Send a Gmail message with subject "Canvas assignments" and body "List my Canvas courses"',
            self.context,
        )
        self.assertEqual(result.status, "selected")
        self.assertEqual(result.operation.name, "gmail.send")
        quoted = self.catalog.select('Say "List my Canvas assignments"', self.context)
        self.assertEqual(quoted.status, "no-match")

    def test_exact_scope_calendar_compiler_and_metadata_not_in_prompt(self):
        chosen = self.catalog.select("Am I free tomorrow?", self.context)
        self.assertEqual(chosen.status, "selected")
        self.assertEqual(chosen.operation.name, "calendar.availability")
        self.assertEqual(chosen.account_ref, self.google.account_ref)
        self.assertTrue(chosen.matches_operation("calendar.availability", self.google.account_ref, 7))
        self.assertFalse(chosen.matches_operation("calendar.create", self.google.account_ref, 7))
        self.assertFalse(chosen.matches_operation("calendar.availability", self.google.account_ref, 8))
        self.assertFalse(chosen.matches_operation("calendar.availability", "different-account", 7))
        model = chosen.model_context()
        self.assertEqual(set(model["capabilities"]), {"calendar.plan"})
        branches = model["capabilities"]["calendar.plan"]["parameters"]["anyOf"]
        self.assertEqual(
            [branch["properties"]["operation"]["const"] for branch in branches], ["calendar.availability"]
        )
        self.assertNotIn(self.google.account_ref, json.dumps(model))
        model["capabilities"].clear()
        self.assertEqual(set(model["catalog_capabilities"]), {"calendar.plan"})

    def test_context_and_account_permission_disconnect_scope_and_other_owner(self):
        read_only = replace(self.context, allowed_operations=frozenset({"gmail.read"}))
        for context, expected_reason in (
            (read_only, "operation-outside-context"),
            (
                replace(self.context, accounts=(replace(self.google, connected=False),)),
                "account-access-unavailable",
            ),
            (
                replace(self.context, accounts=(replace(self.google, scopes=frozenset()),)),
                "account-access-unavailable",
            ),
            (
                replace(self.context, accounts=(replace(self.google, operations=frozenset({"gmail.read"})),)),
                "account-access-unavailable",
            ),
            (
                replace(self.context, accounts=(replace(self.google, owner_id="other-owner"),)),
                "account-access-unavailable",
            ),
        ):
            result = self.catalog.select("Send a Gmail email", context)
            self.assertEqual(result.status, "unavailable", result)
            self.assertEqual(result.reason, expected_reason)
            self.assertEqual(result.model_context()["capabilities"], {})
        result = self.catalog.select("Read Gmail message", read_only)
        self.assertEqual(result.status, "selected")
        self.assertEqual(list(result.model_context()["capabilities"]), ["gmail.read"])
        self.assertEqual(self.catalog.availability("gmail.send", read_only).state, "outside-context")

    def test_ambiguous_app_operation_or_account_needs_clarification(self):
        work = replace(
            self.google, account_ref="work-id", label="Work Google", aliases=("work",), connected=False
        )
        multi = replace(self.context, accounts=(self.google, work))
        cases = (
            ("Search email and Calendar", self.context, "multiple-apps"),
            ("Gmail", self.context, "operation-needed"),
            ("Read and send email", self.context, "multiple-operations"),
            ("Send email", multi, "account-needed"),
        )
        for text, context, reason in cases:
            result = self.catalog.select(text, context)
            self.assertEqual(result.status, "clarify", result)
            self.assertEqual(result.reason, reason)
            self.assertLessEqual(len(result.choices), 8)
            self.assertEqual(result.model_context()["capabilities"], {})
        self.assertEqual(self.catalog.select("Send email from work", multi).status, "unavailable")
        self.assertEqual(
            self.catalog.select("Send email from personal", multi).account_ref, self.google.account_ref
        )
        # Trusted context selects a follow-up, without exposing unrelated apps.
        follow_up = replace(multi, preferred_app="gmail", preferred_account=self.google.account_ref)
        self.assertEqual(self.catalog.select("Read the message", follow_up).operation.name, "gmail.read")
        self.assertEqual(self.catalog.select("How is the weather?", follow_up).status, "no-match")
        stale = replace(follow_up, preferred_account="missing-id")
        self.assertEqual(self.catalog.select("Read the message", stale).status, "unavailable")
        self.assertEqual(
            self.catalog.select("Tell me about calendars in ancient times", self.context).status, "no-match"
        )

    @staticmethod
    def synthetic(count):
        apps, operations, accounts = [], [], []
        receipt = ReceiptContract(("fixture_result",), "Fixture-only response; no production evidence.")
        for index in range(1, count + 1):
            app_id = f"app{index:03d}"
            app = AppContract(app_id, app_id, f"Fixture {app_id}", (app_id,))
            apps.append(app)
            current = []
            for suffix, source in (
                ("read", "gmail.read"),
                ("send", "gmail.send"),
                ("availability", "calendar.availability"),
                ("create", "calendar.create"),
            ):
                contract = OperationContract.from_capability(
                    f"{app_id}.{suffix}",
                    app,
                    CAPABILITIES[source],
                    receipt,
                    (suffix,),
                    implementation="fixture",
                )
                current.append(contract)
                operations.append(contract)
            accounts.append(
                AccountAccess(
                    "fixture-owner",
                    app_id,
                    f"private-id-{index}",
                    f"Fixture account {index}",
                    (f"account {index}",),
                    frozenset(SCOPES),
                    frozenset(item.name for item in current),
                    True,
                    1,
                )
            )
        catalog = IntegrationCatalog(apps, operations, allow_fixtures=True)
        context = SelectionContext(
            "fixture-owner", tuple(accounts), frozenset(item.name for item in operations)
        )
        return catalog, context

    @staticmethod
    def measure(selection, text, *, plan=None):
        session = Session(Response(plan or {"reply": "Synthetic catalog probe.", "action": None}))
        reasoner = ChatReasoner("http://127.0.0.1:1/v1/chat/completions", "fixture", session=session)
        with patch("requests.Session.send", side_effect=AssertionError("unexpected provider transport")):
            reasoner.respond(
                history=[{"role": "user", "content": text}],
                memories=[],
                now="2026-11-23T15:00:00+00:00",
                timezone="America/Chicago",
                **selection.model_context(),
            )
        assert len(session.calls) == 1
        request = session.calls[0][1]["json"]
        return len(json.dumps(request, allow_nan=False).encode("utf-8")), request

    def test_120_app_fixture_actual_serialized_scope_identical_to_one_app(self):
        text = "Read from app001."
        one, one_context = self.synthetic(1)
        full, full_context = self.synthetic(120)
        self.assertEqual(len(full.operations), 480)
        left = one.select(text, one_context)
        right = full.select(text, full_context)
        self.assertEqual(left.status, "selected")
        self.assertEqual(right.status, "selected")
        size_one, request_one = self.measure(left, text)
        size_full, request_full = self.measure(right, text)
        self.assertEqual(size_one, size_full)
        self.assertEqual(request_one, request_full)
        choices = request_full["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"]
        self.assertEqual(len(choices), 2)  # null or one exact selected operation
        self.assertEqual(choices[1]["properties"]["name"]["const"], "app001.read")
        self.assertNotIn("app120", json.dumps(request_full))
        self.assertNotIn("private-id-1", json.dumps(request_full))
        print(
            f"Planner catalog probe: 1 app/4 operations vs 120 apps/480 operations; selected 1; {size_one} vs {size_full} bytes"
        )
        with self.assertRaisesRegex(ProviderError, "reasoning-invalid-response"):
            self.measure(right, text, plan={"reply": "", "action": {"name": "app120.send", "arguments": {}}})
        # Fixture support is opt-in and cannot be advertised by production catalog construction.
        production = IntegrationCatalog(full.apps, full.operations)
        self.assertEqual(production.select(text, full_context).reason, "operation-not-implemented")

    def test_registry_rejects_duplicate_and_open_contracts(self):
        app = AppContract("other", "other", "Other", ("other",))
        receipt = ReceiptContract(("result",), "Fixture")
        with self.assertRaisesRegex(ValueError, "catalog-open-arguments"):
            OperationContract.from_capability(
                "other.read",
                app,
                {"description": "Bad", "parameters": {"type": "object"}, "mutation": False},
                receipt,
                ("read",),
            )
        with self.assertRaisesRegex(ValueError, "duplicate-catalog-contract"):
            IntegrationCatalog((app, app), ())


if __name__ == "__main__":
    unittest.main()
