import test from 'node:test';
import assert from 'node:assert/strict';
import {createSelectionSender} from './selection_sender.mjs';
import {normalizeSelection} from './selected_text.mjs';
import {spawn} from 'node:child_process';
import {endianness} from 'node:os';
import {fileURLToPath} from 'node:url';
const origin = 'https://canvas.example.edu';
const id = n => `00000000-0000-0000-0000-${String(n).padStart(12, '0')}`;
const packet = () => normalizeSelection({text:'Synthetic homework 11\n exact source'},
  {tabId:7, documentId:'doc', url:origin+'/courses/1', receivedAtMs:10});
const hello = () => ({type:'selection-hello',version:1,session:id(1),source_origin:origin,
  lifetime_seconds:300,authority:'preview-only'});
const receipt = n => ({type:'selection-receipt',session:id(1),id:id(n),
  status:'preview-pending',preview_id:id(999),authority:'preview-only'});
function setup(extra={}) {
  const sent=[];
  const sender=createSelectionSender({allowedOrigin:origin,hasGrant:()=>true,
    send:message=>sent.push(message),...extra});
  return {sender,sent};
}
function ready(sender) { assert.equal(sender.start(),true); assert.equal(sender.receive(hello()),true); }

test('closed source handshake, immutable exact packet, preview-only receipt and no source echo in status',()=>{
  const {sender,sent}=setup(); ready(sender);
  assert.deepEqual(sent[0],{type:'selection-hello',version:1});
  assert.equal(sender.offer(id(2),packet()),true);
  assert.equal(Object.isFrozen(sent[1].packet.source),true);
  assert.deepEqual(sent[1],{type:'selection',session:id(1),id:id(2),packet:packet()});
  assert.equal(sender.receive(receipt(2)),true);
  assert.equal(sender.status().receipt.status,'preview-pending');
  assert.equal(JSON.stringify(sender.status()).includes('homework'),false);
});

test('hello schema rejects navigation, mismatched origin, extra fields, wrong types and getters',()=>{
  for(const mutate of [h=>({...h,type:'hello'}),h=>({...h,source_origin:'https://evil.example'}),
    h=>({...h,version:true}),h=>({...h,lifetime_seconds:301}),h=>({...h,token:'secret'}),
    h=>Object.defineProperty(h,'session',{get(){throw Error('private');}})]) {
    const {sender}=setup(); sender.start();
    assert.equal(sender.receive(mutate(hello())),false); assert.equal(sender.status().phase,'stopped');
  }
});

test('only matching pending receipt accepted, never saved/delivered claims',()=>{
  for(const patch of [{id:id(3)},{session:id(4)},{status:'saved'},{preview_id:'bad'},
    {authority:'read-write'},{packet:packet()}]) {
    const {sender}=setup(); ready(sender); sender.offer(id(2),packet());
    assert.equal(sender.receive({...receipt(2),...patch}),false);
    assert.equal(sender.status().phase,'stopped');
  }
});

test('grant loss prevents send and receipt acceptance; throwing callback stays opaque',()=>{
  for(const mode of ['offer','receipt']) {
    let granted=true; const {sender,sent}=setup({hasGrant:()=>{if(!granted)throw Error('PRIVATE');return true;}});
    ready(sender); if(mode==='receipt') sender.offer(id(2),packet()); granted=false;
    assert.equal(mode==='offer'?sender.offer(id(2),packet()):sender.receive(receipt(2)),false);
    assert.equal(sent.length,mode==='offer'?1:2); assert.equal(sender.status().phase,'stopped');
  }
});

test('packet closed canonical validation refuses foreign origin/query/oversize/accessors without invoking getters',()=>{
  let invoked=0;
  for(const mutate of [p=>({...p,extra:1}),p=>({...p,text:'a'.repeat(8193)}),
    p=>({...p,source:{...p.source,url:'https://evil.example/'}}),
    p=>({...p,source:{...p.source,url:origin+'/courses/1?secret=x'}}),
    p=>Object.defineProperty({...p},'text',{get(){invoked++;return 'x';}})]) {
    const {sender,sent}=setup(); ready(sender);
    assert.equal(sender.offer(id(2),mutate(packet())),false); assert.equal(sent.length,1);
  }
  assert.equal(invoked,0);
});

