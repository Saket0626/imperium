import {readFileSync,writeFileSync} from 'node:fs';
import {parseArgs} from 'node:util';
import {pathToFileURL} from 'node:url';
import {PrecisionClutch,deskCalibration} from '../pad-precision/precision-clutch.mjs';

const finite=Number.isFinite;
const pct=(a,b)=>b?Math.round(10000*a/b)/100:null;
const round=v=>Math.round(1000*v)/1000;
const p95=a=>a.length?round([...a].sort((u,v)=>u-v)[Math.ceil(.95*a.length)-1]):null;
const wrap=a=>((a+180)%360+360)%360-180;
function stamp(row,name){
  const n=row[name];
  if(typeof n!=='number'||!finite(n)||n<0)throw Error('Missing monotonic nanoseconds: '+name);
  return n;
}
export function normalize(hand,w,h,allowSingle=false) {
  if(!finite(w)||!finite(h)||w<=0||h<=0)throw Error('Invalid camera frame size');
  const scale=Math.min(640/w,360/h), dx=(640-w*scale)/2,dy=(360-h*scale)/2;
  const points={};
  for(const [role,id] of [['thumb',2],['index',11]]){
    const tag=hand?.[role];
    if(!tag)continue;
    if(tag.id!==id||!Array.isArray(tag.center_px)||tag.center_px.length!==2||
       !tag.center_px.every(finite)||!finite(tag.edge_min_px)||tag.edge_min_px<=0)
      throw Error('Malformed hand marker '+role);
    points[role]={x:dx+scale*tag.center_px[0],y:dy+scale*tag.center_px[1],size:scale*tag.edge_min_px};
  }
  return allowSingle||Object.keys(points).length===2?points:{};
}
function header(rows,mode){
  if(rows[0]?.kind!=='header'||rows[0]?.schema!==1||rows[0]?.mode!==mode)
    throw Error('Expected one schema-1 live '+mode+' recording; recorded-video decode and fixture clocks cannot establish simultaneous capture.');
  if(rows.slice(1).some(r=>r.kind==='header'))throw Error('Concatenated recording not supported');
}
export function makeRecords(pad,optical,{allowSingle,cameraAgeMs}){
  header(pad,'usb');header(optical,'camera');
  if(optical[0].clock!=='time.monotonic_ns')throw Error('Unknown camera clock');
  const out=[],timing=[],frames=[];
  const samples=pad.filter(r=>r.kind==='sample');
  if(!samples.length)throw Error('No pad samples');
  let prevHost=-Infinity,segment=null,offset=Infinity,lastElapsed=-Infinity;
  for(let i=1;i<pad.length;){
    const row=pad[i],host=stamp(row,'host_monotonic_ns');
    if(host<prevHost)throw Error('Backwards pad receipt clock');
    prevHost=host;
    if(row.kind==='boundary'){
      segment=null;offset=Infinity;lastElapsed=-Infinity;
      out.push({type:'boundary',at:host,reason:row.reason});i++;continue;
    }
    if(row.kind!=='sample'){i++;continue;}
    if(!Number.isInteger(row.segment)||row.segment<1)throw Error('Invalid pad segment number');
    if(segment!==null&&segment!==row.segment)throw Error('Undeclared pad segment transition');
    segment=row.segment;
    // Multiple lines can share a USB read receipt. All of this batch was already delivered.
    const batch=[];
    while(i<pad.length){
      const v=pad[i];
      if(v.kind==='boundary'||v.kind==='end'||stamp(v,'host_monotonic_ns')!==host)break;
      if(v.kind==='sample'){
        if(v.segment!==segment||!finite(v.segment_elapsed_us)||v.segment_elapsed_us<0||
           v.segment_elapsed_us<=lastElapsed||typeof v.pressed_raw!=='boolean')
          throw Error('Invalid or reordered pad sample');
        lastElapsed=v.segment_elapsed_us;
        batch.push(v);
      }
      i++;
    }
    offset=Math.min(offset,host-lastElapsed*1000);
    for(const v of batch){
      const source=offset+v.segment_elapsed_us*1000;
      out.push({type:'pad',t:source,at:host,pressed:v.pressed_raw});
    }
  }
  let prevOpt=-Infinity,prevReturn=-Infinity,prevSeq=-Infinity;
  for(const row of optical){
    if(row.kind!=='frame')continue;
    const returned=stamp(row,'host_return_ns'), ready=stamp(row,'host_features_ready_ns');
    if(ready<returned || ready<prevOpt || returned<prevReturn || !Number.isInteger(row.seq) || row.seq<=prevSeq)
      throw Error('Invalid optical sample order');
    prevOpt=ready;prevReturn=returned;prevSeq=row.seq;
    const points=normalize(row.hand,row.width_px,row.height_px,allowSingle);
    const record={type:'vision',t:returned-cameraAgeMs*1e6,at:ready,points,row};
    out.push(record);frames.push(record);
  }
  if(!frames.length)throw Error('No optical frames');
  const start=Math.max(stamp(samples[0],'host_monotonic_ns'),frames[0].at);
  // Use the actual optical observation interval. Do not extend optical coverage beyond its last feature result.
  const endPad=pad.at(-1).kind==='end'?stamp(pad.at(-1),'host_monotonic_ns'):stamp(samples.at(-1),'host_monotonic_ns');
  const end=Math.min(endPad,frames.at(-1).at);
  if(end<=start)throw Error('No overlapping live samples on the stated shared monotonic clock');
  const entries=out.filter(e=>e.at>=start&&e.at<=end).sort((a,b)=>a.at-b.at);
  for(const e of entries){
    if(e.type==='vision')timing.push((e.at-stamp(e.row,'host_return_ns'))/1e6);
    e.at=(e.at-start)/1e6;
    if(e.t!==undefined)e.t=(e.t-start)/1e6;
  }
  return {entries,duration:(end-start)/1e6,timing,origin:start};
}
function scoreLabels(labels,events,end){
  if(labels==null)return null;
  if(labels.clock!=='ms_from_overlap_start'||typeof labels.reference!=='string'||!labels.reference.trim()||!Array.isArray(labels.trials))
    throw Error('Labels must declare the independent reference and ms_from_overlap_start clock');
  const result=[],ids=new Set();let prevEnd=0;
  for(const tr of labels.trials){
    if(typeof tr.id!=='string'||!tr.id||ids.has(tr.id)||typeof tr.intended!=='boolean'||!finite(tr.startMs)||
       !finite(tr.endMs)||tr.startMs<prevEnd||tr.endMs<=tr.startMs||tr.endMs>end+1e-5)throw Error('Invalid or overlapping labelled trial');
    ids.add(tr.id);prevEnd=tr.endMs;
    for(const key of ['touchMs','releaseMs'])
      if(tr[key]!=null&&(!finite(tr[key])||tr[key]<tr.startMs||tr[key]>=tr.endMs))throw Error('Reference event outside trial');
    if(tr.touchMs!=null&&tr.releaseMs!=null&&tr.releaseMs<tr.touchMs)throw Error('Invalid reference contact duration');
    const e=events.filter(e=>e.at>=tr.startMs&&e.at<tr.endMs), starts=e.filter(e=>e.type==='grab');
    const first=starts[0];
    const done=first?e.find(v=>v.at>first.at&&v.type!=='preview'):null;
    const grabDiff=first&&tr.touchMs!=null?round(first.at-tr.touchMs):null;
    const releaseDiff=done?.type==='release'&&tr.releaseMs!=null?round(done.at-tr.releaseMs):null;
    result.push({id:tr.id,intended:tr.intended,grabs:starts.length,losses:e.filter(v=>v.type==='loss').length,
      sequenceCompleted:Boolean(first&&done?.type==='release'&&starts.length===1&&(grabDiff==null||grabDiff>=0)&&
      (releaseDiff==null||releaseDiff>=0)&&(tr.releaseMs==null||first.at<tr.releaseMs)),firstGrabOffsetMs:grabDiff,firstReleaseOffsetMs:releaseDiff});
  }
  return {reference:labels.reference,trials:result,intended:result.filter(r=>r.intended).length,
    completed:result.filter(r=>r.intended&&r.sequenceCompleted).length,negatives:result.filter(r=>!r.intended).length,
    unwanted:result.filter(r=>!r.intended&&r.grabs>0).length};
}
export function replay(pad,optical,options={}) {
  if(options.sameHostSession!==true)throw Error('Confirm both recorders ran simultaneously on the same host and OS boot');
  const c={...deskCalibration,...options.calibration};
  if(![c.x,c.y,c.radius,c.padOffset,c.singleUncertainty].every(finite)||c.radius<=0||c.singleUncertainty<=0)throw Error('Invalid calibration');
  const age=options.cameraAgeMs??0;
  if(!finite(age)||age<0||age>=60)throw Error('camera age must be in [0, 60) ms');
  const {entries,duration,timing,origin}=makeRecords(pad,optical,{allowSingle:options.allowSingle===true,cameraAgeMs:age});
  let grip=new PrecisionClutch(32,c),cursor=0,clock=0,active=false,heldSince=0,heldMs=0,anchor=null;
  const events=[],residuals=[],boundaries={},coverage={padSamples:0,frames:0,both:0,one:0,neither:0,reference:0,
    heldFrames:0,coVisibleDuringHold:0,relativeAngleSamples:0,padSamplesWithRejectedSourceTime:0},paddedAges=[];
  function emit(e){
    events.push(e);
    if(e.type==='grab'){active=true;heldSince=e.at;anchor=null;}
    if((e.type==='release'||e.type==='loss')&&active){heldMs+=e.at-heldSince;active=false;anchor=null;}
  }
  function drain(){while(cursor<grip.events.length)emit(grip.events[cursor++]);}
  for(const e of entries){
    while(clock<=e.at){grip.tick(clock);drain();clock+=4;}
    if(e.type==='boundary'){
      if(active)emit({type:'loss',at:e.at,reason:e.reason});
      boundaries[e.reason]=(boundaries[e.reason]??0)+1;
      grip=new PrecisionClutch(32,c);cursor=0;anchor=null;
    }else if(e.type==='pad'){
      coverage.padSamples++; paddedAges.push(e.at-e.t);
      if(e.at-e.t>32||e.t<=grip.lastPad)coverage.padSamplesWithRejectedSourceTime++;
      grip.input({kind:'contact',t:e.t,at:e.at,pressed:e.pressed});drain();
    }else{
      grip.input({kind:'vision',t:e.t,at:e.at,points:e.points});drain();
      const rawCount=Object.keys(e.row.hand??{}).filter(x=>x==='thumb'||x==='index').length;
      coverage.frames++;coverage[['neither','one','both'][rawCount]]++;
      const ref=e.row.reference;
      if(ref?.id===37)coverage.reference++;
      if(!active)continue;
      coverage.heldFrames++;
      const gesture=e.row.gesture;
      if(!gesture||!finite(gesture.angle_deg)||ref?.id!==37||!finite(ref.heading_deg)){anchor=null;continue;}
      coverage.coVisibleDuringHold++;
      if(!anchor||e.at-anchor.lastAt>120)anchor={finger:gesture.angle_deg,part:ref.heading_deg,lastAt:e.at};
      else {
        // Zero separately per continuous co-visible hold. ID37 never enters the controller.
        residuals.push(Math.abs(wrap((gesture.angle_deg-anchor.finger)-(ref.heading_deg-anchor.part))));
        anchor.lastAt=e.at;
      }
    }
  }
  while(clock<=duration){grip.tick(clock);drain();clock+=4;}
  if(active)heldMs+=duration-heldSince;
  coverage.relativeAngleSamples=residuals.length;
  return {schema:1,mode:'same-host offline desk replay; foil pad plus camera; zero gyro streams',
    timing:{
      originHostMonotonicNs:origin,overlapMs:round(duration),clock:'same host monotonic ns by explicit operator declaration',
      cameraExposure:'unmeasured',cameraReadToFeatureP95Ms:p95(timing),assumedCameraExposureToReadMs:age,
      padSource:'per-segment board elapsed + causal minimum host offset at completed USB-read batches',
      residualPadAgeProxyP95Ms:p95(paddedAges),absoluteUsbLatency:'unknown',motionToPhoton:'unmeasured'},
    options:{allowSingle:options.allowSingle===true,calibration:c},events:events.map(e=>({...e,at:round(e.at)})),boundaries,
    coverage:{...coverage,bothFramePct:pct(coverage.both,coverage.frames),heldMs:round(heldMs),heldFractionPct:pct(heldMs,duration),
      pairedReferencePctOfHeldFrames:pct(coverage.coVisibleDuringHold,coverage.heldFrames)},
    heldAtOverlapEnd:active,relativePlanarKnobAngle:{p95Deg:p95(residuals),sampleCount:residuals.length,
      definition:'Difference of visible finger-to-finger heading change and independently marked knob heading change after a co-visible zero; unevaluable during occlusion.'},
    labels:scoreLabels(options.labels,events,duration)};
}
function readLog(p){return readFileSync(p,'utf8').trim().split(/\r?\n/).map((s,i)=>{
  try{return JSON.parse(s);}catch{throw Error(p+' invalid JSONL on line '+(i+1));}
});}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href) {
  try{
    const {values:v}=parseArgs({options:{pad:{type:'string'},optics:{type:'string'},out:{type:'string'},labels:{type:'string'},
      'same-host-session':{type:'boolean'},'allow-single':{type:'boolean'},'camera-age-ms':{type:'string'},
      'target':{type:'string'},'single-pad-offset':{type:'string'},'single-uncertainty':{type:'string'}}});
    if(!v.pad||!v.optics||!v.out)throw Error('Supply --pad, --optics, --same-host-session and a new --out filename.');
    const opts={sameHostSession:v['same-host-session'],allowSingle:v['allow-single'],cameraAgeMs:Number(v['camera-age-ms']??0),
      labels:v.labels?JSON.parse(readFileSync(v.labels,'utf8')):null};
    if(v.target){const a=v.target.split(',').map(Number);if(a.length!==3)throw Error('Target uses x,y,r in 640x360 coordinates');
      opts.calibration={x:a[0],y:a[1],radius:a[2]};}
    if(v['single-pad-offset']!==undefined||v['single-uncertainty']!==undefined){
      opts.calibration={...opts.calibration};
      if(v['single-pad-offset']!==undefined)opts.calibration.padOffset=Number(v['single-pad-offset']);
      if(v['single-uncertainty']!==undefined)opts.calibration.singleUncertainty=Number(v['single-uncertainty']);
    }
    const r=replay(readLog(v.pad),readLog(v.optics),opts);
    writeFileSync(v.out,JSON.stringify(r,null,2)+'\n',{flag:'wx'});
    console.log('Replayed',r.coverage.frames,'frames and',r.coverage.padSamples,'pad samples.',r.events.length,'controller events.');
  }catch(err){console.error(err.message);process.exitCode=1;}
}
