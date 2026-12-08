"""Summarize workbench trial phases, grip transitions and user-marked moments."""

import argparse
from bisect import bisect_right
from collections import Counter
import json
from math import ceil, degrees, acos, hypot
from pathlib import Path
from statistics import median


PHASES = ["open and hold", "orbit and reverse", "two-hand zoom", "handoff and release", "free movement"]
CYCLE = [
    "open both hands",
    "pinch and hold",
    "turn left",
    "turn right",
    "add second pinch",
    "spread to zoom",
    "squeeze to shrink",
    "release one hand",
]


def timings(values):
    if not values:
        return "n/a"
    return f"{median(values):.0f}/{sorted(values)[ceil(0.95 * len(values)) - 1]:.0f} ms"


def holds(frame):
    return tuple(frame[i] for i in (13, 20))


def zoom_readings(frames):
    """Partition readings during a zoom prompt, without inferring the wearer's intent."""
    paired = both_seen = 0
    for frame in frames:
        if frame[5] == 3:
            both_seen += 1
            paired += holds(frame) == (1, 1)
    return paired, both_seen - paired, len(frames) - both_seen


def describe(frames, draws):
    if not frames:
        return "No tracker readings"
    grips = [holds(row) for row in frames]
    changes = sum(a != b for a, b in zip(grips, grips[1:]))
    counts = Counter(sum(bool(side) for side in grip) for grip in grips)
    zero = sum(row[4] == 0 for row in frames)
    rejected = sum(row[4] > row[5].bit_count() for row in frames)
    response = {}
    for draw in draws:
        response.setdefault(round(draw[2]), draw[1])
    delays = []
    for row in frames:
        match = response.get(round(row[1] - row[2]))
        if match is not None and match >= row[1]:
            delays.append(match - row[1])
    span = ""
    if draws:
        scales = [r[4] for r in draws]
        rotation = [
            degrees(
                2
                * acos(
                    min(
                        1,
                        abs(sum(x * y for x, y in zip(a[7:11], b[7:11])))
                        / (hypot(*a[7:11]) * hypot(*b[7:11])),
                    )
                )
            )
            for a, b in zip(draws, draws[1:])
        ]
        span = (
            f", scale {min(scales):.2f}–{max(scales):.2f}x, largest adjacent rotation "
            f"{max(rotation, default=0):.1f}°"
        )
    return (
        f"{len(frames)} readings, {zero} empty, {rejected} with rejected hands; "
        f"no/one/two grips {counts[0]}/{counts[1]}/{counts[2]}, {changes} changes; "
        f"frame age median/p95 {timings([r[2] for r in frames])}, "
        f"inference {timings([r[3] for r in frames])}, matched result-to-draw {timings(delays)} "
        f"(n={len(delays)}); {len(draws)} draws ({sum(r[3] for r in draws)} preview){span}"
    )


def review(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    frames = [r for r in rows if r[0] == 1]
    draws = [r for r in rows if r[0] == 2]
    phases = [r for r in rows if r[0] == 0 and r[2] >= 0]
    end = next((r for r in rows if r[0] == 4), None)
    cyclic = bool(rows and rows[0] in ([0, 0, -4], [0, 0, -6]))

    def phase_name(index):
        if cyclic:
            group, step = divmod(index, len(CYCLE))
            return f"Round {group + 1}, {CYCLE[step]}"
        return PHASES[index]

    print(
        "End reason:",
        ["timer", "finish button", "tab hidden", "camera stopped", "save backlog"][end[2]]
        if end
        else "still open",
    )
    print("Overall:", describe(frames, draws))
    zoom_frames = []
    for i, phase in enumerate(phases):
        if cyclic and phase[2] % len(CYCLE) == 0:
            following = next(
                (p[1] for p in phases[i + 1 :] if p[2] // len(CYCLE) > phase[2] // len(CYCLE)), float("inf")
            )
            print(
                f"Round {phase[2] // len(CYCLE) + 1} overall:",
                describe(
                    [r for r in frames if phase[1] <= r[1] < following],
                    [r for r in draws if phase[1] <= r[1] < following],
                ),
            )
        limit = phases[i + 1][1] if i + 1 < len(phases) else float("inf")
        readings = [r for r in frames if phase[1] <= r[1] < limit]
        if (cyclic and phase[2] % len(CYCLE) in (5, 6)) or (not cyclic and phase[2] == 2):
            zoom_frames.extend(readings)
        print(
            phase_name(phase[2]),
            describe(
                readings,
                [r for r in draws if phase[1] <= r[1] < limit],
            ),
        )
    if zoom_frames:
        paired, unpaired, missing = zoom_readings(zoom_frames)
        print(
            f"During zoom prompts ({len(zoom_frames)} readings): {paired} both hands tracked and index-pinched, "
            f"{unpaired} both tracked without two index pinches, {missing} with fewer than two hands tracked."
        )
    for marker in [r for r in rows if r[0] == 3]:
        at = marker[1]
        if at < 0:
            names = CYCLE if cyclic else PHASES
            if type(at) is int and -len(names) <= at <= -1:
                print("Flagged after the trial:", names[-1 - at])
            continue
        idx = bisect_right([p[1] for p in phases], at) - 1
        print(
            f"Marked {at / 1000:.2f}s ({phase_name(phases[idx][2]) if idx >= 0 else 'startup'}), preceding two seconds:",
            describe(
                [r for r in frames if at - 2000 <= r[1] <= at], [r for r in draws if at - 2000 <= r[1] <= at]
            ),
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("path", type=Path)
    review(cli.parse_args().path)
