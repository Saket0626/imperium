/* Source VM + real local WebSocket/Vosk. Never a native browser/microphone test. */
import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {performance} from 'node:perf_hooks';
import {join} from 'node:path';
import {harness} from './test_voice_capture.mjs';

const require=createRequire(import.meta.url);
let Socket;try{Socket=require('ws');}catch{Socket=require('../.vance/node_modules/ws');}
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function waitFor(predicate,message,timeout=5000){
  const end=performance.now()+timeout;while(!predicate()&&performance.now()<end)await sleep(5);
  if(!predicate())throw new Error(message);
}
async function connection(ready,source){
  const socket=new Socket(ready.url,{origin:ready.origin,handshakeTimeout:3000});
  const received=[],sent=[];let error=null;
  const h=harness({mainSource:source,send(value){
    sent.push({type:typeof value==='string'?JSON.parse(value).type:'binary',at:performance.now()});
    if(socket.readyState===Socket.OPEN)socket.send(typeof value==='string'?value:Buffer.from(value));
  },close(){socket.close();}});
  socket.on('message',bytes=>{
    try{const value=JSON.parse(bytes.toString());received.push({...value,at:performance.now()});h.receive(value);}
    catch(failure){error=failure;}
  });
  socket.on('error',failure=>{error=failure;});socket.on('close',()=>h.disconnect());
  await waitFor(()=>socket.readyState===Socket.OPEN||error,'fixture-socket-open');if(error)throw error;
  socket.send(JSON.stringify({token:ready.token}));
  await waitFor(()=>received.some(e=>e.type==='ready')||error,'fixture-ready');if(error)throw error;
  return {socket,h,received,sent,error:()=>error,async close(){h.element('leave').onclick();socket.close();await waitFor(()=>socket.readyState===Socket.CLOSED,'fixture-socket-close');await sleep(100);}};
}

async function audioCase(ready,source,row,mode,setting){
  const bridge=await connection(ready,source);const {h,received,sent}=bridge;
  try{
    await waitFor(()=>!h.element('mic').disabled||bridge.error(),'fixture-recognizer-ready',8000);
    if(bridge.error())throw bridge.error();
    h.element('auto').checked=true;
    if(setting){h.element('patience').value=String(setting);h.element('patience').oninput();}
    const pcm=Buffer.from(row.pcm_s16le_base64,'base64');assert.equal(createHash('sha256').update(pcm).digest('hex'),row.sha256);
    const audio=Float32Array.from({length:pcm.length/2},(_,i)=>pcm.readInt16LE(i*2)/32768);
    const padded=new Float32Array(audio.length+56000);padded.set(audio);
    const began=performance.now();await h.element('mic').onclick();
    for(let offset=0;offset<padded.length;offset+=1600){
      const chunk=padded.subarray(offset,offset+1600);
      const due=began+(offset+chunk.length)/16;await sleep(Math.max(0,due-performance.now()));
      h.feed(chunk);
      if(bridge.error())throw bridge.error();
      const failure=received.find(e=>e.type==='capture-error');if(failure)throw new Error('capture failed: '+failure.code);
      if(h.events.some(e=>e.type==='mic-finish'))break;
    }
    const automatic=h.events.some(e=>e.type==='mic-finish');
    if(!automatic)h.element('finish').onclick();
    await waitFor(()=>received.some(e=>e.type==='reply')||bridge.error(),'fixture-reply');if(bridge.error())throw bridge.error();
    const reply=received.find(e=>e.type==='reply'),final=received.find(e=>e.type==='transcript'&&e.final);
    const finish=h.events.find(e=>e.type==='mic-finish'),finishSent=sent.find(e=>e.type==='mic-finish');
    assert.ok(final&&reply&&finish&&finishSent);assert.equal(reply.action_id,null);
    const utterance=h.utterances[0];assert.ok(utterance);utterance.onstart();utterance.onboundary({name:'word',charIndex:2});
    h.element('stop').onclick();utterance.onend();
    await waitFor(()=>received.some(e=>e.type==='interrupted'),'fixture-played-prefix-stop');
    return {case:row.case,mode,explicit_patience_ms:setting||null,input_sha256:row.sha256,
      automatic_finish:automatic,manual_fallback:!automatic,false_cutoff:finish.at<row.last_speech_sample/16,
      source_end_to_finish_ms:finish.at-row.last_speech_sample/16,
      capture_start_to_reply_ms:reply.at-began,finish_sent_to_reply_ms:reply.at-finishSent.at,
      synthesis_requests:h.utterances.length,first_intelligible_audio_ms:null,
      transcript:final.text,endpoint_decisions:received.filter(e=>e.type==='end-decision').map(({at,...e})=>e),
      activity_observations:received.filter(e=>e.type==='speech-activity').length,
      fixture_played_prefix:'A ',reply_generation:reply.generation,external_action_id:null,
      evidence:'current/frozen-baseline browser+worklet source VM over actual loopback WS/Vosk; synthetic audio; simulated playback acknowledgements'};
  }finally{await bridge.close();}
}

