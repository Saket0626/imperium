import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,writeFileSync,readFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {replay,normalize} from './replay.mjs';
const zero=712345678000, ns=t=>zero+t*1e6;
function logs({fault=false,hide=false,silent=false}={}) {
  const pad=[{kind:'header',schema:1,mode:'usb',host_monotonic_ns:ns(0)}];
  let start=0,seg=1;
  for(let t=0;t<=540;t+=8){
    if(t===0||fault&&t===224) {
      if(t>0){seg++;start=t;}
      pad.push({kind:'boundary',segment:seg,reason:t===0?'board_boot':'duplicate_or_reset',host_monotonic_ns:ns(t+4)});
    }
    if(silent&&t>210)break;
    pad.push({kind:'sample',segment:seg,seq:(t-start)/8,board_us:t*1000,segment_elapsed_us:(t-start)*1000,
      pressed_raw:t>=112&&t<320,host_monotonic_ns:ns(t+4)});
  }
  pad.push({kind:'end',host_monotonic_ns:ns(542),reason:'duration'});
  const optical=[{kind:'header',schema:1,mode:'camera',clock:'time.monotonic_ns'}];
  for(let t=0;t<=528;t+=24){
    const tags={thumb:{id:2,center_px:[600,360],edge_min_px:48},index:{id:11,center_px:[680,360],edge_min_px:48}};
    if(hide)delete tags.thumb;
    optical.push({kind:'frame',seq:t/24+1,host_return_ns:ns(t+3),host_features_ready_ns:ns(t+8),width_px:1280,height_px:720,
      hand:tags,gesture:hide?null:{span_px:80,angle_deg:(t-180)*.1},reference:{id:37,heading_deg:8+(t-180)*.1}});
  }
  optical.push({kind:'end',reason:'duration'});
  return {pad,optical};
}
const opt={sameHostSession:true};
test('same host replay joins normalized tag packets and actual pad logger schema',()=>{
  const {pad,optical}=logs(),r=replay(pad,optical,{...opt,labels:{clock:'ms_from_overlap_start',reference:'independent fixture',
    trials:[{id:'hold',startMs:50,endMs:450,intended:true,touchMs:101,releaseMs:310}]}});
  assert.deepEqual(r.events.map(e=>e.type),['preview','grab','release']);
  assert.equal(r.timing.originHostMonotonicNs,ns(8));
  assert.deepEqual(r.events.map(e=>e.at),[116,140,340]);
  assert.equal(r.labels.completed,1);assert.equal(r.labels.trials[0].firstGrabOffsetMs,39);
  assert.equal(r.relativePlanarKnobAngle.p95Deg,0);assert.ok(r.relativePlanarKnobAngle.sampleCount>3);
  assert.equal(r.coverage.bothFramePct,100);assert.equal(r.heldAtOverlapEnd,false);
  assert.equal(r.labels.trials[0].firstReleaseOffsetMs,30);
});
test('clock origin mismatch or file-decoded video requires an independent synchronization workflow',()=>{
  const {pad,optical}=logs();
  assert.throws(()=>replay(pad,optical),/same host/);
  const file=structuredClone(optical);file[0].mode='video';
  assert.throws(()=>replay(pad,file,opt),/Expected one schema/);
  const off=structuredClone(optical);
  for(const r of off.filter(x=>x.kind==='frame')){r.host_return_ns+=1e12;r.host_features_ready_ns+=1e12;}
  assert.throws(()=>replay(pad,off,opt),/No overlapping/);
});
test('board reset while pressed loses ownership once and cannot reacquire until open',()=>{
  const {pad,optical}=logs({fault:true});
  const r=replay(pad,optical,opt);
  assert.deepEqual(r.events.map(e=>e.type),['preview','grab','loss']);
  assert.equal(r.events.at(-1).reason,'duplicate_or_reset');
  assert.equal(r.coverage.relativeAngleSamples>0,true);
});
test('source silence with continued camera observations is a loss and cannot count as release',()=>{
  const {pad,optical}=logs({silent:true});
  const r=replay(pad,optical,opt);
  assert.deepEqual(r.events.map(e=>e.type),['preview','grab','loss']);
  assert.equal(r.heldAtOverlapEnd,false);
});
test('single marker calibration is opt-in; references never influence decisions',()=>{
  const {pad,optical}=logs({hide:true});
  const paired=replay(pad,optical,opt);assert.equal(paired.events.length,0);assert.equal(paired.coverage.one,paired.coverage.frames);
  const single=replay(pad,optical,{...opt,allowSingle:true});
  assert.equal(single.events.filter(x=>x.type==='grab').length,1);
  for(const f of optical)if(f.kind==='frame')f.reference=null;
  assert.deepEqual(replay(pad,optical,{...opt,allowSingle:true}).events,single.events);
});
test('apply a uniform transform with letterboxing to a 4:3 frame',()=>{
  const point=normalize({index:{id:11,center_px:[0,0],edge_min_px:48}},640,480,true).index;
  assert.deepEqual(point,{x:80,y:0,size:36});
});
test('reject malformed inputs and impossible ground-truth windows',()=>{
  const {pad,optical}=logs(),opts={...opt,labels:{clock:'ms_from_overlap_start',reference:'independent fixture',
    trials:[{id:'bad',startMs:80,endMs:650,intended:true}]}};
  assert.throws(()=>replay(pad,optical,opts),/labelled trial/);
  optical[1].hand.thumb.id=11;
  assert.throws(()=>replay(pad,optical,opt),/Malformed/);
});
test('packets arriving in the same USB read keep board spacing and common delivery',()=>{
  const {pad,optical}=logs();
  for(const s of pad.filter(x=>x.kind==='sample'))
    s.host_monotonic_ns=ns(4+Math.ceil(s.seq/3)*24);
  // Last sample in the synthetic serial batch can arrive just past the nominal stop.
  pad.at(-1).host_monotonic_ns=ns(558);
  const r=replay(pad,optical,opt);
  assert.equal(r.events.filter(x=>x.type==='grab').length,1);
  assert.equal(r.coverage.padSamplesWithRejectedSourceTime,0);
  assert.ok(r.timing.residualPadAgeProxyP95Ms>=16);
});
test('CLI reads both JSONL files without opening devices and preserves existing evidence',()=>{
  const dir=mkdtempSync(join(tmpdir(),'vance-pair-')), {pad,optical}=logs();
  try {
    const pp=join(dir,'pad.jsonl'),op=join(dir,'optical.jsonl'),out=join(dir,'result.json');
    writeFileSync(pp,pad.map(x=>JSON.stringify(x)).join('\n')+'\n');
    writeFileSync(op,optical.map(x=>JSON.stringify(x)).join('\n')+'\n');
    const cmd=[fileURLToPath(new URL('./replay.mjs',import.meta.url)),'--pad',pp,'--optics',op,'--out',out,'--same-host-session'];
    assert.equal(spawnSync(process.execPath,cmd).status,0);
    const before=readFileSync(out,'utf8');
    assert.equal(JSON.parse(before).events.length,3);
    assert.equal(spawnSync(process.execPath,cmd).status,1);
    assert.equal(readFileSync(out,'utf8'),before);
  } finally {rmSync(dir,{recursive:true,force:true});}
});
