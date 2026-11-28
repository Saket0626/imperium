"""Source/telemetry tests for the isolated Pocket Rayon trial, no model load."""

import ctypes
from ctypes import wintypes
import os
import threading
import time
import unittest
from unittest.mock import Mock, patch

import probe_pocket_threads as trial


def sample(at, process, idle, kernel, user):
    return {"at_ms": at, "process_cpu_ms": process, "idle_ms": idle, "kernel_ms": kernel, "user_ms": user}


class ThreadProbeTests(unittest.TestCase):
    def test_explicit_only_process_environment_and_exact_native_command(self):
        with patch.dict(os.environ, {"RAYON_NUM_THREADS": "99", "TEST_PRIVATE_API_KEY": "synthetic"}):
            baseline = trial.child_environment(trial.DEFAULT)
            candidate = trial.child_environment(trial.TWO)
            self.assertNotIn("RAYON_NUM_THREADS", baseline)
            self.assertEqual(candidate, baseline | {"RAYON_NUM_THREADS": "2"})
            self.assertNotIn("TEST_PRIVATE_API_KEY", candidate)
            self.assertEqual(os.environ["RAYON_NUM_THREADS"], "99")
            self.assertNotIn(trial.studio.KEY_ENV, candidate)
        self.assertEqual(
            trial.child_command(12345),
            [
                str(trial.studio.POCKET_EXE),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                "12345",
                "--config",
                str(trial.studio.POCKET_CONFIG),
                "--default-voice",
                str(trial.studio.POCKET_VOICE),
                "--quantize",
            ],
        )
        self.assertEqual(
            [arm for arm, _, _ in trial.DESIGN], [trial.DEFAULT, trial.TWO, trial.TWO, trial.DEFAULT]
        )
        self.assertEqual(trial.DESIGN[0][2], trial.DESIGN[1][2])
        self.assertEqual(trial.DESIGN[2][2], trial.DESIGN[3][2])

    def test_owned_native_cleanup_and_refusal_if_port_remains(self):
        child = Mock()
        child.poll.return_value = 1
        for port_closed in (True, False):
            with (
                self.subTest(port_closed=port_closed),
                patch.object(trial.studio, "validate_pocket") as validate,
                patch.object(trial.studio, "ports", return_value=[12345]),
                patch.object(trial.studio, "start_process", return_value=child) as start,
                patch.object(trial.studio, "wait_until"),
                patch.object(trial.studio, "stop_process") as stop,
                patch.object(trial.studio, "socket_closed", return_value=port_closed),
            ):
                report = {}
                if port_closed:
                    with trial.native(trial.TWO, threading.Event(), report) as result:
                        self.assertEqual(result, (12345, child))
                else:
                    with (
                        self.assertRaisesRegex(trial.studio.StudioError, "cleanup-unverified"),
                        trial.native(trial.TWO, threading.Event(), report),
                    ):
                        pass
                validate.assert_called_once()
                self.assertEqual(start.call_args.args[0], trial.child_command(12345))
                self.assertEqual(start.call_args.args[1]["RAYON_NUM_THREADS"], "2")
                stop.assert_called_once_with(child, timeout=12)
                self.assertEqual(report["port_closed"], port_closed)
                self.assertTrue(report["child_exited"])

    def test_filetime_and_system_busy_math(self):
        value = wintypes.FILETIME()
        value.dwHighDateTime = 1
        value.dwLowDateTime = 10_000
        self.assertEqual(trial.filetime_ms(value), ((1 << 32) + 10_000) / 10_000)
        intervals = trial.cpu_intervals(
            [
                sample(0, 10, 100, 200, 300),
                sample(100, 260, 1000, 1200, 800),
                sample(200, 360, 1100, 1700, 1300),
            ]
        )
        self.assertEqual(intervals[0]["process_core_equivalent"], 2.5)
        self.assertAlmostEqual(intervals[0]["host_busy_fraction"], 0.4)
        self.assertAlmostEqual(intervals[1]["host_busy_fraction"], 0.9)
        window = trial.window_summary(intervals, 50, 150)
        self.assertAlmostEqual(window["process_core_equivalent"], 1.75)
        self.assertAlmostEqual(window["host_busy_fraction"], 0.65)
        self.assertEqual(window["host_busy_fraction_coverage_ms"], 100)
        self.assertEqual(window["host_busy_fraction_coverage_fraction"], 1)

    def test_invalid_counter_intervals_are_unknown(self):
        intervals = trial.cpu_intervals(
            [
                sample(0, 100, 100, 100, 100),
                sample(100, 90, 300, 200, 100),
            ]
        )
        self.assertIsNone(intervals[0]["process_core_equivalent"])
        self.assertIsNone(intervals[0]["host_busy_fraction"])
        window = trial.window_summary(intervals, 0, 100)
        self.assertIsNone(window["host_busy_fraction"])
        self.assertEqual(window["host_busy_fraction_coverage_fraction"], 0)

    def test_stall_windows_report_partial_coverage_without_attribution(self):
        native = {
            "frames": [{"ms": 20}, {"ms": 50}, {"ms": 400}, {"ms": 450}],
            "elapsed_ms": 500,
            "first_pcm_ms": 20,
        }
        samples = [
            sample(0, 0, 0, 0, 0),
            sample(100, 200, 500, 1000, 100),
            sample(350, 300, 1000, 2000, 200),
        ]
        telemetry = trial.telemetry_summary(samples, native, 1)
        self.assertFalse(telemetry["available"])  # only 70% whole-window coverage
        self.assertEqual(telemetry["native_gaps_at_least_250ms"], 1)
        stall = telemetry["largest_stall_windows"][0]
        self.assertEqual((stall["start_ms"], stall["end_ms"]), (50, 400))
        self.assertEqual(stall["host_busy_fraction_coverage_ms"], 300)
        self.assertAlmostEqual(stall["host_busy_fraction_coverage_fraction"], 300 / 350)

    def test_paired_timing_gate_requires_each_repeat_and_no_promotion(self):
        rows = []
        for arm, pair, order in trial.DESIGN:
            for literal in order:
                rows.append(
                    {
                        "arm": arm,
                        "pair": pair,
                        "literal": literal,
                        "native": {
                            "elapsed_ms": 1000 if arm == trial.DEFAULT else 700,
                            "first_pcm_ms": 100,
                            "frame_gap_ms": {"max": 100},
                            "sustained_audio_to_wall_ratio": 2,
                        },
                    }
                )
        result = trial.assess(rows)
        self.assertTrue(result["advance_to_browser_trial"])
        self.assertFalse(result["promote"])
        chosen = next(
            row for row in rows if (row["arm"], row["pair"], row["literal"]) == (trial.TWO, 2, "long")
        )
        chosen["native"]["sustained_audio_to_wall_ratio"] = 0.9
        self.assertFalse(trial.assess(rows)["advance_to_browser_trial"])

    @unittest.skipUnless(os.name == "nt", "Windows read-only CPU clock")
    def test_real_read_only_current_process_cpu_clock(self):
        kernel = ctypes.WinDLL("kernel32")
        get_current = kernel.GetCurrentProcess
        get_current.restype = wintypes.HANDLE
        clock = trial.WindowsCpuClock(get_current())
        first = clock.snapshot()
        time.sleep(0.02)
        second = clock.snapshot()
        self.assertTrue(all(second[key] >= first[key] for key in first))
        intervals = trial.cpu_intervals([{"at_ms": 0, **first}, {"at_ms": 20, **second}])
        self.assertIsNotNone(intervals[0]["host_busy_fraction"])
        self.assertGreaterEqual(intervals[0]["process_core_equivalent"], 0)
        self.assertLessEqual(intervals[0]["host_busy_fraction"], 1)


if __name__ == "__main__":
    unittest.main()
