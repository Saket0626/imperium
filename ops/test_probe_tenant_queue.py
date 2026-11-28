"""Small repeatable local regression for the bounded tenant queue rehearsal."""

import unittest

from probe_tenant_queue import rehearse


class TenantQueueFixtureTests(unittest.TestCase):
    def test_existing_pilot_tenant_qualified_routes_and_durable_order(self):
        report = rehearse(3, 2, 2)
        for key in (
            "accepted",
            "deduplicated",
            "conflicting_payload_refusals",
            "wrong_route_refusals",
            "wrong_sender_refusals",
            "invalid_signature_refusals",
            "model_turns",
            "synthetic_submitted",
        ):
            self.assertEqual(report[key], 6)
        for key in ("delivered", "observed_actions", "actual_provider_requests", "spend"):
            self.assertEqual(report[key], 0)
        for key in (
            "journal_reopened_before_drain",
            "tenant_history_and_routing_verified",
            "ordered_turns_verified",
            "queue_drained",
        ):
            self.assertIs(report[key], True)

    def test_fixture_never_unbounded(self):
        for dimensions in ((1, 2, 2), (41, 2, 2), (2, 8, 2), (2, 2, 9)):
            with self.subTest(dimensions=dimensions), self.assertRaises(ValueError):
                rehearse(*dimensions)


if __name__ == "__main__":
    unittest.main()
