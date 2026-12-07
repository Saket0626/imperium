import {readFileSync,writeFileSync} from 'node:fs';
import {parseArgs} from 'node:util';
import {pathToFileURL} from 'node:url';
import {makeRecords} from '../../bench-replay/replay.mjs';
import {deskCalibration} from '../../pad-precision/precision-clutch.mjs';
import {AdaptiveDial} from '../adaptive-dial.mjs';
import {decodeRadio} from './radio.mjs';

class CameraAnchoredDial extends AdaptiveDial {
  healthy() { return false; } // Same selection, gain, gyro-assisted reference and release guard.
}
const wrap=a=>((a+180)%360+360)%360-180;
const round=x=>Math.round(1000*x)/1000;
const quantile95=xs=>xs.length?round([...xs].sort((a,b)=>a-b)[Math.ceil(.95*xs.length)-1]):null;

export function compare(pad,optical,radio,c,options={}) {
  if(options.sameHostSession!==true)throw Error('Confirm three concurrent captures on the same host and boot');
  if(![1,-1].includes(c.referenceSign))throw Error('Calibrate the independent knob marker direction (+1 or -1)');
  const age=options.cameraAgeMs;
  if(!Number.isFinite(age)||age<0||age>=60)throw Error('Set assumed camera exposure-to-read delay in [0,60) ms');
  const live=makeRecords(pad,optical,{allowSingle:false,cameraAgeMs:age});
  const gyro=decodeRadio(radio,c,live.origin,options.bleDelayMs);
  const start=Math.max(0,gyro.start),stop=Math.min(live.duration,gyro.end);
  if(stop<=start)throw Error('Camera, pad and radio captures do not overlap');
  const input=[...live.entries,...gyro.entries].filter(e=>e.at>=start&&e.at<=stop)
    .sort((a,b)=>a.at-b.at||Number(b.type==='boundary')-Number(a.type==='boundary'));
  const settings={gain:c.gain,calibration:{...deskCalibration,x:c.target.x,y:c.target.y,radius:c.target.radius}};
  const policies=[CameraAnchoredDial,AdaptiveDial].map(Type=>({
    Type,d:new Type(settings),segment:0,cursor:0,events:{},samples:[],errors:[],shortStrokeErrors:[],held:0,responding:0,relative:0
  }));
  const coverage={ticks:0,frames:0,referenceFrames:0,bothHeldReferenceFrames:0,pairedErrors:0,
    scoredWithRelative:0,scoredWithFallback:0,gyroSamples:{thumb:0,index:0},boundaries:{}};
  let tick=start,anchor=null,lastRef=-Infinity;
  function drain(p) {
    while(p.cursor<p.d.events.length){
      const e=p.d.events[p.cursor++];
      p.events[e.type]=(p.events[e.type]??0)+1;
      if(e.type==='grab'||e.type==='loss'||e.type==='release')p.segment++;
    }
  }
  function sample() {
    for(const p of policies){
      const s=p.d.tick(tick);drain(p);
      p.samples.push({...s,segment:p.segment});
      p.held+=Number(s.held);p.responding+=Number(s.responding);p.relative+=Number(s.source==='relative');
    }
    coverage.ticks++;tick+=4;
  }
  function score(e) {
    coverage.frames++;
    const knob=e.row.reference;
    if(knob?.id!==37||!Number.isFinite(knob.heading_deg)){anchor=null;return;}
    coverage.referenceFrames++;
    // Look up what the user would have received by the assumed image time, never a later command.
    const idx=Math.floor((e.t-start)/4);
    const states=policies.map(p=>p.samples[idx]);
    if(states.some(s=>!s?.held||!s.responding)){anchor=null;return;}
    coverage.bothHeldReferenceFrames++;
    if(!anchor||e.t-lastRef>120||states.some((s,i)=>s.segment!==anchor.segments[i])){
      anchor={heading:knob.heading_deg,physical:0,outputs:states.map(s=>s.angle),segments:states.map(s=>s.segment)};
    } else {
      anchor.physical+=wrap(knob.heading_deg-anchor.heading)*c.referenceSign;
      anchor.heading=knob.heading_deg;
      for(const [i,s] of states.entries()){
        const error=Math.abs(s.angle-anchor.outputs[i]-anchor.physical*c.gain);
        policies[i].errors.push(error);
        if(states[1].source==='relative')policies[i].shortStrokeErrors.push(error);
      }
      coverage.pairedErrors++;
      if(states[1].source==='relative')coverage.scoredWithRelative++;else coverage.scoredWithFallback++;
    }
    lastRef=e.t;
  }
  for(const e of input){
    while(tick<=e.at)sample();
    if(e.type==='boundary'){
      coverage.boundaries[e.reason]=(coverage.boundaries[e.reason]??0)+1;
      for(const p of policies){
        if(p.d.held)p.events.loss=(p.events.loss??0)+1;
        p.d=new p.Type(settings);p.cursor=0;p.segment++;
      }
      anchor=null;continue;
    }
    if(e.type==='vision')score(e);
    if(e.type==='imu')coverage.gyroSamples[e.role]++;
    const signal=e.type==='pad'?{kind:'contact',at:e.at,t:e.t,pressed:e.pressed}:{...e,kind:e.type};
    // Marker 37 and the gesture annotation are scoring data, never controller inputs.
    if(e.type==='vision')delete signal.row;
    for(const p of policies){p.d.input(signal);drain(p);}
  }
  while(tick<=stop)sample();
  const summary=p=>({
    grabs:p.events.grab??0,releases:p.events.release??0,losses:p.events.loss??0,
    heldTicks:p.held,respondingTicks:p.responding,relativeTicks:p.relative,
    pairedAbsoluteErrorP95Deg:quantile95(p.errors),onRelativeFramesP95Deg:quantile95(p.shortStrokeErrors),
    pairedAbsoluteErrorMaxDeg:p.errors.length?round(p.errors.reduce((a,b)=>Math.max(a,b),0)):null
  });
  return {schema:1,mode:'offline matched planar knob comparison',
    timing:{inputOverlapMs:round(live.duration),radioIntersectionMs:round(stop-start),tickMs:4,assumedCameraAgeMs:age,
      assumedBleDelayMs:options.bleDelayMs,radioEndReason:gyro.endReason},
    gain:c.gain,coverage,fullRadioFileCounts:gyro.counters,cameraAnchored:summary(policies[0]),adaptive:summary(policies[1]),
    relativeImprovementEvaluable:coverage.scoredWithRelative>0,
    scope:'Conditional same-frame knob error in virtual output degrees, referenced to each continuous visible held interval. Source times are estimates. No absolute pose, event truth, motion-to-photon, or unobserved-angle measurement.'};
}
function readLog(f){return readFileSync(f,'utf8').trim().split(/\r?\n/).map(s=>JSON.parse(s));}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  try{
    const defs=Object.fromEntries(['pad','optics','radio','calibration','out','camera-age-ms','ble-delay-ms'].map(k=>[k,{type:'string'}]));
    const {values:v}=parseArgs({options:{...defs,'same-host-session':{type:'boolean'}}});
    if(Object.keys(defs).some(k=>!v[k]))throw Error('Supply all seven named paths/timing fields; see README');
    const result=compare(readLog(v.pad),readLog(v.optics),readLog(v.radio),JSON.parse(readFileSync(v.calibration,'utf8')),
      {sameHostSession:v['same-host-session'],cameraAgeMs:Number(v['camera-age-ms']),bleDelayMs:Number(v['ble-delay-ms'])});
    writeFileSync(v.out,JSON.stringify(result,null,2)+'\n',{flag:'wx'});
  }catch(error){console.error(error.message);process.exitCode=1;}
}
