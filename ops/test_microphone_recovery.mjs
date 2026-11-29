// Execute the actual mic lifecycle functions with deterministic owned device
// and audio-context events. No physical mic or browser permission is used.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const check=(condition,label)=>{if(!condition)throw new Error(label);};
const spin=async predicate=>{for(let i=0;i<30&&!predicate();i++)await Promise.resolve();check(predicate(),'fixture promise did not reach boundary');};

function fixture(source,initial={}){
  const a=source.indexOf('function cancelCapture('),b=source.indexOf('function audioPacket(',a);
  const c=source.indexOf('async function shutdownMic('),d=source.indexOf('ws.onopen=',c);
  const e=source.indexOf('function recognitionState('),f=source.indexOf('function refreshCrewContact(',e);
  check(a>=0&&b>a&&c>=0&&d>c&&e>=0&&f>e,'mic source anchors');
  return new Function('initial',`
    let micEpoch=0,micStarting=false,stream=null,audio=null,node=null,wireCapture=null,transcribing=false,
      finishing=false,submittedRequest=null,awaitingTranscript=null,captureId=null,extraSilence=0,
      preroll=[],voicedMs=0,silenceMs=0,hadSpeech=false,pending=false,connected=true,closed=false,
      companyMuted=false,browserMute=false,priorityPending=null,recognitionAvailable=true,crewContact=true,
      generation=1,presentedReply=null;
    const events=[],tracks=[],contexts=[],nodes=[],timers=new Map(),els={};
    const el=id=>els[id]??={disabled:false,textContent:id==='mic'?'Start microphone':'',checked:false};
    const status=text=>el('status').textContent=text;
    const send=value=>events.push(value),crewContactCurrent=()=>crewContact;
    const window={},speechSynthesis={speaking:false},ws={readyState:1},WebSocket={OPEN:1};
    const stopStockPreview=()=>{},prepareNeuralStream=()=>{},replyIsPlaying=()=>false,retireReplyCopy=()=>{};
    const clearPendingReply=()=>{};
    const retirements={game:0,wait:0},companyGamePanel={retire:()=>{retirements.game++;}},stopWaitAudio=()=>{retirements.wait++;};
    const stopSpeaking=()=>events.push({type:'stop-speaking'});
    const releaseCapture=()=>events.push({type:'release'});
    const startCapture=()=>{wireCapture={id:'capture-'+(events.filter(e=>e.type==='mic-start').length+1)};transcribing=true;events.push({type:'mic-start',capture:wireCapture.id});el('finish').disabled=false;status('Listening locally…');};
    let options={...initial},request=async()=>makeStream();
    let nextTimer=0;
    function setTimeout(fn,_ms){const id=++nextTimer;timers.set(id,fn);return id;}
    function clearTimeout(id){timers.delete(id);}
    function makeStream(){
      const callbacks={};
      const track={stops:0,readyState:'live',addEventListener(kind,fn){callbacks[kind]=fn;},
        stop(){this.stops++;this.readyState='ended';},
        lose(){this.readyState='ended';callbacks.ended?.();}};
      tracks.push(track);return {getTracks:()=>[track],getAudioTracks:()=>[track]};
    }
    const navigator={mediaDevices:{getUserMedia:()=>request()}};
    class AudioContext{
      constructor(){this.state=options.state??'running';this.closes=0;this.listeners={};this.destination={};
        this.audioWorklet={addModule:()=>options.module?.()??Promise.resolve()};contexts.push(this);}
      resume(){if(options.resume==='blocked')return new Promise(()=>{});if(options.resume==='denied')return Promise.reject(new Error('no'));
        this.state='running';return Promise.resolve();}
      createMediaStreamSource(){return {connect(){}};}createGain(){return {gain:{},connect(){}};}
      addEventListener(kind,fn){this.listeners[kind]=fn;}
      change(state){this.state=state;this.listeners.statechange?.();}
      async close(){this.closes++;this.change('closed');if(options.close)return options.close();}
    }
    class AudioWorkletNode{
      constructor(){this.port={postMessage:value=>events.push({type:'worklet-'+value.type,capture:value.capture})};nodes.push(this);}
      connect(){return this;}disconnect(){this.disconnected=true;}
    }
    ${source.slice(a,b)}
    ${source.slice(c,d)}
    ${source.slice(e,f)}
    return {start:microphone,shutdown:shutdownMic,events,tracks,contexts,nodes,timers,el,retirements,
      makeStream,setRequest:fn=>{request=fn;},setOptions:value=>{options=value;},
      unavailableApi:()=>{navigator.mediaDevices=null;},recognition:recognitionState,setMute:value=>{companyMuted=value;},
      runTimers(){for(const [id,fn] of [...timers]){timers.delete(id);fn();}},
      submitted(){wireCapture=null;transcribing=false;submittedRequest={id:'already-submitted'};awaitingTranscript='already-submitted';pending=true;},
      state:()=>({micStarting,stream:!!stream,audio:!!audio,node:!!node,transcribing,submittedRequest,awaitingTranscript,wireCapture})};
  `)(initial);
}

