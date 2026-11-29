/* Exact production worklet source replay, research-only candidate.
 * Actual archived native PCM; controlled frame arrival schedules, no
 * physical device, native inference, or acoustic timing claim.
 */
import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import path from 'node:path';
import {candidateSource,version} from './pocket_zero_tail_candidate.mjs';

const RATE=24000,Q=128,MAX_FRAME=2048;
const SCHEDULES=['fast','steady','slow','uneven','late-terminal'];
const corpusHash='f156c40a9a15201d97259fb2e1c67e0f6c47ce1b8432154535180e146186d849';
function trailing(pcm){let n=0;for(let i=pcm.length-1;i>=0&&pcm[i]===0;i--)n++;return n;}
function makeFrames(pcm,schedule){
  let cursor=0,arrival=0,index=0;const frames=[];
  const sizes=[1920,2048,1536,2048,1024,1920],uneven=[560,2500,1280,3500,480,1700];
  while(cursor<pcm.length){
    const count=Math.min(sizes[index%sizes.length],MAX_FRAME,pcm.length-cursor);
    frames.push({at:arrival,packet:{type:'pcm',samples:pcm.slice(cursor,cursor+count)}});
    cursor+=count;
    const delay=schedule==='fast'?480:schedule==='slow'?Math.round(count*1.25):
      schedule==='uneven'?uneven[index%uneven.length]:count;
    arrival+=delay;index++;
  }
  const end=frames.at(-1).at+(schedule==='late-terminal'?RATE*.6:0);
  return {frames,end};
}

function instance(source,events,time){
  let Processor;
  class FakeWorklet{
    constructor(){this.port={postMessage:value=>events.push({...value,at:time.value})};}
  }
  new Function('AudioWorkletProcessor','registerProcessor',source)(FakeWorklet,(_name,p)=>Processor=p);
  return new Processor();
}

export function replay(source,pcm,schedule,{candidate=false,intermediate=false,stopAt=null,duplicateEnd=false}={}){
  const events=[],time={value:0},processor=instance(source,events,time);
  const {frames,end}=makeFrames(pcm,schedule),outSource=new Int16Array(pcm.length);
  let outputAt=0,frame=0,sentEnd=false,stopped=false,firstActualSignal=null;
  const send=data=>processor.port.onmessage({data});
  while(time.value<Math.max(end,pcm.length)+RATE*30){
    while(frame<frames.length&&frames[frame].at<=time.value){send(frames[frame].packet);frame++;}
    if(stopAt!==null&&time.value>=stopAt&&!stopped){send({type:'stop'});stopped=true;}
    if(!sentEnd&&time.value>=end&&frame===frames.length){
      send(candidate?{type:'end',intermediate}:{type:'end'});sentEnd=true;
      if(duplicateEnd)send(candidate?{type:'end',intermediate}:{type:'end'});
    }
    const prior=processor.count,out=new Float32Array(Q);
    const alive=processor.process([],[[out]]),written=prior-processor.count;
    if(written>0)for(let i=0;i<written;i++){
      const sample=Math.round(out[i]*32768);outSource[outputAt++]=sample;
      if(sample!==0&&firstActualSignal===null)firstActualSignal=time.value+i;
    }
    if(!alive){
      if(stopped){
        // Late PCM and terminal events must never revive a stopped range.
        send({type:'pcm',samples:new Int16Array([440,500])});send({type:'end',intermediate:true});
        time.value+=Q;assert.equal(processor.process([],[[new Float32Array(Q)]]),false);
      }
      break;
    }
    time.value+=Q;
  }
  const finish=events.find(row=>row.type==='finished'),signal=events.find(row=>row.type==='signal');
  const omitted=finish?.omitted_zero_tail_samples||0;
  let exact=outputAt===pcm.length-omitted;
  if(stopAt!==null)exact=outputAt<=pcm.length;
  if(exact)for(let i=0;i<outputAt;i++)if(outSource[i]!==pcm[i]){exact=false;break;}
  let omittedOnlyZeros=true;for(let i=pcm.length-omitted;i<pcm.length;i++)if(pcm[i]!==0)omittedOnlyZeros=false;
  return {
    finish_ms:finish?finish.at/RATE*1000:null,signal_ms:signal?signal.at/RATE*1000:null,
    first_nonzero_ms:firstActualSignal===null?null:firstActualSignal/RATE*1000,
    source_samples:pcm.length,rendered_samples:outputAt,omitted_zero_tail_samples:omitted,
    transport_end_samples:finish?.samples??null,reported_rendered_samples:finish?.rendered_samples??null,
    underrun_samples:finish?.underrun_samples??null,finish_count:events.filter(r=>r.type==='finished').length,
    clean_prefix:exact,omitted_only_zeros:omittedOnlyZeros,ended:!!finish,stopped,tail_samples:trailing(pcm),
    errors:events.filter(r=>r.type==='error').length
  };
}

