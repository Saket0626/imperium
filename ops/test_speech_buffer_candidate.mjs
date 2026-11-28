// Isolated worklet replay: actual production fixed-120ms processor versus a
// bounded candidate. All samples are synthetic numbered sentinels, not speech.
import {readFileSync,writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const RATE=24000,QUANTUM=128,MAX_SAMPLES=480000;
const check=(value,message)=>{if(!value)throw new Error(message);};
class FakeProcessor {
  constructor(){this.events=[];this.port={onmessage:null,postMessage:value=>this.events.push({...value})};}
}

function baselineClass(source){
  let processor=null;
  new Function('AudioWorkletProcessor','registerProcessor',source)(FakeProcessor,(_,type)=>{processor=type;});
  check(processor,'production worklet registration absent');return processor;
}

// Not production. Preserve the same frame validation, queue/total cap,
// exact drain and immediate stop; only startup/starvation policy differs.
// Startup uses the base buffer immediately for observed >=1.1x arrival rate;
// otherwise waits for at most 480ms buffered or 500ms since first PCM.
// Starvation rebuffer waits for 240ms queued or at most 300ms elapsed.
class Candidate extends FakeProcessor {
  constructor(){
    super();this.queue=[];this.count=0;this.offset=0;this.total=0;
    this.playing=false;this.signal=false;this.ended=false;this.retired=false;this.underrun=0;
    this.clock=0;this.firstArrival=null;this.firstFrameSamples=0;this.refillAt=null;
    this.port.onmessage=({data})=>{
      if(data.type==='stop'){this.retired=true;this.queue=[];this.count=0;this.offset=0;return;}
      if(this.retired)return;
      if(data.type==='end'){this.ended=true;return;}
      if(data.type!=='pcm'||this.ended||!(data.samples instanceof Int16Array)||data.samples.length<1||data.samples.length>2048||this.total+data.samples.length>MAX_SAMPLES){
        this.retired=true;this.queue=[];this.count=0;this.port.postMessage({type:'error'});return;
      }
      const block=new Float32Array(data.samples.length);
      for(let i=0;i<block.length;i++)block[i]=data.samples[i]/32768;
      if(this.firstArrival===null){this.firstArrival=this.clock;this.firstFrameSamples=block.length;}
      this.total+=block.length;this.count+=block.length;this.queue.push(block);
    };
  }
  process(_inputs,outputs){
    const out=outputs[0][0],now=this.clock;this.clock+=out.length;out.fill(0);
    if(this.retired)return false;
    if(!this.playing&&!this.ended){
      const age=this.firstArrival===null?0:now-this.firstArrival;
      const ratio=age>0?(this.total-this.firstFrameSamples)/age:0;
      const ready=(this.count>=2880&&ratio>=1.1)||this.count>=11520||(this.count>0&&age>=12000);
      if(!ready)return true;
    }
    if(this.refillAt!==null&&!this.ended&&this.count<5760&&now-this.refillAt<7200){
      if(this.signal)this.underrun+=out.length;return true;
    }
    this.refillAt=null;
    let written=0;
    while(written<out.length&&this.queue.length){
      const part=this.queue[0],n=Math.min(out.length-written,part.length-this.offset);
      out.set(part.subarray(this.offset,this.offset+n),written);written+=n;this.offset+=n;this.count-=n;
      if(this.offset===part.length){this.queue.shift();this.offset=0;}
    }
    if(written&&!this.playing){this.playing=true;this.port.postMessage({type:'playing'});}
    if(!this.signal){for(let i=0;i<written;i++)if(Math.abs(out[i])>=300/32768){this.signal=true;this.port.postMessage({type:'signal'});break;}}
    if(written<out.length&&!this.ended&&this.signal){this.underrun+=out.length-written;this.refillAt=now+written;}
    if(!this.count&&this.ended){this.retired=true;this.port.postMessage({type:'finished',samples:this.total,underrun_samples:this.underrun});return false;}
    return true;
  }
}

// All traces are relative to request origin. Exactly contiguous ordered input
// samples; optional terminal frame time represents the verified stream end.
function validate(trace){
  check(typeof trace.name==='string'&&Array.isArray(trace.frames)&&trace.frames.length>0,'trace shape');
  let previous=-1,total=0;
  for(const frame of trace.frames){
    check(Number.isFinite(frame.ms)&&frame.ms>=previous&&frame.ms>=0&&Number.isSafeInteger(frame.samples)&&frame.samples>=1&&frame.samples<=2048,'trace frame');
    previous=frame.ms;total+=frame.samples;
  }
  check(total<=MAX_SAMPLES&&Number.isFinite(trace.end_ms)&&trace.end_ms>=previous&&trace.end_ms<60000,'trace bounds');
  return total;
}
function synthetic(name,frameMs,{total=144000,first=250,stalls={}}={}){
  const frames=[];let sent=0,clock=first;
  for(let index=0;sent<total;index++){
    clock+=stalls[index]||0;
    const samples=Math.min(2048,total-sent);frames.push({ms:clock,samples});sent+=samples;clock+=frameMs;
  }
  return {name,frames,end_ms:frames.at(-1).ms+10};
}
export const SYNTHETIC=[
  synthetic('fast-producer',35),synthetic('near-realtime',85),
  synthetic('bursty-faster-average',48,{stalls:{8:280,24:440,43:240}}),
  synthetic('slow-producer',150,{first:1000}),
  synthetic('short-complete-before-buffer',40,{total:1500,first:100}),
];

const sentinel=index=>1000+index%10000;
function simulate(Type,trace,{stop=false}={}){
  const total=validate(trace),renderer=new Type();let arrived=0,delivered=0,index=0,endSent=false,first=null,last=null;
  let gap=0,gaps=[],finished=null,stopAt=null,retiredSamples=0,afterStopNonzero=0;
  const maximum=Math.ceil((trace.end_ms/1000*RATE+total+RATE*4)/QUANTUM)*QUANTUM;
  for(let clock=0;clock<=maximum;clock+=QUANTUM){
    const ms=clock*1000/RATE;
    while(index<trace.frames.length&&trace.frames[index].ms<=ms){
      const count=trace.frames[index++].samples,pcm=new Int16Array(count);
      for(let i=0;i<count;i++)pcm[i]=sentinel(arrived+i);
      arrived+=count;renderer.port.onmessage({data:{type:'pcm',samples:pcm}});
    }
    if(!endSent&&trace.end_ms<=ms){endSent=true;renderer.port.onmessage({data:{type:'end'}});}
    if(stop&&first!==null&&stopAt===null&&ms>=first+60&&delivered<total){
      stopAt=ms;renderer.port.onmessage({data:{type:'stop'}});retiredSamples=delivered;
    }
    const out=new Float32Array(QUANTUM),live=renderer.process([],[[out]]);
    for(let i=0;i<out.length;i++){
      const raw=Math.round(out[i]*32768);
      if(raw){
        if(stopAt!==null){afterStopNonzero++;continue;}
        check(raw===sentinel(delivered),'sample lost, duplicated, reordered or altered');
        if(gap){gaps.push(gap);gap=0;}
        if(first===null)first=(clock+i)*1000/RATE;
        last=(clock+i+1)*1000/RATE;delivered++;
      }else if(first!==null&&delivered<total&&stopAt===null)gap++;
    }
    const event=renderer.events.find(value=>value.type==='finished');
    if(event)finished=event;
    check(!renderer.events.some(value=>value.type==='error'),'valid trace produced renderer error');
    if(!stop&&finished)break;
    if(stop&&stopAt!==null){
      // Inject a late frame/end after stop and keep processing bounded; it
      // must not revive the retired worklet or produce a completion ACK.
      renderer.port.onmessage({data:{type:'pcm',samples:new Int16Array([2345,2346])}});
      renderer.port.onmessage({data:{type:'end'}});
      const late=new Float32Array(QUANTUM);check(renderer.process([],[[late]])===false,'retired processor stayed live');
      check(!late.some(x=>x!==0),'late frame rendered after stop');break;
    }
    if(!live&&!finished&&!stop)throw new Error('processor retired before exact drain');
  }
  const ratio=total/RATE/Math.max(0.001,(trace.end_ms-trace.frames[0].ms)/1000);
  if(stop){
    // Short clips may complete inside 60ms; the explicit stop gate uses the
    // long synthetic traces only, where a mid-render stop is possible.
    check(stopAt!==null&&!finished&&delivered===retiredSamples&&!afterStopNonzero,'Stop did not retire exact pending media');
    return {stopped:true,stop_at_ms:stopAt,delivered_before_stop:delivered,after_stop_nonzero:0,completion_ack:false};
  }
  check(finished&&finished.samples===total&&delivered===total,'exact completion ACK mismatch');
  return {total_samples:total,producer_ratio:ratio,first_signal_ms:first,drain_ms:last,
    total_gap_ms:gaps.reduce((a,b)=>a+b,0)*1000/RATE,gap_count:gaps.length,max_gap_ms:Math.max(0,...gaps)*1000/RATE,
    processor_underrun_ms:finished.underrun_samples*1000/RATE,exact_sample_order:true,completion_ack_samples:finished.samples};
}

function assess(rows){
  const critical=[];let material=0;
  for(const row of rows){
    const a=row.baseline,b=row.candidate;
    const onset=b.first_signal_ms-a.first_signal_ms,gap=b.total_gap_ms-a.total_gap_ms,max=b.max_gap_ms-a.max_gap_ms,drain=b.drain_ms-a.drain_ms;
    const regression=[];
    // Initial gates, not a listener comfort claim. The candidate cannot add
    // >200ms onset, >50ms total silence, >100ms individual gap or >500ms drain.
    // For clean/near-real-time streams, preserve fast onset even tighter.
    if(onset>(a.total_gap_ms<20?100:200))regression.push('first-signal');
    if(gap>50)regression.push('total-silence');
    if(max>100)regression.push('maximum-gap');
    if(drain>500)regression.push('drain');
    if(regression.length)critical.push({trace:row.name,regression});
    const improved=a.gap_count>2&&b.gap_count<=a.gap_count*.7&&!regression.length;
    if(improved)material++;
    row.change={first_signal_ms:onset,total_gap_ms:gap,max_gap_ms:max,drain_ms:drain,gap_count:b.gap_count-a.gap_count,material_gap_reduction:improved,regression};
  }
  return {promote:false,advance_to_listening_trial:critical.length===0&&material>0,regressions:critical,material_gap_reductions:material,
    interpretation:'No runtime promotion from synthetic replay alone. A sub-realtime producer cannot be fixed by buffering; silence/delay tradeoffs remain.'};
}

export function run(productionSource,traces=SYNTHETIC){
  const Baseline=baselineClass(productionSource),rows=[];
  for(const trace of traces){
    const baseline=simulate(Baseline,trace),candidate=simulate(Candidate,trace);
    const actual=trace.actual_browser_underrun_ms;
    const replay=Number.isFinite(actual)?{
      actual_browser_underrun_ms:actual,
      baseline_replay_minus_actual_ms:baseline.processor_underrun_ms-actual,
      within_100ms:Math.abs(baseline.processor_underrun_ms-actual)<=100,
      interpretation:'Wire-arrival metadata replay; real source onset and callback scheduling can differ. A >100ms mismatch limits predictive value.',
    }:null;
    rows.push({name:trace.name,baseline,candidate,...(replay?{replay}:{} )});
  }
  const stopTrace=SYNTHETIC[1];
  const stop={baseline:simulate(Baseline,stopTrace,{stop:true}),candidate:simulate(Candidate,stopTrace,{stop:true})};
  return {evidence:'deterministic synthetic PCM sentinel reconstruction, not speech/listening',rows,stop,assessment:assess(rows)};
}

// Accept only metadata traces emitted by the companion probe. No PCM or
// audio file input. Actual browser aggregate underrun is compared separately
// against replay, and replay gap reconstruction is not physical silence.
export function fromProbe(report){
  check(Array.isArray(report.rows),'probe metadata rows required');
  const direct=report.rows.filter(row=>row.path==='direct'&&row.complete===true).map(row=>({
    name:`${row.mode}-direct-${row.literal}-${row.round}-hypothetical`,
    frames:row.native.frames.map(frame=>({ms:frame.ms,samples:frame.samples})),
    end_ms:row.native.elapsed_ms,
  }));
  const browser=report.rows.filter(row=>row.path==='browser'&&row.complete===true).map(row=>{
    check(row.browser_wires.length===1,'aggregate underrun requires one wire');
    const wire=row.browser_wires[0];
    return {
      name:`${row.mode}-${row.literal}-${row.round}`,
      frames:wire.arrivals.map(frame=>({ms:frame.ms,samples:frame.samples})),end_ms:wire.end_ms,
      actual_browser_underrun_ms:row.event_metrics.stream_underrun_ms,
    };
  });
  return [...direct,...browser];
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const source=readFileSync(new URL('../prototype/imperium/pilot/voice_lab/speech-worklet.js',import.meta.url),'utf8');
  const args=process.argv.slice(2),input=args.indexOf('--input'),output=args.indexOf('--output');
  const traces=input<0?SYNTHETIC:[...SYNTHETIC,...fromProbe(JSON.parse(readFileSync(args[input+1],'utf8')))];
  const result=run(source,traces);if(output>=0)writeFileSync(args[output+1],JSON.stringify(result,null,2),{flag:'wx'});
  console.log(JSON.stringify(result,null,2));
}