export async function run(source){
  const rows=[];
  for(const [name,expected] of [['NotAllowedError','denied'],['NotFoundError','No microphone'],['NotReadableError','another app']]){
    const h=fixture(source);h.setRequest(()=>Promise.reject({name}));
    await h.start();check(h.el('status').textContent.includes(expected),name+' actionable error');
    check(h.retirements.game===1&&h.retirements.wait===1,name+' temporary game and wait audio retired before mic start');
    check(h.el('mic').textContent==='Start microphone'&&!h.state().micStarting&&!h.events.some(e=>e.type==='mic-start'),name+' false listening');
    h.setRequest(async()=>h.makeStream());await h.start();check(h.state().transcribing,name+' retry');
    await h.shutdown();rows.push(name);
  }
  const noApi=fixture(source);noApi.unavailableApi();await noApi.start();
  check(noApi.el('status').textContent.includes('cannot access a microphone')&&!noApi.state().stream,'missing browser API');
  rows.push('missing-api');

  const resumed=fixture(source,{state:'suspended'});await resumed.start();
  check(resumed.contexts[0].state==='running'&&resumed.state().transcribing,'resume before mic-start');
  await resumed.shutdown();rows.push('suspended-resumes');

  for(const mode of ['blocked','denied']){
    const h=fixture(source,{state:'suspended',resume:mode});
    const startup=h.start();
    if(mode==='blocked'){await spin(()=>h.timers.size>0);h.runTimers();}
    await startup;
    check(h.el('status').textContent.includes('could not start microphone audio')&&!h.state().stream,'blocked activation state');
    check(!h.events.some(e=>e.type==='mic-start')&&h.tracks[0].stops===1&&h.contexts[0].closes===1,'blocked activation exact cleanup');
    h.setOptions({});await h.start();check(h.state().transcribing,'activation retry');
    await h.shutdown();rows.push('activation-'+mode);
  }
  for(const mode of ['recognition-unavailable','muted','cancel']){
    const h=fixture(source);let release;
    h.setRequest(()=>new Promise(resolve=>release=resolve));
    const startup=h.start();await spin(()=>typeof release==='function');
    check(h.el('mic').textContent==='Cancel microphone start','pending control');
    if(mode==='recognition-unavailable')h.recognition({state:'unavailable',capture_protocol:'vance-capture-v2'});
    if(mode==='muted')h.setMute(true);
    if(mode==='cancel')await h.start();
    release(h.makeStream());await startup;
    check(h.tracks[0].stops===1&&h.contexts.length===0&&!h.state().transcribing,'late permission fenced '+mode);
    check(!h.events.some(e=>e.type==='mic-start'),'late permission started capture '+mode);
    rows.push('late-'+mode);
  }

  const lost=fixture(source);await lost.start();const oldTrack=lost.tracks[0],oldContext=lost.contexts[0];
  oldTrack.lose();await spin(()=>lost.el('mic').textContent==='Start microphone');
  check(lost.el('status').textContent.includes('disconnected')&&!lost.state().stream,'device loss recovery');
  check(lost.events.filter(e=>e.type==='mic-cancel').length===1&&!lost.events.some(e=>e.type==='stop-speaking'||e.type==='cancel-reply'),'device loss cancels capture only');
  await lost.start();const count=lost.events.length;oldTrack.lose();oldContext.change('suspended');
  check(lost.events.length===count&&lost.state().transcribing,'stale owned device callbacks cannot retire retry');
  lost.contexts[1].change('suspended');await spin(()=>!lost.state().stream);
  check(lost.el('status').textContent.includes('audio stopped')&&lost.el('finish').disabled,'unexpected suspended state recovery');
  rows.push('lost-device-and-stale-callback','context-lost');

  let closeOld;
  const slow=fixture(source,{close:()=>new Promise(resolve=>closeOld=resolve)});
  await slow.start();slow.tracks[0].lose();await spin(()=>typeof closeOld==='function');
  check(slow.el('mic').textContent==='Start microphone'&&!slow.state().stream,'slow context close must not block retry');
  slow.setOptions({});await slow.start();closeOld();await Promise.resolve();
  check(slow.state().transcribing&&slow.el('status').textContent.includes('Listening'),'old close must not reset retry');
  await slow.shutdown();rows.push('slow-close-retry');

  let completeModule;
  const moduleLost=fixture(source,{module:()=>new Promise(resolve=>completeModule=resolve)});
  const startupModule=moduleLost.start();await spin(()=>typeof completeModule==='function');
  moduleLost.contexts[0].change('suspended');completeModule();await startupModule;
  check(!moduleLost.events.some(e=>e.type==='mic-start')&&!moduleLost.state().stream,'context loss during module load');
  rows.push('module-load-context-loss');

  const preserved=fixture(source);await preserved.start();preserved.submitted();preserved.tracks[0].lose();
  await spin(()=>!preserved.state().stream);
  check(preserved.state().submittedRequest.id==='already-submitted'&&preserved.state().awaitingTranscript==='already-submitted','submitted turn preserved');
  check(!preserved.events.some(e=>e.type==='cancel-reply'||e.type==='stop-speaking'),'no cancellation of submitted work');
  rows.push('submitted-turn-preserved');

  return {cases:rows,exact_source:true,physical_microphone:false};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const source=readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8');
  console.log(JSON.stringify(await run(source),null,2));
}
