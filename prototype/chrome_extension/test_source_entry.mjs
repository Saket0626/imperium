import test from 'node:test';
import assert from 'node:assert/strict';
import {installSourceProfile} from './source_entry.mjs';
const event=()=>{const f=new Set();return{addListener:x=>f.add(x),removeListener:x=>f.delete(x),fire(...a){for(const x of [...f])x(...a);},listeners:f};};
const origin='https://canvas.example.test',url=origin+'/course',id='00000000-0000-4000-8000-000000000001';
const flush=async()=>{for(let n=0;n<40;n++)await Promise.resolve();};
function fake(){
 const s={reads:0,connections:0,now:100,timers:new Map()};let next=0;
 s.chrome={contextMenus:{onClicked:event(),update(i,p,cb){cb();},create(p,cb){cb();}},runtime:{onInstalled:event(),connectNative(){s.connections++;const port={onMessage:event(),onDisconnect:event(),disconnect(){},postMessage(m){port.onMessage.fire(m.type==='selection-hello'?{type:'selection-hello',version:1,session:id,source_origin:origin,lifetime_seconds:300,authority:'preview-only'}:{type:'selection-receipt',session:id,id:m.id,status:'preview-pending',preview_id:id,authority:'preview-only'});}};return port;}},tabs:{query(){throw Error('no query');},get:async n=>({id:n,url})},scripting:{executeScript:async()=>{s.reads++;return[{frameId:0,documentId:'doc',result:{text:'Synthetic source',href:url}}];}}};
 s.options={chrome:s.chrome,sourceOrigin:origin,clock:()=>s.now,newId:()=>id,setTimer(f,ms){const n=++next;s.timers.set(n,{f,ms});return n;},clearTimer:n=>s.timers.delete(n)};return s;
}
test('repository default disables source profile; invalid setup returns null and touches no reader',()=>{
 const s=fake();assert.equal(installSourceProfile({chrome:s.chrome}),null);assert.equal(installSourceProfile({...s.options,sourceOrigin:'http://bad.test'}),null);assert.equal(s.chrome.contextMenus.onClicked.listeners.size,0);assert.equal(s.connections+s.reads,0);
});
test('configured entry supplies a dispatch-only local predicate and actual accepted preflight/capture works',async()=>{
 const s=fake(),worker=installSourceProfile(s.options);assert.ok(worker);assert.equal(s.connections+s.reads,0);
 s.chrome.contextMenus.onClicked.fire({menuItemId:'imperium-selected-text-preview',frameId:0,editable:false,pageUrl:url},{id:7,url,incognito:false});await flush();
 assert.equal(s.connections,1);assert.equal(s.reads,1);assert.equal(worker.status().last,'preview');assert.equal(s.timers.size,0);worker.close();
});
test('context-menu calls preserve API receiver even when native bindings require it',()=>{
 const s=fake();let updates=0,creates=0;
 s.chrome.contextMenus.update=function(i,p,cb){assert.equal(this,s.chrome.contextMenus);updates++;cb();};
 s.chrome.contextMenus.create=function(p,cb){assert.equal(this,s.chrome.contextMenus);creates++;cb();};
 const worker=installSourceProfile(s.options);assert.ok(worker);assert.equal(updates,1);assert.equal(creates,0);assert.equal(worker.status().menu,'ready');worker.close();
});