function median(data){const a=[...data].sort((x,y)=>x-y);return (a[Math.floor((a.length-1)/2)]+a[Math.ceil((a.length-1)/2)])/2;}
function valid(row,pcm,omissionAllowed){
  return row.ended&&row.errors===0&&row.finish_count===1&&row.clean_prefix&&row.omitted_only_zeros&&
    row.transport_end_samples===pcm.length&&row.rendered_samples+row.omitted_zero_tail_samples===pcm.length&&
    row.omitted_zero_tail_samples<=2880&&(!row.omitted_zero_tail_samples||omissionAllowed)&&
    (row.reported_rendered_samples===null||row.reported_rendered_samples===row.rendered_samples);
}

export function evaluate(worklet,fixtures){
  const candidate=candidateSource(worklet),rows=[];
  for(const fixture of fixtures){
    const pcm=fixture.pcm;assert.equal(trailing(pcm),4800,fixture.id+' exact pinned padding');
    for(const schedule of SCHEDULES){
      const b=replay(worklet,pcm,schedule),c=replay(candidate,pcm,schedule,{candidate:true,intermediate:true});
      const final=replay(candidate,pcm,schedule,{candidate:true,intermediate:false});
      rows.push({id:fixture.id,schedule,voice:fixture.voice,samples:pcm.length,
        baseline:b,candidate:c,final,
        drain_gain_ms:b.finish_ms-c.finish_ms,
        preserved:valid(b,pcm,false)&&valid(c,pcm,true)&&valid(final,pcm,false)&&
          c.signal_ms===b.signal_ms&&c.first_nonzero_ms===b.first_nonzero_ms&&c.underrun_samples===b.underrun_samples&&
          final.omitted_zero_tail_samples===0&&final.finish_ms===b.finish_ms&&final.underrun_samples===b.underrun_samples&&
          c.tail_samples-c.omitted_zero_tail_samples>=1920});
    }
  }
  const exactTail=new Int16Array([...Array(4000).fill(500),...Array(4800).fill(0),...Array(4000).fill(700),...Array(4800).fill(0)]);
  const tests=[
    ['middle-pause',exactTail,true,true],
    ['short-tail',new Int16Array([...Array(4000).fill(600),...Array(4799).fill(0)]),true,false],
    ['longer-tail',new Int16Array([...Array(4000).fill(600),...Array(4801).fill(0)]),true,false],
    ['all-silence',new Int16Array(4800),true,false],
    ['final-range',exactTail,false,false],
    ['nonzero-quiet-tail',new Int16Array([...Array(4000).fill(600),1,...Array(4799).fill(0)]),true,false],
  ];
  const controls=[];
  for(const [name,pcm,intermediate,allow] of tests){
    const b=replay(worklet,pcm,'fast'),c=replay(candidate,pcm,'fast',{candidate:true,intermediate,duplicateEnd:true});
    controls.push({name,passed:valid(b,pcm,false)&&valid(c,pcm,allow)&&
      (allow?c.omitted_zero_tail_samples===2880:c.omitted_zero_tail_samples===0)&&
      c.clean_prefix&&c.first_nonzero_ms===b.first_nonzero_ms&&c.underrun_samples===b.underrun_samples});
  }
  for(const [name,at] of [['stop-mid-range',3500],['stop-after-eos',7000]]){
    const c=replay(candidate,exactTail,'fast',{candidate:true,intermediate:true,stopAt:at});
    controls.push({name,passed:c.stopped&&!c.ended&&c.finish_count===0&&c.clean_prefix&&c.errors===0});
  }
  const schedules={};
  for(const schedule of SCHEDULES){
    const selected=rows.filter(r=>r.schedule===schedule);
    schedules[schedule]={
      n:selected.length,median_drain_gain_ms:median(selected.map(r=>r.drain_gain_ms)),
      min_drain_gain_ms:Math.min(...selected.map(r=>r.drain_gain_ms)),max_drain_gain_ms:Math.max(...selected.map(r=>r.drain_gain_ms)),
      omitted_median_samples:median(selected.map(r=>r.candidate.omitted_zero_tail_samples)),
      baseline_underrun_samples:selected.reduce((n,r)=>n+r.baseline.underrun_samples,0),
      candidate_underrun_samples:selected.reduce((n,r)=>n+r.candidate.underrun_samples,0),
    };
  }
  const gates={
    exact_all_captured_preserved:rows.every(r=>r.preserved),
    all_controls:controls.every(c=>c.passed),
    bounded_intermediate_gain:schedules.fast.median_drain_gain_ms>=100&&schedules.steady.median_drain_gain_ms>=100,
    no_worse_schedule:rows.every(r=>r.drain_gain_ms>=0),
    late_terminal_no_speculation:rows.filter(r=>r.schedule==='late-terminal').every(r=>r.candidate.omitted_zero_tail_samples===0)
  };
  return {version,fixtures:fixtures.length,rows,controls,schedules,gates,passed:Object.values(gates).every(Boolean),
    evidence:'actual captured native PCM; controlled frame arrival replay of exact production worklet',production_changes:false,physical_hearing:false};
}

