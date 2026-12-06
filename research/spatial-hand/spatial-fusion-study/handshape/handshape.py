"""Geometry check on the publicly distributed SHREC hand poses. Python 3, stdlib only."""
from hashlib import sha256
from math import cos, dist, radians, sin
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from urllib.request import urlopen
import json

ROOT = Path(__file__).resolve().parent
REVISION = "a7433bf9c64fe211dfd8ca44f7bd3d159a246ebd"
URL = f"https://raw.githubusercontent.com/geomstats/geomstats/{REVISION}/geomstats/datasets/data/hands/"
# The paper's tracked joint sequence is wrist, palm, then four joints per digit.
FINGERS = {"index": 6, "middle": 10, "ring": 14, "little": 18}
def norm(v):
    return sum(x*x for x in v)**0.5

def q(values, fraction):
    values = sorted(values)
    x = (len(values)-1)*fraction
    i = int(x)
    return values[i]+(x-i)*(values[min(i+1,len(values)-1)]-values[i])

def summary(values):
    return {k: round(x, 5) for k,x in (("median", median(values)), ("p05", q(values,.05)), ("p95", q(values,.95)))}

def fetch(name, target):
    with urlopen(URL+name, timeout=30) as stream:
        data = stream.read()
    (target/name).write_bytes(data)
    return data.decode().splitlines(), sha256(data).hexdigest()

def run(target):
    rows, hand_hash = fetch("hands.txt", target)
    labels, label_hash = fetch("labels.txt", target)
    assert len(rows) == len(labels) and all(l in ("0","1") for l in labels)
    straight = {digit: [] for digit in FINGERS}
    ambiguous = {digit: [] for digit in FINGERS}
    for row in rows:
        vals = [float(x) for x in row.split()]
        assert len(vals) == 66
        joints = [vals[i:i+3] for i in range(0,66,3)]
        # Normalize against each recorded palm, avoiding assumptions about source spatial units.
        breadth = dist(joints[6], joints[18])
        assert breadth > 0
        for digit, base in FINGERS.items():
            mcp, pip, dip, tip = joints[base:base+4]
            axis = [b-a for a,b in zip(mcp,pip)]
            reach = dist(mcp,pip)+dist(pip,dip)+dist(dip,tip)
            extended = [a+v*reach/norm(axis) for a,v in zip(mcp,axis)]
            straight[digit].append(dist(extended,tip)/breadth)
            # Two allowable configurations: change DIP joint 25 degrees in its flexion plane,
            # with the same proximal sensor signal and other fingers fixed in both worlds.
            ambiguous[digit].append(2*dist(dip,tip)*sin(radians(25)/2)/breadth)
    return {
        "implementation": "Final distal bone is treated as perpendicular to a local hinge axis. Controlled 25-degree alternative, not motion observed in the recording.",
        "source_commit": REVISION, "hands_sha256":hand_hash,"labels_sha256":label_hash,
        "raw_pose_count":len(rows),"label_counts":{name:labels.count(lab) for lab,name in (("0","Grab"),("1","Expand"))},
        "unit":"fraction of index-to-little MCP distance in that pose",
        "observed_error_predicting_tip_by_extending_perfectly_known_proximal_axis":{d:summary(v) for d,v in straight.items()},
        "tip_separation_with_unseen_25_degree_DIP_change":{d:summary(v) for d,v in ambiguous.items()},
        "minimax_error_floor_for_these_two_configs_half_separation":{d:summary([x/2 for x in v]) for d,v in ambiguous.items()}
    }

if __name__=="__main__":
    with TemporaryDirectory() as tmp:
        results = run(Path(tmp))
    path = ROOT/"results.json"
    path.write_text(json.dumps(results,indent=2)+"\n", encoding="utf-8")
    print(json.dumps(results,indent=2))
