"""Choose on the original six only; evaluate an independent set of six complete recordings."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from scipy.io import loadmat
from precision import integrate, evaluate
from replay_broad import CACHE, COMMIT, FILES, prepare
HERE = Path(__file__).resolve().parent
HOLDOUT = [
    "02_undisturbed_slow_rotation_B", "05_undisturbed_slow_rotation_with_breaks_B",
    "07_undisturbed_fast_rotation_B", "09_undisturbed_fast_rotation_with_breaks_B",
    "22_undisturbed_fast_combined_240s", "39_disturbed_mixed",
]
DEFAULT_CASES = {
    "nominal": {}, "stress":{"radio_ms":25,"stress":True},
    "104Hz_gyro":{"rate_hz":104}, "60Hz_camera":{"camera_hz":60},
}
GRID = [(0.,12000.),(.5,12000.),(1.,12000.),(.5,30000.),(1.,30000.)]

def source(name):
    path = CACHE/(name+'.mat')
    CACHE.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        url = f"https://raw.githubusercontent.com/dlaidig/broad/{COMMIT}/data_mat/{name}.mat"
        temp = path.with_suffix('.partial')
        urllib.request.urlretrieve(url,temp)
        temp.replace(path)
    return path

def stats(x):
    return dict(n=int(len(x)),p50=round(float(np.quantile(x,.5)),4),p95=round(float(np.quantile(x,.95)),4),
                p99=round(float(np.quantile(x,.99)),4),maximum=round(float(np.max(x)),4))

def train():
    per={str(p):[] for p in GRID}
    for name in FILES:
        d = loadmat(source(name),squeeze_me=True)
        for condition in ('nominal','stress'):
            part = integrate(d,**DEFAULT_CASES[condition])
            mask = part[-1]['visible']
            for param in GRID:
                val = np.quantile(evaluate(part,*param)[mask],.95)
                per[str(param)].append(float(val))
    means = {str(p): float(np.mean(per[str(p)])) for p in GRID}
    return min(GRID,key=lambda p:means[str(p)]), means

def score(files, names, best, crosscheck=False):
    out={}
    for name in files:
        d = loadmat(source(name),squeeze_me=True)
        for c in names:
            part = integrate(d,**DEFAULT_CASES[c])
            scores = [evaluate(part,0.,12000.),evaluate(part,*best)]
            pairs = np.column_stack(scores)
            collection=out.setdefault(c,{'pools':{},'per_trial':{}})
            perfile = collection['per_trial'].setdefault(name,{})
            for k, mask in part[-1].items():
                if not np.any(mask): continue
                arr = pairs[mask]
                assert np.isfinite(arr).all()
                collection['pools'].setdefault(k,[]).append(arr)
                perfile[k] = {'baseline':stats(arr[:,0]),'candidate':stats(arr[:,1])}
            if crosscheck and c in ('nominal','stress'):
                old,_=prepare(d,30,.025,(.025 if c=='stress' else .010),c=='stress')
                np.testing.assert_allclose(scores[0][part[-1]['visible']],old['visible'][:,3],atol=2e-5)
    for c,vals in out.items():
        pooled={}
        for k,lists in vals.pop('pools').items():
            arr=np.concatenate(lists)
            pooled[k]={'baseline':stats(arr[:,0]),'candidate':stats(arr[:,1])}
        vals['pooled']=pooled
    return out

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=HERE/'results.json')
    args=parser.parse_args()
    with ThreadPoolExecutor(max_workers=4) as pool: list(pool.map(source,FILES+HOLDOUT))
    best, scores=train()
    print('Selected', best, 'development set mean p95',scores,flush=True)
    result={'source_commit':COMMIT,'sha256':{n:hashlib.sha256(source(n).read_bytes()).hexdigest() for n in FILES+HOLDOUT},
            'gain':best[0], 'cap_deg_s2':best[1], 'development_grid_mean_p95_degrees':scores,
            'development':score(FILES,DEFAULT_CASES,best,crosscheck=True),
            'held_out':score(HOLDOUT,DEFAULT_CASES,best)}
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    for split in ('development','held_out'):
        for case,results in result[split].items():
            print(split,case, {k:(v['baseline']['p95'],v['candidate']['p95']) for k,v in results['pooled'].items()})
if __name__=='__main__':
    main()
