"""Analytic sign/scale and future-data checks for the finite-stroke replay."""
import numpy as np
from run import cam_at, cumulative, error, increment, inv, prod, rates_at

def check():
    g=np.arange(0,.801,.02)
    w=np.tile(np.deg2rad([70.,-43.,20.]), (len(g),1))
    path=cumulative(w,g)
    ct=np.arange(0,.801,1/30)
    cam=increment(ct[:,None]*w[0])
    a,b=np.array([.284]),np.array([.493])
    want=increment((b-a)[:,None]*w[0])
    def relative(q0,q1):
        return prod(inv(q0),q1)
    got=relative(rates_at(a,a,g,w,path,.010),rates_at(b,b,g,w,path,.010))
    assert error(want,got)[0]<2e-5
    got=relative(cam_at(a,a,ct,cam,"velocity"),cam_at(b,b,ct,cam,"velocity"))
    assert error(want,got)[0]<2e-5
    got=relative(cam_at(a,b+.060,ct,cam,"interp"),cam_at(b,b+.060,ct,cam,"interp"))
    assert error(want,got)[0]<2e-5
    # Introduce a sudden impossible change immediately after the last available sample.
    shock=w.copy();shock[g+.01>b]+=np.deg2rad([800.,-1400.,555.])
    newpath=cumulative(.5*(shock+np.concatenate((shock[1:],shock[-1:]))),g)
    before=rates_at(b,b,g,w,path,.010)
    after=rates_at(b,b,g,shock,newpath,.010)
    assert error(before,after)[0]<2e-5
    cam_shock=cam.copy()
    cam_shock[ct+.025>b]=increment(np.tile([.25,-2.,.8],((ct+.025>b).sum(),1)))
    assert error(cam_at(b,b,ct,cam,"velocity"),cam_at(b,b,ct,cam_shock,"velocity"))[0]<2e-5
    print("Analytic 3D relative motion and unavailable-packet invariance passed.")


if __name__=="__main__":
    check()
