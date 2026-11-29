// Exact standalone advisory source. No media capture or external IO.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const check=(condition,description)=>{if(!condition)throw Error(description);};
export function run(source){
  const factory=new Function(source+'\nreturn globalThis.VanceStudioFinishWait;')();
  const feed=(hint,value,count,recognized=true,step=8)=>{let shown=false;for(let i=0;i<count;i++)shown=hint.observe(typeof value==='function'?value(i):value,step,recognized);return shown;};
  let hint=factory.create();
  check(!feed(hint,0.0035,437),'shown before 3.5-second bound');
  check(feed(hint,0.0035,1),'stable low background missing advisory');
  check(factory.status==='Auto finish is waiting for a quiet moment. Choose Finish my turn when you’re ready.','unsupported claim or command');
  check(!hint.observe(0.02,8,true),'new activity did not hide');
  check(!feed(hint,0.0035,374),'new activity did not reset stable period');
  check(feed(hint,0.0035,15),'fresh stable interval did not recover');
  check(!hint.revision()&&!feed(hint,0.0035,437),'new transcript did not reset advisory');
  check(feed(hint,0.0035,1),'fresh text and stationary interval did not recover');
  check(!hint.reset()&&!hint.observe(0.0035,8,true),'Stop/reset retained advisory');
  for(const [label,value,confirmed] of [
    ['quiet',0.0001,true],['strong',0.02,true],['not recognized',0.0035,false],
    ['varying',i=>i%2?0.001:0.006,true],['louder stationary',0.008,true],
    ['intermittent activity',i=>i%17?0.0035:0.02,true],
  ]){
    hint=factory.create();check(!feed(hint,value,1000,confirmed),label+' incorrectly advised');
  }
  hint=factory.create();
  check(feed(hint,i=>[.0031,.0035,.0039,.0036][i%4],1400,true,8/3),'realistic worklet cadence did not advise');
  check(!hint.observe(NaN,8,true),'invalid RMS retained advisory');
  check(!feed(hint,0.0035,500,false),'unrecognized capture retained advisory');
  check(Object.keys(hint).sort().join(',')==='observe,reset,revision','unexpected authority surface');
  return {passed:true,groups:5};
}
// Same exact synthetic input hashes from the completed acoustic study;
// replays only the authored background tails under a controlled unchanged
// transcript condition. No inference is made about actual ASR revision timing.
export function replayTails(source,fixture){
  const factory=new Function(source+'\nreturn globalThis.VanceStudioFinishWait;')();
  check(fixture.rows.length===24,'missing exact tail fixtures');
  const rows=fixture.rows.map(row=>{
    const hint=factory.create();let first=null,shown=false;
    for(let i=0;i<row.rms.length;i++){
      shown=hint.observe(row.rms[i],8/3,true);
      if(shown&&first===null)first=(i+1)*8/3;
    }
    const expected=['stationary','quiet-stationary','no-lead-stationary'].includes(row.variant);
    check((first!==null)===expected&&shown===expected,row.variant+' tail advisory mismatch');
    if(expected)check(first>=3500&&first<=4000,'advisory timing outside bounded tail');
    check(!hint.revision(),'revision retained advisory');
    return {case:row.case,voice:row.voice,variant:row.variant,pcm_sha256:row.pcm_sha256,first_ms:first};
  });
  return {passed:true,source_report_sha256:fixture.source_report_sha256,rows};
}
if(process.argv[1]===fileURLToPath(import.meta.url)){
  const path=new URL('../prototype/imperium/pilot/voice_lab/studio-finish-wait.js',import.meta.url);
  const source=readFileSync(path,'utf8');
  console.log(JSON.stringify(run(source)));
  if(process.argv[2])console.log(JSON.stringify(replayTails(source,JSON.parse(readFileSync(process.argv[2],'utf8')))));
}
