/* Actual worklet + browser source; deterministic synthetic media, never a mic. */
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import {Blob,Buffer} from 'node:buffer';
import {URL} from 'node:url';

const dir=new URL('../prototype/imperium/pilot/voice_lab/',import.meta.url);
const main=await readFile(new URL('voice.js',dir),'utf8'),worklet=await readFile(new URL('capture.js',dir),'utf8');
export function harness(hooks={}){
  const els=new Map(),events=[],nodes=[],tracks=[],contexts=[],timers=[],scheduled=[],utterances=[],pageEvents={};let nonce=0,now=0,wallOffset=0,socket,Processor;
  const element=id=>{if(!els.has(id))els.set(id,{value:'',checked:id==='speak',disabled:false,textContent:'',children:[],append(x){this.children.push(x);if(!this.value&&x.value)this.value=x.value;},replaceChildren(){this.children=[];this.value='';},scrollIntoView(){},addEventListener(){},dispatchEvent(event){this['on'+event.type]?.(event);}});return els.get(id);};
  const localVoice={name:'Local',voiceURI:'local',lang:'en-US',localService:true};
  const wc={sampleRate:16000,AudioWorkletProcessor:class{constructor(){this.port={postMessage(value){this.deliver?.(value);}};}},registerProcessor(_name,p){Processor=p;}};
  vm.createContext(wc);vm.runInContext(worklet,wc);
  let request=async()=>{const track={stops:0,readyState:'live',addEventListener(){},stop(){this.stops++;this.readyState='ended';}};tracks.push(track);return {getTracks:()=>[track]};};
  let moduleReady=async()=>{};
  const ctx={document:{getElementById:element,createElement:()=>({scrollIntoView(){}}),addEventListener(){}},location:{hash:'#fixture',pathname:'/',host:'127.0.0.1:8796'},history:{replaceState(){}},
    window:{addEventListener(name,fn){pageEvents[name]=fn;}},navigator:{mediaDevices:{getUserMedia:()=>request()}},performance:{now:()=>now},Date:class extends Date{static now(){return now+wallOffset;}},
    crypto:{getRandomValues(bytes){bytes.fill(++nonce);return bytes;}},setTimeout(fn,delay){timers.push(fn);scheduled.push({at:now+delay,fn});},Blob,URL,Event:class{constructor(type){this.type=type;}},Option:class{constructor(text,value){this.textContent=text;this.value=value;}},
    SpeechSynthesisUtterance:class{constructor(text){this.text=text;}},speechSynthesis:{speaking:false,getVoices:()=>[localVoice],addEventListener(){},speak(v){utterances.push(v);},cancel(){events.push({type:'cancel-playback',at:now});}},
    WebSocket:class{static OPEN=1;constructor(){socket=this;this.readyState=1;this.bufferedAmount=0;}send(v){events.push(typeof v==='string'?{...JSON.parse(v),at:now}:{type:'binary',buffer:v,at:now});hooks.send?.(v);}close(){this.readyState=3;hooks.close?.();}},
    AudioContext:class{constructor(){this.state='running';this.audioWorklet={addModule:()=>moduleReady()};this.destination={};this.closes=0;contexts.push(this);}createMediaStreamSource(){return {connect(){}};}createGain(){return {gain:{},connect(){}};}addEventListener(){}async resume(){this.state='running';}async close(){this.closes++;this.state='closed';}},
    AudioWorkletNode:class{constructor(){this.processor=new Processor();const self=this;this.port={postMessage(value){self.processor.port.onmessage({data:value});}};this.processor.port.deliver=value=>this.port.onmessage?.({data:value});nodes.push(this);}connect(){return this;}disconnect(){}},
  };
  vm.createContext(ctx);vm.runInContext(hooks.mainSource||main,ctx);
  const receive=v=>socket.onmessage({data:JSON.stringify(v)});
  receive({type:'ready',asr:true,capture_protocol:'vance-capture-v2',expires_in:60,...hooks.ready});
  function feed(pcm){for(let i=0;i<pcm.length;i+=128){const block=pcm.subarray(i,i+128);now+=block.length/16;nodes.at(-1).processor.process([[block]]);}}
  function runDue(){let next;while((next=scheduled.findIndex(timer=>timer.at<=now))!==-1)scheduled.splice(next,1)[0].fn();}
  return {ctx,events,nodes,tracks,contexts,timers,utterances,element,receive,feed,runDue,advance(ms){now+=ms;},suspend(ms){wallOffset+=ms;},setRequest(fn){request=fn;},setModule(fn){moduleReady=fn;},disconnect(){socket.onclose();},pagehide(){pageEvents.pagehide();},now:()=>now};
}
function header(event){const v=new DataView(event.buffer);return {magic:String.fromCharCode(...new Uint8Array(event.buffer,0,4)),id:Buffer.from(event.buffer,4,12).toString('hex'),seq:v.getUint32(16),start:v.getUint32(20),final:v.getUint8(24),samples:(event.buffer.byteLength-25)/2};}
const sine=n=>Float32Array.from({length:n},(_,i)=>.2*Math.sin(2*Math.PI*320*i/16000));

