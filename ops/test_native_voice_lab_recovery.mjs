// Exact isolated audio-native lab lifecycle source; synthetic media and model wire.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(condition,message)=>{if(!condition)throw new Error(message);};
const spin=async predicate=>{for(let i=0;i<40&&!predicate();i++)await Promise.resolve();check(predicate(),'fixture did not reach async boundary');};

function fixture(source,initial={}){
  return new Function('initial',`
    const els={},contexts=[],tracks=[],sockets=[],nodes=[],sources=[],timers=new Map(),events={};let serial=0,options=initial,requests=0;
    const element=id=>els[id]??={disabled:['finish','end','interrupt'].includes(id),value:id==='pace'?'patient':'',textContent:id==='status'?'Microphone off':'',
      children:[],append(v){this.children.push(v);},replaceChildren(){this.children=[];}};
    const document={getElementById:element,body:{dataset:{}},createElement:()=>({textContent:''})};
    const location={hash:'#fixture-token',pathname:'/',host:'127.0.0.1:9999'},history={replaceState(){}},sessionStorage={setItem(){},getItem(){return '';}};
    const localStorage={setItem(){}},window={addEventListener(name,fn){events[name]=fn;}};
    const setTimeout=(fn,ms)=>{const id=++serial;timers.set(id,{fn,ms});return id;},clearTimeout=id=>timers.delete(id);
    function makeStream(){const callbacks={};const track={readyState:'live',stops:0,addEventListener(name,fn){callbacks[name]=fn;},
      stop(){this.stops++;this.readyState='ended';},lose(){this.readyState='ended';callbacks.ended?.();}};tracks.push(track);
      return {getTracks:()=>[track],getAudioTracks:()=>[track]};}
    let request=async()=>makeStream();
    const navigator={mediaDevices:{getUserMedia:()=>{requests++;return request();}}};
    class WebSocket{static OPEN=1;constructor(){this.readyState=0;this.sent=[];this.closes=0;sockets.push(this);}
      send(data){checkSocket(this);this.sent.push(data);}open(){this.readyState=1;this.onopen?.();}message(value){this.onmessage?.({data:value instanceof ArrayBuffer?value:JSON.stringify(value)});}
      close(){this.closes++;this.readyState=3;this.onclose?.();}}
    function checkSocket(s){if(s.readyState!==1)throw Error('closed socket send');}
    class AudioContext{constructor(){this.state=options.state??'running';this.closes=0;this.currentTime=0;this.destination={};this.listeners={};
      this.audioWorklet={addModule:()=>options.module?.()??Promise.resolve()};contexts.push(this);}
      resume(){if(options.resume==='blocked')return new Promise(()=>{});if(options.resume==='denied')return Promise.reject(Error('denied'));this.state='running';return Promise.resolve();}
      addEventListener(name,fn){this.listeners[name]=fn;}change(value){this.state=value;this.listeners.statechange?.();}
      async close(){this.closes++;this.change('closed');}
      createMediaStreamSource(){return {connect(node){return node;}};}createGain(){return {gain:{},connect(node){return node;}};}
      createBuffer(_channels,length,rate){return {duration:length/rate,getChannelData:()=>new Float32Array(length)};}
      createBufferSource(){const s={stops:0,disconnects:0,starts:0,connect(){},disconnect(){this.disconnects++;},start(){this.starts++;},stop(){this.stops++;}};sources.push(s);return s;}}
    class AudioWorkletNode{constructor(){this.port={sent:[],postMessage(value){this.sent.push(value);}};nodes.push(this);}connect(node){return node;}disconnect(){this.disconnected=true;}emit(data){this.port.onmessage?.({data});}}
    ${source}
    return {start,release,element,contexts,tracks,sockets,nodes,sources,timers,makeStream,
      setOptions(value){options=value;},setRequest(fn){request=fn;},requests:()=>requests,
      run(ms){for(const [id,timer] of [...timers])if(timer.ms===ms){timers.delete(id);timer.fn();}},
      state:()=>({epoch,starting,micOpening,stream:!!microphone,context:!!context,socket:!!socket,busy,utterance,micFrames,playing:playing.size}),
      status:()=>element('status').textContent};
  `)(initial);
}
async function ready(h){await h.start();const socket=h.sockets.at(-1);socket.open();socket.message({type:'ready',rate:24000});await spin(()=>h.nodes.length>0);return socket;}
const pcm=value=>new Int16Array(1600).fill(value).buffer;
function idle(h){return !h.element('start').disabled&&h.element('end').disabled&&!h.state().context&&!h.state().socket;}