async function delayedReply(ready){
  const bridge=await connection(ready);const {h,received}=bridge;
  try{
    h.element('text').value='Fixture delayed reply';h.element('form').onsubmit({preventDefault(){}});
    await waitFor(()=>received.some(e=>e.type==='progress'),'fixture-progress');
    const progress=received.find(e=>e.type==='progress');assert.equal(progress.stage,'reply');assert.equal(h.utterances.length,0);
    h.element('text').value='Fixture replacement';h.element('form').onsubmit({preventDefault(){}});
    const replacement=h.events.findLast(e=>e.type==='text').request;
    await waitFor(()=>received.some(e=>e.type==='reply'&&e.request===replacement),'replacement-reply');
    assert.equal(received.filter(e=>e.type==='reply').length,1);
    return {progress_stage:progress.stage,progress_is_speech:false,obsolete_reply_dropped:true,
      replacement_verified:true,injected_reply_delay_ms:ready.fixture_reply_delay_ms,external_tool_wait:false,
      evidence:'actual local generating state/status and replacement; controlled reply delay, no connector or tool execution'};
  }finally{await bridge.close();}
}

export async function run(directory,{cases=null,modes=['baseline','current'],extra=true}={}){
  const ready=JSON.parse(await readFile(join(directory,'ready.json'),'utf8'));
  assert.match(ready.url,/^ws:\/\/127\.0\.0\.1:\d+\/session$/);
  const dataset=JSON.parse(await readFile(join(directory,'cases.json'),'utf8'));
  const baseline=await readFile(join(directory,'baseline-voice.js'),'utf8');
  assert.equal(createHash('sha256').update(baseline).digest('hex'),ready.baseline_sha256);
  const asset='prototype/imperium/pilot/voice_lab/voice.js';
  const current=await readFile(new URL('../'+asset,import.meta.url),'utf8');
  assert.equal(createHash('sha256').update(current).digest('hex'),ready.source_sha256[asset]);
  const results=[];
  try{
    for(const row of dataset.cases.filter(r=>!cases||cases.includes(r.case))){
      for(const mode of modes){results.push(await audioCase(ready,mode==='baseline'?baseline:current,row,mode));}
    }
    if(extra){
      for(const row of dataset.cases.filter(r=>['clean','quiet','pause1400'].includes(r.case))){
        for(const mode of modes)results.push({...await audioCase(ready,mode==='baseline'?baseline:current,row,mode),trial:2});
      }
      const row=dataset.cases.find(r=>r.case==='pause1400');
      for(const setting of [500,2000])results.push(await audioCase(ready,current,row,'current',setting));
    }
    const progress=extra?await delayedReply(ready):null;
    const report={evidence:'synthetic browser/worklet source VM connected to actual authenticated loopback WS/Vosk; no native UI, carrier or human hearing',
      cases:results,progress,baseline_commit:ready.baseline,baseline_js_sha256:ready.baseline_sha256,
      automatic_voice_accepted:false,external_provider_calls:0,language_model_inference:0,spend:'$0'};
    await writeFile(join(directory,'client-report.json'),JSON.stringify(report,null,2),{flag:'wx'});
    return {cases:results.map(({case:name,mode,explicit_patience_ms,automatic_finish,false_cutoff,source_end_to_finish_ms})=>({case:name,mode,explicit_patience_ms,automatic_finish,false_cutoff,source_end_to_finish_ms})),progress};
  }catch(error){await writeFile(join(directory,'client-failure.json'),JSON.stringify({error:String(error),completed:results},null,2),{flag:'wx'});throw error;}
  finally{await writeFile(join(directory,'stop'),'stop',{flag:'wx'});}
}
