"""Owner-literal selector and receipt pinning, independent of model proposals."""

from dataclasses import replace
import unittest

from imperium.pilot import microsoft_todo_plan as plan, microsoft_todo_provider as todo
from imperium.pilot.contracts import ProviderError
import test_pilot_microsoft_todo_provider as fixture


class MicrosoftTodoPlanTests(unittest.TestCase):
    def setUp(self):
        self.grant = todo.MicrosoftTodoGrant(
            todo.NAMESPACE,
            fixture.ACCOUNT,
            fixture.SUBJECT,
            fixture.TENANT,
            7,
            3,
            todo.SCOPES,
            (todo.TodoListBinding(fixture.LIST_A, "Work"), todo.TodoListBinding(fixture.LIST_B, "Home")),
            fixture.TOKEN,
            fixture.NOW + 3600,
        )

    def test_exact_names_and_ids_and_default_or_literal_limit(self):
        for text, expected in (
            ('Read tasks from Microsoft To Do list "Work".', fixture.ARGS),
            ("Show me 7 tasks in Microsoft To Do list named 'Work'.", {**fixture.ARGS, "max_results": 7}),
            (
                "Read tasks from Microsoft To Do task list name: `Work`, limit to 3.",
                {**fixture.ARGS, "max_results": 3},
            ),
            (
                f'Read my Microsoft To Do list ID "{fixture.LIST_A}" tasks, first 15.',
                {"selector_type": "id", "selector": fixture.LIST_A, "max_results": 15},
            ),
            (
                f"Get tasks in Microsoft To Do list ID:{fixture.LIST_A}.",
                {"selector_type": "id", "selector": fixture.LIST_A, "max_results": 10},
            ),
        ):
            with self.subTest(text=text):
                self.assertEqual(plan.exact_arguments(text, todo.TASKS_LIST), expected)
        self.assertEqual(
            plan.exact_arguments("Show my admitted Microsoft To Do task lists", todo.LISTS_LIST), {}
        )
        self.assertIsNone(plan.exact_arguments('Show list "Work".', todo.LISTS_LIST))
        self.assertEqual(
            plan.canonical_arguments(todo.TASKS_LIST, {"selector_type": "name", "selector": "Work"}),
            fixture.ARGS,
        )

    def test_bad_or_ambiguous_literals_and_explicit_limits_not_guessed(self):
        bad = (
            "Show Microsoft To Do list Work tasks.",
            "Show Microsoft To Do tasks.",
            "Show Microsoft To Do list identifier tasks.",
            "Show Microsoft To Do list idUnsafe tasks.",
            'Show Microsoft To Do list ID "https://example.test/list" tasks.',
            'Show Microsoft To Do list ID "../other" tasks.',
            'Show Microsoft To Do list ID "///" tasks.',
            'Show Microsoft To Do tasks from list "Work" and list "Home".',
            'Show Microsoft To Do list "Work" first 5 and 6 tasks.',
            'Show Microsoft To Do list "Work" first 5 to 6 tasks.',
            'Show Microsoft To Do list "Work" first 5.5 tasks.',
            'Show Microsoft To Do list "Work" first 0 tasks.',
            'Show Microsoft To Do list "Work" first 31 tasks.',
            'Show Microsoft To Do list "Work" first 5, limit 6.',
            'Show Microsoft To Do list "Work" first 05 tasks.',
        )
        for text in bad:
            with self.subTest(text=text):
                self.assertIsNone(plan.exact_arguments(text, todo.TASKS_LIST))
        with self.assertRaises(ProviderError):
            plan.canonical_arguments(todo.TASKS_LIST, {**fixture.ARGS, "max_results": False})

    def test_quoted_data_does_not_select_wrong_app_or_result_limit(self):
        text = 'Read Microsoft To Do tasks in list "GitHub issue first 20" limit 4.'
        masked = plan.mask_literals(text)
        self.assertNotIn("GitHub", masked)
        self.assertNotIn("first 20", masked)
        self.assertEqual(
            plan.exact_arguments(text, todo.TASKS_LIST),
            {
                "selector_type": "name",
                "selector": "GitHub issue first 20",
                "max_results": 4,
            },
        )

    def test_exact_admission_and_receipt_bind_tenant_and_current_list_ids(self):
        self.assertTrue(plan.matches_admitted(self.grant, {}))
        self.assertTrue(plan.matches_admitted(self.grant, fixture.ARGS))
        self.assertFalse(plan.matches_admitted(self.grant, {**fixture.ARGS, "selector": "not admitted"}))
        duplicate = replace(
            self.grant,
            lists=(
                todo.TodoListBinding(fixture.LIST_A, "Work"),
                todo.TodoListBinding(fixture.LIST_B, "work"),
            ),
        )
        self.assertFalse(plan.matches_admitted(duplicate, fixture.ARGS))
        self.assertTrue(plan.matches_admitted(duplicate, {"selector_type": "id", "selector": fixture.LIST_A}))
        catalog = {
            "microsoft_subject": fixture.SUBJECT,
            "microsoft_tenant_id": fixture.TENANT,
            "lists": [{"list_id": fixture.LIST_A}],
            "unavailable_ids": [fixture.LIST_B],
            "admitted_count": 2,
        }
        self.assertTrue(plan.receipt_matches(self.grant, {}, catalog))
        self.assertFalse(
            plan.receipt_matches(self.grant, {}, {**catalog, "unavailable_ids": [fixture.LIST_A]})
        )
        self.assertFalse(
            plan.receipt_matches(self.grant, {}, {**catalog, "microsoft_tenant_id": fixture.WRONG})
        )
        result = {**catalog, "list_id": fixture.LIST_A, "list": {"list_id": fixture.LIST_A}, **fixture.ARGS}
        self.assertTrue(plan.receipt_matches(self.grant, fixture.ARGS, result))
        self.assertFalse(
            plan.receipt_matches(self.grant, fixture.ARGS, {**result, "list_id": fixture.LIST_B})
        )
        self.assertFalse(plan.receipt_matches(self.grant, fixture.ARGS, {**result, "max_results": 9}))


if __name__ == "__main__":
    unittest.main()
