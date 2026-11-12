import test from 'node:test';
import assert from 'node:assert/strict';
import {createSelectionLifecycle} from './selection_lifecycle.mjs';
const ORIGIN='https://canvas.example.test',URL=ORIGIN+'/courses/12?private=CANARY#x';
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return{promise,resolve,reject};};
const flush=async()=>{for(let n=0;n<10;n++)await Promise.resolve();};
function fixture(){
 const timers=new Map(),calls=[],state={grant:true,clock:100,url:URL};let seq=0;
 const chrome={tabs:{query(){throw Error('must bind gesture tab, never current focus');},get:async id=>{calls.push(['get',id]);return{id,url:state.url};}},scripting:{executeScript:async args=>{calls.push(['execute',args.target.tabId]);return[{frameId:0,documentId:'doc',result:{text:'Synthetic accounting syllabus',href:URL}}];}}};
 const options={chrome,allowedOrigin:ORIGIN,hasGrant:()=>state.grant,clock:()=>state.clock,setTimer:(fn,delay)=>{const id=++seq;timers.set(id,{fn,delay});return id;},clearTimer:id=>timers.delete(id)};
 const lifecycle=createSelectionLifecycle(options);
 return{timers,calls,state,chrome,options,lifecycle,fire(){const [id,t]=timers.entries().next().value;timers.delete(id);t.fn();return t.delay;}};
}
test('gesture tab binding, bounded preview and one-shot confirmation without admission',async()=>{
 const f=fixture();assert.equal(f.calls.length,0);assert.equal(f.timers.size,0);
 const preview=await f.lifecycle.begin({id:7,url:URL});
 assert.deepEqual(f.calls,[['execute',7],['get',7]]);assert.equal(preview.phase,'preview');
 assert.equal(preview.preview.source.url,ORIGIN+'/courses/12');assert.equal(preview.preview.authority,'read-only-source');
 assert.equal(f.timers.size,1);assert.equal([...f.timers.values()][0].delay,60000);
 assert.throws(()=>f.lifecycle.confirm(preview.generation-1));
 const packet=f.lifecycle.confirm(preview.generation);assert.equal(packet.text,'Synthetic accounting syllabus');
 assert.deepEqual(f.lifecycle.status(),{generation:preview.generation+1,phase:'confirmed',preview:null});assert.equal(f.timers.size,0);
 assert.throws(()=>f.lifecycle.confirm(preview.generation));
});
test('capture deadline releases hung await, late result cannot publish or run final tab read',async()=>{
 for(const reject of [false,true]){
  const f=fixture(),held=deferred();f.chrome.scripting.executeScript=()=>held.promise;
  const pending=f.lifecycle.begin({id:7,url:URL});assert.equal(f.fire(),3000);
  assert.equal(await pending,null);assert.equal(f.lifecycle.status().phase,'capture-expired');
  if(reject)held.reject(Error('PRIVATE_CANARY'));else held.resolve([{frameId:0,documentId:'doc',result:{text:'late',href:URL}}]);
  await flush();assert.equal(f.calls.length,0);assert.equal(f.lifecycle.status().preview,null);assert.equal(f.timers.size,0);
 }
});
test('cancel/close/revoke settle pending capture without waiting for provider and discard late results',async()=>{
 for(const method of ['cancel','close','revoke']){
  const f=fixture(),held=deferred();f.chrome.scripting.executeScript=()=>held.promise;
  const pending=f.lifecycle.begin({id:7,url:URL});f.lifecycle[method]();assert.equal(await pending,null);
  held.resolve([]);await flush();assert.equal(f.lifecycle.status().preview,null);assert.equal(f.timers.size,0);
  if(method==='close')await assert.rejects(f.lifecycle.begin({id:7,url:URL}));
 }
});
test('preview expires and grant revocation clears text before confirmation',async()=>{
 for(const mode of ['expiry','status','confirm','revoke']){
  const f=fixture(),preview=await f.lifecycle.begin({id:7,url:URL});
  if(mode==='expiry')assert.equal(f.fire(),60000);
  else if(mode==='revoke')f.lifecycle.revoke();
  else f.state.grant=false;
  if(mode==='status')assert.equal(f.lifecycle.status().phase,'revoked');
  assert.throws(()=>f.lifecycle.confirm(preview.generation));assert.equal(f.lifecycle.status().preview,null);assert.equal(f.timers.size,0);
 }
});
test('old timer and capture cannot expire or clear a newer preview',async()=>{
 const f=fixture(),held=deferred();f.chrome.scripting.executeScript=()=>held.promise;
 const old=f.lifecycle.begin({id:7,url:URL});const oldTimer=[...f.timers.values()][0].fn;
 f.lifecycle.cancel();assert.equal(await old,null);
 f.chrome.scripting.executeScript=async()=>[{frameId:0,documentId:'fresh',result:{text:'fresh',href:URL}}];
 const fresh=await f.lifecycle.begin({id:8,url:URL});oldTimer();held.reject(Error('late-private'));await flush();
 assert.equal(f.lifecycle.status().generation,fresh.generation);assert.equal(f.lifecycle.status().preview.text,'fresh');
 assert.equal(f.timers.size,1);assert.equal(f.lifecycle.confirm(fresh.generation).source.tab_id,8);
});
test('invalid gesture, concurrent calls, grant failures and provider errors refuse opaquely',async()=>{
 for(const tab of [undefined,{}, {id:'7',url:URL},{id:7,url:ORIGIN.replace('https','http')+'/x'},{id:7,url:'https://other.example.test'}]){
  const f=fixture();await assert.rejects(f.lifecycle.begin(tab),e=>e.message==='selection-lifecycle-refused'&&!String(e.stack).includes('CANARY')&&!e.cause);
  assert.equal(f.timers.size,0);assert.equal(f.calls.length,0);
 }
 const f=fixture();f.state.grant=false;await assert.rejects(f.lifecycle.begin({id:7,url:URL}));assert.equal(f.calls.length,0);
 f.state.grant=true;const held=deferred();f.chrome.scripting.executeScript=()=>held.promise;
 const p=f.lifecycle.begin({id:7,url:URL});await assert.rejects(f.lifecycle.begin({id:8,url:URL}));
 held.reject(Error('CANARY'));await assert.rejects(p,{message:'selection-lifecycle-refused'});assert.equal(f.timers.size,0);
});
test('timer failures never expose a preview, synchronous timers cannot leave orphan leases',async()=>{
 for(const at of [1,2]){
  const f=fixture();let n=0;const cleared=[];
  const l=createSelectionLifecycle({...f.options,setTimer:(fn,ms)=>{if(++n===at)throw Error('CANARY');return f.options.setTimer(fn,ms);},clearTimer:id=>{cleared.push(id);f.options.clearTimer(id);}});
  await assert.rejects(l.begin({id:7,url:URL}),{message:'selection-lifecycle-refused'});assert.equal(l.status().preview,null);assert.equal(f.timers.size,0);
 }
 const f=fixture(),cleared=[];
 const l=createSelectionLifecycle({...f.options,setTimer:fn=>{fn();return 42;},clearTimer:id=>cleared.push(id)});
 assert.equal(await l.begin({id:7,url:URL}),null);assert.equal(l.status().phase,'capture-expired');assert.deepEqual(cleared,[42]);assert.equal(f.calls.length,0);
});
test('confirmation reentrant revoke from timer cleanup or grant check cannot return text',async()=>{
 for(const via of ['clear','grant']){
  const f=fixture();let l,active=false;
  l=createSelectionLifecycle({...f.options,clearTimer:id=>{f.options.clearTimer(id);if(active&&via==='clear')l.revoke();},hasGrant:()=>{if(active&&via==='grant')l.revoke();return true;}});
  const p=await l.begin({id:7,url:URL});active=true;
  assert.throws(()=>l.confirm(p.generation),{message:'selection-lifecycle-refused'});assert.equal(l.status().preview,null);assert.equal(f.timers.size,0);
 }
});
test('delayed timers cannot extend inclusive capture or preview deadlines',async()=>{
 for(const elapsed of [2999,3000,3001]){
  const f=fixture(),held=deferred();f.chrome.scripting.executeScript=()=>held.promise;
  const pending=f.lifecycle.begin({id:7,url:URL});f.state.clock=100+elapsed;
  held.resolve([{frameId:0,documentId:'doc',result:{text:'text',href:URL}}]);
  const result=await pending;
  assert.equal(result===null,elapsed>=3000);if(elapsed>=3000)assert.equal(f.lifecycle.status().phase,'capture-expired');
 }
 for(const elapsed of [59999,60000,60001]){
  const f=fixture(),p=await f.lifecycle.begin({id:7,url:URL});f.state.clock=100+elapsed;
  if(elapsed<60000)assert.equal(f.lifecycle.confirm(p.generation).text,'Synthetic accounting syllabus');
  else{assert.throws(()=>f.lifecycle.confirm(p.generation));assert.equal(f.lifecycle.status().phase,'preview-expired');}
  assert.equal(f.timers.size,0);
 }
 const f=fixture();await f.lifecycle.begin({id:7,url:URL});f.state.clock=60100;
 assert.equal(f.lifecycle.status().phase,'preview-expired');assert.equal(f.lifecycle.status().preview,null);
});
test('invalid or backwards clock refuses rather than extending source lifetime',async()=>{
 for(const value of [-1,99,NaN,Infinity,'100',Number.MAX_SAFE_INTEGER]){
  const f=fixture(),p=await f.lifecycle.begin({id:7,url:URL});f.state.clock=value;
  assert.throws(()=>f.lifecycle.confirm(p.generation));assert.equal(f.lifecycle.status().preview,null);assert.equal(f.timers.size,0);
 }
});
test('reentrant dependency status is redacted without recursive call amplification',async()=>{
 const f=fixture();let l,count=0;const snapshots=[];
 l=createSelectionLifecycle({...f.options,hasGrant:()=>{count++;snapshots.push(l.status());return true;},clock:()=>{snapshots.push(l.status());return 100;}});
 const p=await l.begin({id:7,url:URL});assert.equal(p.phase,'preview');assert.ok(count<20);
 assert.ok(snapshots.every(s=>s.phase==='checking'&&s.preview===null));
 assert.ok(l.confirm(p.generation));
});
test('reentrant cancel during old preview timer cleanup cannot start a stale capture',async()=>{
 const f=fixture();let l,armed=false;
 l=createSelectionLifecycle({...f.options,clearTimer:id=>{f.options.clearTimer(id);if(armed)l.cancel();}});
 await l.begin({id:7,url:URL});const before=f.calls.length;armed=true;
 assert.equal(await l.begin({id:8,url:URL}),null);assert.equal(f.calls.length,before);assert.equal(l.status().preview,null);
});
