"""Measure actual direct saved briefing status reply text in a disposable fixture.

The existing signed SMS fixture constructs/approves a genuine local schedule
without touching a carrier or provider. Studio's shared voice session reads
it with no model. This is host timing only, not acoustic or live phone proof.
"""

import argparse
import json
import math
from pathlib import Path
import statistics
import time

from test_pilot_briefing_schedule_status import BriefingScheduleStatusTests


def summary(values):
    values = sorted(values)
    return {
        "n": len(values),
        "median_ms": statistics.median(values),
        "p95_nearest_rank_ms": values[math.ceil(0.95 * len(values)) - 1],
    }


def run(output, repeats):
    fixture = BriefingScheduleStatusTests()
    fixture.setUp()
    rows = []
    try:
        for state in ("none", "verified-active"):
            schedule = fixture.schedule() if state == "verified-active" else None
            # No model exists in the actual direct-read path.
            fixture.pilot.reasoner = None
            count = len(fixture.fixture.model.contexts)
            for repeat in range(repeats):
                start = time.perf_counter()
                generation, _, reply = fixture.voice()
                elapsed = (time.perf_counter() - start) * 1000
                status = reply["timing"]["work_status"]
                assert reply["timing"]["model_ms"] == 0
                assert fixture.session.acknowledge(generation, len(reply["text"]), complete=True)
                assert len(fixture.fixture.model.contexts) == count
                if schedule:
                    assert status["schedules"][0]["schedule_id"] == schedule and "8:30 AM" in reply["text"]
                else:
                    assert status["schedules"] == [] and "verified daily briefing" in reply["text"]
                rows.append(
                    {
                        "state": state,
                        "repeat": repeat,
                        "reply_text_ms": elapsed,
                        "model_calls": 0,
                        "reply": reply["text"],
                    }
                )
            # Restore the fixture solely to create the reviewed schedule.
            fixture.pilot.reasoner = fixture.fixture.model
        assert fixture.fixture.connector.calls == []
        with fixture.store.read_db() as db:
            assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='briefing'").fetchone()[0] == 0
        report = {
            "evidence": "Actual local shared voice session and durable approved synthetic schedule; no carrier, provider, model or human audio on status turns.",
            "rows": rows,
            "results": {
                state: summary([row["reply_text_ms"] for row in rows if row["state"] == state])
                for state in ("none", "verified-active")
            },
            "spend": 0,
        }
    finally:
        fixture.doCleanups()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, choices=range(1, 21), default=5)
    args = parser.parse_args()
    print(json.dumps(run(args.output, args.repeats)["results"], indent=2))


if __name__ == "__main__":
    main()