async function main(){
  const [folder,output]=process.argv.slice(2);
  if(!folder||!output)throw Error('pass exact archived corpus folder and fresh report path');
  const reportBytes=await readFile(path.join(folder,'report.json'));
  assert.equal(createHash('sha256').update(reportBytes).digest('hex'),corpusHash);
  const records=JSON.parse(reportBytes).rows;
  const fixtures=[];
  for(const row of records){
    if(row.repeat!==1||![1,2].includes(row.phrase))continue;
    assert.equal(row.file,`${row.voice}-${row.phrase}-${row.repeat}.wav`);
    const file=await readFile(path.join(folder,row.file)),pcm=file.subarray(44);
    assert.equal(pcm.length,row.frames*2);assert.equal(createHash('sha256').update(pcm).digest('hex'),row.pcm_sha256);
    const samples=new Int16Array(row.frames);for(let i=0;i<samples.length;i++)samples[i]=pcm.readInt16LE(i*2);
    fixtures.push({id:row.file,voice:row.voice,pcm:samples});
  }
  assert.equal(fixtures.length,8);
  const worklet=await readFile(new URL('../prototype/imperium/pilot/voice_lab/speech-worklet.js',import.meta.url),'utf8');
  const report=evaluate(worklet,fixtures);
  await writeFile(output,JSON.stringify(report,null,2)+'\n',{flag:'wx'});
  console.log(JSON.stringify({passed:report.passed,gates:report.gates,schedules:report.schedules,controls:report.controls},null,2));
  process.exitCode=report.passed?0:1;
}
if(typeof process!=='undefined'&&process.argv[1]&&process.argv[1].endsWith('study_pocket_zero_tail.mjs'))await main();
