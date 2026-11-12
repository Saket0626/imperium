import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {createSelectionCapture,readSelectedText} from './selection_capture.mjs';

const URL='https://canvas.example.test/courses/12?token=PRIVATE#secret';
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return{promise,resolve,reject};};
function fixture() {
  const calls=[];
  const state={grant:true,url:URL};
  const chrome={tabs:{query:async options=>{calls.push(['query',options]);return[{id:7,url:URL}];},
    get:async id=>{calls.push(['get',id]);return{id,url:state.url};}},
    scripting:{executeScript:async options=>{calls.push(['execute',options]);return[{frameId:0,documentId:'document-1',result:{text:'Professor: Synthetic\ncontact@example.test',href:URL}}];}}};
  const capture=createSelectionCapture({chrome,allowedOrigin:'https://canvas.example.test',hasGrant:()=>state.grant,clock:()=>123456});
  return{calls,state,chrome,capture};
}

test('construction/capture make no calls without explicit invocation and grant',async()=>{
  const f=fixture();assert.equal(f.calls.length,0);f.state.grant=false;
  await assert.rejects(f.capture.capture(),{message:'selection-capture-refused'});
  assert.equal(f.calls.length,0);assert.equal(f.capture.status().busy,false);
});
test('one main-frame isolated selection, sanitized metadata, no admission authority',async()=>{
  const f=fixture(),packet=await f.capture.capture();
  assert.equal(packet.text,'Professor: Synthetic\ncontact@example.test');
  assert.equal(packet.source.url,'https://canvas.example.test/courses/12');
  assert.equal(packet.source.document_id,'document-1');assert.equal(packet.source.received_at_ms,123456);
  assert.equal(packet.authority,'read-only-source');assert.equal(packet.page,'unverified');
  assert.deepEqual(f.calls.map(x=>x[0]),['query','execute','get']);
  assert.deepEqual(f.calls[1][1].target,{tabId:7,frameIds:[0]});
  assert.equal(f.calls[1][1].world,'ISOLATED');assert.equal(f.calls[1][1].func,readSelectedText);
  assert.equal(JSON.stringify(packet).includes('PRIVATE'),false);
});
test('cancel while query pending prevents injection',async()=>{
  const f=fixture(),held=deferred();f.chrome.tabs.query=()=>held.promise;
  const pending=f.capture.capture();f.capture.cancel();held.resolve([{id:7,url:URL}]);
  assert.equal(await pending,null);assert.equal(f.calls.length,0);
});
test('revoke during injection discards success and error without diagnostics',async()=>{
  for(const error of [false,true]){
    const f=fixture(),held=deferred();f.chrome.scripting.executeScript=()=>held.promise;
    const pending=f.capture.capture();await Promise.resolve();f.state.grant=false;
    if(error)held.reject(new Error('PRIVATE_PROVIDER_CANARY'));else held.resolve([{frameId:0,documentId:'d',result:{text:'secret',href:URL}}]);
    assert.equal(await pending,null);assert.equal(f.calls.some(x=>x[0]==='get'),false);
  }
});
test('old cancellation cannot clear newer in-flight state',async()=>{
  const f=fixture(),first=deferred(),second=deferred();let count=0;
  f.chrome.tabs.query=()=>++count===1?first.promise:second.promise;
  const old=f.capture.capture();f.capture.cancel();const fresh=f.capture.capture();
  first.resolve([{id:7,url:URL}]);assert.equal(await old,null);assert.equal(f.capture.status().busy,true);
  second.resolve([{id:7,url:URL}]);assert.ok(await fresh);assert.equal(f.capture.status().busy,false);
});
test('wrong origin, document/frame confusion and navigation refuse',async()=>{
  for(const mutate of [
    f=>f.chrome.tabs.query=async()=>[{id:7,url:'https://other.example.test/'}],
    f=>f.chrome.scripting.executeScript=async()=>[{frameId:1,documentId:'d',result:{text:'x',href:URL}}],
    f=>f.chrome.scripting.executeScript=async()=>[{frameId:0,documentId:'d',result:{text:'x',href:'https://other.example.test/'}}],
    f=>f.chrome.scripting.executeScript=async()=>[],
    f=>f.state.url='https://canvas.example.test/different'
  ]){
    const f=fixture();mutate(f);await assert.rejects(f.capture.capture(),{message:'selection-capture-refused'});
    assert.equal(f.capture.status().busy,false);
  }
});
test('reentrant grant/clock cancellation never publishes or proceeds',async()=>{
  let controller,calls=0;
  controller=createSelectionCapture({chrome:{tabs:{query:()=>{calls++;},get(){}},scripting:{executeScript(){}}},
    allowedOrigin:'https://canvas.example.test',hasGrant:()=>{controller.cancel();return true;},clock:()=>0});
  assert.equal(await controller.capture(),null);assert.equal(calls,0);
  const f=fixture();let reader;
  reader=createSelectionCapture({chrome:f.chrome,allowedOrigin:'https://canvas.example.test',hasGrant:()=>true,
    clock:()=>{reader.close();return 0;}});
  assert.equal(await reader.capture(),null);
});
test('provider errors sanitized, concurrent/closed captures refused',async()=>{
  const f=fixture();f.chrome.tabs.query=async()=>{throw new Error('PRIVATE_URL_CANARY');};
  await assert.rejects(f.capture.capture(),e=>e.message==='selection-capture-refused'&&e.cause===undefined);
  const second=fixture(),held=deferred();second.chrome.tabs.query=()=>held.promise;
  const pending=second.capture.capture();await assert.rejects(second.capture.capture(),{message:'selection-capture-refused'});
  second.capture.close();held.resolve([]);assert.equal(await pending,null);
  await assert.rejects(second.capture.capture(),{message:'selection-capture-refused'});
});
test('serialized DOM function reads only selection and refuses direct editable context',()=>{
  let bodyReads=0;
  const element={closest:()=>null};
  const range={commonAncestorContainer:{querySelectorAll:()=>[]},intersectsNode:()=>false};
  const selection={rangeCount:1,isCollapsed:false,anchorNode:{parentElement:element},focusNode:{parentElement:element},getRangeAt:()=>range,toString:()=> 'Selected synthetic text'};
  const document={activeElement:element,get body(){bodyReads++;throw Error('forbidden');}};
  const context={window:{getSelection:()=>selection,location:{href:URL}},document,TextEncoder};
  assert.equal(vm.runInNewContext('('+readSelectedText.toString()+')()',context).text,'Selected synthetic text');
  assert.equal(bodyReads,0);element.closest=()=>({});
  assert.equal(vm.runInNewContext('('+readSelectedText.toString()+')()',context),null);
  element.closest=()=>null;selection.toString=()=> '\ud800';
  assert.equal(vm.runInNewContext('('+readSelectedText.toString()+')()',context),null);
  selection.toString=()=>{throw Error('must not read text before rejecting editable intersection');};
  range.commonAncestorContainer.querySelectorAll=()=>[{}];range.intersectsNode=()=>true;
  assert.equal(vm.runInNewContext('('+readSelectedText.toString()+')()',context),null);
});
