import test from 'node:test';
import assert from 'node:assert/strict';
import {createSelectionDelivery} from './selection_delivery.mjs';
import {createSelectionLifecycle} from './selection_lifecycle.mjs';
const origin='https://canvas.example.test',url=origin+'/courses/11?private=x#p';
const identity=n=>`00000000-0000-0000-0000-${String(n).padStart(12,'0')}`;
const flush=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};
const hello={type:'selection-hello',version:1,session:identity(1),source_origin:origin,lifetime_seconds:300,authority:'preview-only'};
const receipt=n=>({type:'selection-receipt',session:identity(1),id:identity(n),status:'preview-pending',preview_id:identity(99),authority:'preview-only'});
function fixture({auto=false}={}) {
  const state={now:100,grant:true},sent=[],calls=[],timers=new Map();let seq=0,delivery;
  const options={allowedOrigin:origin,hasGrant:()=>state.grant,clock:()=>state.now,
    setTimer(fn,delay){const id=++seq;timers.set(id,{fn,delay});return id;},
    clearTimer(id){timers.delete(id);},
    send(message){sent.push(message);if(auto)delivery.receive(message.type==='selection-hello'?hello:receipt(Number(message.id.slice(-12))));},
    chrome:{tabs:{query(){throw Error('wrong tab');},get:async id=>{calls.push(['get',id]);return{id,url};}},
      scripting:{executeScript:async args=>{calls.push(['execute',args.target.tabId]);return[{frameId:0,documentId:'doc',result:{text:'Synthetic problem 11',href:url}}];}}}};
  const build=()=>delivery=createSelectionDelivery(options);build();
  return {state,sent,calls,timers,options,build,get delivery(){return delivery;},
    fire(delay){const [id,t]=[...timers].find(([,t])=>t.delay===delay);timers.delete(id);t.fn();}};
}
test('actual gesture capture transfers ephemeral packet and gets ONLY host preview receipt',async()=>{
  const f=fixture({auto:true});const result=await f.delivery.begin({id:7,url},identity(2));
  assert.deepEqual(result,receipt(2));assert.deepEqual(f.calls,[['execute',7],['get',7]]);
  assert.deepEqual(f.sent.map(m=>m.type),['selection-hello','selection']);
  assert.equal(f.sent[1].packet.source.url,origin+'/courses/11');
  assert.equal(f.sent[1].packet.text,'Synthetic problem 11');
  assert.equal(f.timers.size,0);assert.deepEqual(f.delivery.status(),{phase:'idle'});
});
test('freshness transfer has explicit phase and one-shot token, never human/storage authority',async()=>{
  const f=fixture();const lifecycle=createSelectionLifecycle(f.options);
  const result=await lifecycle.begin({id:7,url});const packet=lifecycle.takeForHostPreview(result.generation);
  assert.equal(packet.page,'unverified');assert.equal(lifecycle.status().phase,'transferred');
  assert.throws(()=>lifecycle.takeForHostPreview(result.generation));assert.equal(f.sent.length,0);
});
test('hung hello/send promise is bounded by delivery timer with no retry',async()=>{
  const f=fixture();f.options.send=()=>new Promise(()=>{});f.build();
  const result=f.delivery.begin({id:7,url},identity(2));await flush();
  assert.equal(f.delivery.status().phase,'hello');f.fire(5000);
  assert.equal(await result,null);assert.equal(f.timers.size,0);
});
test('inclusive absolute deadline refuses late receipt even if timer never fires',async()=>{
  for(const elapsed of [4999,5000,5001]) {
    const f=fixture();const result=f.delivery.begin({id:7,url},identity(2));await flush();
    f.delivery.receive(hello);await flush();assert.equal(f.sent.length,2);
    f.state.now=100+elapsed;
    assert.equal(f.delivery.receive(receipt(2)),elapsed<5000);
    assert.deepEqual(await result,elapsed<5000?receipt(2):null);assert.equal(f.timers.size,0);
  }
});
test('cancel/revoke/disconnect/close settle pending hello and discard late replies',async()=>{
  for(const method of ['cancel','revoke','disconnect','close']) {
    const f=fixture();const result=f.delivery.begin({id:7,url},identity(2));await flush();
    f.delivery[method]();assert.equal(await result,null);
    assert.equal(f.delivery.receive(hello),false);assert.equal(f.sent.length,1);assert.equal(f.timers.size,0);
  }
});
test('hung capture is bounded and late provider rejection stays handled',async()=>{
  const f=fixture({auto:true});let reject;f.options.chrome.scripting.executeScript=()=>new Promise((_,r)=>{reject=r;});f.build();
  const result=f.delivery.begin({id:7,url},identity(2));await flush();f.fire(3000);
  assert.equal(await result,null);reject(Error('PRIVATE late'));await flush();
  assert.equal(f.sent.length,1);assert.equal(f.timers.size,0);
});
test('grant loss and malformed handshake stop before source transfer',async()=>{
  for(const mode of ['grant','malformed']) {
    const f=fixture();const result=f.delivery.begin({id:7,url},identity(2));await flush();
    if(mode==='grant')f.state.grant=false;
    assert.equal(f.delivery.receive(mode==='grant'?hello:{...hello,extra:'bad'}),false);
    assert.equal(await result,null);assert.equal(f.sent.length,1);assert.equal(f.timers.size,0);
  }
});
test('old timer cannot clear a replacement operation; concurrent begin refuses',async()=>{
  const f=fixture();const old=f.delivery.begin({id:7,url},identity(2));await flush();
  const timer=[...f.timers.values()].find(t=>t.delay===5000).fn;
  assert.equal(await f.delivery.begin({id:8,url},identity(3)),null);
  f.delivery.cancel();assert.equal(await old,null);
  const next=f.delivery.begin({id:8,url},identity(3));await flush();timer();
  assert.equal(f.delivery.status().phase,'hello');f.delivery.receive(hello);await flush();
  f.delivery.receive(receipt(3));assert.deepEqual(await next,receipt(3));
});
test('gesture snapshots precede injected callbacks and invalid ID never captures',async()=>{
  const f=fixture({auto:true});const tab={id:7,url};const set=f.options.setTimer;
  f.options.setTimer=(fn,delay)=>{tab.id=999;return set(fn,delay);};f.build();
  assert.deepEqual(await f.delivery.begin(tab,identity(2)),receipt(2));
  assert.equal(f.calls[0][1],7);f.calls.length=0;
  assert.equal(await f.delivery.begin(tab,'invalid'),null);assert.equal(f.calls.length,0);
});
test('synchronous timer and throwing timer setup never capture or leak pending work',async()=>{
  for(const mode of ['sync','throw']) {
    const f=fixture();f.options.setTimer=fn=>{if(mode==='throw')throw Error('PRIVATE');fn();return 7;};f.build();
    assert.equal(await f.delivery.begin({id:7,url},identity(2)),null);
    assert.equal(f.calls.length,0);assert.equal(f.sent.length,0);
  }
});
test('reentrant clock status is redacted; cancellation from clock cannot resume old operation',async()=>{
  const f=fixture();let interrupt=false;const states=[];
  f.options.clock=()=>{if(interrupt){states.push(f.delivery.status());f.delivery.cancel();}return f.state.now;};f.build();
  const result=f.delivery.begin({id:7,url},identity(2));await flush();interrupt=true;
  assert.equal(f.delivery.receive(hello),false);assert.equal(await result,null);
  assert.deepEqual(states,[{phase:'checking'}]);assert.equal(f.sent.length,1);
});
test('closed delivery refuses new capture and invalid/backward clock releases pending result',async()=>{
  const f=fixture();f.delivery.close();assert.equal(await f.delivery.begin({id:7,url},identity(2)),null);
  for(const now of [NaN,-1,99]){
    const g=fixture();const result=g.delivery.begin({id:7,url},identity(2));await flush();g.state.now=now;
    assert.equal(g.delivery.receive(hello),false);assert.equal(await result,null);assert.equal(g.timers.size,0);
  }
});
