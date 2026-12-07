"""Held-out synthetic pixel tests for the static desk plane and independent knob tag."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import cv2 as cv
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent/"optical-bench"))
import record_optics as capture
from plane_angles import CENTERS, SQUARE, from_detections

# Fixed test conditions; no calibration parameter is learned from any trial.
CONDS = {
    "near_perpendicular": (4,0,0,0,0), "desk_oblique": (34,0,0,0,0),
    "desk_steep": (53,0,0,0,0), "mild_radial": (35,-.19,0,0,0),
    "severe_radial": (41,-.45,0,0,0), "movement_blur": (34,0,7,0,0),
    "one_anchor_hidden": (34,0,0,1,0), "two_anchors_hidden": (34,0,0,2,0),
    "knob_hidden": (34,0,0,3,0), "raised_parallel_15mm": (34,0,0,0,0),
    "knob_tilted_25deg": (34,0,0,0,25), "bent_sheet": (34,0,0,0,0)}
HEIGHT, WIDTH = 480, 640
PATTERNS = {code: cv.aruco.generateImageMarker(capture.DICTIONARY,code,96)
            for code in (*CENTERS,37,2,11)}
SOURCE = np.float32([[-.5,-.5],[95.5,-.5],[95.5,95.5],[-.5,95.5]])
SEEDS = [721, 1733, 3001, 4919, 6503]
DEGREES = np.linspace(-67,67,23)


def rotation(axis, degree):
    vec = np.zeros(3)
    vec[axis] = math.radians(degree)
    return cv.Rodrigues(vec)[0]


def paint(image, code, image_quad):
    quad = image_quad.astype(np.float32)
    lo = np.maximum(0, np.floor(quad.min(axis=0)-1).astype(int))
    hi = np.minimum([WIDTH, HEIGHT], np.ceil(quad.max(axis=0)+2).astype(int))
    if np.any(hi<=lo): return
    local = (quad-lo).astype(np.float32)
    # Supersample locally and average to a camera pixel.
    hom = cv.getPerspectiveTransform(SOURCE, local*2+.5)
    chip = cv.warpPerspective(PATTERNS[code],hom,tuple((2*(hi-lo)).tolist()),
                              flags=cv.INTER_NEAREST,borderValue=255)
    patch = cv.resize(chip, tuple((hi-lo).tolist()),interpolation=cv.INTER_AREA)
    roi = image[lo[1]:hi[1],lo[0]:hi[0]]
    np.minimum(roi,patch,out=roi)


class Fixture:
    def __init__(self, condition, seed):
        degree,k1,self.blur,self.hide,self.tilt = CONDS[condition]
        rand = np.random.default_rng(seed)
        self.rng = rand
        self.camera = rotation(2,rand.uniform(-10,10)) @ rotation(0,degree+rand.uniform(-3,3)) @ rotation(1,rand.uniform(-12,12))
        self.K = np.array([[rand.uniform(650,780),0,318.],[0,0.,237.],[0,0,1.]])
        self.K[1,1] = self.K[0,0]*rand.uniform(.995,1.005)
        self.offset = np.array([rand.uniform(-18,18),rand.uniform(-8,8),rand.uniform(355,408)])
        self.condition = condition
        self.distort = None
        if k1:
            grid=np.mgrid[:HEIGHT,:WIDTH][::-1].transpose(1,2,0).astype(np.float32)
            src=cv.undistortPoints(grid.reshape(-1,1,2),self.K,np.array([k1,.02,0,0,0]),P=self.K)
            self.distort=src.reshape(HEIGHT,WIDTH,2)

    def project(self, coords):
        cam = (coords-[107.5,146.,0]) @ self.camera.T+self.offset
        pixels = cam @ self.K.T
        return pixels[:,:2]/pixels[:,2,None]

    def frame(self, angle, i, baseline=False):
        background=np.full((HEIGHT,WIDTH),249,np.uint8)
        for j,(code,xy) in enumerate(CENTERS.items()):
            if not baseline and 6<=i<=15 and j<self.hide and self.hide in (1,2): continue
            world=np.column_stack((SQUARE*32+xy,np.zeros(4)))
            if self.condition=='bent_sheet' and code==4 and not baseline: world[:,2]-=13
            paint(background,code,self.project(world))
        phi=rotation(2,angle)
        local = np.column_stack((SQUARE*30, np.zeros(4))) @ phi.T @ rotation(1,self.tilt).T
        z=-15 if self.condition=='raised_parallel_15mm' else -1
        knob = local+[108.,129.,z]
        if self.hide!=3 or not (6<=i<=15) or baseline: paint(background,37,self.project(knob))
        for code,offset in ((2,-19),(11,19)):
            local=np.column_stack((SQUARE*15+[offset,0],np.zeros(4))) @ phi.T
            paint(background,code,self.project(local+[111.,181.,-3.]))
        if self.distort is not None:
            background=cv.remap(background,self.distort,None,cv.INTER_LINEAR,borderValue=249)
        if self.blur and not baseline:
            kernel=np.zeros((self.blur,self.blur),np.float32)
            kernel[self.blur//2]=1/self.blur
            background=cv.filter2D(background,-1,kernel)
        noise=self.rng.normal(0,2.,size=background.shape)
        return np.clip(background.astype(float)+noise,0,255).astype(np.uint8)


def take(image, detector):
    corners, ids, others = detector.detectMarkers(image)
    base = capture.get_features(image,detector,(corners,ids,others))
    refined = from_detections(corners,ids)
    raw = base["reference"]["heading_deg"] if base["reference"] else None
    return raw,refined


def summarize(rows):
    def errors(key):
        a=[r[key] for r in rows if r[key] is not None]
        return {"n":len(a),"p95_deg":round(float(np.percentile(a,95)),3) if a else None,
                "worst_deg":round(max(a),3) if a else None}
    common=[r for r in rows if r["raw"] is not None and r["rectified"] is not None]
    return {"offered":len(rows),"raw":errors("raw"),"rectified":errors("rectified"),
        "paired_n":len(common),"paired_raw_p95_deg":round(float(np.percentile([r["raw"] for r in common],95)),3) if common else None,
        "paired_rectified_p95_deg":round(float(np.percentile([r["rectified"] for r in common],95)),3) if common else None,
        "reference_rejections":dict(Counter(r["reason"] for r in rows if r["reason"]))}


def score():
    detector=capture.detector()
    allrows=[]
    for condition in CONDS:
        for seed in SEEDS:
            scene=Fixture(condition,seed)
            zero_raw,base=take(scene.frame(0.,-1,True),detector)
            zero_rect=base["reference_heading_deg"]
            for i,angle in enumerate(DEGREES):
                raw,rec=take(scene.frame(angle,i),detector)
                rect=rec["reference_heading_deg"]
                def deviation(value,zero):
                    return abs(capture.wrap(value-zero-angle)) if value is not None and zero is not None else None
                allrows.append({"scene":condition,"seed":seed,"angle":float(angle),"raw":deviation(raw,zero_raw),
                            "rectified":deviation(rect,zero_rect),"reason":rec["reason"] or
                            ("no_initial_zero" if zero_rect is None else None)})
    return {"synthetic":True,"camera_pixels":[WIDTH,HEIGHT],"poses":len(allrows),"angles_deg":DEGREES.tolist(),
            "seeds":SEEDS,"groups":{k:summarize([r for r in allrows if r["scene"]==k]) for k in CONDS},
            "all":summarize(allrows)},allrows


def print_art_check():
    # Identity of existing printable desk sheet; decode the rendered actual PDF where Poppler is available.
    pdf=ROOT/"desk-registration-letter.pdf"
    assert hashlib.sha256(pdf.read_bytes()).hexdigest()=="64065f86e1e49f1b5ff03e7887f508fa14887f3b5ef58d039b927fb0adb3bcca"
    if not shutil.which("pdftoppm"): return False
    with tempfile.TemporaryDirectory() as tmp:
        prefix=Path(tmp)/"page"
        subprocess.run(["pdftoppm","-gray","-singlefile","-r","120",str(pdf),str(prefix)],check=True)
        image=cv.imread(str(prefix.with_suffix(".pgm")),cv.IMREAD_GRAYSCALE)
        corners,ids,_=capture.detector().detectMarkers(image)
        found={}
        for code,raw in zip(ids.ravel(),corners):
            if int(code) in CENTERS:
                center=raw.reshape(4,2).mean(axis=0)*25.4/120
                found[int(code)]=float(np.linalg.norm(center-CENTERS[int(code)]))
        assert set(found)==set(CENTERS) and max(found.values())<.45
    return True


def normal_entry_test():
    with tempfile.TemporaryDirectory() as tmp:
        clip=Path(tmp)/"plane.avi"
        writer=cv.VideoWriter(str(clip),cv.VideoWriter_fourcc(*"MJPG"),30,(WIDTH,HEIGHT))
        if not writer.isOpened(): raise RuntimeError("OpenCV MJPG writer unavailable")
        f=Fixture("knob_hidden",SEEDS[0])
        for i,a in enumerate(DEGREES):
            writer.write(cv.cvtColor(f.frame(a,i),cv.COLOR_GRAY2BGR))
        writer.release()
        outputs=[]
        for enabled in (True,False):
            path=Path(tmp)/("plane.jsonl" if enabled else "base.jsonl")
            cmd=[sys.executable,str(ROOT.parent/"optical-bench"/"record_optics.py"),"--video",str(clip),"--out",str(path)]
            if enabled: cmd.append("--plane")
            subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL)
            outputs.append([json.loads(line) for line in path.read_text().splitlines()])
        on,off=outputs
        for a,b in zip(on[1:-1],off[1:-1],strict=True):
            for key in ("hand","gesture","reference","rejected"):assert a[key]==b[key]
            assert "plane_reference" in a and "plane_reference" not in b
        assert len(on)==len(off)==len(DEGREES)+2
        result=on[-1]["plane_reference"]
        assert result["reference_frames"]==len(DEGREES)-10
        assert "plane_reference" not in off[-1]
        return result


if __name__=="__main__":
    cv.setNumThreads(1)
    result,rows=score()
    result["cli_fixture"]=normal_entry_test()
    result["actual_print_pdf_checked"]=print_art_check()
    (ROOT/"results.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    (ROOT/"frames.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows),encoding="utf8")
    for k,x in result["groups"].items():
        print(k,x["paired_n"],x["paired_raw_p95_deg"],x["paired_rectified_p95_deg"],x["rectified"])
