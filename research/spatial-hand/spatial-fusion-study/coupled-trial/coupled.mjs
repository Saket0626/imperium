// Paired end-to-end test. Only the generator and scorer have reference motion or intent.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import {resolve} from 'node:path';
import {makeTrial} from '../grab/scenarios.mjs';
import {ContactClutch} from '../grab/grasp-policy.mjs';
import {PrecisionClutch} from '../pad-precision/precision-clutch.mjs';
import {PrecisionTurn} from '../turn-precision/precision-turn.mjs';
import {TurnFusion} from '../turn/turn-fusion.mjs';
import {EdgeHistory} from './edge-history.mjs';
import {MarkerHeading} from './marker-heading.mjs';

const D2R = Math.PI/180;
const ids=['ordinary','fast','hidden-close-short','hidden-close-long','hidden-release',
  'air-twin','near-pinch','off-target','shift-while-hidden','accidental-brush','sustained-brush','common-slip','rolling-fingers'];
const seeds=Array.from({length:48},(_,i)=>8701+13*i);
const opticalStress=['tag-shift','both-dark'];
const q=(xs,p)=>xs.length?[...xs].sort((a,b)=>a-b)[Math.ceil(p*xs.length)-1]:null;
function random(seed) {
  let a=seed>>>0;
  return ()=>{a=(Math.imul(1664525,a)+1013904223)>>>0;return (a+.5)/4294967296;};
}
function smooth(t,a,b) {
  const f=Math.max(0,Math.min(1,(t-a)/(b-a)));
  return f*f*(3-2*f);
}
export function trial(id,seed,gain,profile,taskMagnitudeDeg=null) {
  const special=['common-slip','rolling-fingers','sustained-brush'].includes(id);
  const scene=makeTrial(special?'ordinary':opticalStress.includes(id)?'hidden-close-long':id,seed);
  const rng=random(seed+89);
  const opticalRng=random(seed+71023);
  const randomSign=rng()>.5?1:-1, direction=seed%2?1:-1;
  const originalMagnitude=5+2*rng();
  const target=direction*(taskMagnitudeDeg??originalMagnitude);
  const wait=profile==='early'?10:68;
  const start=scene.touchAt+wait, stop=scene.breakAt-18;
  // Same intended 5–7° object adjustment in both modes. Fine mode needs four times the movement.
  const intention=t=>id==='common-slip'||scene.negative||id==='sustained-brush'?0:target*smooth(t,start,stop);
  const phase=2*Math.PI*rng(), slippage=3+4*rng();
  // Relative movement at the grip; both sensors may turn along with a stationary part.
  const common=t=>id==='common-slip'?direction*12*smooth(t,start,stop):
      id==='rolling-fingers'?randomSign*slippage*smooth(t,start,stop):0;
  const body=t=>id==='sustained-brush'||scene.negative?target/gain*smooth(t,start,stop):
      intention(t)/gain+common(t);
  const rotation=t=>body(t)-direction*12*smooth(t,scene.breakAt+5,scene.breakAt+100);
  const irregular=(t,j)=> (id==='rolling-fingers'?2:.28)*(j?1:-1)*
        Math.sin((t-start)*.035+phase)*smooth(t,start,start+35);
  const bias=[(rng()-.5)*3,(rng()-.5)*3], scale=[.97+.06*rng(),.97+.06*rng()];
  let stream=[];
  for (const item of scene.inputs) {
    if(item.kind==='contact'){
      stream.push(item);
    }else if(item.kind==='vision'){
      const a=rotation(item.t)*D2R;
      const points=structuredClone(item.points);
      // Rotate the visible tag geometry. Pinch distance and the aim/occlusion history
      // still come from the original camera generator. No rigid object marker is supplied.
      const x0=points.thumb&&points.index?(points.thumb.x+points.index.x)/2:320;
      for(const [j,role] of ['thumb','index'].entries()){
        if(!points[role])continue;
        const p=points[role], dx=p.x-x0,dy=p.y-180,phi=a+irregular(item.t,j)*D2R;
        const displaced={x:x0+dx*Math.cos(phi)-dy*Math.sin(phi),y:180+dx*Math.sin(phi)+dy*Math.cos(phi)};
        // Preserve off-target/single-digit translations on the original coordinates.
        points[role]={...p,...displaced};
        // The sensor measures its own marker yaw. Opening, rolling and mount slip can
        // change its relationship to the inter-marker vector used as our command axis.
        const flex=smooth(item.t,scene.closeStart,scene.touchAt)-smooth(item.t,scene.breakAt,scene.breakAt+110);
        const disturbed=id==='tag-shift'&&j===1?18*smooth(item.t,scene.touchAt-60,scene.touchAt+40):0;
        const yawNoise=2*(opticalRng()+opticalRng()+opticalRng()-1.5);
        points[role].yawDeg=rotation(item.t)+irregular(item.t,j)+(j?-26:41)+(j?6:-9)*flex+disturbed+yawNoise;
      }
      if(id==='both-dark'&&!points.thumb)delete points.index;
      stream.push({...item,points});
    }else if(item.kind==='imu'&&(item.role==='thumb'||item.role==='index')){
      const j=Number(item.role==='index'), prev=item.t-item.period;
      const delta=rotation(item.t)-rotation(prev)+irregular(item.t,j)-irregular(prev,j);
      stream.push({...item,dps:scale[j]*1000*delta/item.period+bias[j]+(rng()-.5)*5});
    }
  }
  // The sustained brush and intended ordinary pinch can have identical observed input.
  return {stream,target,truth:intention,negative:scene.negative||id==='sustained-brush',
    end:scene.end,touch:scene.touchAt,separation:scene.breakAt,stationary:id==='common-slip'};
}
export function run(scene,mode,gain) {
  const clutch=mode==='old'?new ContactClutch(110,40):new PrecisionClutch(32);
  const fusion=mode==='old'?new TurnFusion({roles:['thumb','index']}):new PrecisionTurn();
  const history=new EdgeHistory();
  const marker=new MarkerHeading();
  let displayed=0,held=false,startPose=null,startOutput=0,i=0,ce=0;
  let grabbed=null, released=null, grabs=0, losses=0, peak=0, errors=[], demand=0,live=0;
  let grabJump=0,releaseJump=0;
  function angle(at){const x=fusion.at(at);return x.ageMs!==null && x.ageMs<=150 && x.status!=='expired'?x.angleDeg:null;}
  function update(at) {
    if(!held)return;
    const pose=angle(at);
    if(pose===null){
      // Suspend and reanchor without applying unknown movement when the view returns.
      startPose=null;
    }else if(startPose===null){startPose=pose;startOutput=displayed;}
    else displayed=startOutput+gain*(pose-startPose);
  }
  function transitions(){
    while(ce<clutch.events.length){
      const {type,at}=clutch.events[ce++];
      if(type==='grab'){
        grabs++;
        held=true;startPose=angle(at);startOutput=displayed;
        if(mode==='edges' && startPose!==null){
          const edgePose=history.read(true,at,'pose');
          if(edgePose!==null){grabJump=Math.abs(gain*(startPose-edgePose));startPose=edgePose;}
        }
        if(grabbed===null)grabbed=at;
      }else if(type==='release'||type==='loss'){update(at);
        if(type==='release'&&mode==='edges'){
          const edgeOutput=history.read(false,at,'output');
          if(edgeOutput!==null){releaseJump=Math.abs(edgeOutput-displayed);displayed=edgeOutput;}
        }
        held=false;startPose=null;
        if(type==='loss')losses++;else if(released===null)released=at;
      }
    }
  }
  for(let t=0;t<scene.end;t+=1000/120){
    while(i<scene.stream.length && scene.stream[i].at<=t){
      const e=scene.stream[i++];
      if(e.kind==='imu')fusion.imu({role:e.role,t:e.t,dps:e.dps,epoch:1},e.at);
      if(e.kind==='vision'){
        const {thumb,index}=e.points;
        if(mode==='marker'){
          const fix=marker.observe(e);
          if(fix)fusion.optical({t:e.t,angleDeg:fix.angleDeg},e.at);
        }else if(thumb&&index){
          const heading=Math.atan2(index.y-thumb.y,index.x-thumb.x)/D2R;
          fusion.optical({t:e.t,angleDeg:heading},e.at);
        }
      }
      history.contact(e);clutch.input(e);transitions();
    }
    clutch.tick?.(t);transitions();update(t);history.capture(t,angle(t),displayed,held);
    peak=Math.max(peak,Math.abs(displayed));
    if(t>=scene.touch&&t<=scene.separation+80){
      errors.push(Math.abs(displayed-scene.truth(t)));
      if(t<=scene.separation){demand++;if(held&&angle(t)!==null)live++;}
    }
  }
  const finalError=Math.abs(displayed-scene.truth(scene.end));
  return {negative:scene.negative, stationary:scene.stationary,grabbed:grabbed!==null,
    released:released!==null,uninterrupted:grabs===1&&grabbed>=scene.touch&&grabbed<scene.separation&&
      released!==null&&released>=scene.separation&&losses===0,
    endError:finalError,peak,errors,demand,live,grabJump,releaseJump,peakStroke:Math.abs(scene.target)/gain};
}
export function statistics(rows){
  const rotating=rows.filter(r=>!r.negative&&!r.stationary);
  const still=rows.filter(r=>r.stationary), negatives=rows.filter(r=>r.negative);
  const tolerance=2*Math.asin(1/100)/D2R;
  return {turnTrials:rotating.length,completed:rotating.filter(r=>r.uninterrupted).length,
    completedWithin1mm:rotating.filter(r=>r.uninterrupted&&r.endError<=tolerance).length,
    endErrorP95Deg:q(rotating.map(r=>r.endError),.95),endErrorMedianDeg:q(rotating.map(r=>r.endError),.5),
    movingErrorP95Deg:q(rotating.flatMap(r=>r.errors),.95),activeFraction:rotating.reduce((s,r)=>s+r.live,0)/rotating.reduce((s,r)=>s+r.demand,0),
    grabCorrectionP95Deg:q(rotating.map(r=>r.grabJump),.95),releaseCorrectionP95Deg:q(rotating.map(r=>r.releaseJump),.95),
    negativeTrials:negatives.length,unwanted:negatives.filter(r=>r.grabbed).length,
    stationaryTrials:still.length,stationaryPeakP95Deg:q(still.map(r=>r.peak),.95)};
}
function main(){
const rows=[];const results={};
for(const mode of ['old','revised','edges','marker'])for(const gain of [1,.25]){
  const block=[];
  for(const id of [...ids,...opticalStress])for(const seed of seeds)for(const profile of ['early','wait']){
    const s=trial(id,seed,gain,profile);
    const r=run(s,mode,gain);
    assert.ok(r.errors.length>0&&Number.isFinite(r.endError));
    block.push({...r,id,seed,profile});
    const {errors,...row}=r;
    rows.push({id,seed,profile,mode,gain,...row,withinTrialP95:q(errors,.95)});
  }
  const key=mode+(gain===1?'Direct':'Fine');
  results[key]={all:statistics(block.filter(r=>ids.includes(r.id)))};
  for(const id of [...ids,...opticalStress,'early','wait']){
    const subset=block.filter(r=>r.id===id||(r.profile===id&&ids.includes(r.id)));
    results[key][id]=statistics(subset);
  }
}
for(const seed of seeds){
  const one=trial('ordinary',seed,1,'wait'), two=trial('sustained-brush',seed,1,'wait');
  assert.deepEqual(one.stream,two.stream);
}
assert.equal(rows.length,(ids.length+opticalStress.length)*seeds.length*2*8);
const dir=fileURLToPath(new URL('.',import.meta.url));
fs.writeFileSync(dir+'results.json',JSON.stringify({synthetic:true,seeds,perPolicy:ids.length*seeds.length*2,additionalStressPerPolicy:opticalStress.length*seeds.length*2,results},null,2)+'\n');
fs.writeFileSync(dir+'trials.jsonl',rows.map(r=>JSON.stringify(r)).join('\n')+'\n');
console.table(Object.fromEntries(Object.entries(results).map(([k,v])=>[k,v.all])));
}
if(process.argv[1] && fileURLToPath(import.meta.url)===resolve(process.argv[1])) main();
