/** Replay matched packets in arrival order. Motion reference is used only in scoring. */
import fs from 'node:fs';
import {TurnFusion} from '../turn/turn-fusion.mjs';
import {PrecisionTurn} from './precision-turn.mjs';
import {duration,scene} from './stimulus.mjs';

const split = process.argv[2] || 'holdout';
if (!['dev','holdout'].includes(split)) throw Error('Expected dev or holdout');
const seeds = split === 'dev' ? [1,2,3,4,5,6] : [42,77,113,158,217,263,304,351,409,456,503,558];
const models = {
  oldPair: () => new TurnFusion(),
  midpoint: () => new PrecisionTurn({adapt:false,acceleration:false,steady:false}),
  extrapolate: () => new PrecisionTurn({adapt:false,steady:false}),
  couplingOnly: () => new PrecisionTurn({steady:false}),
  coupled: () => new PrecisionTurn(),
};
const tolerance = 2*Math.asin(1/100)*180/Math.PI;
const outputs = {}, rows=[];
function bag() { return {error:[], early:[], visible:[], hidden:[], jumps:[], recovery:[],
  coverage:0, hiddenCoverage:0, within:0, weakCoupling:0}; }
function quantile(sorted,p) {return sorted.length ? +sorted[Math.floor(p*(sorted.length-1))].toFixed(3):null;}
function summarize(b) {
  for(const k of ['error','early','visible','hidden','jumps','recovery']) b[k].sort((a,b)=>a-b);
  const p = key => quantile(b[key],.95), pct = (n,total) => total ? +(100*n/total).toFixed(2):null;
  return {samples:b.error.length,wholeP95:p('error'),visibleP95:p('visible'),earlyP95:p('early'),hiddenP95:p('hidden'),jumpP95:p('jumps'),worst:quantile(b.error,1),
    recoveryFirst100msP95:p('recovery'),within1mmAt50mmPct:pct(b.within,b.error.length),coveragePct:pct(b.coverage,b.error.length),
    hiddenCoveragePct:pct(b.hiddenCoverage,b.hidden.length),gainBelowPoint2WhileFreshPct:pct(b.weakCoupling,b.coverage)};
}
function add(group,src) {
  const dest = outputs[group] ??= bag();
  for (const k of ['error','early','visible','hidden','jumps','recovery']) dest[k].push(...src[k]);
  for (const k of ['within','coverage','hiddenCoverage','weakCoupling'])dest[k]+=src[k];
}
for(const seed of seeds) for(const motion of ['rigid','hardStop','fingerPivot','idleSlip']) {
  for(const profile of ['clean','rough']) for (const dark of [0,100,250,500,1000]) {
    const s=scene(motion,seed,dark,profile);
    for(const [name,create] of Object.entries(models)) {
      const f=create(), b=bag();
      let idx=0;
      for(let now=0;now<duration;now+=1000/144) {
        while (idx<s.events.length && s.events[idx].a<=now) {
          const e=s.events[idx++];
          if(e.k==='imu'){f.imu(e,e.a); continue;}
          const before=e.after ? f.at(e.a).angleDeg:null;
          if(f.optical(e,e.a) && before!==null)b.jumps.push(Math.abs(f.at(e.a).angleDeg-before));
        }
        if(now<350) continue;
        const x=f.at(now);
        if(x.angleDeg===null) throw Error('Missing output after warmup');
        const error=Math.abs(s.truth(now)-x.angleDeg);
        const hidden=dark>0 && now>=s.outageStart && now<s.hiddenEnd;
        b.error.push(error);
        if(hidden) {b.hidden.push(error); if(x.ageMs<=150)b.early.push(error); if(x.status!=='expired')b.hiddenCoverage++;}
        else b.visible.push(error);
        if(x.status!=='expired'){b.coverage++; if((f.scale??1)<.20)b.weakCoupling++;}
        if(s.hiddenEnd && now>=s.hiddenEnd && now<s.hiddenEnd+100)b.recovery.push(error);
        if(error<=tolerance)b.within++;
      }
      for(const label of ['all',motion,profile,'dark'+dark]) add(name+'|'+label,b);
      rows.push({name,seed,motion,profile,dark,...summarize(b)});
    }
  }
}
const aggregate = Object.fromEntries(Object.entries(outputs).map(([key,b])=>[key,summarize(b)]));
const write=(name,contents)=>fs.writeFileSync(new URL(name,import.meta.url),contents);
write(split+'.json',JSON.stringify({synthetic:true,split,seeds,trialCount:rows.length/Object.keys(models).length,angularTolerance:tolerance,aggregate},null,2)+'\n');
write(split+'-trials.jsonl',rows.map(r=>JSON.stringify(r)).join('\n')+'\n');
console.table(Object.fromEntries(Object.keys(models).map(k=>[k,aggregate[k+'|all']])));
console.table(Object.fromEntries(Object.keys(models).map(k=>[k,aggregate[k+'|idleSlip']])));