test('one pending operation; duplicate ids and lifetime cap survive reconnect',()=>{
  const {sender,sent}=setup(); ready(sender);
  for(let n=2;n<66;n++) { assert.equal(sender.offer(id(n),packet()),true); assert.equal(sender.offer(id(777),packet()),false); assert.equal(sender.receive(receipt(n)),true); }
  sender.stop(); ready(sender); assert.equal(sender.offer(id(66),packet()),false);
  assert.equal(sender.status().attempts,64); assert.equal(sent.filter(x=>x.type==='selection').length,64);
  const other=setup().sender; ready(other); other.offer(id(2),packet());other.receive(receipt(2));
  other.stop();ready(other);assert.equal(other.offer(id(2),packet()),false);
});

test('synchronous send stop and delayed rejection never revive or retry',async()=>{
  let sender; const sent=[];
  sender=setup({send:m=>{sent.push(m);sender.stop();return Promise.reject(Error('PRIVATE'));}}).sender;
  assert.equal(sender.start(),false); await Promise.resolve();await Promise.resolve();
  assert.equal(sender.status().phase,'stopped'); assert.equal(sent.length,1);
});

test('old rejected send cannot stop a fresh connection or acknowledged next operation',async()=>{
  const rejects=[];const {sender}=setup({send:()=>new Promise((_,reject)=>rejects.push(reject))});
  ready(sender);sender.offer(id(2),packet());sender.receive(receipt(2));
  rejects[0](Error('late hello'));rejects[1](Error('late acknowledged selection'));
  await Promise.resolve();await Promise.resolve();assert.equal(sender.status().phase,'ready');
  sender.stop();ready(sender);assert.equal(sender.status().phase,'ready');
});

test('current async send failure stops without replay and an unsolicited message closes ready state',async()=>{
  let reject;const {sender}=setup({send:()=>new Promise((_,r)=>{reject=r;})});
  sender.start();reject(Error('PRIVATE transport failure'));
  await Promise.resolve();await Promise.resolve();assert.equal(sender.status().phase,'stopped');
  const other=setup().sender;ready(other);
  assert.equal(other.receive(receipt(2)),false);assert.equal(other.status().phase,'stopped');
});

test('copied wire packet cannot be changed through the caller after offer',()=>{
  const {sender,sent}=setup();ready(sender);
  const original=JSON.parse(JSON.stringify(packet()));assert.equal(sender.offer(id(2),original),true);
  original.text='CHANGED';original.source.url='https://evil.example/';
  assert.deepEqual(sent[1].packet,packet());
});

test('reentrant permission callback sees no text and cannot recursively send',()=>{
  let sender, recurse=false; const states=[];
  const made=setup({hasGrant:()=>{
    if(recurse){states.push(sender.status());assert.equal(sender.offer(id(8),packet()),false);}
    return true;
  }});sender=made.sender;ready(sender);recurse=true;
  assert.equal(sender.offer(id(2),packet()),true);
  assert.deepEqual(states,[{phase:'checking'}]);assert.equal(made.sent.length,2);
});

test('reflective reentrant stop cannot resume an old packet or destroy a fresh hello',()=>{
  const {sender,sent}=setup();ready(sender);
  const p=new Proxy(packet(),{ownKeys(target){sender.stop();sender.start();return Reflect.ownKeys(target);}});
  assert.equal(sender.offer(id(2),p),false);
  assert.equal(sender.status().phase,'awaiting-hello');assert.equal(sent.length,2);
});

test('receipt after disconnect refused; no retry and host preview may remain unknown',()=>{
  const {sender,sent}=setup();ready(sender);sender.offer(id(2),packet());sender.stop();
  assert.equal(sender.receive(receipt(2)),false);assert.equal(sent.length,2);
});

