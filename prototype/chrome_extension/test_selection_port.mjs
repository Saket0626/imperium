import test from 'node:test';
import assert from 'node:assert/strict';
import {createSelectionPort,SELECTION_HOST} from './selection_port.mjs';
import {createWorker} from './worker.mjs';
const origin='https://canvas.example.test',url=origin+'/courses/11?private=x';
const uuid=n=>`00000000-0000-0000-0000-${String(n).padStart(12,'0')}`;
const hello={type:'selection-hello',version:1,session:uuid(1),source_origin:origin,lifetime_seconds:300,authority:'preview-only'};
const ack=n=>({type:'selection-receipt',session:uuid(1),id:uuid(n),status:'preview-pending',preview_id:uuid(99),authority:'preview-only'});
const flush=async()=>{for(let n=0;n<30;n++)await Promise.resolve();};
function event(){const listeners=new Set();return{listeners,addListener:f=>listeners.add(f),removeListener:f=>listeners.delete(f),fire(...args){for(const f of [...listeners])f(...args);}};}
function fixture({auto=false}={}) {
  const state={grant:true,now:100,lastErrorReads:0},ports=[],calls=[],timers=new Map();let seq=0,adapter;
  const chrome={action:{onClicked:event(),setBadgeText:async()=>{}},runtime:{
    get lastError(){state.lastErrorReads++;return {message:'PRIVATE native details'};},
    connectNative(host){
      assert.equal(host,SELECTION_HOST);
      const port={onMessage:event(),onDisconnect:event(),sent:[],closed:0,
        postMessage(message){if(port.closed)throw Error('PRIVATE');port.sent.push(message);
          if(auto)port.onMessage.fire(message.type==='selection-hello'?hello:ack(Number(message.id.slice(-12))));},
        disconnect(){port.closed++;}};
      ports.push(port);return port;
    }},tabs:{create:async()=>({id:50}),query(){throw Error('no focus query');},get:async id=>({id,url})},
    scripting:{executeScript:async args=>{calls.push(args.target.tabId);return[{frameId:0,documentId:'doc',result:{text:'Synthetic selection',href:url}}];}}};
  const options={chrome,allowedOrigin:origin,hasGrant:()=>state.grant,clock:()=>state.now,
    setTimer(fn,delay){const id=++seq;timers.set(id,{fn,delay});return id;},clearTimer:id=>timers.delete(id)};
  const build=()=>adapter=createSelectionPort(options);build();
  return {state,ports,calls,timers,chrome,options,build,get adapter(){return adapter;},
    fire(delay){const [id,t]=[...timers].find(([,t])=>t.delay===delay);timers.delete(id);t.fn();}};
}
test('explicit gesture creates one fixed source port and closes/detaches after preview receipt',async()=>{
  const f=fixture({auto:true});assert.equal(f.ports.length,0);assert.equal(f.chrome.action.onClicked.listeners.size,0);
  assert.deepEqual(await f.adapter.capture({id:7,url},uuid(2)),ack(2));
  assert.equal(f.ports.length,1);const port=f.ports[0];assert.equal(port.closed,1);
  assert.equal(port.onMessage.listeners.size,0);assert.equal(port.onDisconnect.listeners.size,0);
  assert.deepEqual(port.sent.map(m=>m.type),['selection-hello','selection']);
  assert.deepEqual(f.adapter.status(),{phase:'idle',connected:false});assert.equal(f.timers.size,0);
});
test('timeout physically disconnects source port, settles result and never reconnects',async()=>{
  const f=fixture();const result=f.adapter.capture({id:7,url},uuid(2));await flush();f.fire(5000);
  assert.equal(await result,null);assert.equal(f.ports[0].closed,1);assert.equal(f.ports.length,1);
  assert.equal(f.ports[0].onMessage.listeners.size,0);assert.equal(f.timers.size,0);
});
test('native error disconnect consumes lastError without exposing it and clears source listeners',async()=>{
  const f=fixture();const result=f.adapter.capture({id:7,url},uuid(2));await flush();
  f.ports[0].onDisconnect.fire();assert.equal(await result,null);assert.equal(f.state.lastErrorReads,1);
  assert.equal(JSON.stringify(f.adapter.status()).includes('PRIVATE'),false);assert.equal(f.ports[0].closed,1);
});
test('malformed host hello closes without sending source text',async()=>{
  const f=fixture();const result=f.adapter.capture({id:7,url},uuid(2));await flush();
  f.ports[0].onMessage.fire({...hello,authority:'write'});assert.equal(await result,null);
  assert.equal(f.ports[0].sent.length,1);assert.equal(f.ports[0].closed,1);
});
test('grant refusal, invalid tab/id/origin and closed adapter do not even connect',async()=>{
  const f=fixture();f.state.grant=false;assert.equal(await f.adapter.capture({id:7,url},uuid(2)),null);
  f.state.grant=true;
  for(const [tab,id] of [[{},uuid(2)],[{id:7,url:'https://other.example/'},uuid(2)],
    [{id:7,url},'bad'],[{id:7,url},'00000000-0000-0000-000000000002']])
    assert.equal(await f.adapter.capture(tab,id),null);
  f.adapter.close();assert.equal(await f.adapter.capture({id:7,url},uuid(2)),null);
  assert.equal(f.ports.length,0);assert.equal(f.calls.length,0);
});
test('cancel/revoke/close during capture disconnect and discard late provider results',async()=>{
  for(const method of ['cancel','revoke','close']){
    const f=fixture({auto:true});let resolve;f.chrome.scripting.executeScript=()=>new Promise(r=>{resolve=r;});
    const result=f.adapter.capture({id:7,url},uuid(2));await flush();f.adapter[method]();assert.equal(await result,null);
    resolve([]);await flush();assert.equal(f.ports[0].closed,1);assert.equal(f.timers.size,0);
  }
});
test('connectNative throwing is opaque and cannot start capture',async()=>{
  const f=fixture();f.chrome.runtime.connectNative=()=>{throw Error('PRIVATE');};
  assert.equal(await f.adapter.capture({id:7,url},uuid(2)),null);assert.equal(f.calls.length,0);
});
test('old detached callbacks cannot cancel or inject into replacement port',async()=>{
  const f=fixture();const old=f.adapter.capture({id:7,url},uuid(2));await flush();
  const message=[...f.ports[0].onMessage.listeners][0],disconnect=[...f.ports[0].onDisconnect.listeners][0];
  f.adapter.cancel();assert.equal(await old,null);
  const fresh=f.adapter.capture({id:8,url},uuid(3));await flush();
  message(hello);disconnect();assert.equal(f.ports[1].closed,0);
  f.ports[1].onMessage.fire(hello);await flush();f.ports[1].onMessage.fire(ack(3));
  assert.deepEqual(await fresh,ack(3));assert.equal(f.ports[1].closed,1);
});
test('reentrant connect cancellation closes orphan port without starting capture',async()=>{
  const f=fixture();const connect=f.chrome.runtime.connectNative;
  f.chrome.runtime.connectNative=host=>{const port=connect(host);f.adapter.cancel();return port;};
  assert.equal(await f.adapter.capture({id:7,url},uuid(2)),null);
  assert.equal(f.ports[0].closed,1);assert.equal(f.calls.length,0);
});
test('partial listener setup failure detaches registrations and closes the port',async()=>{
  const f=fixture();const connect=f.chrome.runtime.connectNative;
  f.chrome.runtime.connectNative=host=>{const port=connect(host);port.onDisconnect.addListener=()=>{throw Error('PRIVATE');};return port;};
  assert.equal(await f.adapter.capture({id:7,url},uuid(2)),null);
  assert.equal(f.ports[0].closed,1);assert.equal(f.ports[0].onMessage.listeners.size,0);assert.equal(f.calls.length,0);
});
test('permission callback sees redacted status and cannot recursively create ports',async()=>{
  const f=fixture({auto:true});const observed=[],recursive=[];
  f.options.hasGrant=()=>{observed.push(f.adapter.status());recursive.push(f.adapter.capture({id:8,url},uuid(3)));return true;};f.build();
  assert.deepEqual(await f.adapter.capture({id:7,url},uuid(2)),ack(2));
  assert.deepEqual(observed[0],{phase:'checking',connected:false});assert.equal(f.ports.length,1);
  assert.ok(recursive.length>1);assert.ok((await Promise.all(recursive)).every(value=>value===null));
});

