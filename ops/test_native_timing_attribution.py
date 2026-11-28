"""Pure sample attribution checks, including fail-closed partial ranges."""

from copy import deepcopy
import unittest

from native_timing_attribution import attribute


def example():
    return {
        "request_known": True,
        "truncated": False,
        "rate": 24000,
        "response_status": "completed",
        "response_done_ms": 300,
        "total_arrived_samples": 3360,
        "ranges": [
            {
                "start": 0,
                "end": 1440,
                "arrival_ms": 200,
                "schedule_call_ms": 201,
                "planned_start_ms": 266,
                "planned_end_ms": 326,
                "terminal_ms": 327,
                "state": "drained",
            },
            {
                "start": 1440,
                "end": 3360,
                "arrival_ms": 265,
                "schedule_call_ms": 266,
                "planned_start_ms": 326,
                "planned_end_ms": 406,
                "terminal_ms": 407,
                "state": "drained",
            },
        ],
    }


class AttributionTests(unittest.TestCase):
    def test_known_sample_maps_to_exact_packet_and_queue(self):
        value = attribute(example(), 2400)
        self.assertEqual(value["packet_sample_range"], [1440, 3360])
        self.assertEqual(value["source_onset_ms"], 100)
        self.assertEqual(value["onset_packet_available_ms"], 265)
        self.assertEqual(value["onset_availability_after_first_packet_ms"], 65)
        self.assertEqual(value["packet_schedule_wait_ms"], 61)
        self.assertEqual(value["onset_within_packet_ms"], 40)
        self.assertEqual(value["planned_onset_ms"], 366)
        self.assertEqual(value["planned_onset_after_availability_ms"], 101)
        self.assertEqual(value["last_natural_drain_event_ms"], 407)
        self.assertFalse(value["physical_output_verified"])

    def test_packet_boundaries_are_half_open(self):
        self.assertEqual(attribute(example(), 1439)["packet_sample_range"], [0, 1440])
        self.assertEqual(attribute(example(), 1440)["packet_sample_range"], [1440, 3360])

    def test_refuse_cancelled_or_truncated_or_stale_ranges(self):
        for change in (
            lambda x: x.update(truncated=True),
            lambda x: x.update(request_known=False),
            lambda x: x.update(response_status="cancelled"),
            lambda x: x["ranges"][0].update(state="retired"),
            lambda x: x["ranges"][1].update(start=1441),
            lambda x: x["ranges"][1].update(planned_end_ms=405),
            lambda x: x["ranges"][1].update(arrival_ms=199),
        ):
            turn = deepcopy(example())
            change(turn)
            with self.assertRaises(ValueError):
                attribute(turn, 2400)

    def test_invalid_index_or_bool_refused(self):
        for onset in (-1, 3360, 1.5, True):
            with self.assertRaises(ValueError):
                attribute(example(), onset)


if __name__ == "__main__":
    unittest.main()
