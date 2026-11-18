"""Trace one synthetic voice test; no microphone, carrier or live Hume access.

Run with PYTHONPATH=prototype;prototype/tests in the existing research environment.
Labels describe the caller's load condition; they do not prove a live model.
No raw media, transcript or expression score is retained.
"""

import argparse
from contextlib import ExitStack, contextmanager
import hashlib
import json
import math
from pathlib import Path
import statistics
import threading
import time
import unittest
from typing import Any
from unittest.mock import patch

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.store import Store
from imperium.pilot.voice_analysis import CaptureAnalysis
from imperium.pilot.voice_capture import CaptureStream, HEADER
from test_pilot_voice_analysis import VoiceAnalysisTests
from test_pilot_voice_interruption import WatchTransportTests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, choices=("loaded", "idle"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runs", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--scenario", choices=("analysis", "watch"), default="analysis")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = args.output
    if output.exists():
        parser.error("output already exists; choose a new evidence path")
    rows: list[dict[str, Any]] = []
    context = threading.local()
    lock = threading.Lock()

    def trace(cls, name, label):
        original = getattr(cls, name)

        def measured(self, *values, **kwargs):
            stack = getattr(context, "stack", [])
            row = {"stage": label, "parent": stack[-1] if stack else None}
            if label == "control_ack_wait":
                row["event_type"] = values[1]
            if label == "capture_offer":
                _, _, sequence, start, _ = HEADER.unpack(values[0][: HEADER.size])
                row["sequence"] = sequence
                row["age_ms_at_entry"] = (
                    None if self.started is None else (self.clock() - self.started - start / self.rate) * 1000
                )
            context.stack = stack + [label]
            began = time.perf_counter()
            try:
                return original(self, *values, **kwargs)
            except Exception as error:
                row["error_type"] = type(error).__name__
                raise
            finally:
                row["elapsed_ms"] = (time.perf_counter() - began) * 1000
                context.stack = stack
                with lock:
                    if len(rows) < 10000:
                        rows.append(row)

        return patch.object(cls, name, measured)

    original_db = Store.db

    @contextmanager
    def database(self, *values, **kwargs):
        began = time.perf_counter()
        closing = None
        stack = getattr(context, "stack", [])
        parent = stack[-1] if stack else None
        try:
            with original_db(self, *values, **kwargs) as db:
                with lock:
                    if len(rows) < 10000:
                        rows.append(
                            {
                                "stage": "database_open",
                                "parent": parent,
                                "elapsed_ms": (time.perf_counter() - began) * 1000,
                            }
                        )
                try:
                    yield db
                finally:
                    closing = time.perf_counter()
        finally:
            if closing is not None:
                with lock:
                    if len(rows) < 10000:
                        rows.append(
                            {
                                "stage": "database_commit_close",
                                "parent": parent,
                                "elapsed_ms": (time.perf_counter() - closing) * 1000,
                            }
                        )

    cls, method = (
        (WatchTransportTests, "test_ignored_watch_is_bounded_and_has_no_transcript")
        if args.scenario == "watch"
        else (VoiceAnalysisTests, "test_opt_in_same_text_and_voice_only_ephemeral_rate_changes")
    )
    suite = unittest.TestSuite(cls(method) for _ in range(args.runs))
    with ExitStack() as patches:
        patches.enter_context(patch.object(Store, "db", database))
        for cls, name, label in (
            (CaptureStream, "_offer", "capture_offer"),
            (CaptureAnalysis, "offer", "analysis_offer"),
            (CaptureAnalysis, "delivery", "analysis_delivery"),
            (LocalVoiceSession, "_valid", "session_valid"),
            (Store, "account", "account_lookup"),
            (VoiceAnalysisTests, "audio", "client_send"),
            (WatchTransportTests, "audio", "client_send"),
            (LocalVoiceSession, "select_voice", "voice_preference"),
            (LocalVoiceSession, "acknowledge", "played_ack"),
            (LocalVoiceSession, "interrupt", "interrupt"),
            (LocalVoiceSession, "close", "session_close"),
            (WatchTransportTests, "until", "control_ack_wait"),
        ):
            patches.enter_context(trace(cls, name, label))
        result = unittest.TextTestRunner(verbosity=1).run(suite)
    passed = (
        result.wasSuccessful() and not result.skipped and any(r["stage"] == "capture_offer" for r in rows)
    )
    summary = {}
    for stage in sorted({r["stage"] for r in rows}):
        durations = sorted(r["elapsed_ms"] for r in rows if r["stage"] == stage)
        summary[stage] = {
            "n": len(durations),
            "median_ms": statistics.median(durations),
            "max_ms": max(durations),
            "p95_ms": durations[math.ceil(len(durations) * 0.95) - 1],
            "p95_method": "nearest-rank; fixture stages, not acoustic latency",
        }
    data = {
        "evidence_type": "instrumented synthetic loopback test; no microphone/carrier/Hume/human result",
        "label": args.label,
        "scenario": args.scenario,
        "clock_evidence": (
            "watch fixture uses a synthetic sample clock; stage durations use perf_counter"
            if args.scenario == "watch"
            else "paced synthetic capture uses monotonic time; stage durations use perf_counter"
        ),
        "test_runs": result.testsRun,
        "passed": passed,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "actual_neural_calls": 0,
        "provider_writes": 0,
        "summary": summary,
        "rows": rows,
        "source_sha256": {
            str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [
                root / "prototype/imperium/pilot/voice_capture.py",
                root / "prototype/imperium/pilot/voice_analysis.py",
                root / "prototype/imperium/pilot/local_voice.py",
                root / "prototype/tests/test_pilot_voice_analysis.py",
                root / "prototype/tests/test_pilot_voice_interruption.py",
                root / "prototype/imperium/pilot/store.py",
                Path(__file__).resolve(),
            ]
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    ages = [
        r["age_ms_at_entry"]
        for r in rows
        if r["stage"] == "capture_offer" and r.get("age_ms_at_entry") is not None
    ]
    print(
        json.dumps(
            {
                "label": args.label,
                "passed": passed,
                "tests": result.testsRun,
                "summary": summary,
                "max_capture_age_ms": max(ages) if ages else None,
            }
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
