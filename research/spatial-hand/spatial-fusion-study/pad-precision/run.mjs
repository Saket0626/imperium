import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {ContactClutch} from '../grab/grasp-policy.mjs';
import {makeTrial, suites} from '../grab/scenarios.mjs';
import {PrecisionClutch} from './precision-clutch.mjs';

const oldScenarios = suites.map(([name]) => name);
const challenges = [
  'high-off-target','same-image-other-depth','same-input-unintended','brush48','brush80',
  'pad-dead','pad-stuck-from-start','pad-stuck-after-touch','pad-stream-stops-held',
  'whole-hand-moves-hidden','oblique-single','remount','outage-recovery-held',
  'one-sample-open-glitch','three-sample-open-glitch'
];
function scenario(name, seed, options={}) {
  if (oldScenarios.includes(name)) return makeTrial(name, seed, options);
  const positive = ['pad-dead','pad-stuck-from-start','pad-stuck-after-touch',
    'pad-stream-stops-held','oblique-single','remount','outage-recovery-held',
    'one-sample-open-glitch','three-sample-open-glitch'].includes(name);
  const s = makeTrial(name==='oblique-single'?'hidden-close-short':'ordinary',seed,options);
  const shiftAt=s.touchAt-52, axis=65*Math.PI/180;
  s.id=name;
  s.negative=!positive;
  const amended=[];
  for (const e of s.inputs) {
    if (e.kind==='vision') {
      if(name==='high-off-target') for(const p of Object.values(e.points)) p.y+=76;
      if(name==='oblique-single') for(const p of Object.values(e.points)){
        const x=p.x-320,y=p.y-180;
        p.x=320+Math.cos(axis)*x-Math.sin(axis)*y;
        p.y=180+Math.sin(axis)*x+Math.cos(axis)*y;
      }
      if(name==='remount') for(const [digit,p] of Object.entries(e.points)){
        p.x+=digit==='thumb'?-5:8;
        p.y+=6;
      }
      if(name==='whole-hand-moves-hidden'&&e.t>=shiftAt) {
        if(e.t<s.touchAt+170){delete e.points.thumb;delete e.points.index;}
        else for(const p of Object.values(e.points)) p.x+=80;
      }
    }
    if (e.kind==='contact') {
      if(name==='pad-dead') e.pressed=false;
      if(name==='pad-stuck-from-start') e.pressed=true;
      if(name==='pad-stuck-after-touch'&&e.t>=s.touchAt+22&&!s.contactDead) e.pressed=true;
      if(name==='pad-stream-stops-held'&&e.t>=s.touchAt+100) continue;
      if(name==='outage-recovery-held'&&e.t>=s.touchAt+100&&e.t<s.touchAt+174) continue;
      const glitchMs=name==='one-sample-open-glitch'?8:name==='three-sample-open-glitch'?24:0;
      if(glitchMs&&e.t>=s.touchAt+114&&e.t<s.touchAt+114+glitchMs) e.pressed=false;
      const extended=name==='brush48'?48:name==='brush80'?80:0;
      if(extended&&e.t>=s.touchAt+extended) e.pressed=false;
    }
    amended.push(e);
  }
  s.inputs=amended;
  return s;
}
function deliver(impl, scene, radioInterval=0) {
  const seq=scene.inputs.filter(e=>e.kind!=='imu'||['thumb','index'].includes(e.role)).map(e=>{
    if(!radioInterval || e.kind!=='contact')return e;
    const phase=scene.seed%radioInterval;
    const at=phase+Math.ceil((e.t-phase)/radioInterval)*radioInterval+4;
    return {...e,at};
  }).sort((a,b)=>a.at-b.at || a.t-b.t);
  let tick=0;
  for(const e of seq) {
    while(tick<=e.at){impl.tick?.(tick);tick+=4;}
    impl.input(e);
  }
  while(tick<=scene.end+45){impl.tick?.(tick);tick+=4;}
  return impl.events;
}
function score(scene,mode,events) {
  const starts=events.filter(e=>e.type==='grab');
  const grab=starts.find(e=>e.at>=scene.touchAt&&e.at<scene.breakAt);
  const finish=grab?events.find(e=>e.at>grab.at&&['loss','release','grab'].includes(e.type)):null;
  const release=finish?.type==='release'&&finish.at>=scene.breakAt&&finish.at<=scene.end?finish:null;
  const preview=events.find(e=>e.type==='preview'&&e.at>=scene.touchAt&&e.at<scene.breakAt);
  return {id:scene.id,seed:scene.seed,mode,negative:scene.negative,grab:grab?.at??null,release:release?.at??null,
    grabDelay:grab?grab.at-scene.touchAt:null,releaseDelay:release?release.at-scene.breakAt:null,
    previewDelay:preview?preview.at-scene.touchAt:null,activated:starts.length>0,
    loss:events.some(e=>e.type==='loss'),earlyRelease:finish?.type==='release'&&finish.at<scene.breakAt,
    duplicate:starts.length>1,stuck:starts.length>0&&!events.some(e=>e.type==='release'||e.type==='loss')};
}
function quant(v,p) {
  if(!v.length)return null;
  const a=[...v].sort((a,b)=>a-b);
  return Number(a[Math.ceil(p*a.length)-1].toFixed(2));
}
function stats(rows) {
  const pos=rows.filter(r=>!r.negative),neg=rows.filter(r=>r.negative);
  const delays=(key)=>pos.map(r=>r[key]).filter(x=>x!==null);
  return {positive:pos.length,acquired:pos.filter(r=>r.grab!==null).length,completed:pos.filter(r=>r.release!==null).length,
    negative:neg.length,unwanted:neg.filter(r=>r.activated).length,suppressed:pos.filter(r=>r.grab===null).length,
    lossPositive:pos.filter(r=>r.loss).length,undetectedStuck:pos.filter(r=>r.stuck).length,
    prematureRelease:pos.filter(r=>r.earlyRelease).length,duplicate:pos.filter(r=>r.duplicate).length,
    grabMedian:quant(delays('grabDelay'),.5),grabP95:quant(delays('grabDelay'),.95),
    releaseMedian:quant(delays('releaseDelay'),.5),releaseP95:quant(delays('releaseDelay'),.95),
    previewMedian:quant(delays('previewDelay'),.5),previewP95:quant(delays('previewDelay'),.95)};
}
function batch(names,first,count,radioInterval=0,thresholds=[24,32,40]){
  const rows=[];
  for(let seed=first;seed<first+count;seed++)for(const id of names){
    const scene=scenario(id,seed);
    for(const [mode,impl] of [['fast',new ContactClutch()],['deliberate',new ContactClutch(110,40)],
      ...(thresholds.includes(32)?[['guard32padOnly',new PrecisionClutch(32,undefined,{guardRelease:false})]]:[]),
      ...thresholds.map(n=>['guard'+n,new PrecisionClutch(n)])]){
      rows.push(score(scene,mode,deliver(impl,scene,radioInterval)));
    }
  }
  return rows;
}
function summary(rows) {
  const modes=[...new Set(rows.map(r=>r.mode))];
  const byMode=r=>Object.fromEntries(modes.map(m=>[m,stats(r.filter(x=>x.mode===m))]));
  const byScene=Object.fromEntries([...new Set(rows.map(r=>r.id))].map(name=>[name,byMode(rows.filter(r=>r.id===name))]));
  const paired={};
  const targets=new Map(rows.filter(r=>r.mode==='deliberate').map(r=>[r.id+'/'+r.seed,r]));
  for(const mode of modes){
    const shared=rows.filter(r=>r.mode===mode&&!r.negative&&r.grab!==null&&targets.get(r.id+'/'+r.seed).grab!==null);
    const change=shared.map(r=>targets.get(r.id+'/'+r.seed).grab-r.grab);
    paired[mode]={n:shared.length,medianMsEarlier:quant(change,.5),p05MsEarlier:quant(change,.05),p95MsEarlier:quant(change,.95)};
  }
  return {overall:byMode(rows),byScene,paired};
}
const dev=batch(oldScenarios,1301,36);
const development=summary(dev);
const eligible=[24,32,40].filter(n=>development.overall['guard'+n].unwanted===0);
assert.ok(eligible.length,'Development criterion: no actions on original negative cases.');
eligible.sort((a,b)=>development.overall['guard'+b].completed-development.overall['guard'+a].completed ||
                     development.overall['guard'+a].grabMedian-development.overall['guard'+b].grabMedian);