const h=harness();await h.element('mic').onclick();h.feed(sine(2000));h.element('finish').onclick();
const binary=h.events.filter(e=>e.type==='binary').map(header);
assert.deepEqual(binary.map(r=>[r.magic,r.seq,r.start,r.samples,r.final]),[['VNC2',0,0,1600,0],['VNC2',1,1600,400,1]]);
assert.equal(binary[0].id,binary[1].id);
const done=h.events.findIndex(e=>e.type==='mic-finish');assert.ok(done>h.events.findLastIndex(e=>e.type==='binary'));
assert.equal(h.tracks[0].stops,1);
h.receive({type:'transcript',capture:binary[0].id,text:'Reviewed current transcript',final:true});assert.equal(h.element('text').value,'Reviewed current transcript');
const old=h.nodes[0];await h.element('mic').onclick();const before=h.events.filter(e=>e.type==='binary').length;
old.port.onmessage({data:{pcm:new ArrayBuffer(3200),capture:binary[0].id,start:0}});
h.receive({type:'transcript',capture:binary[0].id,text:'Stale transcript',final:true});assert.notEqual(h.element('text').value,'Stale transcript');
assert.equal(h.events.filter(e=>e.type==='binary').length,before);
h.element('stop').onclick();assert.equal(h.events.at(-1).type,'interrupt');

// A permission result or worklet load after close cannot retain a track or restart capture.
const p=harness();let resolvePermission;const delayedTrack={stops:0,stop(){this.stops++;}};
p.setRequest(()=>new Promise(resolve=>{resolvePermission=resolve;}));
const pending=p.element('mic').onclick();p.pagehide();resolvePermission({getTracks:()=>[delayedTrack]});await pending;
assert.equal(delayedTrack.stops,1);assert.equal(p.nodes.length,0);assert.equal(p.events.filter(e=>e.type==='mic-start').length,0);
const m=harness();let resolveModule;m.setModule(()=>new Promise(resolve=>{resolveModule=resolve;}));
const starting=m.element('mic').onclick();for(let i=0;i<20&&!resolveModule;i++)await Promise.resolve();assert.equal(typeof resolveModule,'function');m.disconnect();resolveModule();await starting;
assert.equal(m.tracks[0].stops,1);assert.equal(m.contexts[0].closes,1);assert.equal(m.nodes.length,0);

