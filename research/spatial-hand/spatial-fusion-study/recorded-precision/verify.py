"""Regression checks on baseline parity, timing, angle signs and unavailable-packet independence."""
import numpy as np
from precision import integrate, estimate
from replay_broad import cumulative, error, prepare

def main():
    hz=250.
    t=np.arange(0,10,1/hz)
    w=np.column_stack((.8*np.sin(3*t),.7*np.sin(2*t),.5*np.sin(t)))
    w[t<2]=0
    q=cumulative(w,t)
    base={'sampling_rate':hz,'imu_gyr':w,'opt_quat':q,'movement': t>2.5}
    for stress in (False, True):
        delay=25 if stress else 10
        args={'radio_ms':delay,'stress':stress}
        parts=integrate(base,**args)
        old,_=prepare(base,30,.025,.001*delay,stress)
        err=error(estimate(parts,0,12000),q)
        np.testing.assert_allclose(err[parts[-1]['visible']],old['visible'][:,3],atol=2e-5)
        for cutoff in (3.524,5.040,6.320):
            data={**base,'imu_gyr':w.copy(),'opt_quat':q.copy()}
            data['imu_gyr'][t+delay*.001>cutoff]=[.6,-1.,1.1]
            data['opt_quat'][t+.025>cutoff]=[1.,0.,0.,0.]
            changed=integrate(data,**args)
            available=(t>2)&(t<=cutoff)
            np.testing.assert_allclose(estimate(parts,.5,30000)[available],estimate(changed,.5,30000)[available],atol=3e-13)
    print('Baseline parity and changed-future/unavailable-packet invariance passed in nominal and stressed conditions.')
if __name__=='__main__':
    main()
