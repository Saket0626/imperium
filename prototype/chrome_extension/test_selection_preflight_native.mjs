// Actual trusted Python framing + Scoped inbox/Broker, fake Chrome only.
// Not a registered host, not OS/browser permission or identity evidence.
import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn,execFileSync} from 'node:child_process';
import {endianness} from 'node:os';
import {fileURLToPath} from 'node:url';
import {createSelectionPort} from './selection_port.mjs';
const origin='https://canvas.example.test',url=origin+'/course',id='00000000-0000-4000-8000-000000000002';
const code=`import sys,tempfile
from imperium.broker import Broker
from imperium.scoped_browser_selection import ScopedBrowserSelection
from imperium.selection_wire import SelectionReceiver,SelectionConnection
from imperium.browser_bridge_wire import serve
from imperium.runtime import RuntimeFault
mode=sys.argv[1]
with tempfile.TemporaryDirectory(prefix='imperium-preflight-') as root:
 broker=Broker(root)
 inbox=ScopedBrowserSelection(broker,'https://canvas.example.test')
 if mode!='disabled':inbox.issue(True,True)
 receiver=SelectionReceiver('chrome-extension://'+'a'*32+'/',inbox)
 connection=SelectionConnection(receiver,'chrome-extension://'+'a'*32+'/')
 class Hook:
  def handle(self,message):
   response=connection.handle(message)
   if mode=='revoke' and message['type']=='selection-hello':inbox.revoke()
   return response
  def close(self):connection.close()
 try:serve(Hook(),sys.stdin.buffer,sys.stdout.buffer)
 except RuntimeFault:pass
 assert broker.inspect_state()['sources']==[]
 assert broker.effects()==[]
 if mode=='enabled':
  preview=inbox.pending()
  assert preview['status']=='browser-selection-preview'
  assert preview['packet']['text']=='SYNTHETIC selected text'
 else:assert inbox.pending()['status']=='browser-selection-unavailable'
 receiver.close();inbox.close()
`;
function event(){const fs=new Set();return{addListener:f=>fs.add(f),removeListener:f=>fs.delete(f),fire(...args){for(const f of [...fs])f(...args);}};}
for(const python of ['/usr/bin/python3','/usr/local/bin/python3.14'])for(const mode of ['disabled','enabled','revoke']){
 test(`source preflight / ${mode} / ${python}`,{timeout:5000},async t=>{
  t.diagnostic(execFileSync(python,['--version'],{encoding:'utf8'}).trim());
  const child=spawn(python,['-c',code,mode],{cwd:fileURLToPath(new URL('../',import.meta.url)),stdio:['pipe','pipe','pipe'],env:{PATH:'/usr/bin:/bin',LANG:'en_US.UTF-8'}});
  const done=new Promise((resolve,reject)=>{child.on('error',reject);child.on('close',(code,signal)=>resolve({code,signal}));});
  let bytes=Buffer.alloc(0),stderr='',reads=0,gets=0,port=null,streamError=null;const sent=[];
  child.stderr.on('data',data=>{stderr+=data.toString();});child.stdin.on('error',error=>{streamError=error.code;});
  child.stdout.on('data',data=>{
   try{
    bytes=Buffer.concat([bytes,data]);assert.ok(bytes.length<=32768);
    while(bytes.length>=4){const length=endianness()==='LE'?bytes.readUInt32LE():bytes.readUInt32BE();assert.ok(length>0&&length<=16384);if(bytes.length<4+length)return;
     const reply=JSON.parse(bytes.subarray(4,4+length));bytes=bytes.subarray(4+length);assert.equal('packet' in reply,false);port.onMessage.fire(reply);}
   }catch(error){streamError=String(error);child.kill();}
  });
  child.on('close',()=>port?.onDisconnect.fire());
  const chrome={runtime:{get lastError(){return undefined;},connectNative(){
   port={onMessage:event(),onDisconnect:event(),postMessage(message){sent.push(message.type);const body=Buffer.from(JSON.stringify(message),'utf8'),head=Buffer.alloc(4);if(endianness()==='LE')head.writeUInt32LE(body.length);else head.writeUInt32BE(body.length);child.stdin.write(Buffer.concat([head,body]));},disconnect(){child.stdin.end();}};return port;
  }},tabs:{query(){throw Error('no query');},get:async n=>{gets++;return{id:n,url};}},scripting:{executeScript:async()=>{reads++;return[{frameId:0,documentId:'synthetic',result:{text:'SYNTHETIC selected text',href:url}}];}}};
  const adapter=createSelectionPort({chrome,allowedOrigin:origin,hasGrant:()=>true,clock:()=>Math.floor(performance.now()),setTimer:setTimeout,clearTimer:clearTimeout});
  try{
   const receipt=await adapter.capture({id:7,url},id);
   assert.equal(receipt?.status??null,mode==='enabled'?'preview-pending':null);
   assert.equal(reads,mode==='disabled'?0:1);assert.equal(gets,reads);
   assert.deepEqual(sent,mode==='disabled'?['selection-hello']:['selection-hello','selection']);
   assert.deepEqual(await done,{code:0,signal:null});assert.equal(stderr,'');assert.equal(bytes.length,0);assert.equal(streamError,null);
  }finally{adapter.close();child.stdin.destroy();if(child.exitCode===null)child.kill();await done;}
 });
}
