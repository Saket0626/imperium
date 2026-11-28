/* Deterministic transport and PCM queue contract; actual Chrome tested separately. */
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';

const root=new URL('../prototype/imperium/pilot/voice_lab/',import.meta.url);
const source=await readFile(new URL('speech-stream.js',root),'utf8');
const worklet=await readFile(new URL('speech-worklet.js',root),'utf8');
const sockets=[],nodes=[],contexts=[];
class Socket {
  static OPEN=1;static CONNECTING=0;
  constructor(url){this.url=url;this.readyState=0;this.sent=[];sockets.push(this);}
  send(value){this.sent.push(JSON.parse(value));}
  open(){this.readyState=1;this.onopen?.();}
  receive(value){this.onmessage?.({data:typeof value==='object'&&!(value instanceof ArrayBuffer)?JSON.stringify(value):value});}
  close(){this.readyState=3;}
}
class Node {
  constructor(){this.messages=[];this.port={postMessage:value=>this.messages.push(value)};nodes.push(this);}
  connect(){this.connected=true;}
  disconnect(){this.connected=false;}
  receive(value){this.port.onmessage?.({data:value});}
}
class AudioContext {
  constructor(){this.state='running';this.sampleRate=24000;this.audioWorklet={addModule:async()=>{}};this.listeners=new Set();contexts.push(this);}
  addEventListener(kind,listener){assert.equal(kind,'statechange');this.listeners.add(listener);}
  removeEventListener(kind,listener){assert.equal(kind,'statechange');this.listeners.delete(listener);}
  change(state){this.state=state;for(const listener of [...this.listeners])listener();}
  resume(){this.change('running');return Promise.resolve();}
  close(){this.change('closed');return Promise.resolve();}
}
const env={window:{},location:{host:'127.0.0.1:8899'},AudioContext,AudioWorkletNode:Node,WebSocket:Socket,
  ArrayBuffer,DataView,Int16Array,Float32Array,setTimeout,clearTimeout};
