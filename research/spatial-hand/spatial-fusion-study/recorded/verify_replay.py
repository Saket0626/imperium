"""Regression checks for causality and orientation math in replay_broad.py."""
import numpy as np
from replay_broad import prepare, cumulative, error, increment


def main():
    hz = 250.
    t = np.arange(0, 24, 1/hz)
    w = np.zeros((len(t),3))
    # Deliberate off-axis reversals reveal sign, frame and multiplication errors.
    start = t > 3
    w[start,0] = 1.2*np.sin(1.7*t[start])
    w[start,1] = 0.9*np.sin(3.1*t[start]+0.3)
    w[start,2] = 1.1*np.cos(2.1*t[start])
    q = cumulative(w,t)
    data = {"sampling_rate": hz, "opt_quat": q, "imu_gyr": w, "movement": (t>3)&(t<15)}
    stable_w = np.tile([0.,0.,np.pi/4.],(len(t),1))
    np.testing.assert_allclose(error(cumulative(stable_w,t), increment(stable_w*t[:,None])),
                               0, atol=4e-6)
    for stressed in (False,True):
        a,_ = prepare(data,30,.025,.01,stressed)
        # Entire record after t=15 is replaced; predictions scored before t=15
        # must remain identical even when optical anchors and gyros disagree.
        changed = dict(data)
        changed["opt_quat"] = q.copy()
        changed["opt_quat"][t>=15] = [1,0,0,0]
        changed["imu_gyr"] = w.copy()
        changed["imu_gyr"][t>=15] = [4,1.3,-.6]
        b,_ = prepare(changed,30,.025,.01,stressed)
        for k in a:
            np.testing.assert_array_equal(a[k],b[k])
        if not stressed:
            assert np.quantile(a['visible'][:,3],.95) < .35
            assert np.quantile(a['visible'][:,3],.95) < np.quantile(a['visible'][:,1],.95)
    print("Passed axis-angle, multi-axis recovery, and future-data invariance checks.")


if __name__ == "__main__":
    main()
