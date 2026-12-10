"""Grade a single positive-discharge fault capture. Fixture and sensor admission are independent."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

COLUMNS = ["t_s", "terminal_V", "pack_mA", "path_mA", "run_V"]


def grade(path, digest, iu, vu, tu):
    if not all(math.isfinite(n) and n > 0 for n in (iu, vu, tu)):
        raise ValueError("Use measured positive expanded uncertainties (mA, V, s)")
    h = hashlib.sha256()
    def lines(raw):
        for line in raw:
            h.update(line)
            yield line.decode("utf-8-sig")
    with path.open("rb") as raw:
        reader = csv.DictReader(lines(raw))
        if reader.fieldnames != COLUMNS:
            raise ValueError("Expected " + ",".join(COLUMNS))
        rows = []
        for row in reader:
            if None in row:
                raise ValueError("Unexpected columns")
            values = tuple(float(row[k]) for k in COLUMNS)
            if not all(map(math.isfinite, values)):
                raise ValueError("Nonfinite sample")
            rows.append(values)
    if h.hexdigest() != digest.lower():
        raise ValueError("SHA-256 mismatch")
    if not rows or rows[0][0] > -10e-6 or rows[-1][0] < 70e-6:
        raise ValueError("Need 10 us pretrigger and 70 us after the physically witnessed fault edge at t=0")
    if rows[0][0] > -tu or rows[-1][0] < 60e-6+tu:
        raise ValueError("Insufficient capture for the guarded energy window")
    if any(not 0 < b[0]-a[0] <= 1.001e-9 for a, b in zip(rows, rows[1:])):
        raise ValueError("Time reversal, gap or sampling below 1 GS/s")
    if any(row[4]-vu < 2.0 for row in rows if row[0] < -tu):
        raise ValueError("Expected an armed, high RUN level before the fault")
    failed = []
    post = [row for row in rows if row[0] >= 0]
    if not any(row[3]-iu >= 25.5 and row[4]-vu >= 2.0 for row in post):
        failed.append("witnessed pickup before switch-off")
    peak = max(row[2] for row in rows)+iu
    if peak > 40:
        failed.append("40 mA input peak")
    # Last out-of-band sample prevents accepting a transient low or a re-enable.
    bad = [i for i, (_, _, pack, branch, run) in enumerate(post)
           if run+vu > .4 or abs(branch)+iu > .5 or abs(pack)+iu > 1]
    start = bad[-1]+1 if bad else 0
    isolated = post[start][0] if start < len(post) else None
    if isolated is None or post[-1][0]-isolated < 10e-6+tu or isolated+tu > 50e-6:
        failed.append("source isolation and 10 us hold")
    # Start at the sample preceding the earliest possible crossing given vertical uncertainty.
    trip = next((max(0, i-1) for i, row in enumerate(post) if row[3]+iu >= 30), None)
    latency = None
    if trip is not None and isolated is not None:
        latency = isolated-post[trip][0]+2*tu
        if latency > 1e-6:
            failed.append("30 mA crossing to measured source isolation")
    # Always report the complete, fixed qualification window including the shutoff tail.
    # Endpoint envelope plus measurement uncertainties. Intersample peaks need analog validation.
    energy = reverse = 0.0
    for a,b in zip(rows, rows[1:]):
        dt = min(b[0], 60e-6+tu)-max(a[0], -tu)
        if dt <= 0:
            continue
        vmax = max(abs(a[1]), abs(b[1]))+vu
        energy += vmax*max(0.0, max(a[2], b[2])+iu)*.001*dt
        reverse += vmax*max(0.0, -min(a[2], b[2])+iu)*.001*dt
    if energy > 10.08e-6:
        failed.append("gross forward terminal energy through 60 us")
    return dict(sha256=h.hexdigest(), samples=len(rows), guarded_peak_mA=peak,
                isolation_s=isolated, guarded_30mA_to_isolation_s=latency,
                guarded_forward_J=energy, guarded_reverse_J=reverse,
                uncertainty=dict(current_mA=iu, voltage_V=vu, timing_s=tu),
                failed=failed, scope="numeric screen of submitted event only")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv", type=Path)
    p.add_argument("sha256")
    p.add_argument("--u-mA", type=float, required=True)
    p.add_argument("--u-V", type=float, required=True)
    p.add_argument("--u-s", type=float, required=True)
    a = p.parse_args()
    try:
        out = grade(a.csv, a.sha256, a.u_mA, a.u_V, a.u_s)
    except (TypeError, ValueError, OSError) as e:
        p.exit(2, str(e)+"\n")
    print(json.dumps(out, indent=2, allow_nan=False))
    raise SystemExit(bool(out["failed"]))