vm.createContext(env);vm.runInContext(source,env);
const client=env.window.VancePcmSpeech;client.prepare();await new Promise(resolve=>setImmediate(resolve));assert.equal(client.ready(),true);
let live=true,events=[];
function begin(){
  live=true;events=[];
  const session=client.start({key:'fixture-grant',generation:7,start:3,end:12,live:()=>live,
    onStart:()=>events.push('playing'),onSignal:()=>events.push('signal'),onDone:ms=>events.push(['done',ms]),onFailure:fallback=>events.push(['failed',fallback])});
  const wire=sockets.at(-1),node=nodes.at(-1);wire.open();
  assert.equal(wire.url,'ws://127.0.0.1:8899/speech-stream');
  assert.deepEqual(wire.sent,[{type:'render',protocol:'vance-local-pcm-v1',key:'fixture-grant',generation:7,start:3,end:12}]);
  return {session,wire,node};
}
const header={type:'speech-start',protocol:'vance-local-pcm-v1',generation:7,start:3,end:12,sample_rate:24000,format:'pcm16le'};
function packet(sequence,samples=[123,-456]){const bytes=new ArrayBuffer(4+samples.length*2),view=new DataView(bytes);view.setUint32(0,sequence,false);samples.forEach((s,i)=>view.setInt16(4+i*2,s,true));return bytes;}
{
  const {wire,node}=begin();wire.receive(header);wire.receive(packet(0));wire.receive(packet(1,[999]));
  assert.deepEqual(Array.from(node.messages[0].samples),[123,-456]);
  wire.receive({type:'speech-end',frames:2,samples:3});node.receive({type:'playing'});node.receive({type:'signal'});node.receive({type:'finished',samples:3,underrun_samples:24});
  assert.deepEqual(events,['playing','signal',['done',1]]);assert.equal(node.connected,false);
}
for(const reason of ['unavailable','stale','busy']){
  const {wire}=begin();wire.receive(header);wire.receive({type:'speech-error',reason});
  assert.deepEqual(events,[['failed',reason==='unavailable']]);
}
{
  const {wire}=begin();wire.receive(header);wire.receive(packet(0));wire.receive({type:'speech-error',reason:'unavailable'});
  assert.deepEqual(events,[['failed',false]]); // No fallback after any accepted PCM.
}
for(const corrupt of [packet(1),packet(0,new Array(2049).fill(1)),{type:'speech-end',frames:1,samples:2}]){
  const {wire,node}=begin();wire.receive(header);wire.receive(corrupt);
  assert.deepEqual(events,[['failed',false]]);assert.equal(node.connected,false);
}
{
  const {wire,node}=begin();wire.receive(header);wire.receive(packet(0));live=false;
  wire.receive(packet(1));node.receive({type:'finished',samples:4,underrun_samples:0});assert.deepEqual(events,[]);assert.equal(node.connected,false);
}
{
  const {wire,node,session}=begin();wire.receive(header);wire.receive(packet(0));session.stop();
  wire.receive(packet(1));node.receive({type:'playing'});assert.deepEqual(events,[]);assert.equal(node.connected,false);assert.equal(wire.readyState,3);
}
{
  const {wire,node,session}=begin();wire.receive(header);wire.receive(packet(0));
  const lateFrame=wire.onmessage,lateCompletion=node.port.onmessage;session.stop();
  lateFrame({data:packet(1)});lateCompletion({data:{type:'finished',samples:2,underrun_samples:0}});
  assert.deepEqual(events,[]);assert.equal(node.connected,false);
}
{
  const {wire,node}=begin();wire.receive(header);wire.receive(packet(0));wire.receive({type:'speech-end',frames:1,samples:3});
  assert.deepEqual(events,[['failed',false]]);assert.equal(node.connected,false);
}
{
  const {wire}=begin();wire.receive(header);const block=new Array(2048).fill(100);
  for(let i=0;i<235;i++)wire.receive(packet(i,block)); // exceeds 480,000 samples
  assert.deepEqual(events,[['failed',false]]);
}
{
  const grant='a'.repeat(32);
  const common={key:'fixture-grant',generation:7,start:0,end:9,live:()=>true,onStart(){},onSignal(){},onDone(){},onFailure(){}};
  assert.equal(client.start({...common,workGrant:'wrong'}),null);
  const session=client.start({...common,workGrant:grant}),wire=sockets.at(-1);wire.open();
  assert.deepEqual(wire.sent,[{type:'render',protocol:'vance-local-pcm-v1',key:'fixture-grant',generation:7,start:0,end:9,work_grant:grant}]);
  session.stop();
}
// Output device/context loss is not an ordinary underrun. No accepted
// samples can resume after a later gesture or be acknowledged as drain.
{
  const {wire,node}=begin();wire.receive(header);wire.receive(packet(0));
  const ctx=contexts.at(-1),lateFrame=wire.onmessage,lateDone=node.port.onmessage,lateState=[...ctx.listeners][0];
  ctx.change('suspended');
  assert.deepEqual(events,[['failed',false]]);assert.equal(node.connected,false);assert.equal(wire.readyState,3);assert.equal(ctx.listeners.size,0);
  lateFrame({data:packet(1)});lateDone({data:{type:'finished',samples:2,underrun_samples:0}});
  assert.deepEqual(events,[['failed',false]]);assert.equal(client.ready(),false);
  client.prepare();assert.equal(client.ready(),true);
  const fresh=begin();lateState();assert.equal(fresh.node.connected,true);assert.deepEqual(events,[]);fresh.session.stop();
}
{
  const {wire,node}=begin();contexts.at(-1).change('interrupted');
  assert.deepEqual(events,[['failed',false]]);assert.equal(node.connected,false);assert.equal(wire.readyState,3);
  client.prepare();assert.equal(client.ready(),true);
}
{
  const {wire,node}=begin();wire.receive(header);wire.receive(packet(0));
  contexts.at(-1).state='suspended'; // frame callback can precede statechange notification
  wire.receive(packet(1));assert.deepEqual(events,[['failed',false]]);assert.equal(node.connected,false);
  client.prepare();assert.equal(client.ready(),true);
}
{
  const {wire,node}=begin();wire.receive(header);wire.receive(packet(0));
  const old=contexts.at(-1),lateDone=node.port.onmessage,lateState=[...old.listeners][0];
  client.shutdown();assert.equal(node.connected,false);assert.equal(wire.readyState,3);assert.equal(old.listeners.size,0);
  lateDone({data:{type:'finished',samples:2,underrun_samples:0}});assert.deepEqual(events,[]);
  client.prepare();await new Promise(resolve=>setImmediate(resolve));assert.equal(client.ready(),true);assert.notEqual(contexts.at(-1),old);
  const fresh=begin();old.state='suspended';lateState();assert.equal(fresh.node.connected,true);assert.deepEqual(events,[]);fresh.session.stop();
}
{
  const {wire,node}=begin();wire.receive(header);wire.receive(packet(0));wire.receive({type:'speech-end',frames:1,samples:2});node.receive({type:'playing'});node.receive({type:'finished',samples:2,underrun_samples:0});
  assert.deepEqual(events,['playing',['done',0]]);contexts.at(-1).change('closed');assert.deepEqual(events,['playing',['done',0]]);
  client.prepare();await new Promise(resolve=>setImmediate(resolve));assert.equal(client.ready(),true);
}
client.shutdown();assert.equal(client.ready(),false);

let Worklet,workletMessages=[];
const processorEnv={AudioWorkletProcessor:class{constructor(){this.port={postMessage:value=>workletMessages.push(value)};}},
  registerProcessor:(name,type)=>{assert.equal(name,'vance-pcm-speech');Worklet=type;},Int16Array,Float32Array};
vm.createContext(processorEnv);vm.runInContext(worklet,processorEnv);
const p=new Worklet();const send=data=>p.port.onmessage({data});
const output=new Float32Array(128);const render=()=>p.process([],[[output]]);
send({type:'pcm',samples:new Int16Array(1200).fill(600)});render();assert.equal(output.every(value=>value===0),true);
send({type:'end'});render();assert.equal(output[0],600/32768);assert.equal(workletMessages.some(value=>value.type==='playing'),true);
while(render()){}assert.equal(workletMessages.at(-1).type,'finished');assert.equal(workletMessages.at(-1).samples,1200);
send({type:'pcm',samples:new Int16Array(120).fill(900)});render();assert.equal(output.every(value=>value===0),true);
workletMessages=[];const interrupted=new Worklet();interrupted.port.onmessage({data:{type:'pcm',samples:new Int16Array(2048).fill(800)}});
interrupted.port.onmessage({data:{type:'pcm',samples:new Int16Array(2048).fill(800)}});
interrupted.process([],[[output]]);assert.equal(output[0],800/32768);
interrupted.port.onmessage({data:{type:'stop'}});interrupted.port.onmessage({data:{type:'pcm',samples:new Int16Array(128).fill(1000)}});
assert.equal(interrupted.process([],[[output]]),false);assert.equal(output.every(value=>value===0),true);
assert.equal(workletMessages.some(value=>value.type==='finished'),false);
console.log('Speech stream contracts: exact authorization, sequence/size/format, guarded fallback, complete-range drain, stale/stop rejection, bounded prebuffer and five output-context recovery gates passed.');
