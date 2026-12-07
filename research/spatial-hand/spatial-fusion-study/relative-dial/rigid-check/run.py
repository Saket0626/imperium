"""Independent finite-stroke orientation replay on six physical BROAD recordings."""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "recorded-precision"))
from experiment import HOLDOUT, source
from replay_broad import COMMIT, cumulative, error, increment, inv, logq, prod


def prepare(d, stressed):
    hz = float(d["sampling_rate"])
    t = np.arange(len(d["opt_quat"])) / hz
    truth = d["opt_quat"].astype(float)
    truth /= np.linalg.norm(truth, axis=1, keepdims=True)
    ci = np.unique(np.floor(np.arange(0,t[-1],1/30)*hz).astype(int))
    ci = ci[np.isfinite(truth[ci]).all(axis=1)]
    cam = truth[ci].copy()
    gi = np.unique(np.floor(np.arange(0,t[-1],1/52)*hz).astype(int))
    gyro = d["imu_gyr"]
    # Bias estimated once in initial 2 seconds; evaluation begins after this period.
    w = gyro[gi] - np.median(gyro[t<2],axis=0)
    if stressed:
        w = Rotation.from_rotvec(np.deg2rad([5.,0,0])).apply(w) + np.deg2rad([0.,0.,1.])
        cam = prod(cam,increment(np.deg2rad(np.random.default_rng(13117).normal(0,.5,(len(cam),3)))))
    mid = (w + np.concatenate((w[1:],w[-1:]))) * .5
    paths = cumulative(mid, t[gi])
    return t,truth,t[ci],cam,t[gi],w,paths


def physical_windows(data, t):
    hz = float(data["sampling_rate"])
    # Prescheduled rigid motion windows; no truth angle/rate selects timing or estimator parameters.
    ticks = np.arange(2.503, t[-1]-.26,.377)
    lengths = np.resize([.150,.200,.250],len(ticks))
    ends = np.rint((ticks+lengths)*hz).astype(int)
    starts = np.rint(ticks*hz).astype(int)
    moving = data["movement"].astype(bool)
    bad = np.cumsum(np.r_[0, ~moving])
    fully_moving = bad[ends+1]==bad[starts]
    valid = np.isfinite(data["opt_quat"][[starts,ends]]).all(axis=(0,2))
    return starts,ends,fully_moving&valid


def rates_at(query,deadline,g,w,paths,lag):
    # Each returned pose uses no rate received after the supplied decision deadline.
    last=np.searchsorted(g+lag,deadline,side="right")-1
    i=np.minimum(last,np.searchsorted(g,query,side="right")-1)
    j=np.minimum(i+1,last)
    assert (i>=0).all()
    dt=(query-g[i])[:,None]
    slope=(w[j]-w[i])/np.maximum((g[j]-g[i])[:,None],1e-12)
    return prod(paths[i],increment(w[i]*dt+.5*slope*dt**2))


def cam_at(query,deadline,ct,cam,method):
    last=np.searchsorted(ct+.025,deadline,side="right")-1
    i=np.minimum(last,np.searchsorted(ct,query,side="right")-1)
    assert (i>=1).all()
    if method=="hold":
        return cam[i]
    if method=="velocity":
        rel=logq(prod(inv(cam[i-1]),cam[i]))
        frac=(query-ct[i])/(ct[i]-ct[i-1])
        return prod(cam[i],increment(rel*np.minimum(frac,3)[:,None]))
    j=np.minimum(i+1,last)
    frac=np.minimum(1,(query-ct[i])/np.maximum(1e-12,ct[j]-ct[i]))
    return prod(cam[i],increment(logq(prod(inv(cam[i]),cam[j]))*frac[:,None]))


def compare(data,stress=False):
    t,truth,ct,cam,g,w,paths=prepare(data,stress)
    a,b,eligible=physical_windows(data,t)
    a,b=a[eligible],b[eligible]
    ts,te=t[a],t[b]
    target=prod(inv(truth[a]),truth[b])
    lag=.025 if stress else .010
    def disp(start,end):
        return error(prod(inv(start),end),target)
    hold=disp(cam_at(ts,ts,ct,cam,"hold"),cam_at(te,te,ct,cam,"hold"))
    cv=disp(cam_at(ts,ts,ct,cam,"velocity"),cam_at(te,te,ct,cam,"velocity"))
    live=disp(rates_at(ts,ts,g,w,paths,lag),rates_at(te,te,g,w,paths,lag))
    # At release, readings covering the beginning have already arrived; the release remains immediate.
    refit=disp(rates_at(ts,te,g,w,paths,lag),rates_at(te,te,g,w,paths,lag))
    wait=.060
    delayed=disp(rates_at(ts,te+wait,g,w,paths,lag),rates_at(te,te+wait,g,w,paths,lag))
    delayed_camera=disp(cam_at(ts,te+wait,ct,cam,"interp"),cam_at(te,te+wait,ct,cam,"interp"))
    identity=np.array([1.,0.,0.,0.])
    return np.column_stack([hold,cv,live,refit,delayed_camera,delayed]),len(eligible),te-ts,error(target,identity)


NAMES=["latest_camera_delta","predicted_camera_delta","online_gyro_delta","release_refit_gyro_delta","camera_60ms_wait","gyro_60ms_wait"]


def summary(rows):
    return {"windows":len(rows), **{name:{"p50_deg":round(float(np.median(rows[:,i])),4),
            "p95_deg":round(float(np.quantile(rows[:,i],.95)),4),
            "within1mm_at50_fraction":round(float(np.mean(rows[:,i]<=np.rad2deg(2*np.arcsin(.01)))),4)}
            for i,name in enumerate(NAMES)}}


def main():
    result={"dataset_commit":COMMIT,"input_sha256":{},"recordings":{},"pooled":{}}
    for stress in (False,True):
        group="stress" if stress else "nominal"
        stack=[]; durations=[]; turns=[]
        for name in HOLDOUT:
            path=source(name)
            result["input_sha256"][name]=hashlib.sha256(path.read_bytes()).hexdigest()
            rows,n,length,turn=compare(loadmat(path,squeeze_me=True),stress)
            result["recordings"].setdefault(name,{})[group]={"scheduled_count":n,**summary(rows)}
            stack.append(rows)
            durations.append(length)
            turns.append(turn)
        allrows,length,turn=np.concatenate(stack),np.concatenate(durations),np.concatenate(turns)
        result["pooled"][group]={"all":summary(allrows),**{
            str(round(s*1000))+"ms":summary(allrows[np.abs(length-s)<.005]) for s in (.150,.200,.250)},
            "reference_turn_magnitude_deg_percentiles":np.quantile(turn,[.05,.50,.95]).round(3).tolist(),
            **{f"physical_turn_{lo}_{hi}_deg":summary(allrows[(turn>=lo)&(turn<=hi)]) for lo,hi in ((5,7),(20,28))}}
    (HERE/"results.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({c:p["all"] for c,p in result["pooled"].items()},indent=2))
    print({k: v["nominal"]["release_refit_gyro_delta"]["p95_deg"] for k,v in result["recordings"].items()})


if __name__=="__main__":
    main()
