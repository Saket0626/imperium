"""Grade calibrated exported samples. Result is limited to the supplied capture window."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


def grade(path, expected, mode, current_u, voltage_u):
    verifier = hashlib.sha256()
    def verified_lines(stream):
        for line in stream:
            verifier.update(line)
            yield line.decode("utf-8-sig")
    if mode not in ("peak", "normal", "asserted"):
        raise ValueError("Unknown capture mode")
    if not all(math.isfinite(v) and v > 0 for v in (current_u, voltage_u)):
        raise ValueError("Supply positive expanded uncertainties")
    cols = ["time_s", "pack_mA", "vin_V", "vpre_V", "vload_V", "enable_V"]
    low, high = dict.fromkeys(cols[1:], math.inf), dict.fromkeys(cols[1:], -math.inf)
    prev = first = None
    max_gap = 0.0
    count = 0
    u1_low_failed = False
    with path.open("rb") as f:
        rows = csv.DictReader(verified_lines(f))
        if rows.fieldnames != cols:
            raise ValueError(f"Required calibrated columns: {cols}")
        for row in rows:
            if None in row:
                raise ValueError("Unexpected columns")
            t, *values = [float(row[c]) for c in cols]
            if not all(math.isfinite(n) for n in (t, *values)):
                raise ValueError("Non-finite reading")
            if prev is None:
                first = t
            else:
                if t <= prev:
                    raise ValueError("Non-increasing time")
                max_gap = max(max_gap, t - prev)
            prev = t
            for key, val in zip(cols[1:], values):
                low[key] = min(low[key], val)
                high[key] = max(high[key], val)
            if mode == "asserted" and values[1] + voltage_u >= 1.6:
                u1_low_failed |= values[4] + voltage_u > 0.30
            count += 1
    digest = verifier.hexdigest()
    if digest != expected.lower():
        raise ValueError("Capture digest mismatch")
    if mode == "peak" and (count < 100001 or prev-first < 99.999e-6 or max_gap > 1.001e-9):
        raise ValueError("Fast peak window needs 100 µs at 1 GS/s or faster")
    if count < 1000 or max_gap > 1.001e-8:
        raise ValueError("Need at least 1000 samples, each gap at most 10 ns plus clock rounding")
    failed = []
    if high["pack_mA"] + current_u > 40:
        failed.append("pack peak")
    if mode == "normal":
        if low["vin_V"] - voltage_u < 2.80:
            failed.append("accuracy headroom")
        if low["vpre_V"] - voltage_u < 2.46 or high["vpre_V"] + voltage_u > 2.54:
            failed.append("regulated DC voltage")
        if low["vload_V"] - voltage_u < 2.44 or high["vload_V"] + voltage_u > 2.56:
            failed.append("load voltage")
    if mode == "asserted" and high["enable_V"] + voltage_u > 0.35:
        failed.append("shutdown logic low")
    if u1_low_failed:
        failed.append("regulator enable low")
    return {"scope": "numerical screen of supplied samples only", "mode": mode,
            "sha256": digest, "samples": count, "duration_s": prev-first,
            "maximum_gap_s": max_gap, "minimum": low, "maximum": high,
            "expanded_current_uncertainty_mA": current_u, "expanded_voltage_uncertainty_V": voltage_u,
            "failed_limits": failed}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture", type=Path)
    p.add_argument("sha256")
    p.add_argument("mode", choices=("peak", "normal", "asserted"))
    p.add_argument("--current-u-mA", type=float, required=True)
    p.add_argument("--voltage-u-V", type=float, required=True)
    a = p.parse_args()
    try:
        result = grade(a.capture, a.sha256, a.mode, a.current_u_mA, a.voltage_u_V)
    except (OSError, ValueError, TypeError) as error:
        p.exit(2, f"Invalid capture: {error}\n")
    print(json.dumps(result, indent=2, allow_nan=False))
    raise SystemExit(bool(result["failed_limits"]))
