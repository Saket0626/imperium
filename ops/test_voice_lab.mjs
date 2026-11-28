/* Deterministic browser-contract tests. No browser, microphone or network IO. */
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import {Blob, Buffer} from 'node:buffer';
import {URL} from 'node:url';

const root = new URL('../prototype/imperium/pilot/voice_lab/', import.meta.url);
const source = await readFile(new URL('voice.js',root),'utf8');
const capture = await readFile(new URL('capture.js',root),'utf8');
const elements = new Map();
function element(id){if(!elements.has(id))elements.set(id,{
  value:'',checked:id==='speak',disabled:false,textContent:'',children:[],
  append(value){this.children.push(value);if(!this.value&&value.value)this.value=value.value;},
  replaceChildren(){this.children=[];this.value='';},scrollIntoView(){},click(){},addEventListener(){},
  dispatchEvent(event){this['on'+event.type]?.(event);},
});return elements.get(id);}
let sockets=[],utterances=[],events=[],clock=1000, voiceListener,nonce=0,micRequests=0;
const remote={name:'Cloud',voiceURI:'remote',localService:false};
const local={name:'Installed',voiceURI:'installed',lang:'en-US',localService:true};
let available=[];
const context={
  document:{getElementById:element,createElement:()=>({scrollIntoView(){},click(){}}),addEventListener(){}},
  location:{hash:'#test-token',pathname:'/',host:'127.0.0.1:8796'},history:{replaceState(){}},
  window:{addEventListener(){}},navigator:{mediaDevices:{getUserMedia(){micRequests++;return new Promise(()=>{});}}},performance:{now:()=>clock},
  setTimeout(){},clearTimeout(){},Blob,URL,Event:class{constructor(type){this.type=type;}},Option:class{constructor(text,value){this.textContent=text;this.value=value;}},
  crypto:{getRandomValues(bytes){bytes.fill(++nonce);return bytes;}},
  SpeechSynthesisUtterance:class{constructor(text){this.text=text;}},
  speechSynthesis:{speaking:false,getVoices:()=>available,
    addEventListener(_kind,listener){voiceListener=listener;},
    speak(value){utterances.push(value);},cancel(){events.push('cancel');}},
  WebSocket:class{static OPEN=1;constructor(){sockets.push(this);this.readyState=1;this.bufferedAmount=0;}
    send(value){events.push(typeof value==='string'?JSON.parse(value):value);}close(){this.readyState=3;}},
};
vm.createContext(context);vm.runInContext(source,context);
assert.equal(element('speak').disabled,true);
available=[remote,local];voiceListener();
assert.equal(element('speak').disabled,false);
assert.equal(element('speak').checked,true);
assert.equal(element('voice').children.length,1);
assert.equal(element('voice').value,'installed');
const socket=sockets[0];socket.onopen();
assert.equal(events.at(-1).token,'test-token');
assert.equal(events.at(-1).work_progress_protocol,'vance-foreground-work-v1');
assert.equal(events.at(-1).work_result_protocol,'vance-foreground-result-v1');
assert.equal(events.at(-1).work_speech_media_protocol,'vance-work-speech-media-v1');
assert.equal(events.at(-1).company_status_protocol,'vance-company-status-v1');
assert.equal(events.at(-1).pronunciation_protocol,'vance-local-pronunciations-v1');
const receive=value=>socket.onmessage({data:JSON.stringify(value)});
receive({type:'ready',asr:true,capture_protocol:'vance-capture-v2',work_speech:true,work_results:true,expires_in:60});
element('voice').onchange();assert.equal(events.at(-1).type,'voice-select');
assert.equal(events.at(-1).voice_id,'installed');
receive({type:'voice-selected',voice:{voice_id:'installed'}});
element('voice').value='unsaved';
vm.runInContext('pending=true',context);
receive({type:'voice-selection-error',message:"I couldn't save the voice change. You can try again."});
assert.equal(element('voice').value,'installed');
assert.equal(vm.runInContext('pending',context),true);
assert.equal(element('status').textContent,"I couldn't save the voice change. You can try again.");
function turn(generation,text){receive({type:'turn',generation,text:'hello'});receive({type:'reply',generation,text,voice:{speed:.9},timing:{}});}
turn(1,'Zoë 🚀 says hello. Never played.');
assert.equal(utterances.length,1);
const first=utterances[0];assert.equal(first.voice,local);assert.equal(first.rate,.9);
first.onstart();first.onboundary({name:'word',charIndex:7});
assert.equal(events.at(-1).heard,6); // UTF-16 surrogate pair converted to Unicode points.
element('stop').onclick();
assert.equal(events.at(-2),'cancel');
assert.equal(events.at(-1).type,'interrupt');
const before=events.length;
first.onend();first.onboundary({name:'word',charIndex:20});
assert.equal(events.length,before);
receive({type:'reply',generation:1,text:'Late words',voice:{},timing:{}});
assert.equal(utterances.length,1);
receive({type:'interrupted',generation:2});
receive({type:'history-unavailable',generation:1,message:'stale history warning'});
assert.notEqual(element('status').textContent,'stale history warning');
receive({type:'history-unavailable',generation:2,message:'Current context could not be saved.'});
assert.equal(element('status').textContent,'Current context could not be saved.');
receive({type:'interrupted',generation:2,context_saved:false,journal_saved:false});
assert.match(element('status').textContent,/Speech stopped.*couldn't be saved/);
turn(3,'A short reply.');
const beforeLateStart=events.length;first.onstart();assert.equal(events.length,beforeLateStart);
receive({type:'error',generation:1,message:'stale'});
assert.notEqual(element('status').textContent,'stale');
utterances.at(-1).onend();
assert.equal(events.at(-1).complete,true);
assert.equal(events.at(-1).heard,'A short reply.'.length);

receive({type:'turn',generation:31,text:'Say hello in the story'});
receive({type:'reply',generation:31,text:'José met Ana.',voice:{pronunciations:{José:'ho ZAY'}},apply_pronunciations:true});
const guided=utterances.at(-1);
assert.equal(guided.text,'ho ZAY met Ana.');
assert.match(element('thread').children.at(-1).textContent,/José met Ana/);
guided.onboundary({name:'word',charIndex:3}); // Inside the spoken name.
assert.equal(events.at(-1).heard,0);
guided.onboundary({name:'word',charIndex:7}); // First boundary after the spoken name.
assert.equal(events.at(-1).heard,5);
guided.onend();
assert.equal(events.at(-1).heard,Array.from('José met Ana.').length);
assert.equal(events.at(-1).complete,true);
receive({type:'turn',generation:32,text:'A verified status'});
receive({type:'reply',generation:32,text:'José was the exact recipient.',voice:{pronunciations:{José:'ho ZAY'}},apply_pronunciations:false});
assert.equal(utterances.at(-1).text,'José was the exact recipient.');
utterances.at(-1).onend();
const chunks=vm.runInContext(
  `speechChunks('a '.repeat(89)+'José-Luis, Joselyn and José.', {'José-Luis':'ho say loo ees',José:'ho ZAY',Joselyn:'<tag>'})`,context
);
assert.equal(chunks[0].text.length,178);
assert.equal(chunks[1].text,'ho say loo ees, Joselyn and ho ZAY.');
assert.equal(chunks[1].boundaries[3],178);
assert.equal(chunks[1].boundaries[14],187); // A whole name at the chunk boundary.

const spokenBeforeMute=utterances.length;
receive({type:'turn',generation:4,text:'Priority mute'});
assert.equal(element('speak').checked,false);
assert.equal(events.at(-1),'cancel');
receive({type:'reply',generation:4,text:'Company paused.',voice:{},timing:{}});
assert.equal(utterances.length,spokenBeforeMute);
receive({type:'turn',generation:5,text:'Resume company'});
receive({type:'reply',generation:5,text:'Resumed.',voice:{},timing:{}});
assert.equal(utterances.length,spokenBeforeMute); // Playback requires a human toggle after priority mute.
element('speak').checked=true;
element('priority').onclick();
assert.equal(element('speak').checked,false);
assert.equal(events.at(-1).text,'Priority mute');
const firstMute=events.at(-1).request;
assert.match(firstMute,/^[a-f0-9]{24}$/);
assert.equal(element('mic').disabled,true);
assert.equal(element('speak').disabled,true);
assert.equal(element('send').disabled,true);
element('mic').onclick();
receive({type:'context-changed',generation:6,company:{active:false}});
receive({type:'recognition-state',state:'ready',capture_protocol:'vance-capture-v2'});
receive({type:'reply',generation:6,request:'unrelated',company:{active:false,muted:true}});
assert.equal(micRequests,0);
assert.equal(element('mic').disabled,true);
assert.equal(element('send').disabled,true);
receive({type:'error',request:firstMute,code:'voice-journal-busy'});
assert.equal(element('mic').disabled,true);
assert.match(element('status').textContent,/try Human channel again/);
element('priority').onclick();
const confirmedMute=events.at(-1).request;
assert.notEqual(confirmedMute,firstMute);
receive({type:'reply',generation:6,request:confirmedMute,company:{active:false,muted:true}});
assert.equal(element('mic').disabled,true);
assert.equal(element('send').disabled,false);
assert.match(element('status').textContent,/Muted for human communication/);
assert.equal(utterances.length,spokenBeforeMute);
receive({type:'context-changed',generation:6,company:{active:false,muted:false}});
assert.equal(element('speak').checked,false);
element('thread').children=[{textContent:'old-private-sentinel'}];
element('speak').checked=true;
receive({type:'turn',generation:7,text:'Company erase'});
assert.equal(element('speak').checked,false);
assert.equal(element('thread').children.length,1);
assert.equal(element('thread').children[0].textContent,'You: Company erase');
receive({type:'ready',asr:false,work_speech:true,work_results:true,expires_in:60,
  company:{active:true,context:'fixture',recall:'facts',checkins:'off',scope:1},
  company_availability:{scope:1,link:'offline',conversation:'unavailable'}});
assert.equal(element('recall').value,'facts');assert.equal(element('apply-recall').disabled,false);
const availability=element('company-availability');
assert.match(availability.textContent,/simulated link is offline.*unavailable/);
receive({type:'company-availability',scope:1,link:'offline',conversation:'ready'});
assert.match(availability.textContent,/simulated link is offline.*local model is ready/);
assert.equal(element('mic').disabled,true); // Conversation readiness never starts or enables capture.
receive({type:'company-availability',scope:0,link:'online',conversation:'ready'});
assert.match(availability.textContent,/simulated link is offline/);
element('recall').value='off';element('apply-recall').onclick();
assert.equal(events.at(-1).text,'Company recall off');
element('checkin-preview').onclick();assert.equal(events.at(-1).text,'Company check-ins preview');
element('checkin-off').onclick();assert.equal(events.at(-1).text,'Company check-ins off');
receive({type:'context-changed',generation:8,company:{active:false,scope:2}});
assert.equal(element('apply-recall').disabled,true);
assert.equal(availability.hidden,true);
assert.equal(availability.textContent,'');
receive({type:'company-availability',scope:1,link:'offline',conversation:'ready'});
assert.equal(availability.hidden,true);
receive({type:'company-availability',scope:3,link:'online',conversation:'unverified'});
assert.match(availability.textContent,/simulated link is online.*readiness is unverified/);
receive({type:'priority-stop',control:'fixture-signal'});
assert.equal(availability.hidden,true);
receive({type:'company-availability',scope:4,link:'online',conversation:'ready'});
assert.equal(availability.textContent,'');
receive({type:'context-changed',generation:8,control:'fixture-signal',company:{active:false,scope:4,muted:true}});
receive({type:'context-changed',generation:8,company:{active:false,scope:5,muted:false}});
assert.equal(availability.hidden,true);

// Crew media holds during a durable browser or reconnect mute until its matching receipt.
receive({type:'ready',asr:true,capture_protocol:'vance-capture-v2',work_speech:true,work_results:true,priority_control:true,expires_in:60});
element('speak').checked=true;
element('priority').onclick();
const crewRequest=events.at(-1);
assert.equal(crewRequest.type,'priority-mute');
assert.equal(crewRequest.text,undefined);
assert.match(crewRequest.request,/^[a-f0-9]{24}$/);
assert.equal(element('mic').disabled,true);
assert.equal(element('send').disabled,true);
receive({type:'priority-stop',control:'browser-signal'});
receive({type:'context-changed',generation:8,control:'old-signal',company:{active:false,muted:true}});
assert.equal(element('send').disabled,true);
receive({type:'context-changed',generation:8,control:'browser-signal',company:{active:false,muted:true}});
assert.equal(events.findLast(event=>event?.type==='priority-received').control,'browser-signal');
assert.equal(element('send').disabled,false);
assert.equal(element('mic').disabled,true);
receive({type:'ready',asr:true,capture_protocol:'vance-capture-v2',work_speech:true,work_results:true,priority_control:true,priority_pending:'reconnect-signal',expires_in:60});
assert.equal(element('mic').disabled,true);
assert.equal(element('send').disabled,true);
receive({type:'context-changed',generation:8,control:'reconnect-signal',company:{active:false,muted:true}});
assert.equal(element('send').disabled,false);
assert.equal(element('mic').disabled,true);
receive({type:'context-changed',generation:8,company:{active:false,muted:false}});
assert.equal(element('speak').checked,false);
receive({type:'recognition-state',state:'preparing',capture_protocol:'vance-capture-v2'});

// The same installed voice and unchanged text receive only a bounded rate factor.
element('speak').checked=true;
receive({type:'turn',generation:9,text:'hello'});
receive({type:'reply',generation:9,text:'Same verified words.',voice:{speed:1},delivery:{speed_factor:.9},timing:{}});
assert.equal(utterances.at(-1).voice,local);assert.equal(utterances.at(-1).rate,.9);
utterances.at(-1).onend();
receive({type:'turn',generation:10,text:'hello'});
receive({type:'reply',generation:10,text:'Same verified words.',voice:{speed:1},delivery:{speed_factor:7},timing:{}});
assert.equal(utterances.at(-1).rate,1);utterances.at(-1).onend();

// Work updates are visual by default and stay outside the conversation.
const action='a'.repeat(32);
receive({type:'turn',generation:11,text:'Check my calendar tomorrow.'});
receive({type:'reply',generation:11,text:'Review saved.',voice:{},action_id:action,action_state:'proposed'});
utterances.at(-1).onend();
const update={type:'work-progress',generation:11,action_id:action,message:'Still in progress.',request:null};
const beforeNotice=[utterances.length,events.length,element('thread').children.length,element('status').textContent];
receive({...update,action_id:'f'.repeat(32)});
assert.equal(element('work-progress').hidden,true);
receive(update);
assert.equal(element('work-progress').hidden,false);
assert.equal(element('work-progress').textContent,'Still in progress.');
assert.deepEqual([utterances.length,events.length,element('thread').children.length,element('status').textContent],beforeNotice);
receive({...update,message:null});
assert.equal(element('work-progress').hidden,true);
element('stop').onclick();
receive(update);
assert.equal(element('work-progress').hidden,true);

element('speak-work').checked=true;
function proposeWork(generation){
  receive({type:'turn',generation,text:'Check my calendar tomorrow.'});
  receive({type:'reply',generation,text:'Review saved.',voice:{speed:.85},action_id:action,action_state:'proposed'});
  return {...update,generation};
}
const spokenNotice=proposeWork(12),main=utterances.at(-1);
const beforePrepare=events.length;
receive(spokenNotice);
assert.equal(events.length,beforePrepare); // Finish the normal reply first.
main.onend();
assert.deepEqual(events.at(-1),{type:'prepare-work-playback',generation:12,request:null,action_id:action});
const offer={...spokenNotice,type:'work-playback'};
const beforeSpeech=[utterances.length,events.length,element('thread').children.length];
receive({...offer,generation:11});
assert.equal(utterances.length,beforeSpeech[0]);
receive(offer);
const work=utterances.at(-1);
assert.equal(work.text,offer.message);assert.equal(work.rate,.85);assert.equal(work.voice,local);
work.onstart();work.onboundary?.({name:'word',charIndex:8});
receive(offer);
assert.deepEqual([utterances.length,events.length,element('thread').children.length],
  [beforeSpeech[0]+1,beforeSpeech[1],beforeSpeech[2]]);
element('stop').onclick();
assert.equal(events[beforeSpeech[1]],'cancel');assert.equal(events[beforeSpeech[1]+1].type,'interrupt');
const afterStop=events.length;work.onend();receive(offer);assert.equal(events.length,afterStop);
const clearNotice=proposeWork(13);utterances.at(-1).onend();receive(clearNotice);
receive({...clearNotice,message:null});
const afterClear=utterances.length;receive({...clearNotice,type:'work-playback'});
assert.equal(utterances.length,afterClear);
const expired=proposeWork(14);utterances.at(-1).onend();receive(expired);
clock+=751;receive({...expired,type:'work-playback'});
assert.equal(utterances.at(-1).text,'Review saved.');
const noise=proposeWork(15);utterances.at(-1).onend();
vm.runInContext('watchTalkAt=performance.now()',context);
const beforeNoise=events.length;receive(noise);
assert.equal(events.length,beforeNoise);assert.equal(element('work-progress').hidden,false);
vm.runInContext('watchTalkAt=-Infinity',context);
const off=proposeWork(16);utterances.at(-1).onend();receive(off);
element('speak-work').checked=false;element('speak-work').onchange();
receive({...off,type:'work-playback'});assert.equal(utterances.at(-1).text,'Review saved.');
element('speak-work').checked=true;
const barged=proposeWork(17);utterances.at(-1).onend();receive(barged);
receive({...barged,type:'work-playback'});
const beforeBarge=events.length,bargedUtterance=utterances.at(-1);
vm.runInContext("wireCapture={id:'work-watch',watch:true,auto:true}",context);
receive({type:'speech-confirmed',capture:'work-watch',generation:17,source_samples:1600});
assert.equal(events[beforeBarge],'cancel');
assert.deepEqual(events[beforeBarge+1],{type:'interrupt',generation:17,heard:13,capture:'work-watch'});
bargedUtterance.onend();assert.equal(events.length,beforeBarge+2);
assert.equal(vm.runInContext('wireCapture.confirmed&&transcribing',context),true);
vm.runInContext('cancelCapture()',context);

// A typed side question interrupts playback but retains the server's work watch.
proposeWork(18);
const beforeSide=events.length;
vm.runInContext("submitText('What is a workshop?')",context);
assert.equal(events[beforeSide],'cancel');
assert.deepEqual(events[beforeSide+1],{type:'interrupt',generation:18,heard:0,next_turn:true});
const sideRequest=events.at(-1).request;
assert.equal(events.at(-1).type,'text');
receive({type:'interrupted',generation:19});
receive({type:'turn',generation:20,request:sideRequest,text:'What is a workshop?'});
receive({type:'reply',generation:20,request:sideRequest,text:'A hands-on session.',voice:{},work_action_id:action});
const sideReply=utterances.at(-1);
const sideUpdate={...update,generation:20,request:sideRequest,message:'Still checking your Calendar request.'};
receive({...sideUpdate,generation:18});
receive({...sideUpdate,request:null});
assert.equal(element('work-progress').hidden,true);
receive(sideUpdate);
assert.equal(element('work-progress').textContent,sideUpdate.message);
sideReply.onend();
assert.deepEqual(events.at(-1),{type:'prepare-work-playback',generation:20,request:sideRequest,action_id:action});
const result={...sideUpdate,type:'work-result',message:'No busy time was returned for that window.'};
receive({...result,generation:18});
assert.equal(element('work-progress').textContent,sideUpdate.message);
receive(result);
assert.equal(element('work-progress').textContent,result.message);
assert.deepEqual(events.at(-1),{type:'prepare-work-result',generation:20,request:sideRequest,action_id:action});
receive({...sideUpdate,type:'work-playback'});
assert.equal(utterances.at(-1),sideReply);
receive({...result,type:'work-result-playback'});
const resultSpeech=utterances.at(-1);
assert.equal(resultSpeech.text,result.message);
receive({...result,message:null});
assert.equal(element('work-progress').hidden,true);
assert.equal(events.at(-1),'cancel');
element('stop').onclick();
assert.equal(element('work-progress').hidden,true);
receive({...sideUpdate,type:'work-playback'});
assert.equal(utterances.at(-1),resultSpeech);

proposeWork(21);
const beforeResultReplyEnd=events.length;
receive({...result,generation:21,request:null});
assert.equal(events.length,beforeResultReplyEnd);
utterances.at(-1).onend();
assert.deepEqual(events.at(-1),{type:'prepare-work-result',generation:21,request:null,action_id:action});
element('stop').onclick();

// Exercise actual capture callbacks: analysis patience is bounded and explicit
// user controls win. A cancelled capture cannot change the next capture's timer.
let processor;
context.navigator.mediaDevices={getUserMedia:async()=>({getTracks:()=>[{readyState:'live',addEventListener(){},stop(){}}]})};
context.AudioContext=class{constructor(){this.state='running';this.audioWorklet={addModule:async()=>{}};this.destination={};}
  createMediaStreamSource(){return {connect(){}};}createGain(){return {gain:{},connect(){}};}addEventListener(){}async resume(){this.state='running';}async close(){this.state='closed';}};
context.AudioWorkletNode=class{constructor(){processor=this;const self=this;this.port={postMessage(value){if(value.type==='finish')self.port.onmessage({data:{type:'finished',capture:value.capture}});}};}connect(){return this;}disconnect(){}};
element('auto').checked=true;element('barge').checked=false;element('patience').value='500';element('sustain').value='150';
assert.equal(element('mic').disabled,true);
receive({type:'recognition-state',state:'ready',elapsed_ms:1400,capture_protocol:'vance-capture-v2'});
assert.equal(element('mic').disabled,false);
vm.runInContext("submittedRequest={id:'earlier-reply'}",context);
await element('mic').onclick();
assert.deepEqual(events.find(value=>value.type==='cancel-reply'&&value.request==='earlier-reply'),
  {type:'cancel-reply',request:'earlier-reply',next_turn:true});
receive({type:'capture',capture:'first'});receive({type:'cadence',capture:'first',extra_silence_ms:200});
processor.port.onmessage({data:{rms:.1,ms:200}});
let finishes=events.filter(e=>e.type==='mic-finish').length;
processor.port.onmessage({data:{rms:0,ms:600}});
assert.equal(events.filter(e=>e.type==='mic-finish').length,finishes);
processor.port.onmessage({data:{rms:0,ms:150}});
assert.equal(events.filter(e=>e.type==='mic-finish').length,finishes+1);
await element('mic').onclick();
receive({type:'capture',capture:'second'});
receive({type:'cadence',capture:'first',extra_silence_ms:200});
processor.port.onmessage({data:{rms:.1,ms:200}});
finishes=events.filter(e=>e.type==='mic-finish').length;
processor.port.onmessage({data:{rms:0,ms:600}});
assert.equal(events.filter(e=>e.type==='mic-finish').length,finishes+1);
await element('mic').onclick();
receive({type:'capture',capture:'third'});receive({type:'cadence',capture:'third',extra_silence_ms:200});
element('patience').oninput();
processor.port.onmessage({data:{rms:.1,ms:200}});
finishes=events.filter(e=>e.type==='mic-finish').length;
processor.port.onmessage({data:{rms:0,ms:600}});
assert.equal(events.filter(e=>e.type==='mic-finish').length,finishes+1);

function resample(rate,block){
  let Processor,frames=[];
  const worklet={sampleRate:rate,AudioWorkletProcessor:class{constructor(){this.port={postMessage(value){if(value.pcm)frames.push(value.pcm);}};}},
    registerProcessor(_name,constructor){Processor=constructor;}};
  vm.createContext(worklet);vm.runInContext(capture,worklet);
  const instance=new Processor();
  const signal=Float32Array.from({length:rate},(_,i)=>.3*Math.sin(2*Math.PI*512*i/rate));
  for(let start=0;start<signal.length;start+=block)instance.process([[signal.subarray(start,start+block)]]);
  return {frames,signal};
}
const a=resample(48000,128),b=resample(48000,223);
assert.equal(a.frames.length,10);assert.equal(b.frames.length,10);
for(let i=0;i<10;i++)assert.deepEqual(Buffer.from(a.frames[i]),Buffer.from(b.frames[i]));
const firstFrame=new DataView(a.frames[0]);
for(let i=0;i<1600;i++){
  const value=(a.signal[3*i]+a.signal[3*i+1]+a.signal[3*i+2])/3;
  assert.equal(firstFrame.getInt16(i*2,true),Math.round(value*(value<0?32768:32767)));
}
assert.equal(resample(44100,128).frames.length,10);
vm.runInContext("submittedRequest={id:'bbbbbbbbbbbbbbbbbbbbbbbb',auto:true};pending=true;entry('You','Old context fixture');",context);
element('text').value='Old draft';element('partial').textContent='Old partial';
receive({type:'error',request:'aaaaaaaaaaaaaaaaaaaaaaaa',context_changed:true,live_generation:41,company:{active:false},message:'stale context error'});
assert.notEqual(element('thread').children.length,0);
assert.equal(vm.runInContext('pending',context),true);
receive({type:'error',request:'bbbbbbbbbbbbbbbbbbbbbbbb',context_changed:true,live_generation:42,company:{active:false},message:'Conversation changed; please send again.'});
assert.equal(element('thread').children.length,0);
assert.equal(element('text').value,'');assert.equal(element('partial').textContent,'');
assert.equal(vm.runInContext('pending',context),false);
assert.equal(vm.runInContext('generation',context),42);
assert.equal(element('speak').checked,false);
element('text').value='Another old draft';element('partial').textContent='Another partial';
receive({type:'context-changed',generation:43,company:{active:false}});
assert.equal(element('text').value,'');assert.equal(element('partial').textContent,'');
element('speak').checked=true;
turn(44,'Queued speech has not started.');
const queuedSpeech=utterances.at(-1);
assert.equal(context.speechSynthesis.speaking,false);
assert.equal(queuedSpeech.text,'Queued speech has not started.');
const waitAt=events.length;
element('text').value='Wait';
element('form').onsubmit({preventDefault(){}});
assert.equal(events[waitAt],'cancel');
assert.equal(events[waitAt+1].type,'interrupt');
assert.equal(events[waitAt+1].heard,0);
assert.equal(events.at(-1).text,'Wait');
const afterWait=events.length;
queuedSpeech.onstart();queuedSpeech.onboundary({name:'word',charIndex:7});queuedSpeech.onend();
assert.equal(events.length,afterWait);
const statusRequest='a'.repeat(24);
element('speak').checked=true;
vm.runInContext(`submittedRequest={id:'${statusRequest}'}`,context);
receive({type:'turn',generation:45,text:'Status',request:statusRequest});
receive({type:'reply',generation:45,text:'Outdated private status. Never play this part.',request:statusRequest,voice:{},timing:{}});
const obsolete=utterances.at(-1);
const beforeWithdrawal=events.length;
receive({type:'status-withdrawn',generation:44,next_generation:45,request:statusRequest});
receive({type:'status-withdrawn',generation:45,next_generation:46,request:'b'.repeat(24)});
assert.equal(events.length,beforeWithdrawal);
vm.runInContext("submittedRequest={id:'dddddddddddddddddddddddd'}",context);
receive({type:'status-withdrawn',generation:45,next_generation:46,request:statusRequest});
assert.equal(events[beforeWithdrawal],'cancel');
assert.equal(events.length,beforeWithdrawal+1);
assert.equal(vm.runInContext('submittedRequest.id',context),'d'.repeat(24));
assert.equal(vm.runInContext('generation',context),46);
assert.ok(element('thread').children.every(row=>!row.textContent.includes('Outdated private status')));
const afterWithdrawal=events.length;
obsolete.onstart();obsolete.onboundary({name:'word',charIndex:9});obsolete.onend();
assert.equal(events.length,afterWithdrawal);
function reviewTranscript(capture,text){
  vm.runInContext(`awaitingTranscript='${capture}'`,context);
  receive({type:'transcript',capture,text,final:true,review_required:true});
}
// Optional second recognizer never replaces the authenticated user's draft
// automatically, and a local edit/stop/context change retires the result.
vm.runInContext('transcriptShadowEnabled=true;connected=true;closed=false;companyMuted=false;browserMute=false;priorityPending=null',context);
const shadowCapture='a'.repeat(24),shadowGeneration=vm.runInContext('generation',context);
const primary='Meet Jo on Friday.',alternate='Meet Joe on Friday.';
reviewTranscript(shadowCapture,primary);
const shadowFrame={type:'transcript-shadow',capture:shadowCapture,generation:shadowGeneration,primary,alternate,comparison:'different',elapsed_ms:120};
receive({...shadowFrame,capture:'b'.repeat(24)});assert.equal(element('transcript-shadow').hidden,true);
receive({...shadowFrame,generation:shadowGeneration+1});assert.equal(element('transcript-shadow').hidden,true);
receive(shadowFrame);assert.equal(element('transcript-shadow').hidden,false);assert.equal(element('text').value,primary);
assert.equal(element('transcript-shadow-text').textContent,alternate);
const beforeSelect=events.length;element('transcript-shadow-use').onclick();
assert.equal(element('text').value,alternate);assert.equal(element('transcript-shadow').hidden,true);
assert.deepEqual(events.slice(beforeSelect),[{type:'transcript-review-dismiss',capture:shadowCapture,generation:shadowGeneration}]);
receive(shadowFrame);assert.equal(element('transcript-shadow').hidden,true);
element('form').onsubmit({preventDefault(){}});assert.equal(events.at(-1).text,alternate);assert.equal(events.at(-1).review,shadowCapture);
const editedCapture='b'.repeat(24),editedGeneration=vm.runInContext('generation',context);
reviewTranscript(editedCapture,primary);element('text').value='Meet Joseph on Friday.';element('text').oninput();
receive({...shadowFrame,capture:editedCapture,generation:editedGeneration});assert.equal(element('transcript-shadow').hidden,true);
assert.equal(element('text').value,'Meet Joseph on Friday.');assert.equal(events.at(-1).type,'transcript-review-dismiss');
const stoppedCapture='9'.repeat(24),stoppedGeneration=vm.runInContext('generation',context);
reviewTranscript(stoppedCapture,primary);receive({...shadowFrame,capture:stoppedCapture,generation:stoppedGeneration});assert.equal(element('transcript-shadow').hidden,false);
element('stop').onclick();assert.equal(element('transcript-shadow').hidden,true);receive({...shadowFrame,capture:stoppedCapture,generation:stoppedGeneration});assert.equal(element('transcript-shadow').hidden,true);
vm.runInContext('clearTranscriptReview();transcriptShadowEnabled=false',context);
const roomCapture='c'.repeat(24);
reviewTranscript(roomCapture,'Company offline');
element('text').value='Company offline.';
element('form').onsubmit({preventDefault(){}});
assert.equal(events.at(-1).text,'Company offline.');
assert.equal(events.at(-1).review,roomCapture);
assert.equal(element('partial').textContent,'');
reviewTranscript('d'.repeat(24),'Old room transcript');
receive({type:'context-changed',generation:45,company:{active:false}});
assert.equal(element('text').value,'');
element('text').value='Company status';
element('form').onsubmit({preventDefault(){}});
assert.equal(events.at(-1).text,'Company status');
assert.equal('review' in events.at(-1),false);
const listeningRequest='f'.repeat(24);
vm.runInContext(`pending=true; submittedRequest={id:'${listeningRequest}'}`,context);
const listeningGeneration=vm.runInContext('generation+1',context);
element('partial').textContent='Private speech';
const listeningThreadSize=element('thread').children.length;
receive({type:'listening-only',generation:listeningGeneration,request:statusRequest});
assert.equal(element('partial').textContent,'Private speech');
assert.equal(vm.runInContext('pending',context),true);
receive({type:'listening-only',generation:listeningGeneration,request:listeningRequest});
assert.equal(element('partial').textContent,'');
assert.equal(element('thread').children.length,listeningThreadSize);
assert.equal(vm.runInContext('pending',context),false);
assert.match(element('status').textContent,/you can answer now/);
reviewTranscript('e'.repeat(24),'Priority mute');
element('form').onsubmit({preventDefault(){}});
assert.equal(events.at(-1).text,'Priority mute');
assert.equal(events.at(-1).review,'e'.repeat(24));
assert.equal(element('mic').disabled,true);
// A stale render response is authoritative: never fall back to speaking its
// retired text. Only a current renderer-unavailable response may fall back.
context.AbortController=AbortController;context.localVoice=local;
const resetNeural=()=>vm.runInContext("closed=false;connected=true;companyMuted=false;browserMute=false;priorityPending=null;crewContact=null;sample=null;pending=false;submittedRequest=null;generation=100;heard=0;reply='A verified reply.';neuralKey='speech-grant';voices=[localVoice];el('voice').value='installed';el('neural').checked=true;el('speak').checked=true",context);
const settleNeural=()=>new Promise(resolve=>setImmediate(resolve));
resetNeural();
context.fetch=async(url,options)=>{assert.match(url,/generation=100&start=0&end=17/);assert.equal(options.headers['X-Vance-Speech-Key'],'speech-grant');return {ok:false,status:409};};
let neuralBaseline=utterances.length;
vm.runInContext("speak(reply,{speed:1,language:'en-US'},{});",context);
await settleNeural();
assert.equal(utterances.length,neuralBaseline);
assert.match(element('status').textContent,/available as text/);
resetNeural();
context.fetch=async()=>({ok:false,status:503});
vm.runInContext("speak(reply,{speed:1,language:'en-US'},{});",context);
await settleNeural();
assert.equal(utterances.length,neuralBaseline+1);
assert.equal(utterances.at(-1).text,'A verified reply.');
// The negotiated host plan maps only original codepoint offsets on the wire;
// if Pocket is unavailable before any audio, the installed voice gets the
// exact same guide and no character boundary inside it is acknowledged.
resetNeural();
vm.runInContext("pronunciationProtocol=true;reply='🚀 JOSE\\u0301 waved.'",context);
const aliasOriginal='🚀 JOSE\u0301 waved.';
const aliasSpans=[{start:2,end:7,guide:'ho ZAY'}];
context.aliasSpans=aliasSpans;
let aliasFetches=[];
context.fetch=async(url)=>{aliasFetches.push(url);return {ok:false,status:503};};
vm.runInContext("speak(reply,{speed:1,language:'en-US',pronunciations:{José:'not the bound guide'}},{},null,true,true,aliasSpans);",context);
await settleNeural();
assert.equal(aliasFetches.length,1);
assert.equal(aliasFetches[0],`/speech?generation=100&start=0&end=${Array.from(aliasOriginal).length}`);
const aliased=utterances.at(-1);
assert.equal(aliased.text,'🚀 ho ZAY waved.');
aliased.onboundary({name:'word',charIndex:6});
assert.equal(events.at(-1).heard,2);
aliased.onend();
assert.equal(events.at(-1).heard,Array.from(aliasOriginal).length);
assert.equal(events.at(-1).complete,true);

resetNeural();aliasFetches=[];neuralBaseline=utterances.length;
context.fetch=async(url)=>{aliasFetches.push(url);return {ok:false,status:409};};
vm.runInContext("speak(reply,{speed:1,language:'en-US',pronunciations:{José:'ho ZAY'}},{},null,true,true,[]);",context);
await settleNeural();
assert.equal(aliasFetches.length,1); // unmatched preference does not force SAPI
assert.equal(utterances.length,neuralBaseline);

resetNeural();aliasFetches=[];
vm.runInContext("speak(reply,{speed:1,language:'en-US'},{},null,false,true,[{start:0,end:1,guide:'wrong'}]);",context);
await settleNeural();
assert.equal(aliasFetches.length,0); // exact receipt cannot gain a guide
assert.match(element('status').textContent,/Speech unavailable/);

const compressed=vm.runInContext(`(()=>{const name='A'.repeat(80),text=name+' '+name+' '+name+'.';return speechChunks(text,null,[{start:0,end:80,guide:'A'},{start:81,end:161,guide:'B'},{start:162,end:242,guide:'C'}]);})()`,context);
assert.equal(compressed.length,2);
assert.equal(compressed.at(-1).boundaries.at(-1),243);
assert.ok(compressed.every(chunk=>chunk.boundaries.at(-1)-chunk.boundaries[0]<=180&&Array.from(chunk.text).length<=180));

// Work media uses a separate exact grant, not the primary played/approval
// acknowledgment. A real primary renderer may already be retired.
let workStream=null,workStops=0;
context.window.VancePcmSpeech={ready:()=>true,prepare(){},start(options){workStream=options;return {stop(){workStops++;}};}};
const workGrant='c'.repeat(32),workText='I checked the saved Calendar result.';
function setupPocketWork(speed=1,withVoice=false){
  resetNeural();vm.runInContext(`workMediaSupported=true;workSpeechSupported=true;workResultsSupported=true;neuralStreaming=true;sample=newSample(100);heard=17;transcribing=false;finishing=false;micStarting=false;watchTalkAt=-Infinity;el('speak-work').checked=true;voices=${withVoice?'[localVoice]':'[]'};workProgressTarget={generation:100,request:null,action:'a'.repeat(32),speed:${speed},voice:{language:'en-US'},offeredAt:null,preparedAt:null,eligible:false,played:false};`,context);
  const offered={type:'work-progress',generation:100,request:null,action_id:'a'.repeat(32),message:workText};
  receive(offered);assert.equal(events.at(-1).type,'prepare-work-playback');
  return {...offered,type:'work-playback',work_speech_grant:workGrant};
}
let workOffer=setupPocketWork();let workStartEvents=events.length;let beforeWorkVoice=utterances.length;
receive(workOffer);
assert.equal(workStream.workGrant,workGrant);assert.equal(workStream.start,0);assert.equal(workStream.end,workText.length);
assert.equal(utterances.length,beforeWorkVoice);assert.equal(workStream.live(),true);
workStream.onStart();workStream.onDone(0);
assert.equal(vm.runInContext('workMedia',context),null);
assert.equal(events.length,workStartEvents);assert.equal(vm.runInContext('heard',context),17);

workOffer=setupPocketWork(1,true);receive(workOffer);const retiredWork=workStream;
workStartEvents=events.length;let beforeWorkStop=workStops;beforeWorkVoice=utterances.length;
element('speak-work').checked=false;element('speak-work').onchange();
assert.equal(workStops,beforeWorkStop+1);assert.equal(retiredWork.live(),false);
retiredWork.onDone(0);retiredWork.onFailure(true);
assert.equal(events.length,workStartEvents);assert.equal(utterances.length,beforeWorkVoice);

workOffer=setupPocketWork(1,true);receive(workOffer);workStream.onFailure(false);
assert.equal(utterances.length,beforeWorkVoice); // stale/busy never re-speak
workOffer=setupPocketWork(1,true);receive(workOffer);workStream.onFailure(true);
assert.equal(utterances.at(-1).text,workText);utterances.at(-1).onend();

workOffer=setupPocketWork(.9,true);let workFetch=null;
context.fetch=async url=>{workFetch=url;return {ok:false,status:503};};
receive(workOffer);await settleNeural();
assert.equal(workFetch,`/speech?generation=100&start=0&end=${workText.length}&work_grant=${workGrant}`);
assert.equal(utterances.at(-1).text,workText);assert.equal(utterances.at(-1).rate,.9);
utterances.at(-1).onend();
export const report={passed:true,checks:['voice-loading-race','local-voices-only','word-boundary-unicode','pronunciation-original-prefix-map','pronunciation-longest-name-and-chunk-boundary','exact-status-excludes-pronunciation','voice-save-failure-restores-confirmed-selection','history-save-warning-fences','changed-status-withdrawal-is-request-scoped','listening-only-clears-matching-preview-without-adding-a-turn',
 'queued-context-error-is-request-scoped','type-wait-retires-queued-speech','reviewed-transcript-keeps-capture-through-edit-and-mute',
 'immediate-cancel-before-network','late-playback-and-result-fences','completed-chunk-ack','stale-neural-response-no-fallback',
 'priority-human-mute-and-explicit-playback-resume','company-erasure-clears-pane-and-playback','company-settings-authoritative-state-and-commands',
 'same-local-voice-bounded-delivery-rate','scoped-work-update-with-no-playback','fresh-interruptible-work-playback',
 'capture-patience-and-stale-cues','explicit-patience-precedence',
 '48k-resampling-reference','capture-chunk-invariance','44.1k-frame-alignment','literal-host-pronunciation-plan','expressive-pronunciation-fallback-original-offsets','unmatched-guide-keeps-expressive-voice','protected-receipt-no-guide','compressed-original-chunk-limit','work-expressive-no-primary-ack','work-media-immediate-opt-out','work-media-stale-no-fallback','work-media-buffered-speed-fallback']};
