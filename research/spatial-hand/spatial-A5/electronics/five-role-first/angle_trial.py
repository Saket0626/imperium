"""Measure one-axis travel between two physical stops using the real verified board."""
import argparse
import json
import statistics
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from finger_radio import ROLES


def score(rows, reference, axis):
    keys=set()
    values={"start":[], "end":[]}
    bad=0
    for phase, snap, role in rows:
        d=snap.get("roles",{}).get(role,{})
        v=d.get("integratedDeg")
        if d.get("state")!="fresh" or not d.get("identityVerified") or not d.get("biasReady") or not v:
            bad+=1
            continue
        keys.add((snap["bridgeId"],d["chipId"],d["session"],d["integrationEpoch"]))
        if phase in values:
            values[phase].append(v[axis])
    valid=not bad and len(keys)==1 and all(len(x)>=10 for x in values.values())
    delta=statistics.median(values["end"])-statistics.median(values["start"]) if valid else None
    return {"continuous":valid,"unusablePolls":bad,"epochs":len(keys),"usableEndPointPolls":{k:len(v) for k,v in values.items()},
            "measuredDeg":delta,"referenceDeg":reference,"signedErrorDeg":None if delta is None else delta-reference}


def run(args):
    rows=[]
    for phase in ("start","turn","end"):
        message={"start":"Hold still at the zero stop.","turn":f"Rotate about the chosen {args.axis} axis to the measured {args.angle} degree stop.",
                 "end":"Hold still at the second stop."}[phase]
        print(message,flush=True)
        duration=2 if phase=="turn" else .8
        end=time.monotonic()+duration
        while time.monotonic()<end:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{args.port}/modules",timeout=.2) as response:
                    snap=json.load(response)
                if snap.get("source")!="ble": snap={}
            except (OSError,ValueError):
                snap={}
            rows.append((phase,snap,args.role))
            time.sleep(.016)
    result=score(rows,args.angle,"xyz".index(args.axis))
    result["axis"]=args.axis
    result["proposedAcceptanceDeg"]=args.max_error
    result["screenPass"]=bool(result["continuous"] and abs(result["signedErrorDeg"])<=args.max_error)
    output=Path(args.output or "angle-trial-"+datetime.now().strftime("%Y%m%d-%H%M%S")+".json")
    with output.open("x",encoding="utf8") as f:
        json.dump({"result":result,"polls":rows},f,allow_nan=False)
    print(json.dumps(result,indent=2),flush=True)
    print("Saved",output)
    return result["screenPass"]


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role",default="little",choices=ROLES)
    parser.add_argument("--angle",required=True,type=float,help="Independently measured signed fixture travel, degrees")
    parser.add_argument("--axis",required=True,choices=list("xyz"))
    parser.add_argument("--max-error",type=float,default=2,help="Proposed first article screen, degrees")
    parser.add_argument("--port",type=int,default=8789)
    parser.add_argument("--output")
    args=parser.parse_args()
    if not 0<abs(args.angle)<=180 or not 0<args.max_error<=180: parser.error("Invalid angle or tolerance")
    raise SystemExit(0 if run(args) else 1)
