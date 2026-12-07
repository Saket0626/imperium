"""Record optical features of a planar knob trial. No camera is opened on import."""
import argparse
import json
import math
import time
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import cv2 as cv
import numpy as np

CODES = {2:"thumb", 11:"index", 37:"reference"}
DICTIONARY = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)

def detector():
    config = cv.aruco.DetectorParameters()
    config.cornerRefinementMethod = cv.aruco.CORNER_REFINE_SUBPIX
    config.cornerRefinementWinSize = 2
    config.errorCorrectionRate = 0
    return cv.aruco.ArucoDetector(DICTIONARY, config)

def heading(x, y):
    return math.degrees(math.atan2(y, x))

def wrap(x):
    return (x+180) % 360 - 180

def get_features(image, decode, detections=None):
    found, ids, _ = detections if detections is not None else decode.detectMarkers(image)
    matched = {}
    reasons = {}
    codes = [] if ids is None else ids.ravel().tolist()
    counts = Counter(codes)
    for raw, code in zip(found,codes):
        role = CODES.get(code)
        if role is None:
            continue
        if counts[code] > 1:
            reasons[role] = "duplicate_id"
            continue
        c = raw.reshape(4,2).astype(float)
        edges = np.roll(c,-1,axis=0)-c
        lengths = np.linalg.norm(edges,axis=1)
        if min(lengths) < 18 or min(lengths)/max(lengths) < .70:
            reasons[role] = "small_or_foreshortened"
            continue
        # Canonical ArUco orientation, two opposite edges averaged (clockwise image axes).
        x,y = edges[0] - edges[2]
        matched[role] = {"id":code,"center_px":c.mean(axis=0).round(3).tolist(),
                         "heading_deg":round(heading(x,y),4),"corners_px":c.round(3).tolist(),
                         "edge_min_px":round(float(min(lengths)),3)}
    hand = {k:matched[k] for k in ("thumb","index") if k in matched}
    gesture = None
    if "thumb" in hand and "index" in hand:
        x,y = np.subtract(hand["index"]["center_px"],hand["thumb"]["center_px"])
        baseline = math.hypot(x,y)
        if baseline >= 20:
            gesture={"span_px":round(baseline,3),"angle_deg":round(heading(x,y),4)}
        else:
            reasons["gesture"]="short_lever"
    return {"hand":hand,"gesture":gesture,"reference":matched.get("reference"),"rejected":reasons}

def p95(samples):
    return round(float(np.percentile(samples,95)),4) if samples else None