test('one active capture; source postMessage throwing closes once without reconnect or text send',async()=>{
  const f=fixture();const result=f.adapter.capture({id:7,url},uuid(2));
  assert.equal(await f.adapter.capture({id:8,url},uuid(3)),null);await flush();
  f.ports[0].postMessage=()=>{throw Error('PRIVATE send');};f.ports[0].onMessage.fire(hello);await flush();
  assert.equal(f.ports[0].sent.length,1); // Only hello was sent.
  assert.equal(await result,null);assert.equal(f.ports[0].closed,1);assert.equal(f.ports.length,1);
  assert.equal(f.timers.size,0); // Synchronous failure already settled before timeout.
});

test('listener removal or native disconnect failure cannot reactivate a retired client',async()=>{
  const f=fixture({auto:true});const connect=f.chrome.runtime.connectNative;let disconnects=0;
  f.chrome.runtime.connectNative=host=>{const port=connect(host);
    port.onMessage.removeListener=()=>{throw Error('PRIVATE cleanup');};
    port.disconnect=()=>{disconnects++;throw Error('PRIVATE disconnect');};return port;};
  assert.deepEqual(await f.adapter.capture({id:7,url},uuid(2)),ack(2));
  assert.equal(disconnects,1);assert.equal(f.ports[0].onMessage.listeners.size,1);
  f.ports[0].onMessage.fire(hello);assert.equal(f.adapter.status().phase,'idle');
  assert.equal(f.ports.length,1);assert.equal(f.timers.size,0);
});
test('source completion preserves independent navigation port and its scheduled polling',async()=>{
  const f=fixture();const worker=createWorker({chrome:f.chrome,schedule:f.options.setTimer,cancel:f.options.clearTimer});
  worker.install();f.chrome.action.onClicked.fire();const nav=f.ports[0];
  nav.onMessage.fire({type:'hello',version:1,session:uuid(88),capabilities:['navigate.doordash-home'],reads:false,screen:false,accounts:false});
  const result=f.adapter.capture({id:7,url},uuid(2));await flush();const source=f.ports[1];
  source.onMessage.fire(hello);await flush();source.onMessage.fire(ack(2));assert.deepEqual(await result,ack(2));
  assert.equal(source.closed,1);assert.equal(nav.closed,0);assert.equal(worker.status().connected,true);
  assert.equal(worker.status().timer,true);assert.equal(worker.status().controller.state,'ready');
  f.chrome.action.onClicked.fire();assert.equal(nav.closed,1);assert.equal(f.timers.size,0);
});
