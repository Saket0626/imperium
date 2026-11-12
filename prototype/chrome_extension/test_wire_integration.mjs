// Real local IPC/native framing, simulated Chrome only. No extension installed.
import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {endianness} from 'node:os';
import {fileURLToPath} from 'node:url';
import {createController} from './controller.mjs';

for (const python of ['/usr/bin/python3','/usr/local/bin/python3.14']) {
 test(`controller interoperates with Python native wrapper ${python}`, {timeout:5000}, async()=>{
  const child=spawn(python,['-m','tests.browser_bridge_wire_fixture'],{
   cwd:fileURLToPath(new URL('../',import.meta.url)),stdio:['pipe','pipe','pipe'],
   env:{PATH:'/usr/bin:/bin',LANG:'en_US.UTF-8'},
  });
  let bytes=Buffer.alloc(0),stderr='',tabCalls=0;
  const replies=[];let notify=null;
  const done=new Promise((resolve,reject)=>{child.on('error',reject);child.on('close',(code,signal)=>resolve({code,signal}));});
  child.stderr.on('data',data=>{stderr+=data.toString();});
  const controller=createController({
   send(message){
    const body=Buffer.from(JSON.stringify(message),'utf8'),head=Buffer.alloc(4);
    if(endianness()==='LE')head.writeUInt32LE(body.length);else head.writeUInt32BE(body.length);
    child.stdin.write(Buffer.concat([head,body]));
   },
   createTab(args){tabCalls++;assert.deepEqual(args,{url:'https://www.doordash.com/',active:true});return {id:42};},
  });
  child.stdout.on('data',data=>{
   bytes=Buffer.concat([bytes,data]);
   while(bytes.length>=4){
    const size=endianness()==='LE'?bytes.readUInt32LE():bytes.readUInt32BE();
    if(size===0||size>16384){notify?.reject(new Error('invalid frame'));return;}
    if(bytes.length<size+4)return;
    const message=JSON.parse(bytes.subarray(4,4+size).toString('utf8'));bytes=bytes.subarray(4+size);
    replies.push(message);controller.receive(message);
    if(notify&&message.type===notify.type){const value=notify;notify=null;value.resolve(message);}
   }
  });
  const waitFor=type=>new Promise((resolve,reject)=>{notify={type,resolve,reject};});
  try{
   const hello=waitFor('hello');controller.start();await hello;
   assert.equal(controller.status().state,'ready');
   const receipt=waitFor('receipt');controller.poll();await receipt;
   const status=controller.status();
   assert.equal(tabCalls,1);assert.equal(status.state,'ready');
   assert.equal(status.operations[0].receipt,'extension-reported-opened');
   assert.equal(status.operations[0].page,'not-observed');
   const idle=waitFor('idle');controller.poll();await idle;
   assert.equal(tabCalls,1);
   controller.stop();child.stdin.end();
   assert.deepEqual(await done,{code:0,signal:null});
   assert.equal(stderr,'');assert.equal(bytes.length,0);
   assert.deepEqual(replies.map(m=>m.type),['hello','navigate','receipt','idle']);
  }finally{
   child.stdin.destroy();if(child.exitCode===null)child.kill();await done;
  }
 });
}
