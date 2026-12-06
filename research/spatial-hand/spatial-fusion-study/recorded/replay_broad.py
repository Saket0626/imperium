"""Replay real BROAD gyro and optical rigid-body orientation, with emulated sensor delivery."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import urllib.request

import numpy as np
from scipy.io import loadmat
from scipy.spatial.transform import Rotation

COMMIT = "7e2f8189bb4a3ac91eae32c69b6bc87f08a6e2ad"
FILES = [
    "01_undisturbed_slow_rotation_A", "04_undisturbed_slow_rotation_with_breaks_A",
    "06_undisturbed_fast_rotation_A", "08_undisturbed_fast_rotation_with_breaks_A",
    "19_undisturbed_slow_combined_240s", "21_undisturbed_fast_combined",
]
CACHE = Path(tempfile.gettempdir()) / "vance_broad_7e2f8189"
METHODS = ["camera_hold", "camera_velocity", "gyro_fusion", "gyro_trapezoid"]
DURATIONS = np.array([0.10, 0.30, 1.0])


def prod(a, b):
    w = a[..., :1] * b[..., :1] - np.sum(a[..., 1:] * b[..., 1:], axis=-1, keepdims=True)
    v = a[..., :1] * b[..., 1:] + b[..., :1] * a[..., 1:] + np.cross(a[..., 1:], b[..., 1:])
    return np.concatenate((w, v), axis=-1)


def inv(q):
    return q * [1, -1, -1, -1]


def increment(rotvec):
    r = Rotation.from_rotvec(rotvec)
    return np.roll(r.as_quat(), 1, axis=-1)


def logq(q):
    return Rotation.from_quat(np.roll(q, -1, axis=-1)).as_rotvec()


def error(a, b):
    return np.rad2deg(2 * np.arccos(np.clip(np.abs(np.sum(a*b, axis=1)), 0, 1)))


def cumulative(w, times):
    inc = increment(w[:-1] * np.diff(times)[:, None])
    # Hamilton product in the body frame, component form to keep the loop inexpensive.
    out = np.empty((len(times), 4))
    out[0] = [1, 0, 0, 0]
    for i, (p, x, y, z) in enumerate(inc):
        s, a, b, c = out[i]
        out[i+1] = [s*p-a*x-b*y-c*z, s*x+a*p+b*z-c*y, s*y-a*z+b*p+c*x, s*z+a*y-b*x+c*p]
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def gap(t):
    # Deterministic schedule independent of recorded motion. 0.10, 0.30 and 1.00 s
    # blackouts repeat every 12 s. Exposure clock, same schedule for every method.
    cycle = np.floor(t / 4.0).astype(int)
    elapsed = t - (4*cycle + 1.0)
    dur = DURATIONS[cycle % len(DURATIONS)]
    return (elapsed >= 0) & (elapsed < dur), elapsed, dur


def prepare(d, camera_hz, optical_latency, radio_latency, stressed, gyro_hz=52):
    truth = d["opt_quat"].astype(float)
    truth /= np.linalg.norm(truth, axis=1, keepdims=True)
    hz = float(d["sampling_rate"])
    ts = np.arange(len(truth))/hz
    valid = np.isfinite(truth).all(axis=1)
    gy = d["imu_gyr"]
    gidx = np.unique(np.floor(np.arange(0, ts[-1], 1/gyro_hz) * hz).astype(int))
    gt = ts[gidx]
    zero = np.median(gy[ts < 2], axis=0)
    omega = gy[gidx] - zero
    # A separate stress condition, not a claim about actual VANCE hardware.
    if stressed:
        omega = Rotation.from_rotvec(np.deg2rad([5., 0, 0])).apply(omega)
        omega += np.deg2rad([0., 0., 1.])
    integrated = cumulative(omega, gt)
    integrated_mid = cumulative((omega + np.concatenate((omega[1:], omega[-1:]))) * .5, gt)

    def gyro_at(query, last):
        return prod(integrated[last], increment(omega[last] * (query-gt[last])[:, None]))

    cidx = np.unique(np.floor(np.arange(0, ts[-1], 1/camera_hz) * hz).astype(int))
    blackout, _, _ = gap(ts[cidx])
    anchors = cidx[valid[cidx] & ~blackout]
    ct = ts[anchors]
    cq = truth[anchors].copy()
    if stressed:
        rng = np.random.default_rng(48315)
        cq = prod(cq, increment(np.deg2rad(rng.normal(0, 0.5, size=(len(cq), 3)))))
    latest = np.maximum(0, np.searchsorted(ct+optical_latency, ts, side="right")-1)
    last = np.maximum(0, np.searchsorted(gt+radio_latency, ts, side="right")-1)
    age = ts - ct[latest]
    camera = cq[latest]
    prev = np.maximum(0, latest-1)
    olddt = ct[latest]-ct[prev]
    deriv = logq(prod(inv(cq[prev]), camera)) / np.maximum(olddt[:, None], 0.001)
    deriv[(olddt > 0.105) | (olddt == 0)] = 0
    extrap = prod(camera, increment(deriv * np.minimum(np.maximum(age, 0), .120)[:, None]))
    # Only the latest gyro that has arrived may contribute, even if a camera
    # exposure has a shorter delivery delay than the radio. Historical pose at
    # exposure is reconstructed from past gyro data; replay through the present.
    at_anchor = np.minimum(last, np.maximum(0, np.searchsorted(gt, ct[latest], side="right")-1))
    fused = prod(camera, prod(inv(gyro_at(ct[latest], at_anchor)), gyro_at(ts, last)))
    # Trapezoidal preintegration only uses both readings once the later reading
    # has arrived. Reconstruct the partial historical interval at camera exposure
    # using both ends if available; always extrapolate forward from the last
    # received gyro sample with its current rate. No future packet enters either.
    dt_anchor = ct[latest]-gt[at_anchor]
    after = np.minimum(at_anchor+1, last)
    step = gt[after]-gt[at_anchor]
    slope = (omega[after]-omega[at_anchor])/np.maximum(step[:,None],1e-12)
    rot_anchor = omega[at_anchor]*dt_anchor[:,None] + .5*slope*dt_anchor[:,None]**2
    mid_anchor = prod(integrated_mid[at_anchor], increment(rot_anchor))
    mid_now = prod(integrated_mid[last], increment(omega[last]*(ts-gt[last])[:,None]))
    mid = prod(camera, prod(inv(mid_anchor), mid_now))
    score = valid & d["movement"].astype(bool) & (ts > 2) & (age >= 0)
    score[cidx] = False  # score withheld optical timestamps only
    blocked, elapsed, dur = gap(ts - optical_latency)
    # Scoring truth only: velocity change of the physical gyro across 100 ms
    # identifies reversals/starts/stops/rapid changes; it never chooses anchors.
    offset = round(0.100*hz)
    speed_change = np.linalg.norm(gy - np.roll(gy, offset, axis=0), axis=1)
    speed = np.rad2deg(np.linalg.norm(gy, axis=1))
    older_speed = np.roll(speed, offset)
    groups = {"visible": ~blocked & (age < optical_latency + .04),
              "visible_fast_velocity_change": ~blocked & (age < optical_latency + .04)
                                             & (speed_change > np.deg2rad(90))}
    groups["visible_turn_start"] = groups["visible"] & (older_speed < 20) & (speed > 80)
    groups["visible_turn_stop"] = groups["visible"] & (older_speed > 80) & (speed < 20)
    for dur_s in DURATIONS:
        groups[f"gap_{round(dur_s*1000)}ms_last30ms"] = blocked & (dur == dur_s) & (elapsed >= dur_s-.03)
    errors = np.column_stack([error(x, truth) for x in [camera, extrap, fused, mid]])
    return {k: errors[score & mask] for k, mask in groups.items()}, {
        "seconds_movement": round(d["movement"].sum()/hz, 2),
        "optical_nonfinite_samples_all": int((~valid).sum()),
        "initial_gyro_bias_rad_s": zero.tolist(),
        "max_initial_gyro_speed_deg_s": round(float(np.rad2deg(np.max(np.linalg.norm(gy[ts<2],axis=1)))),2),
    }


def summarize(x):
    return {"n": len(x), **{k: {"p50_deg": round(float(np.median(x[:,i])),3),
                                  "p95_deg": round(float(np.quantile(x[:,i],.95)),3)}
                            for i,k in enumerate(METHODS)}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("recorded_results.json"))
    args = parser.parse_args()
    args.cache.mkdir(exist_ok=True, parents=True)
    out = {"repository":"https://github.com/dlaidig/broad", "commit":COMMIT, "sha256":{}, "trials":{}, "cases":{}}
    cases = {"30Hz_nominal": (30,.025,.010,False),
             "30Hz_stress": (30,.025,.025,True),
             "104Hz_gyro": (30,.025,.010,False,104),
             "60Hz_camera": (60,.025,.010,False)}
    pools = {c:{} for c in cases}
    for name in FILES:
        f = args.cache/(name+".mat")
        if not f.exists():
            urllib.request.urlretrieve(f"https://raw.githubusercontent.com/dlaidig/broad/{COMMIT}/data_mat/{name}.mat", f)
        out["sha256"][name] = hashlib.sha256(f.read_bytes()).hexdigest()
        d = loadmat(f,squeeze_me=True)
        for label, params in cases.items():
            groups, meta = prepare(d, *params)
            out["trials"][name] = meta
            case = out["cases"].setdefault(label, {"per_trial":{}})
            case["per_trial"][name] = {k:summarize(v) for k,v in groups.items() if len(v)}
            for k, values in groups.items():
                pools[label].setdefault(k, []).append(values)
    for label, groups in pools.items():
        out["cases"][label]["pooled"] = {k:summarize(np.concatenate(v)) for k,v in groups.items()}
    args.output.write_text(json.dumps(out, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({c:r["pooled"] for c,r in out["cases"].items()}, indent=2))


if __name__ == "__main__":
    main()
