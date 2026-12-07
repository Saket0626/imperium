"""Render the delivered PDF; verify glyphs, card margins and size using the actual bench detector."""
import argparse
import json
from pathlib import Path
import sys
import subprocess
import tempfile

import cv2 as cv
import numpy as np
import pymupdf as pdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "optical-bench"))
from record_optics import detector, get_features
from check_view import inspect

TAGS = [(2, "thumb", 38, 12, 16), (11, "index", 100, 12, 16), (37, "reference", 165, 30, 40)]


def run(pdf_path, preview=None):
    with pdf.open(str(pdf_path)) as doc:
        assert len(doc) == 1
        assert tuple(doc[0].rect) == (0., 0., 612., 792.)
        page_text = doc[0].get_text()
        assert all(label in page_text for label in ["ID 2", "ID 11", "ID 37", "50 mm", "100%"])
        for b in doc[0].get_text("blocks"):
            assert b[0] >= 10 and b[1] >= 10 and b[2] <= 602 and b[3] <= 782, "Clipped text"

    summary = {"page_inches":[8.5, 11], "dictionary":"DICT_4X4_50", "raster_engine":"Poppler pdftoppm", "dpi_checks":[]}
    decode = detector()
    with tempfile.TemporaryDirectory() as tmp:
        for dpi in (100, 150, 300):
            prefix = Path(tmp) / f"sheet-{dpi}"
            subprocess.run(["pdftoppm","-r",str(dpi),"-singlefile","-png",str(pdf_path),str(prefix)],check=True)
            gray = cv.imread(str(prefix.with_suffix(".png")), cv.IMREAD_GRAYSCALE)
            mm = dpi/25.4
            rect = lambda lo,hi: slice(int(np.ceil(lo*mm)), int(np.floor(hi*mm)))
            frame = cv.cvtColor(gray, cv.COLOR_GRAY2BGR)
            features = get_features(frame, decode)
            assert features["rejected"] == {} and features["gesture"] is not None
            row = {"dpi":dpi, "ids":{}, "black_edges_mm":{}, "preserved_margins":True}
            for code, role, x, black, outer in TAGS:
                tag = features["reference"] if role == "reference" else features["hand"][role]
                assert tag["id"] == code and abs(tag["heading_deg"]) < 1.2
                region=gray[rect(135-outer/2,135+outer/2), rect(x-outer/2,x+outer/2)]
                ys,xs = np.nonzero(region<80)
                dims = [(xs.max()-xs.min()+1)/mm, (ys.max()-ys.min()+1)/mm]
                assert max(abs(v-black) for v in dims) <= .45, (dpi,code,dims)
                outer_half=outer/2-.45
                quiet=gray[rect(135-outer_half,135+outer_half),rect(x-outer_half,x+outer_half)].copy()
                pad=int((outer_half-(black/2+.45))*mm)
                assert pad>0 and min(quiet[:pad].min(),quiet[-pad:].min(),quiet[:,:pad].min(),quiet[:,-pad:].min())>=250
                row["ids"][role]=code
                row["black_edges_mm"][role]=[round(float(v),3) for v in dims]
            bar = gray[round(70*mm),rect(140,199)]
            dark = np.flatnonzero(bar<80)
            assert dark.size>0 and np.all(np.diff(dark)==1)
            width = len(dark)/mm
            assert abs(width-50)<.45
            row["check_bar_mm"]=round(width,3)
            summary["dpi_checks"].append(row)
            if dpi==100 and preview:
                cv.imwrite(str(preview),gray)
            if dpi==300:
                cut_test=[]
                for black_px in (22,30):
                    # Simulate cut cards against plain stock in the actual 640x360 bench view.
                    canvas=np.full((360,640),184,np.uint8)
                    for (_,role,x,black,outer), dest_x in zip(TAGS,(160,270,400)):
                        src=gray[rect(135-outer/2,135+outer/2),rect(x-outer/2,x+outer/2)]
                        side=round(black_px*outer/12)
                        resized=cv.resize(src,(side,side),interpolation=cv.INTER_AREA)
                        canvas[140-side//2:140-side//2+side,dest_x-side//2:dest_x-side//2+side]=resized
                    f=get_features(cv.cvtColor(canvas, cv.COLOR_GRAY2BGR),decode)
                    assert set(f["hand"])=={"thumb","index"} and f["reference"]["id"]==37 and f["gesture"]
                    original=cv.cvtColor(canvas,cv.COLOR_GRAY2BGR)
                    shifted=cv.warpAffine(original,np.float32([[1,0,105],[0,1,40]]),(640,360),borderValue=(184,184,184))
                    assert not inspect(original,decode)[1]["pinch_midpoint_in_default_aim_region"]
                    shifted_features,aligned=inspect(shifted,decode)
                    assert all(aligned.values()), (black_px,aligned,shifted_features)
                    cut_test.append({"finger_black_px_approx":black_px,"seen_ids":[2,11,37],
                                     "off_center_and_on_target_framing_verified":True})
                summary["cut_card_checks"]=cut_test
    return summary


if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("--preview",type=Path,help="Optional PNG of the actual PDF at 100 dpi")
    opts=args.parse_args()
    result=run(HERE/"thumb-index-knob-letter.pdf",opts.preview)
    (HERE/"sheet-check.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
