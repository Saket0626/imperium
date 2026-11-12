import test from 'node:test';
import assert from 'node:assert/strict';
import {createController} from './controller.mjs';
const session='abcdef12-2222-4333-8444-555555555555';
const id='aaaaaaaa-bbbb-4ccc-8ddd-000000000001';
const hello={type:'hello',version:1,session,capabilities:['navigate.doordash-home'],reads:false,screen:false,accounts:false};
const command={type:'navigate',session,id,url:'https://www.doordash.com/'};
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function ready(c){c.start();c.receive(hello);c.poll();}

test('stop from pending report must prevent browser dispatch', async()=>{
 let c, tabs=0;const sent=[];
 c=createController({send:m=>sent.push(m),createTab:()=>{tabs++;return {id:3};},
  report:op=>{if(op.status==='tab-pending')c.stop();}});
 ready(c);c.receive(command);await flush();
 assert.equal(tabs,0);assert.equal(c.status().state,'stopped');
 assert.equal(sent.filter(m=>m.type==='result').length,0);
});

test('stop from completed report must prevent acknowledgement publication', async()=>{
 let c;const sent=[];
 c=createController({send:m=>sent.push(m),createTab:()=>({id:3}),
  report:op=>{if(op.status==='reported-opened')c.stop();}});
 ready(c);c.receive(command);await flush();
 assert.equal(c.status().state,'stopped');
 assert.equal(sent.filter(m=>m.type==='result').length,0);
});