const chosen=eligible[0];
// Separately report a longer dwell alternative for reversible/high-consequence interaction design.
// It is a duration sensitivity, never counted as the frozen candidate or as independent evidence.
const old=batch(oldScenarios,2501,96,0,[chosen,88]);
const stress=batch(challenges,2501,96,0,[chosen,88]);
const radio=batch(oldScenarios,2501,96,30,[chosen,88]);
const finalOld=batch(oldScenarios,4501,96,0,[chosen,88]);
const finalStress=batch(challenges,4501,96,0,[chosen,88]);
const finalRadio=batch(oldScenarios,4501,96,30,[chosen,88]);
for(const id of ['same-image-other-depth','same-input-unintended']){
  for(const seed of [2501,2532,2596]) assert.deepEqual(scenario(id,seed).inputs,scenario('ordinary',seed).inputs);
}
const data={schema:1,synthetic:true,developmentSeeds:[1301,1336],testSeeds:[2501,2596],chosenDwellMs:chosen,
  development,nominal:summary(old),extraChallenges:summary(stress),combined:summary([...old,...stress]),radioBatched30ms:summary(radio),
  finalSeeds:[4501,4596],finalNominal:summary(finalOld),finalStress:summary(finalStress),finalRadio30:summary(finalRadio)};
writeFileSync(new URL('results.json',import.meta.url),JSON.stringify(data,null,2)+'\n');
for(const [name,group] of [['original cases',data.nominal],['additional challenges',data.extraChallenges],['slower radio',data.radioBatched30ms]]) {
  console.log(name);console.table(group.overall);
}
console.log('selected dwell',chosen,'paired',data.nominal.paired);
