"""Score manually annotated, constant-frame-rate, single-camera physical trials."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import median

def score(path, video, fps):
    if not math.isfinite(fps) or fps < 240:
        raise ValueError("Use a verified constant frame rate of at least 240 fps")
    with video.open("rb") as capture:
        digest = hashlib.file_digest(capture, "sha256").hexdigest()
    samples = list(csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()))
    if not samples or any(r["clip_sha256"] != digest for r in samples):
        raise ValueError("Every trial must identify the actual clip")
    seen, results = set(), {}
    for r in samples:
        group, trial = r["condition"].strip(), r["trial"].strip()
        if not group or not trial or (group, trial) in seen:
            raise ValueError("Missing or duplicate trial")
        seen.add((group, trial))
        times, misses = results.setdefault(group, ([], []))
        motion = int(r["first_motion_frame"])
        if motion < 1:
            raise ValueError("Keep a preceding stationary frame")
        if r["first_pixel_frame"] == "":
            misses.append(trial)
            continue
        pixel = int(r["first_pixel_frame"])
        if pixel < motion:
            raise ValueError("Pixel precedes motion; review synchronization")
        times.append((pixel - motion) * 1000 / fps)
    def summarize(times, misses):
        n = len(times)
        p95 = sorted(times)[math.ceil(.95*n)-1] if n else None
        return {"measured":n, "missed":len(misses), "missing_trials":misses,
                "median_ms":median(times) if n else None, "p95_ms":p95,
                "worst_ms":max(times, default=None),
                "frame_quantization_ms":1000/fps,
                "timing_screen_pass":n>=30 and not misses and p95+1000/fps<=85}
    return {"clip_sha256":digest, "annotations_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
            "fps":fps, "conditions":{k:summarize(*v) for k,v in results.items()}}
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations",type=Path)
    parser.add_argument("video",type=Path)
    parser.add_argument("--fps",type=float,required=True)
    args=parser.parse_args()
    print(json.dumps(score(args.annotations,args.video,args.fps),indent=2))
