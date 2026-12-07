import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {compare} from './compare.mjs';
import {decodeRadio} from './radio.mjs';
const origin=700000000000, ns=t=>origin+1e6*t;
const c={target:{x:319.5,y:179.5,radius:46.8},gain:.25,referenceSign:1,mountCheck:'test fixture',
  thumb:{chipId:'1234567890abcdef',turn:{axis:2,sign:1},opening:{axis:1,sign:1}},
  index:{chipId:'0123456789abcdef',turn:{axis:2,sign:1},opening:{axis:1,sign:1}}};
const opts={sameHostSession:true,cameraAgeMs:0,bleDelayMs:0};
function setup(){
  const pad=[{kind:'header',schema:1,mode:'usb',host_monotonic_ns:ns(0)},
    {kind:'boundary',segment:1,reason:'board_boot',host_monotonic_ns:ns(0)}];
  for(let t=0;t<=760;t+=8)pad.push({kind:'sample',segment:1,seq:t/8,board_us:t*1000,segment_elapsed_us:t*1000,pressed_raw:t>=280&&t<504,host_monotonic_ns:ns(t)});
  pad.push({kind:'end',host_monotonic_ns:ns(768)});
  const optics=[{kind:'header',schema:1,mode:'camera',clock:'time.monotonic_ns'}];
  const radio=[{kind:'header',schema:1,mode:'a5-radio',clock:'time.monotonic_ns',host_monotonic_ns:ns(0)}];
  for(let t=0;t<=750;t+=10){
    const a=Math.max(0,t-280)*.08, v=a*Math.PI/180;
    if(t%20===0){
      const tag=(sign,id)=>({id,center_px:[320+sign*20*Math.cos(v),180+sign*20*Math.sin(v)],edge_min_px:24});
      optics.push({kind:'frame',seq:t/20,width_px:640,height_px:360,host_return_ns:ns(t),host_features_ready_ns:ns(t+1),
        hand:{thumb:tag(-1,2),index:tag(1,11)},reference:{id:37,heading_deg:a}});
    }
    const role=id=>({state:'fresh',identityVerified:true,chipId:id,sequence:t/10,biasReady:true,integrationEpoch:3,session:1,integratedDeg:[0,0,a],ageMs:0});
    radio.push({kind:'snapshot',host_monotonic_ns:ns(t+2),bridgeId:'fixture',localSseDelayMs:0,roles:{thumb:role(c.thumb.chipId),index:role(c.index.chipId)}});
  }
  radio.push({kind:'end',host_monotonic_ns:ns(755),reason:'duration'});
  return {pad,optics,radio};
}
test('paired real-schema pipeline exposes conditional reference errors and coverage; blind reference does not influence controllers',()=>{
  const {pad,optics,radio}=setup(), a=compare(pad,optics,radio,c,opts);
  assert.ok(a.coverage.scoredWithRelative>0);assert.equal(a.adaptive.grabs,1);
  assert.ok(a.adaptive.relativeTicks>0);assert.equal(a.cameraAnchored.relativeTicks,0);
  for(const f of optics)delete f.reference;
  const b=compare(pad,optics,radio,c,opts);
  assert.equal(b.adaptive.grabs,a.adaptive.grabs);assert.equal(b.adaptive.relativeTicks,a.adaptive.relativeTicks);
  assert.equal(b.adaptive.pairedAbsoluteErrorP95Deg,null);assert.equal(b.relativeImprovementEvaluable,false);
});
test('stale, wrong board, reset, duplicate and sequence gaps never generate spurious angular samples',()=>{
  const {radio}=setup(), base=decodeRadio(radio,c,origin,0);
  const r=radio[3];r.roles.thumb.chipId=c.index.chipId;radio[5].roles.index.sequence=radio[4].roles.index.sequence;
  for(let i=11;i<radio.length-1;i++)radio[i].roles.index.integrationEpoch=4;
  radio[18].localSseDelayMs=100;
  const x=decodeRadio(radio,c,origin,0);assert.ok(x.entries.length<base.entries.length);
  assert.ok(x.entries.some(e=>e.reason==='index_new_epoch'));assert.ok(x.entries.some(e=>e.reason==='thumb_identity_lost'));
  assert.ok(x.counters.index.duplicate);assert.ok(x.counters.index.gap);assert.ok(x.counters.index.staleOrUnusable);
});
test('missing radio yields optical-only support and no claim of improving it; validates clocks and axes',()=>{
  const {pad,optics,radio}=setup();for(const r of radio)if(r.kind==='snapshot')r.roles={};
  const a=compare(pad,optics,radio,c,opts);
  assert.equal(a.coverage.gyroSamples.index,0);assert.equal(a.adaptive.relativeTicks,0);assert.equal(a.adaptive.grabs,1);
  assert.equal(a.relativeImprovementEvaluable,false);
  assert.throws(()=>compare(pad,optics,radio,c,{...opts,sameHostSession:false}),/same host/);
  const bad=structuredClone(c);bad.index.turn.axis=4;assert.throws(()=>decodeRadio(radio,bad,origin,0),/axis/);
  const shifted=radio.map(r=>({...r,host_monotonic_ns:r.host_monotonic_ns+1e12}));
  assert.throws(()=>compare(pad,optics,shifted,c,opts),/overlap/);
});
test('bridge restart while held ends ownership; a foil pad held closed cannot silently reacquire',()=>{
  const {pad,optics,radio}=setup();
  for(let i=39;i<radio.length-1;i++)radio[i].bridgeId='fixture-restarted';
  const r=compare(pad,optics,radio,c,opts);
  assert.equal(r.coverage.boundaries.radio_bridge_restart,1);
  for(const policy of [r.cameraAnchored,r.adaptive]){
    assert.equal(policy.grabs,1);assert.equal(policy.losses,1);assert.equal(policy.releases,0);
  }
});
test('standalone CLI reads three captured formats, requires explicit settings, and preserves an earlier output',()=>{
  const dir=mkdtempSync(join(tmpdir(),'dial-bench-'));
  try{
    const {pad,optics,radio}=setup(), out=join(dir,'result.json');
    for(const [key,lines] of Object.entries({pad,optics,radio})){
      writeFileSync(join(dir,key+'.jsonl'),lines.map(line=>JSON.stringify(line)).join('\n'));
    }
    writeFileSync(join(dir,'c.json'),JSON.stringify(c));
    const args=[fileURLToPath(new URL('./compare.mjs',import.meta.url)),
      '--pad',join(dir,'pad.jsonl'),'--optics',join(dir,'optics.jsonl'),'--radio',join(dir,'radio.jsonl'),
      '--calibration',join(dir,'c.json'),'--out',out,'--same-host-session','--camera-age-ms','0','--ble-delay-ms','0'];
    assert.equal(spawnSync(process.execPath,args).status,0);
    const first=readFileSync(out,'utf8');assert.ok(JSON.parse(first).relativeImprovementEvaluable);
    assert.notEqual(spawnSync(process.execPath,args).status,0);assert.equal(readFileSync(out,'utf8'),first);
  }finally{rmSync(dir,{recursive:true,force:true});}
});