export async function run(source){
  const cases=[];
  const blocked=fixture(source,{state:'suspended',resume:'blocked'});const beginning=blocked.start();
  check(blocked.element('start').disabled&&!blocked.element('end').disabled&&!blocked.sockets.length&&!blocked.requests(),'explicit cancellable activation');
  blocked.run(2500);await beginning;check(idle(blocked)&&blocked.status().includes('could not start')&&!blocked.sockets.length,'activation timeout before any wire');
  blocked.setOptions({});await ready(blocked);check(blocked.status().includes('Checking microphone')&&!blocked.state().micFrames,'no false listening');
  blocked.nodes.at(-1).emit({pcm:new ArrayBuffer(0)});check(blocked.state().micFrames===0,'invalid frame not readiness');
  blocked.nodes.at(-1).emit({pcm:pcm(0)});check(blocked.status()==='Listening…'&&blocked.state().micFrames===1,'actual PCM readiness');
  blocked.release();cases.push('activation-timeout-and-retry');

  const context=fixture(source,{state:'suspended',resume:'denied'});await context.start();check(idle(context)&&!context.sockets.length,'activation rejection no wire');cases.push('activation-rejected');
  const noReady=fixture(source);await noReady.start();const unopened=noReady.sockets[0];const staleOpen=unopened.onopen;noReady.run(38000);
  check(idle(noReady)&&!noReady.requests()&&noReady.status().includes('did not become ready'),'readiness timeout no microphone');
  await noReady.start();const newSocket=noReady.sockets[1];newSocket.open();staleOpen();check(newSocket.sent.length===1&&newSocket.sent[0]==='fixture-token','stale onopen cannot send to new socket');
  noReady.release();cases.push('model-ready-timeout-stale-open-fenced');

  for(const [name,phrase] of [['NotAllowedError','denied'],['NotFoundError','No selected microphone'],['NotReadableError','another app']]){
    const h=fixture(source);h.setRequest(()=>Promise.reject({name}));await h.start();const s=h.sockets[0];check(h.requests()===0,'permission before ready');
    s.open();s.message({type:'ready',rate:24000});await spin(()=>idle(h));check(h.status().includes(phrase),'actionable device '+name);
    h.setRequest(async()=>h.makeStream());await ready(h);h.nodes.at(-1).emit({pcm:pcm(0)});check(h.state().micFrames===1,'device retry '+name);h.release();cases.push(name);
  }
  const late=fixture(source);let deliver;late.setRequest(()=>new Promise(resolve=>deliver=resolve));await late.start();const old=late.sockets[0];old.open();old.message({type:'ready',rate:24000});
  old.message({type:'ready',rate:24000});check(late.requests()===1,'duplicate ready no second grant');late.release();
  late.setRequest(async()=>late.makeStream());await ready(late);const oldTrack=late.makeStream();deliver(oldTrack);await spin(()=>late.tracks.at(-1).stops===1);
  check(late.state().stream&&late.tracks[0].stops===0,'late permission cannot close retry');late.release();cases.push('late-permission-owned-release');

  const module=fixture(source,{module:()=>new Promise(()=>{})});await module.start();const ms=module.sockets[0];ms.open();ms.message({type:'ready',rate:24000});await spin(()=>[...module.timers.values()].some(t=>t.ms===5000));
  module.run(5000);check(idle(module)&&module.tracks[0].stops===1&&module.status().includes('capture did not start'),'worklet timeout releases');cases.push('worklet-start-timeout');
  const silent=fixture(source);await ready(silent);silent.run(3000);check(idle(silent)&&silent.tracks[0].stops===1&&silent.status().includes('No microphone audio'),'no PCM timeout fully releases');
  await ready(silent);silent.nodes.at(-1).emit({pcm:pcm(0)});check(silent.state().micFrames===1,'no PCM retry');silent.release();cases.push('no-pcm-timeout-and-retry');
  const lost=fixture(source);await ready(lost);lost.nodes[0].emit({pcm:pcm(0)});const retiredContext=lost.contexts[0],retiredTrack=lost.tracks[0],retiredNode=lost.nodes[0];
  retiredContext.change('suspended');check(idle(lost)&&lost.status().includes('Browser audio stopped'),'context loss retires');await ready(lost);lost.nodes.at(-1).emit({pcm:pcm(0)});
  retiredTrack.lose();retiredContext.change('closed');retiredNode.emit({pcm:pcm(2500)});check(lost.state().stream&&lost.state().micFrames===1,'stale callbacks fenced');
  lost.tracks.at(-1).lose();check(idle(lost)&&lost.status().includes('disconnected'),'track loss retires');cases.push('context-track-loss-stale-retry');

  const turn=fixture(source);const wire=await ready(turn);const node=turn.nodes[0];node.emit({pcm:pcm(0)});node.emit({pcm:pcm(2500)});node.emit({pcm:pcm(2500)});
  check(turn.state().utterance,'existing speech threshold');turn.element('finish').onclick();node.emit({pcm:new Int16Array(100).buffer});node.emit({type:'finished'});
  check(wire.sent.at(-1)==='finish'&&turn.state().busy,'manual finish and tail preserved');wire.message({type:'reply-start'});wire.message({type:'text',delta:'Fixture reply'});wire.message(pcm(1000));
  check(turn.sources[0].starts===1&&turn.state().playing===1,'exact existing playback');const lateEnd=turn.sources[0].onended;
  turn.element('interrupt').onclick();check(turn.sources[0].stops===1&&wire.sent.at(-1)==='interrupt'&&!turn.state().playing,'immediate playback cancellation');
  wire.message(pcm(1000));check(turn.sources.length===1,'late output discarded');wire.message({type:'reply-end'});turn.release();await ready(turn);const before=turn.status();lateEnd();
  check(turn.status()===before,'retired playback completion cannot change retry');turn.release();cases.push('manual-turn-tail-interrupt-stale-playback');
  return {cases,exact_source:true,physical_mic:false,native_model:false};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])
  console.log(JSON.stringify(await run(readFileSync(new URL('./native_voice_lab/voice.js',import.meta.url),'utf8')),null,2));
