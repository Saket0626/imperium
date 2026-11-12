import test from 'node:test';
import assert from 'node:assert/strict';
import {createSelectionDelivery} from './selection_delivery.mjs';
const origin='https://canvas.example.test',url=origin+'/course',id=n=>`00000000-0000-4000-8000-${String(n).padStart(12,'0')}`;
const hello={type:'selection-hello',version:1,session:id(1),source_origin:origin,lifetime_seconds:300,authority:'preview-only'};
const ack=n=>({type:'selection-receipt',session:id(1),id:id(n),status:'preview-pending',preview_id:id(99),authority:'preview-only'});
const flush=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};
function fixture(auto=false){
 const state={now:100,grant:true},events=[],timers=new Map();let seq=0,d;
 const options={allowedOrigin:origin,hasGrant:()=>state.grant,clock:()=>state.now,
 setTimer(fn,ms){const n=++seq;timers.set(n,{fn,ms});return n;},clearTimer:n=>timers.delete(n),
 send(m){events.push(m.type);if(auto)d.receive(m.type==='selection-hello'?hello:ack(Number(m.id.slice(-12))));},
 chrome:{tabs:{query(){throw Error('no query');},get:async n=>({id:n,url})},scripting:{executeScript:async()=>{events.push('executeScript');return[{frameId:0,documentId:'doc',result:{text:'Synthetic selected text',href:url}}];}}}};
 d=createSelectionDelivery(options);return{d,options,state,events,timers};
}
test('preflight waits for validated host hello before any page read; refusal reads nothing',async()=>{
 const f=fixture();const pending=f.d.begin({id:7,url},id(2));await flush();
 assert.deepEqual(f.events,['selection-hello']);f.d.receive({...hello,authority:'write'});assert.equal(await pending,null);assert.equal(f.timers.size,0);
});
test('validated hello precedes capture and only a preview receipt completes',async()=>{
 const f=fixture(true);assert.deepEqual(await f.d.begin({id:7,url},id(2)),ack(2));
 assert.deepEqual(f.events,['selection-hello','executeScript','selection']);assert.equal(f.timers.size,0);
});
test('reused id refuses before hello or read across cancellation and successful delivery',async()=>{
 const f=fixture(true);await f.d.begin({id:7,url},id(2));const before=[...f.events];
 assert.equal(await f.d.begin({id:7,url},id(2)),null);assert.deepEqual(f.events,before);
 const g=fixture();const pending=g.d.begin({id:7,url},id(3));g.d.cancel();assert.equal(await pending,null);
 assert.equal(await g.d.begin({id:7,url},id(3)),null);assert.deepEqual(g.events,['selection-hello']);
});
test('64 unique failed preflights consume lifetime attempts; cancel does not reset or read',async()=>{
 const f=fixture();for(let n=0;n<64;n++){const p=f.d.begin({id:7,url},id(n+10));f.d.receive({...hello,extra:true});assert.equal(await p,null);}
 const before=[...f.events];assert.equal(await f.d.begin({id:7,url},id(999)),null);assert.deepEqual(f.events,before);
 assert.equal(f.events.filter(e=>e==='executeScript').length,0);assert.equal(f.events.length,64);
});
test('inclusive whole deadline refuses late hello without reading, including blocked-timer case',async()=>{
 for(const elapsed of [5000,5001]){const f=fixture(),p=f.d.begin({id:7,url},id(2));f.state.now+=elapsed;assert.equal(f.d.receive(hello),false);assert.equal(await p,null);assert.deepEqual(f.events,['selection-hello']);}
});
test('a hello at 4.999s still cannot read if the continuation reaches 5s',async()=>{
 const f=fixture(),p=f.d.begin({id:7,url},id(2));f.state.now=5099;assert.equal(f.d.receive(hello),true);f.state.now=5100;await flush();assert.equal(await p,null);assert.deepEqual(f.events,['selection-hello']);
});
test('cancel, revoke, disconnect, close or grant loss before preflight completion reads nothing',async()=>{
 for(const method of ['cancel','revoke','disconnect','close']){const f=fixture(),p=f.d.begin({id:7,url},id(2));f.d[method]();assert.equal(await p,null);assert.equal(f.d.receive(hello),false);assert.deepEqual(f.events,['selection-hello']);}
 const f=fixture(),p=f.d.begin({id:7,url},id(2));f.state.grant=false;assert.equal(f.d.receive(hello),false);assert.equal(await p,null);assert.deepEqual(f.events,['selection-hello']);
});
