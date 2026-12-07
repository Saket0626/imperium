import assert from 'node:assert/strict';
import fs from 'node:fs';
import { trial, run } from '../coupled-trial/coupled.mjs';
import { RelativeDial } from './relative-dial.mjs';
import { AdaptiveDial } from './adaptive-dial.mjs';

const scenarios=['ordinary','fast','hidden-close-short','hidden-close-long','hidden-release','rolling-fingers',
  'common-slip','air-twin','near-pinch','off-target','shift-while-hidden','accidental-brush','sustained-brush'];
const tolerance=2*Math.asin(1/100)*180/Math.PI;
const q=(values,p)=>values.length?[...values].sort((a,b)=>a-b)[Math.ceil(values.length*p)-1]:null;

function stressPackets(scene,seed,stress) {
  if(stress==='nominal')return;
  const sign=seed%2?1:-1;
  const phase=seed%120;
  scene.stream=scene.stream.filter(e=>{
    if(e.kind!=='imu')return true;
    if(stress==='midstroke')return e.t<scene.touch+55||e.t>scene.touch+165;
    const phaseMs=(e.t+phase)%430;
    return !(phaseMs<85 || (e.role==='thumb' && phaseMs<125));
  }).map(e=>{
    if(e.kind!=='imu')return e;
    if(stress==='midstroke')return e;
    const lag=e.role==='thumb'?14:9;
    return {...e, dps:e.dps*(1+.12*sign)+(e.role==='index'?8:4)*sign, at:e.at+lag};
  }).sort((a,b)=>a.at-b.at);
}

function runRelative(s,gain,mode) {
  const dial=mode==='adaptive'?new AdaptiveDial({gain}):new RelativeDial({gain});
  let i=0,idx=0,grabbed=null,released=null,grabs=0,losses=0,live=0,demand=0,peak=0;
  const errors=[];
  for(let t=0;t<s.end;t+=1000/120){
    while(i<s.stream.length && s.stream[i].at<=t){
      const e=s.stream[i++];
      dial.input(e.kind==='imu'?{...e,epoch:1}:e);
    }
    const x=dial.tick(t);
    while(idx<dial.events.length){
      const e=dial.events[idx++];
      if(e.type==='grab'){grabs++;grabbed??=e.at;}
      if(e.type==='release')released??=e.at;
      if(e.type==='loss')losses++;
    }
    peak=Math.max(peak,Math.abs(x.angle));
    if(t>=s.touch&&t<=s.separation+80){
      errors.push(Math.abs(x.angle-s.truth(t)));
      if(t<=s.separation){demand++;if(x.responding)live++;}
    }
  }
  return {endError:Math.abs(dial.output-s.truth(s.end)),errors,demand,live,peak,grabbed:grabs>0,
    uninterrupted:grabs===1&&grabbed>=s.touch&&grabbed<s.separation&&released!==null&&released>=s.separation&&losses===0};
}

function summarize(block) {
  const positive=block.filter(x=>!x.stationary&&!x.negative), neg=block.filter(x=>x.negative);
  const staticTrials=block.filter(x=>x.stationary);
  const availability=positive.reduce((s,r)=>s+r.live,0)/positive.reduce((s,r)=>s+r.demand,0);
  return {n:positive.length,completed:positive.filter(x=>x.uninterrupted).length,
    within:positive.filter(x=>x.uninterrupted&&x.endError<=tolerance).length,
    median:q(positive.map(x=>x.endError),.5),p95:q(positive.map(x=>x.endError),.95),
    worst:q(positive.map(x=>x.endError),1),movingP95:q(positive.flatMap(x=>x.errors),.95),
    availability:Number.isFinite(availability)?availability:null, negatives:neg.length,unwanted:neg.filter(x=>x.grabbed).length,
    slipPeak:q(staticTrials.map(x=>x.peak),.95),slipN:staticTrials.length};
}

const configurations=[
  ['prior-seeds', Array.from({length:48},(_,i)=>8701+13*i),false,'nominal'],
  ['new-seeds', Array.from({length:72},(_,i)=>40109+73*i),false,'nominal'],
  ['broader-turns', Array.from({length:36},(_,i)=>50287+61*i),true,'nominal'],
  ['radio-and-mount', Array.from({length:36},(_,i)=>50287+61*i),true,'degraded'],
  ['final-nominal',Array.from({length:96},(_,i)=>91193+137*i),false,'nominal'],
  ['final-midstroke-loss',Array.from({length:96},(_,i)=>91193+137*i),false,'midstroke'],
  ['sealed-nominal',Array.from({length:64},(_,i)=>283751+523*i),false,'nominal'],
  ['sealed-midstroke-loss',Array.from({length:64},(_,i)=>283751+523*i),false,'midstroke']
];
const result={synthetic:true,tolerance,conditions:{}};
for(const [name,seeds,broader,stress] of configurations) {
  const bundles=new Map();
  for(const gain of [1,.25]) for(const seed of seeds) for(const id of scenarios) for(const profile of ['early','wait']){
    const magnitude=broader?(gain===1?12+seed%19:3+seed%7):null;
    const s=trial(id,seed,gain,profile,magnitude);
    stressPackets(s,seed,stress);
    for(const mode of ['existing','relative','adaptive']){
      const r=mode==='existing'?run(s,'revised',gain):runRelative(s,gain,mode);
      const key=mode+(gain===1?'Direct':'Fine');
      if(!bundles.has(key))bundles.set(key,[]);
      bundles.get(key).push({...r,id,negative:s.negative,stationary:s.stationary});
    }
  }
  const groups={};
  for(const [key,block] of bundles) {
    groups[key]={all:summarize(block),byCase:Object.fromEntries(scenarios.map(id=>[id,summarize(block.filter(x=>x.id===id))]))};
  }
  result.conditions[name]={seeds,stress,groups};
  console.log(name);
  for(const [k,v] of Object.entries(groups)){
    const x=v.all;console.log(k,x.within+'/'+x.n,'degrees p50/p95',x.median.toFixed(2),x.p95.toFixed(2),
      'available',Math.round(100*x.availability)+'%','stationary-slip p95',x.slipPeak.toFixed(2),'unwanted',x.unwanted+'/'+x.negatives);
  }
}
assert.equal(result.conditions['prior-seeds'].groups.existingFine.all.within,377);
assert.equal(result.conditions['prior-seeds'].groups.existingDirect.all.within,212);
fs.writeFileSync(new URL('results.json',import.meta.url),JSON.stringify(result,null,2)+'\n');