def record(source, mode, out_path, max_frames=0, seconds=0, plane=False):
    if plane:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plane-reference"))
        from plane_angles import from_detections, PlaneSummary
        plane_summary = PlaneSummary()
    origin = time.monotonic_ns()
    counts, costs, residuals = Counter(), [], []
    reference_zero = None
    first_return = last_return = last_media = None
    opened = cv.VideoCapture(source)
    if not opened.isOpened():
        opened.release()
        raise RuntimeError("Could not open the requested input")
    decode = detector()
    try:
        # Exclusive creation prevents overwriting original trials. Save feature records only.
        with Path(out_path).open("x", encoding="utf-8") as stream:
            def emit(item):
                stream.write(json.dumps(item,separators=(",",":"),allow_nan=False)+"\n")
            fps_reported=opened.get(cv.CAP_PROP_FPS)
            emit({"kind":"header","schema":1,"mode":mode,"clock":"time.monotonic_ns",
                  "wall_start_utc":datetime.now(timezone.utc).isoformat(),"opencv":cv.__version__,
                  "backend":opened.getBackendName(),"codes":CODES,"fps_reported":fps_reported if fps_reported>0 and math.isfinite(fps_reported) else None,
                  "raw_video_saved":False,"exposure_time_available":False,
                  **({"desk_plane_reference":True} if plane else {})})
            stop="eof"
            try:
                while True:
                    if max_frames and counts["frames"] >= max_frames:
                        stop="frame_limit"; break
                    if seconds and (time.monotonic_ns()-origin)*1e-9 >= seconds:
                        stop="duration"; break
                    before = time.monotonic_ns()
                    ok,image = opened.read()
                    returned = time.monotonic_ns()
                    if not ok:
                        stop = "eof" if mode == "video" else "camera_read_failed"
                        break
                    media = opened.get(cv.CAP_PROP_POS_MSEC) if mode == "video" else None
                    # Some backends return zero repeatedly. Such a clock is unusable.
                    if media is not None and (not math.isfinite(media) or media<0 or (last_media is not None and media<=last_media)):
                        media=None
                    if media is not None:
                        last_media = media
                    detect_start = time.monotonic_ns()
                    observations = decode.detectMarkers(image)
                    features = get_features(image, decode, observations)
                    if plane:
                        desk = from_detections(observations[0], observations[1])
                        features["plane_reference"] = desk
                        plane_summary.observe(desk)
                    ready = time.monotonic_ns()
                    counts["frames"] += 1
                    for role in features["hand"]:
                        counts[role] += 1
                    if features["reference"] is not None:
                        counts["reference"] += 1
                    if features["gesture"] is not None:
                        counts["gesture"] += 1
                    if features["reference"] is not None and features["gesture"] is not None:
                        counts["both"] += 1
                        delta=wrap(features["gesture"]["angle_deg"]-features["reference"]["heading_deg"])
                        if reference_zero is None:
                            reference_zero=delta
                        residuals.append(abs(wrap(delta-reference_zero)))
                    costs.append((ready-detect_start)*1e-6)
                    first_return = returned if first_return is None else first_return
                    last_return=returned
                    emit({"kind":"frame","seq":counts["frames"],"frame_read_start_ns":before,
                          "host_return_ns":returned,"host_features_ready_ns":ready,"media_ms":media,
                          "width_px":image.shape[1],"height_px":image.shape[0],**features})
                    if counts["frames"]%30==0: stream.flush()
            except KeyboardInterrupt:
                stop="operator_stop"
            n=counts["frames"]
            fps = ((n-1)*1e9/(last_return-first_return)
                   if mode=="camera" and n>1 and last_return>first_return else None)
            summary={"kind":"end","reason":stop,"frames":n,
                     "coverage":{k:[counts[k],n] for k in ["thumb","index","reference","gesture","both"]},
                     "delivered_camera_fps":None if fps is None else round(fps,3),
                     "detection_ms_p95":p95(costs),"visible_paired_angle_residual_deg_p95":p95(residuals),
                     "paired_samples":len(residuals),"zero_offset_deg":reference_zero}
            if plane:
                summary["plane_reference"] = plane_summary.report()
            emit(summary)
            return summary
    finally:
        opened.release()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--camera",type=int,help="Explicitly open this camera index")
    source.add_argument("--video",type=Path,help="Replay an existing local clip")
    parser.add_argument("--out",type=Path,required=True,help="New JSONL observations file")
    parser.add_argument("--seconds",type=float,default=0)
    parser.add_argument("--max-frames",type=int,default=0)
    parser.add_argument("--plane",action="store_true",help="Also score angles against the four-symbol A5 desk sheet.")
    args=parser.parse_args()
    if args.max_frames<0 or not math.isfinite(args.seconds) or args.seconds<0:
        parser.error("Choose nonnegative limits")
    if args.out.exists():
        parser.error("Output exists; choose a new trial name")
    mode="video" if args.video else "camera"
    result=record(str(args.video) if args.video else args.camera,mode,args.out,args.max_frames,args.seconds,plane=args.plane)
    print(json.dumps(result,indent=2))
    return 0 if result["frames"] and result["reason"]!="camera_read_failed" else 1

if __name__=="__main__":
    raise SystemExit(main())
