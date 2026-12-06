import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {HandEngine} from '../../spatial-A5/runtime/handlab/engine.mjs';
import {AperturePreview,ContactClutch,OpticallyConfirmed} from './grasp-policy.mjs';
import {makeTrial,suites} from './scenarios.mjs';
const dir=path.dirname(fileURLToPath(import.meta.url));
const roles=['thumb','index','middle','ring','little'];
const q=(a,p)=>{if(!a.length)return null;const b=a.slice().sort((x,y)=>x-y);return Math.round(10*b[Math.ceil(b.length*p)-1])/10;};
function execute(scene){
 const camera=new HandEngine(),cameraEvents=[],contact=new ContactClutch(),shortContact=new ContactClutch(55),deliberate=new ContactClutch(110,40);
 const variants={cv:new AperturePreview([]),index:new AperturePreview(['index']),pinch:new AperturePreview(['thumb','index']),five:new AperturePreview(roles)};
 const guarded=Object.fromEntries(Object.entries(variants).map(([k,p])=>[k+'Confirmed',new OpticallyConfirmed(p)]));
 let i=0;
 for(let now=0;now<=scene.end+20;now+=1000/120){
   while(i<scene.inputs.length&&scene.inputs[i].at<=now){
     const e=scene.inputs[i++];
     if(e.kind==='vision'){const s=camera.update({schema:1,seq:e.seq,t_ms:e.t,width:640,height:360,points:e.points});if(s.event)cameraEvents.push({type:s.event,at:e.at});for(const g of Object.values(guarded))g.input(e,s.event);}
     for(const v of Object.values(variants))v.input(e);
     contact.input(e);shortContact.input(e);deliberate.input(e);
   }
   for(const v of Object.values(variants))v.tick(now);
 }
 return {A5:cameraEvents,...Object.fromEntries(Object.entries({...variants,...guarded}).map(([n,v])=>[n,v.events])),contact:contact.events,contact55:shortContact.events,deliberate:deliberate.events};
}
function record(scene,mode,events){
 const grasps=events.filter(e=>e.type==='grab'),grab=grasps.find(e=>e.at>=scene.closeStart&&e.at<scene.breakAt);
 const endOfHold=grab?events.find(e=>e.at>grab.at&&['loss','release','grab'].includes(e.type)):undefined;
 const release=endOfHold?.type==='release'?endOfHold:undefined;
 return {id:scene.id,seed:scene.seed,mode,negative:scene.negative,dead:scene.contactDead,touch:scene.touchAt,break:scene.breakAt,grab:grab?.at??null,release:release?.at??null,
         any:grasps.length>0,grabs:grasps.length,loss:events.some(e=>e.type==='loss'),events};
}
function summarize(rows){
 const positive=rows.filter(r=>!r.negative),negative=rows.filter(r=>r.negative);
 const matched=positive.filter(r=>r.grab!==null),released=matched.filter(r=>r.release!==null);
 const g=matched.map(r=>r.grab-r.touch),l=released.map(r=>r.release-r.break);
 return {positive:positive.length,acquired:matched.length,missed:positive.length-matched.length,beforeTouch:g.filter(x=>x<0).length,moreThan20msEarly:g.filter(x=>x< -20).length,
         medianGrabMs:q(g,.5),p95GrabMs:q(g,.95),released:released.length,medianReleaseMs:q(l,.5),p95ReleaseMs:q(l,.95),
         unwantedTrials:negative.length,unwanted:negative.filter(r=>r.any).length,duplicatePositive:positive.filter(r=>r.grabs>1).length,lossPositive:positive.filter(r=>r.loss).length};
}
function experiment(options,seeds=72){
 const rows=[];for(const [id] of suites){
  for(let s=1;s<=seeds;s++){
   const scene=makeTrial(id,1000+s,options);
   for(const [mode,events] of Object.entries(execute(scene)))rows.push(record(scene,mode,events));
  }
 }
 return rows;
}
const rows=experiment({}),modes=[...new Set(rows.map(r=>r.mode))];
for(let s=1001;s<=1072;s++){
 const a=makeTrial('ordinary',s),b=makeTrial('air-twin',s);
 assert.deepEqual(a.inputs.filter(e=>e.kind!=='contact'),b.inputs.filter(e=>e.kind!=='contact'));
}
function comparisons(rows){
 const a5=new Map(rows.filter(r=>r.mode==='A5'&&!r.negative).map(r=>[r.id+r.seed,r]));
 const result={};for(const m of modes){
   const x=rows.filter(r=>!r.negative&&r.mode===m&&r.grab!==null&&a5.get(r.id+r.seed)?.grab!=null);
   result[m]={n:x.length,medianEarlierGrabMs:q(x.map(r=>a5.get(r.id+r.seed).grab-r.grab),.5),
    medianEarlierReleaseMs:q(x.filter(r=>r.release!==null&&a5.get(r.id+r.seed).release!==null).map(r=>a5.get(r.id+r.seed).release-r.release),.5)};
 }
 return result;
}
const byMode=Object.fromEntries(modes.map(m=>[m,summarize(rows.filter(r=>r.mode===m))]));
const byScene=Object.fromEntries(suites.map(([id])=>[id,Object.fromEntries(modes.map(m=>[m,summarize(rows.filter(r=>r.mode===m&&r.id===id))]))]));
const variants={fasterCamera:{cameraHz:90},slowRadio:{radioDelay:35},unreliableClosure:{contactFail:.15}};
const sensitivity={};for(const [study,options] of Object.entries(variants)){
 const rs=experiment(options,24);sensitivity[study]=Object.fromEntries(modes.map(m=>[m,summarize(rs.filter(r=>r.mode===m))]));
}
const engineFile=fileURLToPath(new URL('../../spatial-A5/runtime/handlab/engine.mjs',import.meta.url));
const fingerprint=createHash('sha256').update(fs.readFileSync(engineFile)).digest('hex');
function compareModes(reference,candidate){
 const ref=new Map(rows.filter(r=>r.mode===reference&&!r.negative).map(r=>[r.id+r.seed,r]));
 const pair=rows.filter(r=>r.mode===candidate&&!r.negative&&r.grab!==null&&ref.get(r.id+r.seed).grab!==null);
 const deltas=pair.map(r=>ref.get(r.id+r.seed).grab-r.grab);
 return {reference,candidate,sharedAcquisitions:pair.length,medianEarlierMs:q(deltas,.5),p05EarlierMs:q(deltas,.05),p95EarlierMs:q(deltas,.95)};
}
const incrementalComparisons=[['cv','pinch'],['pinch','five'],['cvConfirmed','pinchConfirmed'],['pinchConfirmed','fiveConfirmed'],['contact','deliberate']].map(([a,b])=>compareModes(a,b));
for(const entry of Object.values(byMode)){assert.equal(entry.positive,504);assert.equal(entry.unwantedTrials,360);assert.ok(entry.released<=entry.acquired);}
const result={synthetic:true,hardwareCaptured:false,A5EngineSHA256:fingerprint,seeds:72,startSeed:1001,scenes:suites.length,byMode,byScene,matchedDifferences:comparisons(rows),incrementalComparisons,sensitivitySeeds:24,sensitivityAssumptions:variants,sensitivity};
fs.writeFileSync(path.join(dir,'summary.json'),JSON.stringify(result,null,2)+'\n');
fs.writeFileSync(path.join(dir,'trials.ndjson'),rows.map(r=>JSON.stringify(r)).join('\n')+'\n');
console.table(byMode);console.table(result.matchedDifferences);