// Typed fallback supersedes a microphone startup, including its eventual failure.
for(const phase of ['permission','worklet','worklet-failure']){
  const fallback=harness();
  const delayed={stops:0,stop(){this.stops++;}};
  let release;
  if(phase==='permission'){
    fallback.setRequest(()=>new Promise(resolve=>{release=()=>resolve({getTracks:()=>[delayed]});}));
  }else{
    fallback.setModule(()=>new Promise((resolve,reject)=>{
      release=phase==='worklet'?resolve:()=>reject(Error('fixture module failure'));
    }));
  }
  const startup=fallback.element('mic').onclick();
  for(let i=0;i<20&&!release;i++)await Promise.resolve();
  assert.equal(typeof release,'function',phase);
  fallback.element('speak').checked=false;
  fallback.element('text').value='A typed fallback.';
  fallback.element('form').onsubmit({preventDefault(){}});
  const sent=fallback.events.find(e=>e.type==='text');
  assert.equal(sent.text,'A typed fallback.');
  fallback.receive({type:'turn',request:sent.request,generation:1,text:sent.text});
  const status=fallback.element('status').textContent;
  release();await startup;
  assert.equal(fallback.element('status').textContent,status,phase);
  assert.equal(fallback.events.filter(e=>['mic-start','cancel-reply','binary'].includes(e.type)).length,0,phase);
  assert.equal(fallback.nodes.length,0,phase);
  const track=phase==='permission'?delayed:fallback.tracks[0];
  assert.equal(track.stops,1,phase);
  assert.equal(fallback.contexts[0]?.closes??0,phase==='permission'?0:1,phase);
  fallback.receive({type:'reply',request:sent.request,generation:1,text:'The typed turn finished.',voice:{speed:1}});
  assert.match(fallback.element('thread').children.at(-1).textContent,/The typed turn finished/);
}

// An explicit later start is independent of the retired worklet.
const retry=harness();let releaseRetired;
retry.setModule(()=>new Promise(resolve=>{releaseRetired=resolve;}));
const retired=retry.element('mic').onclick();
for(let i=0;i<20&&!releaseRetired;i++)await Promise.resolve();
assert.equal(typeof releaseRetired,'function');
retry.element('speak').checked=false;
retry.element('text').value='Use text while the microphone starts.';
retry.element('form').onsubmit({preventDefault(){}});
const replacement=retry.events.find(e=>e.type==='text');
retry.receive({type:'turn',request:replacement.request,generation:1,text:replacement.text});
retry.receive({type:'reply',request:replacement.request,generation:1,text:'Typed reply.',voice:{speed:1}});
retry.setModule(async()=>{});
await retry.element('mic').onclick();
releaseRetired();await retired;
assert.equal(retry.events.filter(e=>e.type==='mic-start').length,1);
assert.equal(retry.nodes.length,1);
assert.deepEqual(retry.tracks.map(track=>track.stops),[1,0]);
assert.deepEqual(retry.contexts.map(context=>context.closes),[1,0]);
assert.equal(retry.element('status').textContent,'Listening locally…');
assert.match(retry.element('thread').children.at(-1).textContent,/Typed reply/);

// A delayed finish callback/timeout cannot finish or cancel a later capture.
const t=harness();await t.element('mic').onclick();const node=t.nodes[0],realPost=node.port.postMessage;
node.port.postMessage=value=>{if(value.type!=='finish')realPost(value);};t.feed(sine(100));t.element('finish').onclick();
const previous=t.events.find(e=>e.type==='mic-start').capture;t.element('stop').onclick();
await t.element('mic').onclick();await t.element('mic').onclick(); // Stop idle stream, then start a fresh one.
const finishCount=t.events.filter(e=>e.type==='mic-finish').length;node.port.onmessage({data:{type:'finished',capture:previous}});
for(const timer of t.timers.slice(1))timer();assert.equal(t.events.filter(e=>e.type==='mic-finish').length,finishCount);