test('dependency and canonical fixed origin validation',()=>{
  for(const allowedOrigin of ['http://canvas.example.edu',origin+'/',origin+'?x',null])
    assert.throws(()=>setup({allowedOrigin}),/selection-sender-refused/);
  assert.throws(()=>createSelectionSender({}),/selection-sender-refused/);
});

// Trusted disposable local peer, NOT a registered native host. Actual receiver,
// inbox and SQLite broker; normal EOF must preserve a preview but store nothing.
const fixture = `import sys,tempfile
from imperium.broker import Broker
from imperium.browser_selection_inbox import BrowserSelectionInbox
from imperium.selection_wire import SelectionReceiver,SelectionConnection
from imperium.browser_bridge_wire import serve
with tempfile.TemporaryDirectory(prefix='imperium-sender-') as root:
 broker=Broker(root)
 inbox=BrowserSelectionInbox(broker,'https://canvas.example.edu',lambda origin:True)
 receiver=SelectionReceiver('chrome-extension://'+'a'*32+'/',inbox)
 connection=SelectionConnection(receiver,'chrome-extension://'+'a'*32+'/')
 serve(connection,sys.stdin.buffer,sys.stdout.buffer)
 pending=inbox.pending()
 assert pending['status']=='browser-selection-preview'
 assert pending['packet']['text']=='Synthetic homework 11\\n exact source'
 assert broker.inspect_state()['sources']==[]
 assert broker.effects()==[]
 receiver.close();inbox.close()
`;
for(const python of ['/usr/bin/python3','/usr/local/bin/python3.14']) {
  test(`real native framing/source receiver interop, no persistent admission: ${python}`,{timeout:5000},async()=>{
    const child=spawn(python,['-c',fixture],{cwd:fileURLToPath(new URL('../',import.meta.url)),
      stdio:['pipe','pipe','pipe'],env:{PATH:'/usr/bin:/bin',LANG:'en_US.UTF-8'}});
    let bytes=Buffer.alloc(0),stderr='',waiting=null;
    const done=new Promise((resolve,reject)=>{child.on('error',reject);child.on('close',(code,signal)=>resolve({code,signal}));});
    const sender=createSelectionSender({allowedOrigin:origin,hasGrant:()=>true,send(message){
      const body=Buffer.from(JSON.stringify(message),'utf8'),head=Buffer.alloc(4);
      if(endianness()==='LE')head.writeUInt32LE(body.length);else head.writeUInt32BE(body.length);
      child.stdin.write(Buffer.concat([head,body]));
    }});
    child.stderr.on('data',data=>{stderr+=data.toString();});
    child.stdout.on('data',data=>{
      try {
        bytes=Buffer.concat([bytes,data]);
        while(bytes.length>=4){
          const length=endianness()==='LE'?bytes.readUInt32LE():bytes.readUInt32BE();
          assert.ok(length>0&&length<=16384);
          if(bytes.length<length+4)return;
          const reply=JSON.parse(bytes.subarray(4,length+4));bytes=bytes.subarray(length+4);
          assert.equal(sender.receive(reply),true);
          const next=waiting;waiting=null;next?.resolve(reply);
        }
      }catch(error){waiting?.reject(error);waiting=null;child.kill();}
    });
    const next=()=>new Promise((resolve,reject)=>{waiting={resolve,reject};});
    try {
      let reply=next();assert.equal(sender.start(),true);assert.equal((await reply).type,'selection-hello');
      reply=next();assert.equal(sender.offer(id(2),packet()),true);
      const ack=await reply;assert.equal(ack.status,'preview-pending');assert.equal('packet' in ack,false);
      sender.stop();child.stdin.end();assert.deepEqual(await done,{code:0,signal:null});
      assert.equal(stderr,'');assert.equal(bytes.length,0);
    }finally{child.stdin.destroy();if(child.exitCode===null)child.kill();await done;}
  });
}
