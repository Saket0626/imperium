"""A day-planning fault must not publish after authority has already changed."""
import json
import tempfile
import unittest

import imperium.day_plan as day_plan
from imperium.broker import Broker, Rejected
from imperium.source_day import SourceDayPlanner


class SourceDayReviewTests(unittest.TestCase):
    def test_planning_fault_is_discarded_when_authority_changes_during_calculation(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        broker = Broker(folder.name)
        original = day_plan.propose_day
        invalid = {"schema": "imperium.day-fixture.v1", "now": "2030-12-03T15:40:00Z",
                   "until": "2030-12-03T16:40:00Z", "hard": [],
                   "work": [{"id": "job", "title": "Job", "minutes": True,
                             "earliest": "2030-12-03T15:40:00Z", "deadline": "2030-12-03T16:40:00Z",
                             "priority": 0, "state": "open"}]}
        reasons = {"revoke": "source grant denied or stale", "replace": "source changed during answer"}
        try:
            for change, reason in reasons.items():
                with self.subTest(change=change):
                    broker.grant("day", "source-fixture")
                    broker.register_source("fixture:day", json.dumps(invalid).encode(), "v1", "day")

                    def calculated(*args, **kwargs):
                        if change == "revoke":
                            broker.revoke("day")
                        else:
                            broker.register_source("fixture:day", b"{}", "v2", "day")
                        return original(*args, **kwargs)

                    day_plan.propose_day = calculated
                    with self.assertRaises(Rejected) as caught:
                        SourceDayPlanner(broker).propose("fixture:day")
                    self.assertEqual(str(caught.exception), reason)
                    self.assertEqual(broker.effects(), [])
        finally:
            day_plan.propose_day = original
