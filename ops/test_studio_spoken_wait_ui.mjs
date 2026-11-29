/* Deterministic exact production wait helpers; no audio, network or browser. */
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8');
const section=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
const contract=section('function stopWaitAudio(){','function suspendSpeech(){');
const run=new Function('assert',`
  const sent=[],played=[],revoked=[],nodes=new Map();
  const el=id=>{if(!nodes.has(id))nodes.set(id,{checked:true,textContent:''});return nodes.get(id);};
  const document={hidden:false},URL={createObjectURL:()=> 'blob:fixture',revokeObjectURL:url=>revoked.push(url)};
  const send=frame=>sent.push(frame),voiceLocalePlan=()=>({pocket:true}),rememberLocale=()=>{};
  const workAudioActive=()=>false,replyIsPlaying=()=>false;
  class Audio {constructor(url){this.url=url;} play(){played.push(this);return Promise.resolve();}
    pause(){this.paused=true;} removeAttribute(){} load(){}}
  const replyWaitProtocol='vance-reply-wait-audio-v1';
  let replyWaitSupported=true,studioOwnerOffline=true,studioCompanyActive=false,connected=true,closed=false;
  let companyMuted=false,browserMute=false,browserMuteRequest=null,priorityPending=null,voiceReviewRequired=false;
  let stream=null,micStarting=false,transcribing=false,finishing=false,awaitingTranscript=null,wireCapture=null,transcriptReview=null;
  let stockPreview=null,neuralKey='fixture',stockVoiceState={active:'pocket-alba',voices:[{id:'pocket-alba'}]};
  let mariusBalanced=false;
  let localeSaved={},localeFingerprint='automatic',waitSpeed=1,companyScope=0,voices=[];
  let waitClip=null,waitPrepare=null,waitPlayback=null,generation=1,pending=true,submittedRequest={id:'a'.repeat(24)};
  ${contract}
  const frame={protocol:replyWaitProtocol,generation,request:submittedRequest.id,scope:0,voice_id:'pocket-alba'};
  const reset=()=>{waitClip={blob:{},signature:waitVoiceSignature(),voice:'pocket-alba',lastGeneration:null};el('speak-wait').checked=true;};
  reset();showWaitAudio({...frame,generation:2});showWaitAudio({...frame,scope:1});showWaitAudio({...frame,request:'b'.repeat(24)});
  assert.equal(played.length,0);
  for(const [set,restore] of [
    [()=>studioOwnerOffline=false,()=>studioOwnerOffline=true],
    [()=>studioCompanyActive=true,()=>studioCompanyActive=false],
    [()=>companyMuted=true,()=>companyMuted=false],
    [()=>browserMute=true,()=>browserMute=false],
    [()=>priorityPending='human',()=>priorityPending=null],
    [()=>document.hidden=true,()=>document.hidden=false],
    [()=>stream={},()=>stream=null],[()=>wireCapture={watch:true},()=>wireCapture=null],
    [()=>micStarting=true,()=>micStarting=false],
    [()=>transcriptReview='review',()=>transcriptReview=null],
    [()=>el('speak-wait').checked=false,()=>el('speak-wait').checked=true],
    [()=>el('speak').checked=false,()=>el('speak').checked=true],
    [()=>el('neural').checked=false,()=>el('neural').checked=true],
    [()=>stockVoiceState.active='pocket-george',()=>stockVoiceState.active='pocket-alba'],
    [()=>pending=false,()=>pending=true],
  ]){set();showWaitAudio(frame);assert.equal(played.length,0);restore();}
  showWaitAudio(frame);showWaitAudio(frame);assert.equal(played.length,1);
  stopWaitAudio();assert.equal(played[0].paused,true);assert.equal(revoked.length,1);
  showWaitAudio(frame);assert.equal(played.length,1);
  reset();retireWaitClip();assert.equal(waitClip,null);assert.equal(el('speak-wait').checked,false);
  assert.equal(sent.at(-1).enabled,false);showWaitAudio(frame);assert.equal(played.length,1);
  reset();updateWaitVoice({speed:1.4});assert.equal(waitClip,null);
`);
run(assert);
assert(section('function cancelSpeechOutput','function stopSpeaking').includes('stopWaitAudio();'));
assert(section('function speak(','function startCapture').includes('stopWaitAudio();'));
assert(section('async function microphone()','ws.onopen').includes('stopWaitAudio();'));
assert(section('function companyPreference','function submitText').includes('retireWaitClip();'));
assert(section("document.addEventListener('visibilitychange'","el('export').onclick").includes('retireWaitClip();'));
console.log('Spoken-wait UI scope, one-shot, retirement and explicit opt-in contract passed.');
