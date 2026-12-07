"""Desk-referenced planar angles from a single set of detected ArUco corners."""
import math
import cv2 as cv
import numpy as np

# Registered desk sheet, ArUco 4x4_50. X right, Y down, in millimetres.
CENTERS = {4: (38., 68.), 17: (177., 68.), 36: (38., 224.), 43: (177., 224.)}
SQUARE = np.array([[-.5, -.5], [.5, -.5], [.5, .5], [-.5, .5]])
REFERENCE = 37


def mapped(H, points):
    points = np.asarray(points, np.float64).reshape(-1, 1, 2)
    return cv.perspectiveTransform(points, H).reshape(-1, 2)


def append_plane_points(groups):
    world, image = [], []
    accepted = []
    for code, center in CENTERS.items():
        quads = groups.get(code, [])
        if len(quads) > 1:
            return [], [], [], "duplicate_anchor"
        if quads:
            lengths = np.linalg.norm(np.roll(quads[0], -1, axis=0)-quads[0], axis=1)
            if min(lengths) >= 18 and max(lengths)/min(lengths) < 3:
                accepted.append(code)
                world.extend(SQUARE*32. + center)
                image.extend(quads[0])
    return world, image, accepted, None


def from_detections(corners, ids):
    groups = {}
    for code, raw in zip(np.asarray(ids).ravel() if ids is not None else [], corners):
        groups.setdefault(int(code), []).append(np.asarray(raw).reshape(4, 2))
    world, image, accepted, reason = append_plane_points(groups)
    result = {"reference_heading_deg": None, "gesture_heading_deg": None, "anchors": accepted,
              "reason": None, "reprojection_max_px": None, "reference_square_residual": None}
    if reason or len(accepted) < 3:
        result["reason"] = reason or "insufficient_anchors"
        return result
    world = np.asarray(world, np.float64)
    image = np.asarray(image, np.float64)
    H, _ = cv.findHomography(world, image, 0)
    if H is None or not np.isfinite(H).all() or abs(np.linalg.det(H)) < 1e-10:
        result["reason"] = "degenerate_map"
        return result
    rim = mapped(H, [CENTERS[k] for k in (4,17,43,36)]).astype(np.float32)
    residual = np.linalg.norm(mapped(H, world)-image, axis=1)
    result["reprojection_max_px"] = round(float(max(residual)),4)
    if (not cv.isContourConvex(rim) or cv.contourArea(rim, oriented=True)<4000 or
            max(residual)>3 or math.sqrt(np.mean(residual**2))>1.6):
        result["reason"] = "inconsistent_or_edge_on"
        return result
    inverse = np.linalg.inv(H)
    def quad(code):
        if len(groups.get(code, []))!=1:
            return None
        pixels = groups[code][0]
        if min(np.linalg.norm(np.roll(pixels,-1,axis=0)-pixels,axis=1)) < 14:
            return None
        return mapped(inverse, pixels)
    knob = quad(REFERENCE)
    if knob is None:
        result["reason"] = "knob_lost_or_duplicated"
    else:
        center = knob.mean(axis=0)
        if not 38<=center[0]<=177 or not 68<=center[1]<=224:
            result["reason"] = "knob_outside_workspace"
        else:
            canonical = SQUARE[:,0]+1j*SQUARE[:,1]
            observed = (knob[:,0]-center[0])+1j*(knob[:,1]-center[1])
            fit = np.vdot(canonical, observed) / np.vdot(canonical,canonical)
            rms = np.sqrt(np.mean(abs(observed-fit*canonical)**2))/max(abs(fit),1e-12)
            result["reference_square_residual"] = round(float(rms),5)
            # A size-known marker also guards severe parallax from a raised or tilted face.
            if not 26.5<=abs(fit)<=34 or rms>.045:
                result["reason"] = "knob_size_or_shape_disagrees"
            else:
                result["reference_heading_deg"] = round(float(np.degrees(np.angle(fit))),4)
    thumb, index = quad(2), quad(11)
    if thumb is not None and index is not None:
        # Map both centres to intersections of their sight rays with the desk. Unequal
        # marker heights or a tilted pinch plane bias this quantity.
        vector = index.mean(axis=0)-thumb.mean(axis=0)
        if np.linalg.norm(vector) >= 15:
            result["gesture_heading_deg"] = round(math.degrees(math.atan2(vector[1],vector[0])),4)
    return result


class PlaneSummary:
    """Report coverage and co-visible relative motion, using the knob only for scoring."""
    def __init__(self):
        self.frames = self.reference_frames = self.paired = 0
        self.zero = None
        self.mismatches = []
        self.reasons = {}

    def observe(self, plane):
        self.frames += 1
        a, b = plane["reference_heading_deg"], plane["gesture_heading_deg"]
        if plane["reason"]:
            reason = plane["reason"]
            self.reasons[reason] = self.reasons.get(reason, 0) + 1
        if a is not None:
            self.reference_frames += 1
        if a is None or b is None:
            self.zero = None
            return
        self.paired += 1
        if self.zero is None:
            self.zero = b-a
        else:
            self.mismatches.append(abs((b-a-self.zero+180)%360-180))

    def report(self):
        return {"frames": self.frames, "reference_frames": self.reference_frames,
                "paired_frames": self.paired, "after_zero_samples": len(self.mismatches),
                "reference_rejections": self.reasons,
                "paired_motion_disagreement_deg_p95": round(float(np.percentile(self.mismatches,95)),4)
                if self.mismatches else None}
