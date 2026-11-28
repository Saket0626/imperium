// Exact pure native-lab timing metadata, no device/voice/model IO.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(condition,label)=>{if(!condition)throw Error(label);};

export function run(source){
  const library=new Function('window',source+'\nreturn window.VanceNativeTiming;')({});
  const timing=library.create();const cases=[];
  timing.submitted(100);timing.begin(24000,200);
  const a=timing.arrival(1440,300),b=timing.arrival(1920,365);
  timing.scheduled(a,301,366);timing.scheduled(b,366,426);
  timing.drained(a,427);timing.done('completed',400);timing.drained(b,507);
  let turn=timing.snapshot()[0];
  check(turn.request_known&&turn.response_start_ms===100&&turn.response_done_ms===300,'relative clock origin');
  check(turn.total_arrived_samples===3360&&turn.ranges[0].start===0&&turn.ranges[0].end===1440&&turn.ranges[1].start===1440&&turn.ranges[1].end===3360,'exact variable sample offsets');
  check(turn.ranges.every(r=>r.state==='drained')&&turn.ranges[0].planned_end_ms===326&&turn.ranges[1].planned_start_ms===326&&turn.ranges[1].planned_end_ms===406,'exact clock and drain');
  check(!('origin' in turn)&&!JSON.stringify(turn).includes('token'),'no origin/content metadata');cases.push('variable-packet-exact-relative-sample-clock');

  timing.submitted(1000);timing.begin(24000,1100);const pending=timing.arrival(1920,1200);timing.scheduled(pending,1201,1266);
  timing.interrupted(1230);timing.retired(pending,1231);timing.cancelSent(1232);const late=timing.arrival(480,1240,true);timing.scheduled(late,1241,1300);timing.drained(late,1310);timing.drained(pending,1400);timing.done('cancelled',1250);
  turn=timing.snapshot()[1];check(turn.interruption_ms===230&&turn.cancel_sent_ms===232&&turn.response_status==='cancelled','cancel relative clocks');
  check(turn.ranges[0].state==='retired'&&turn.ranges[0].terminal_ms===231&&turn.ranges[1].state==='discarded'&&turn.ranges[1].start===1920&&turn.ranges[1].planned_start_ms===null,'retired and late ranges never drain');cases.push('interrupt-retired-late-discard');

  timing.submitted(1500);timing.interrupted(1520);timing.cancelSent(1521);
  check(timing.arrival(10,1522,true)===null&&timing.snapshot().at(-1).cancel_sent_ms===232,'pending cancellation does not contaminate prior turn');
  timing.begin(24000,1550);const pendingLate=timing.arrival(100,1560,true);timing.done('cancelled',1570);
  turn=timing.snapshot().at(-1);check(pendingLate&&turn.interruption_ms===20&&turn.cancel_sent_ms===21&&turn.ranges[0].start===0&&turn.ranges[0].state==='discarded','pre-response cancel belongs to exact new range');cases.push('pre-response-cancel-binding');

  timing.submitted(2000);timing.begin(24000,2050);const fresh=timing.arrival(400,2060);timing.scheduled(fresh,2061,2126);
  timing.retired(pending,3000);timing.drained(fresh,2200);turn=timing.snapshot().at(-1);check(turn.ranges[0].start===0&&turn.ranges[0].state==='drained','new response new sample clock');
  timing.clear();timing.drained(fresh,2300);check(timing.snapshot().length===0,'End erase and stale callback');cases.push('new-turn-and-clear-stale-fence');

  timing.begin(24000,0);for(let i=0;i<513;i++)timing.arrival(1,i);turn=timing.snapshot()[0];
  check(turn.ranges.length===512&&turn.truncated&&turn.total_arrived_samples===513,'bounded ranges with honest truncation');
  for(let i=0;i<9;i++)timing.begin(24000,i);check(timing.snapshot().length===8,'bounded turns');
  const copy=timing.snapshot();copy[0].ranges.push('private');check(timing.snapshot()[0].ranges.length===0,'snapshot copy no mutation');cases.push('hard-finite-retention');

  timing.clear();timing.begin(0,0);check(timing.arrival(10,1)===null,'invalid rate rejected');timing.submitted(500);timing.begin(24000,600);
  check(timing.arrival(0,601)===null&&timing.arrival(24001,601)===null&&timing.arrival(2,400)===null,'invalid count or clock rejected');
  const c=timing.arrival(10,601);timing.scheduled(c,600,700);check(timing.snapshot()[0].ranges[0].state==='received','schedule cannot precede arrival');
  timing.done('untrusted provider reason',700);check(timing.snapshot()[0].response_status==='other','fixed status categories only');cases.push('invalid-bounds-and-fixed-status');
  return {cases,exact_source:true,raw_audio_retained:false};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])
  console.log(JSON.stringify(run(readFileSync(new URL('./native_voice_lab/timing.js',import.meta.url),'utf8')),null,2));
