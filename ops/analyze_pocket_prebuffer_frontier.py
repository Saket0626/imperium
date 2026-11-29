"""One-time startup delay oracle over archived Pocket frame-arrival metadata.

No PCM, browser, native process, model or network. This is an optimistic
hindsight bound for a constant-rate renderer, not a deployable predictor or
a claim about physical silence/hearing. Unknown future producer stalls are
precisely what a causal watermark cannot see.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from math import ceil, floor, isfinite
from pathlib import Path


RATE = 24000
QUANTUM = 128
PREROLL = 2880
MAX_SAMPLES = 480000
CAPS_MS = (0, 250, 500, 1000, 1500, 2000)


def quantized(ms: float) -> int:
    return ceil(ms * RATE / 1000 / QUANTUM) * QUANTUM


def ms(samples: int) -> float:
    return round(samples * 1000 / RATE, 3)


@dataclass(frozen=True)
class Trace:
    name: str
    source: str
    arrivals: tuple[tuple[int, int], ...]
    end: int
    actual_browser_underrun_ms: float | None = None

    @property
    def samples(self):
        return sum(count for _, count in self.arrivals)


def trace(name, source, frames, end_ms, actual=None):
    if (
        not isinstance(frames, list)
        or not frames
        or not isinstance(end_ms, (float, int))
        or not isfinite(end_ms)
    ):
        raise ValueError("invalid arrival metadata")
    previous = -1.0
    total = 0
    result = []
    for frame in frames:
        arrival, count = frame["ms"], frame["samples"]
        if (
            isinstance(arrival, bool)
            or not isinstance(arrival, (int, float))
            or not isfinite(arrival)
            or not 0 <= arrival < 60000
            or arrival < previous
            or type(count) is not int
            or not 1 <= count <= 2048
        ):
            raise ValueError("invalid frame")
        total += count
        previous = arrival
        result.append((quantized(arrival), count))
    if not (previous <= end_ms < 60000 and 0 < total <= MAX_SAMPLES):
        raise ValueError("invalid trace boundary")
    if actual is not None and (not isinstance(actual, (int, float)) or not isfinite(actual) or actual < 0):
        raise ValueError("invalid observed browser underrun")
    return Trace(name, source, tuple(result), quantized(end_ms), actual)


def default_start(item: Trace) -> int:
    count = 0
    for arrival, samples in item.arrivals:
        count += samples
        if count >= PREROLL:
            return arrival
    return item.end  # complete shorter clip is admitted by current renderer


def uninterrupted_start(item: Trace) -> int:
    # To play frame starting at source offset p without starvation, its first
    # sample must be available no later than start+p. Satisfy every constraint.
    required = 0
    offset = 0
    for arrival, samples in item.arrivals:
        required = max(required, arrival - offset)
        offset += samples
    return max(default_start(item), ceil(required / QUANTUM) * QUANTUM)


def replay(item: Trace, start: int, *, stop: int | None = None):
    if start < default_start(item) or start % QUANTUM:
        raise ValueError("invalid startup")
    cursor = start
    count = 0
    gaps = []
    first = None
    for arrival, samples in item.arrivals:
        when = max(cursor, arrival)
        if stop is not None and stop <= when:
            break
        if count and when > cursor:
            gaps.append(when - cursor)
        if first is None:
            first = when
        emitted = samples if stop is None else min(samples, stop - when)
        cursor = when + emitted
        count += emitted
        if emitted < samples:
            break
    # Physical silence inside encoded PCM is not measured. End marker can be
    # later than final PCM; that trailing transport wait is kept distinct.
    complete = count == item.samples and stop is None
    if complete:
        assert cursor - start == count + sum(gaps)
    return {
        "samples_rendered": count,
        "exact_count": complete,
        "completion_ack": complete,
        "first_sample_ms": ms(first) if first is not None else None,
        "last_sample_ms": ms(cursor) if first is not None else None,
        "gap_count": len(gaps),
        "total_interleaved_gap_ms": ms(sum(gaps)),
        "max_interleaved_gap_ms": ms(max(gaps, default=0)),
        "post_signal_through_end_underrun_ms": ms(sum(gaps) + max(0, item.end - cursor))
        if complete
        else None,
        "ack_ms": ms(max(item.end, ceil(cursor / QUANTUM) * QUANTUM)) if complete else None,
    }


def frontier(item):
    baseline_start = default_start(item)
    safe_start = uninterrupted_start(item)
    baseline = replay(item, baseline_start)
    options = []
    for cap in CAPS_MS:
        # Largest permitted quantum shift, but never wait beyond the known
        # perfect start. Since later starts cannot increase any individual
        # interleaved gap on fixed arrivals, this is the optimistic oracle.
        available = floor(cap * RATE / 1000 / QUANTUM) * QUANTUM
        start = min(safe_start, baseline_start + available)
        result = replay(item, start)
        assert result["exact_count"] and result["samples_rendered"] == item.samples
        assert result["total_interleaved_gap_ms"] <= baseline["total_interleaved_gap_ms"]
        assert result["max_interleaved_gap_ms"] <= baseline["max_interleaved_gap_ms"]
        options.append({"cap_ms": cap, "extra_startup_ms": ms(start - baseline_start), **result})
    uninterrupted = replay(item, safe_start)
    assert uninterrupted["total_interleaved_gap_ms"] == 0
    if safe_start > baseline_start:
        assert replay(item, safe_start - QUANTUM)["total_interleaved_gap_ms"] > 0
    # Stop inside the available source prefix and suppress all subsequent
    # arrivals/terminal data in this idealized replay. Actual production
    # worklet Stop/sample parity is independently covered by the earlier V8
    # fixture; this count-only study changes none of that code.
    stop = baseline_start + QUANTUM
    interrupted = replay(item, baseline_start, stop=stop)
    assert not interrupted["completion_ack"] and interrupted["samples_rendered"] <= QUANTUM
    return {
        "name": item.name,
        "source": item.source,
        "samples": item.samples,
        "zero_gap_extra_startup_ms": ms(safe_start - baseline_start),
        "baseline": baseline,
        "oracle": options,
        "actual_browser_underrun_ms": item.actual_browser_underrun_ms,
        "count_only_stop": {"samples": interrupted["samples_rendered"], "completion_ack": False},
    }


def traces(path):
    raw = path.read_bytes()
    report = json.loads(raw)
    if not report.get("complete") or not isinstance(report.get("rows"), list):
        raise ValueError("incomplete archived report")
    digest = sha256(raw).hexdigest()
    rows = []
    for row in report["rows"]:
        if row.get("complete") is not True:
            raise ValueError("incomplete accepted row")
        name = f"{path.parent.name}:{row['mode']}:{row['path']}:{row['literal']}:{row['round']}"
        if row["path"] == "direct":
            native = row["native"]
            item = trace(name, "direct", native["frames"], native["elapsed_ms"])
            assert item.samples == native["samples"]
        elif row["path"] == "browser":
            wires = row["browser_wires"]
            if len(wires) != 1 or not row["exact_played_receipt"]:
                raise ValueError("unmatched browser range")
            wire = wires[0]
            if wire["badSequence"] or not wire["closed"]:
                raise ValueError("incomplete browser wire")
            item = trace(
                name, "browser", wire["arrivals"], wire["end_ms"], row["event_metrics"]["stream_underrun_ms"]
            )
            assert item.samples == wire["samples"] == row["native"]["samples"]
        else:
            raise ValueError("unknown trace path")
        rows.append(item)
    return digest, rows


def study(inputs):
    sources = {}
    rows = []
    for path in inputs:
        digest, items = traces(path)
        sources[path.parent.name] = digest
        rows.extend(frontier(item) for item in items)
    slow_browser = [
        row
        for row in rows
        if row["source"] == "browser" and row["baseline"]["total_interleaved_gap_ms"] >= 1000
    ]
    gates = []
    for row in slow_browser:
        chosen = next(option for option in row["oracle"] if option["cap_ms"] == 1000)
        gates.append(
            {
                "name": row["name"],
                "oracle_1s_pass": chosen["max_interleaved_gap_ms"] <= 250
                and chosen["total_interleaved_gap_ms"] <= row["baseline"]["total_interleaved_gap_ms"] / 2,
            }
        )
    return {
        "evidence": "Optimistic count-only fixed-arrival oracle, no PCM/physical hearing. Not causal, not a runtime candidate.",
        "source_sha256": sources,
        "sample_rate": RATE,
        "quantum": QUANTUM,
        "default_preroll_samples": PREROLL,
        "startup_caps_ms": list(CAPS_MS),
        "predeclared_gate": "For every browser trace with >=1s baseline interleaved gap, <=1s added startup must halve total gap AND cap maximum gap at 250ms, even with hindsight.",
        "gates": gates,
        "oracle_feasible": bool(gates and all(row["oracle_1s_pass"] for row in gates)),
        "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = study(args.input)
    with args.output.open("x", encoding="utf8") as output:
        json.dump(result, output, indent=2)
    print(
        json.dumps(
            {
                "traces": len(result["rows"]),
                "gates": result["gates"],
                "oracle_feasible": result["oracle_feasible"],
            }
        )
    )
