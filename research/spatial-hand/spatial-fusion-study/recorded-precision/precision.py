"""Causal endpoint prediction on timestamped BROAD rotations. Angles in radians internally."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "recorded"))
import numpy as np
from scipy.spatial.transform import Rotation
from replay_broad import cumulative, error, gap, increment, inv, prod

def capped_acceleration(rate, times, limit_deg_s2):
    dt = np.diff(times)
    alpha = np.zeros_like(rate)
    alpha[1:] = np.diff(rate, axis=0) / dt[:, None]
    length = np.linalg.norm(alpha, axis=1)
    return alpha * np.minimum(1., np.deg2rad(limit_deg_s2)/np.maximum(length, 1e-12))[:, None]

def integrate(data, *, rate_hz=52, radio_ms=10, stress=False, camera_hz=30):
    truth = data["opt_quat"].astype(float)
    truth /= np.linalg.norm(truth, axis=1)[:, None]
    hz = float(data["sampling_rate"])
    t = np.arange(len(truth))/hz
    valid = np.isfinite(truth).all(axis=1)
    native = data["imu_gyr"]
    gi = np.unique(np.floor(np.arange(0,t[-1],1/rate_hz)*hz).astype(int))
    g = t[gi]
    w = native[gi] - np.median(native[t<2], axis=0)
    if stress:
        w = Rotation.from_rotvec(np.deg2rad([5., 0., 0.])).apply(w) + np.deg2rad([0., 0., 1.])
    midw = .5*(w + np.concatenate((w[1:], w[-1:])))
    integrated = cumulative(midw, g)
    ci = np.unique(np.floor(np.arange(0,t[-1],1/camera_hz)*hz).astype(int))
    blackout,_,_ = gap(t[ci])
    anchors = ci[valid[ci] & ~blackout]
    at = t[anchors]
    cam = truth[anchors].copy()
    if stress:
        noise = np.random.default_rng(48315).normal(0., .5, (len(cam),3))
        cam = prod(cam,increment(np.deg2rad(noise)))
    latest = np.maximum(0, np.searchsorted(at+.025,t,side='right')-1)
    last = np.maximum(0,np.searchsorted(g+radio_ms*.001,t,side='right')-1)
    age = t-at[latest]
    at_g = np.minimum(last,np.maximum(0,np.searchsorted(g,at[latest],side='right')-1))
    after = np.minimum(at_g+1,last)
    dt = (at[latest]-g[at_g])[:,None]
    slope = (w[after]-w[at_g])/np.maximum((g[after]-g[at_g])[:,None],1e-12)
    at_r = prod(integrated[at_g],increment(w[at_g]*dt + .5*slope*dt**2))
    anchor = prod(prod(cam[latest],inv(at_r)),integrated[last])
    since = (t-g[last])[:,None]
    arm = w[last]*since
    gate = valid & data['movement'].astype(bool) & (t>2) & (age>=0)
    gate[ci] = False
    blocked, elapsed, duration = gap(t-.025)
    visible = ~blocked & (age<.025+.04)
    back = round(hz*.100)
    past = np.roll(native,back,axis=0)
    speed = np.rad2deg(np.linalg.norm(native,axis=1))
    past_speed = np.roll(speed,back)
    reversal = (speed>40) & (past_speed>40) & (np.einsum('ij,ij->i',native,past)<0)
    masks = {'all':gate, 'visible':gate & visible,
             'rapid':gate & visible & (np.linalg.norm(native-past,axis=1)>np.deg2rad(90)),
             'reversal':gate & visible & reversal,
             'start':gate & visible & (past_speed<20)&(speed>80),
             'stop':gate & visible & (past_speed>80)&(speed<20)}
    for s in (.1,.3,1.):
        masks[f'gap_{int(s*1000)}ms'] = gate & blocked & (duration==s) & (elapsed>=s-.03)
    return anchor,arm,since,last,w,g,truth,masks

def estimate(parts, gain, cap):
    anchor, arm, since, last, w, g, _, _ = parts
    # Slope is known at sample k only when that packet arrives. Limit the interval
    # over which acceleration persists and then continue at the resulting rate.
    horizon = np.minimum(since, .030)
    extra_angle = (.5*horizon**2 + horizon*(since-horizon))*capped_acceleration(w,g,cap)[last]
    return prod(anchor, increment(arm + gain*extra_angle))

def evaluate(parts, gain, cap):
    return error(estimate(parts,gain,cap), parts[6])
