"""Descriptive accuracy/coverage and transport sensitivity using the fixed selected predictor."""
import json
from pathlib import Path
import numpy as np
from scipy.io import loadmat
from experiment import HOLDOUT, source, stats
from precision import integrate, evaluate, capped_acceleration
ROOT = Path(__file__).resolve().parent
TARGET_DEG = np.rad2deg(2*np.arcsin(1./(2*50.)))  # 1 mm chord on a 50 mm radius

def pool(rows):
    all_errors = np.concatenate(rows)
    return {**stats(all_errors),'within_1mm_pct':round(float(100*np.mean(all_errors<=TARGET_DEG)),2)}

def main():
    cfg = json.loads((ROOT/'results.json').read_text(encoding='utf-8'))
    rows, reported = {}, {}
    for name in HOLDOUT:
        d = loadmat(source(name),squeeze_me=True)
        for lag in (2,5,10,20):
            x=integrate(d,radio_ms=lag)
            v=evaluate(x,cfg['gain'],cfg['cap_deg_s2'])
            mask=x[-1]['visible']
            rows.setdefault(f'visible_radio_{lag}ms',[]).append(v[mask])
            if lag!=10: continue
            omega_sensor=x[4][x[3]]
            acceleration=capped_acceleration(x[4],x[5],cfg['cap_deg_s2'])[x[3]]
            speed=np.rad2deg(np.linalg.norm(omega_sensor,axis=1))
            slope=np.rad2deg(np.linalg.norm(acceleration,axis=1))
            # Inference gates receive only the last delivered gyro speed, its backward
            # difference, and whether optical pose is recent. Withheld truth scores them.
            for omega in (45,90,180,360):
                selected=mask & (speed<=omega) & (slope<=1000.)
                rows.setdefault(f'visible_speed_le_{omega}_accel_le_1000',[]).append(v[selected])
    denom=sum(map(len,rows['visible_radio_10ms']))
    for k,groups in rows.items():
        agg=pool(groups)
        agg['fraction_of_nominal_visible_pct']=round(100*agg['n']/denom,2)
        reported[k]=agg
    out={'held_out_only':True,'target_deg':float(TARGET_DEG),'radius_mm':50,'results':reported}
    (ROOT/'envelope.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(reported,indent=2))
if __name__=='__main__':
    main()