// Actual waveform/8-ms block callbacks: brief noise is not sustained speech;
// intentional speech cancels pending playback and keeps contiguous preroll.
const b=harness();b.element('barge').checked=true;await b.element('mic').onclick();b.element('finish').onclick();
b.receive({type:'turn',generation:1,text:'fixture model wait'});
const interrupts=b.events.filter(e=>e.type==='interrupt').length;
b.feed(sine(320));b.feed(new Float32Array(3200));assert.equal(b.events.filter(e=>e.type==='interrupt').length,interrupts);
const began=b.now();b.feed(sine(4800));
const interruption=b.events.findLast(e=>e.type==='interrupt');assert.ok(interruption.at-began<=300);
const recent=b.events.filter(e=>e.type==='binary').map(header);assert.ok(recent.length>=2);
for(let i=1;i<recent.length;i++)if(recent[i].id===recent[i-1].id)assert.equal(recent[i].start,recent[i-1].start+recent[i-1].samples);

const e=harness();await e.element('mic').onclick();e.feed(sine(100));e.element('finish').onclick();const awaiting=e.events.find(x=>x.type==='mic-finish').capture;
e.receive({type:'capture-error',capture:awaiting,message:'Audio could not be verified.'});assert.equal(e.element('status').textContent,'Audio could not be verified.');
const q=harness();q.element('text').value='A typed question';q.element('form').onsubmit({preventDefault(){}});const request=q.events.find(x=>x.type==='text').request;
q.element('stop').onclick();assert.ok(q.events.some(x=>x.type==='cancel-reply'&&x.request===request));
q.receive({type:'turn',request,generation:1,text:'A typed question'});q.receive({type:'reply',request,generation:1,text:'Late reply.',voice:{speed:1},timing:{}});
assert.equal(q.utterances.length,0);assert.equal(q.element('thread').children.length,0);

// The server can require manual review even if the capture began in auto mode.
const forced=harness();forced.element('auto').checked=true;await forced.element('mic').onclick();
forced.feed(sine(100));forced.element('finish').onclick();
const forcedId=forced.events.find(x=>x.type==='mic-finish').capture;
forced.receive({type:'transcript',capture:forcedId,text:'Unreviewed shared audio',final:true,review_required:true});
assert.equal(forced.element('text').value,'Unreviewed shared audio');
assert.equal(forced.events.filter(e=>e.type==='text').length,0);

const crew=harness();crew.element('auto').checked=true;
crew.receive({type:'ready',asr:true,capture_protocol:'vance-capture-v2',expires_in:60,company:{active:true,context:'drycrew',voice_review_required:true}});
assert.equal(crew.element('auto').disabled,true);
assert.equal(crew.element('auto').checked,false);
await crew.element('mic').onclick();
assert.equal(crew.events.find(e=>e.type==='mic-start').auto,false);

export const report={passed:true,checks:['worklet-tail-preserved','wire-header-sequence-and-position','tail-before-finish-command','cancelled-worklet-cannot-feed-new-turn',
 'late-permission-track-disposed','late-worklet-load-disposed','typing-supersedes-late-permission','typing-supersedes-late-worklet','late-worklet-rejection-preserves-text','explicit-mic-retry-after-text','late-finish-and-timeout-fenced','brief-noise-not-sustained-speech','synthetic-interruption-control-under-300ms','barge-preroll-contiguous',
 'transcripts-bound-to-capture','finalization-error-after-hardware-close','cancel-before-turn-ack-fences-late-reply','server-can-force-manual-review','drycrew-disables-auto-submit'],
 evidence:'actual worklet/browser source VM; synthetic PCM/control timing, not acoustic or human proof'};

export async function measure(pcm,sustain=240){
  const h=harness();h.element('barge').checked=true;h.element('sustain').value=String(sustain);
  await h.element('mic').onclick();h.element('finish').onclick();h.receive({type:'turn',generation:1,text:'synthetic pending reply'});
  h.feed(pcm);const event=h.events.find(e=>e.type==='interrupt');h.element('leave').onclick();
  return {interrupted:!!event,source_start_to_control_ms:event?.at??null,sustain_ms:sustain,evidence:'source VM synthetic waveform; not acoustic stopping latency'};
}
