'use strict';
(() => {
  const protocol='vance-local-pcm-v1',sampleRate=24000,maxSamples=480000;
  let context=null,loaded=false,loading=null;
  const activeStreams=new Set();
  function prepare(){
    // AudioContext activation belongs to a user gesture (text submission,
    // microphone start, or enabling local voice), never page load.
    if(typeof AudioContext!=='function'||typeof AudioWorkletNode!=='function')return;
    try{
      if(context?.state==='closed')shutdown();
      if(!context){context=new AudioContext({sampleRate});if(context.sampleRate!==sampleRate){shutdown();return;}}
      const owned=context;
      if(!loaded&&!loading)loading=owned.audioWorklet.addModule('/speech-worklet.js').then(()=>{if(context===owned)loaded=true;}).catch(()=>{if(context===owned)shutdown();}).finally(()=>{if(context===owned)loading=null;});
      if(owned.state!=='running'&&owned.state!=='closed')owned.resume().catch(()=>{});
    }catch{shutdown();}
  }
  function ready(){return loaded&&context?.state==='running'&&context.sampleRate===sampleRate;}
  function shutdown(){
    const owned=context;context=null;loaded=false;loading=null;
    // Retire data/playback before closing hardware. Closing an AudioContext
    // alone is not a media Stop and cannot produce a completed range receipt.
    for(const stop of [...activeStreams])stop();
    try{owned?.close().catch(()=>{});}catch{}
  }
  function start({key,generation,start,end,live,onStart,onSignal,onDone,onFailure,workGrant=null}){
    if(!ready()||!live()||(workGrant!==null&&(typeof workGrant!=='string'||!/^[a-f0-9]{32}$/.test(workGrant))))return null;
    const owned=context;
    let renderer,wire;
    try{
      renderer=new AudioWorkletNode(owned,'vance-pcm-speech',{numberOfInputs:0,numberOfOutputs:1,outputChannelCount:[1]});
      renderer.connect(owned.destination);
      wire=new WebSocket(`ws://${location.host}/speech-stream`);wire.binaryType='arraybuffer';
    }catch{try{renderer?.disconnect();}catch{}return null;}
    let retired=false,header=false,endReceived=false,frames=0,samples=0,timeout=null;
    const current=()=>!retired&&context===owned&&live();
    function release(){
      if(retired)return;retired=true;clearTimeout(timeout);
      activeStreams.delete(release);
      owned.removeEventListener('statechange',stateChanged);
      // Disconnect synchronously before closing the socket. A renderer that
      // has received a stale frame can never play it into a later turn.
      renderer.port.onmessage=null;
      try{renderer.disconnect();}catch{}
      try{renderer.port.postMessage({type:'stop'});}catch{}
      renderer.onprocessorerror=null;
      wire.onopen=wire.onmessage=wire.onerror=wire.onclose=null;
      try{if(wire.readyState===WebSocket.OPEN||wire.readyState===WebSocket.CONNECTING)wire.close();}catch{}
    }
    function fail(reason){
      if(!current()){release();return;}
      // Conservatively forbid re-speaking as soon as any PCM was accepted,
      // even if a render-thread playback marker hasn't reached the UI yet.
      const fallback=reason==='unavailable'&&samples===0&&owned.state==='running';
      release();onFailure(fallback);
    }
    function guard(){
      if(!current()){release();return false;}
      if(owned.state!=='running'){fail('renderer');return false;}
      return true;
    }
    function stateChanged(){if(owned.state!=='running')guard();}
    activeStreams.add(release);
    owned.addEventListener('statechange',stateChanged);
    timeout=setTimeout(()=>fail('timeout'),45000);
    renderer.onprocessorerror=()=>fail('renderer');
    renderer.port.onmessage=({data})=>{
      if(!guard())return;
      if(data.type==='playing')onStart();
      else if(data.type==='signal')onSignal();
      else if(data.type==='error')fail('renderer');
      else if(data.type==='finished'){
        if(!endReceived||!samples||data.samples!==samples||!Number.isSafeInteger(data.underrun_samples)||data.underrun_samples<0){fail('incomplete');return;}
        release();onDone(data.underrun_samples*1000/sampleRate);
      }
    };
    wire.onopen=()=>{
      if(!guard())return;
      wire.send(JSON.stringify({type:'render',protocol,key,generation,start,end,...(workGrant?{work_grant:workGrant}:{})}));
    };
    wire.onmessage=({data})=>{
      if(!guard())return;
      if(typeof data==='string'){
        if(data.length>1024){fail('format');return;}
        let value;try{value=JSON.parse(data);}catch{fail('format');return;}
        if(value?.type==='speech-error'){fail(value.reason);return;}
        if(value?.type==='speech-start'&&!header&&!endReceived&&value.protocol===protocol&&value.generation===generation&&value.start===start&&value.end===end&&value.sample_rate===sampleRate&&value.format==='pcm16le'){
          header=true;return;
        }
        if(value?.type==='speech-end'&&header&&!endReceived&&samples>0&&value.frames===frames&&value.samples===samples){
          endReceived=true;renderer.port.postMessage({type:'end'});return;
        }
        fail('format');return;
      }
      if(!header||endReceived||!(data instanceof ArrayBuffer)||data.byteLength<6||data.byteLength>4100||(data.byteLength-4)%2){fail('format');return;}
      const view=new DataView(data),size=(data.byteLength-4)/2;
      if(view.getUint32(0,false)!==frames||samples+size>maxSamples){fail('format');return;}
      const pcm=new Int16Array(size);
      for(let i=0;i<size;i++)pcm[i]=view.getInt16(4+i*2,true);
      frames++;samples+=size;renderer.port.postMessage({type:'pcm',samples:pcm},[pcm.buffer]);
    };
    wire.onerror=()=>fail('transport');
    wire.onclose=()=>{if(guard()&&!endReceived)fail('transport');};
    return Object.freeze({stop:release});
  }
  window.VancePcmSpeech=Object.freeze({protocol,prepare,ready,start,shutdown});
})();
