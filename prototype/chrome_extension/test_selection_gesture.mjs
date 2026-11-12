import test from 'node:test';
import assert from 'node:assert/strict';
import {createSelectionGesture,SELECTION_MENU} from './selection_gesture.mjs';
const origin='https://canvas.example.test',url=origin+'/courses/11?private=x',id='00000000-0000-0000-0000-000000000001';
const ack={type:'selection-receipt',session:id,id,status:'preview-pending',preview_id:id,authority:'preview-only'};
function fixture(){
 const f={calls:[],grant:true,stops:0,closes:0};
 f.options={allowedOrigin:origin,hasGrant:()=>f.grant,newId:()=>id,port:{capture:async(tab,uuid)=>{f.calls.push([tab,uuid]);return ack;},cancel:()=>f.stops++,close:()=>f.closes++}};
 f.build=()=>f.gesture=createSelectionGesture(f.options);f.build();
 f.info=()=>({menuItemId:SELECTION_MENU,editable:false,frameId:0,pageUrl:url});f.tab=()=>({id:7,url,incognito:false});return f;
}
test('configuration has one fixed-origin selection item; only explicit click captures',async()=>{
 const f=fixture();assert.equal(f.calls.length,0);assert.deepEqual(f.gesture.menu(),{id:SELECTION_MENU,title:'Preview selected text in Imperium',contexts:['selection'],documentUrlPatterns:[origin+':443/*']});
 assert.ok(Object.isFrozen(f.gesture.menu().contexts));assert.deepEqual(await f.gesture.click(f.info(),f.tab()),ack);assert.ok(Object.isFrozen(f.calls[0][0]));
});
test('wrong menu, editable, iframe, missing metadata, URL mismatch and nonHTTPS refuse before grant/UUID/capture',async()=>{
 const f=fixture();let checks=0;f.options.hasGrant=()=>{checks++;return true;};f.build();
 for(const change of [{menuItemId:'other'},{editable:true},{editable:undefined},{frameId:1},{frameId:undefined},{pageUrl:origin+'/other'}])assert.equal(await f.gesture.click({...f.info(),...change},f.tab()),null);
 for(const tab of [{},{id:true,url},{id:-1,url},{id:7,url:'http://canvas.example.test/a'},{id:7,url:'https://u:p@canvas.example.test/a'},{id:7,url:'https://other.test/a'}])assert.equal(await f.gesture.click(f.info(),tab),null);
 assert.equal(checks,0);assert.equal(f.calls.length,0);
});
test('accessor fields are refused without invoking getters and text metadata is never read',async()=>{
 const f=fixture();let reads=0;const info=f.info();Object.defineProperty(info,'selectionText',{get(){reads++;throw Error('PRIVATE');}});
 assert.deepEqual(await f.gesture.click(info,f.tab()),ack);assert.equal(reads,0);
 const tab=f.tab();Object.defineProperty(tab,'url',{get(){reads++;return url;}});assert.equal(await f.gesture.click(f.info(),tab),null);assert.equal(reads,0);
});
test('gesture tab is copied before grant/UUID callbacks change caller objects',async()=>{
 const f=fixture(),tab=f.tab(),info=f.info();f.options.hasGrant=()=>{tab.id=99;tab.url='https://other.test/';info.pageUrl='https://other.test/';return true;};f.build();
 assert.deepEqual(await f.gesture.click(info,tab),ack);assert.deepEqual(f.calls[0],[{id:7,url},id]);
});
test('exact current grant and canonical UUID required, with recheck after UUID callback',async()=>{
 for(const grant of [false,1,{},null]){const f=fixture();f.grant=grant;assert.equal(await f.gesture.click(f.info(),f.tab()),null);assert.equal(f.calls.length,0);}
 const f=fixture();f.options.newId=()=>{f.grant=false;return id;};f.build();assert.equal(await f.gesture.click(f.info(),f.tab()),null);assert.equal(f.calls.length,0);
});
test('cancel/revoke/close settle hung calls; late result cannot revive state',async()=>{
 for(const method of ['cancel','revoke','close']){
  const f=fixture();let done;f.options.port.capture=()=>new Promise(r=>{done=r;});f.build();const pending=f.gesture.click(f.info(),f.tab());
  f.gesture[method]();assert.equal(await pending,null);done(ack);await Promise.resolve();assert.equal(f.gesture.status().phase,method==='close'?'closed':'idle');
 }
});
test('reentrant grant/cancel and cleanup cannot start replacement captures',async()=>{
 const f=fixture();let inner;f.options.hasGrant=()=>{inner=f.gesture.click(f.info(),f.tab());f.gesture.cancel();return true;};f.build();
 assert.equal(await f.gesture.click(f.info(),f.tab()),null);assert.equal(await inner,null);assert.equal(f.calls.length,0);
 f.options.port.cancel=()=>{inner=f.gesture.click(f.info(),f.tab());};f.gesture.cancel();assert.equal(await inner,null);
});
test('old rejection leaves replacement active; malformed/private receipt stays opaque',async()=>{
 const f=fixture();let fail,finish;f.options.port.capture=()=>new Promise((r,j)=>{finish=r;fail=j;});f.build();const old=f.gesture.click(f.info(),f.tab()),oldFail=fail;
 f.gesture.cancel();assert.equal(await old,null);const next=f.gesture.click(f.info(),f.tab());oldFail(Error('PRIVATE'));await Promise.resolve();assert.equal(f.gesture.status().phase,'active');finish({...ack,text:'PRIVATE'});assert.equal(await next,null);assert.equal(JSON.stringify(f.gesture.status()).includes('PRIVATE'),false);
});

test('recursive cleanup runs once and terminal close is idempotent',()=>{
 const f=fixture();let count=0;f.options.port.cancel=()=>{count++;if(count<20)f.gesture.cancel();};f.build();f.gesture.cancel();assert.equal(count,1);f.gesture.close();f.gesture.close();assert.equal(f.closes,1);
});

test('a terminal request during cancel propagates exactly once after cleanup',()=>{
 const f=fixture();let closes=0;f.options.port.cancel=()=>{f.gesture.close();f.gesture.close();};f.options.port.close=()=>{closes++;f.gesture.close();};f.build();f.gesture.cancel();assert.equal(closes,1);assert.equal(f.gesture.status().phase,'closed');f.gesture.close();assert.equal(closes,1);
});
