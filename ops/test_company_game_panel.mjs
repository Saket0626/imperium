// Exact temporary game panel source in deterministic isolated DOM, no Browser.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(value,message)=>{if(!value)throw Error(message);};
const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
class Element {
  constructor(tag='div'){this.tag=tag;this.children=[];this.hidden=false;this.disabled=false;this.events={};this.attrs={};this._text='';this.value='';this.isConnected=true;}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
  set innerHTML(_){throw Error('unsafe markup');}
  append(...e){this.children.push(...e);}
  replaceChildren(...e){this._text='';this.children=e;}
  setAttribute(k,v){this.attrs[k]=String(v);}
  getClientRects(){return this.hidden?[]:[{}];} closest(){return null;}
  addEventListener(k,fn){this.events[k]=fn;}
  click(){if(!this.disabled)this.events.click?.({preventDefault(){}});}
  submit(){this.events.submit?.({preventDefault(){}});}
}
const scope=4,generation=9;
function fixture(source,{available=true,nonce=null,failSend=false}={}){
  const root=new Element('section'),wire=[],paints=[],timers=new Map();
  const events={},windowEvents={};let next=0,timerId=0,current=available?{scope,generation}:null,sendFails=failSend;
  const document={hidden:false,visibilityState:'visible',createElement:tag=>new Element(tag),addEventListener:(key,fn)=>events[key]=fn};
  const window={addEventListener:(key,fn)=>windowEvents[key]=fn,getComputedStyle:()=>({visibility:'visible'})};
  const setTimeout=fn=>{const id=++timerId;timers.set(id,fn);return id;};
  const clearTimeout=id=>timers.delete(id);
  new Function('window','document','setTimeout','clearTimeout',source)(window,document,setTimeout,clearTimeout);
  const api=window.VanceCompanyWordGamePanel.mount(root,{
    request:value=>{wire.push(value);return !sendFails;},
    binding:()=>current,nonce:nonce||(()=> (++next).toString(16).padStart(24,'0')),
    scheduleDisplay:fn=>paints.push(fn),
  });
  const walk=e=>[e,...e.children.flatMap(walk)],id=name=>walk(root).find(e=>e.id==='studio-word-game-'+name);
  const last=()=>wire.at(-1);
  const reply=(turn,text='Moon. Your turn: N.',serial=1,extra={})=>({
    type:'studio-word-game-reply',scope:turn.scope,generation:turn.generation,panel:turn.panel,
    request:turn.request,game_generation:serial,text,...extra,
  });
  const result=(turn,serial=1,active=true,rounds=0,extra={})=>({
    type:'studio-word-game-result',scope:turn.scope,generation:turn.generation,panel:turn.panel,
    request:turn.request,game_generation:serial,accepted:true,active,rounds,...extra,
  });
  const retire=turn=>({type:'studio-word-game-retired',scope:turn.scope,generation:turn.generation,panel:turn.panel});
  const paint=()=>{while(paints.length)paints.shift()();};
  const start=()=>{id('start').click();return last();};
  const complete=(turn,text='Moon. Your turn: N.',serial=1,active=true,rounds=0)=>{
    api.receive(reply(turn,text,serial));paint();api.receive(result(turn,serial,active,rounds));
  };
  return {root,wire,paints,id,api,last,reply,result,retire,paint,start,complete,walk,state(value){current=value;api.sync();},
    hidden(value){document.hidden=value;document.visibilityState=value?'hidden':'visible';events.visibilitychange();},end(){windowEvents.pagehide();},
    expire(){for(const fn of [...timers.values()])fn();},
    fail(value){sendFails=value;}};
}
export function run(source){
  let f=fixture(source,{available:false});
  check(f.root.hidden&&!f.wire.length,'ordinary unavailable panel visible/dispatched');
  f.state({scope,generation});
  check(!f.root.hidden&&!f.id('start').disabled&&f.id('play').disabled&&f.id('stop').disabled&&f.root.textContent.includes('No saved history'),'initial controls/privacy missing');
  const initial=f.start();
  check(eq(Object.keys(initial).sort(),['command','generation','panel','request','scope','type'])&&initial.type==='studio-word-game-turn'&&initial.command==='Short game'&&initial.scope===scope&&initial.generation===generation&&initial.panel!==initial.request,'closed start frame');
  f.id('start').click();check(f.wire.length===1,'duplicate start dispatched');
  f.api.receive(f.reply(initial,'Old reply',1,{panel:'f'.repeat(24)}));
  f.api.receive(f.reply(initial,'Wrong request',1,{request:'e'.repeat(24)}));
  check(!f.id('reply').textContent&&!f.paints.length,'foreign frame displayed');
  const literal='Moon <img src=x>. Your turn: N.';
  f.api.receive(f.reply(initial,literal));
  check(f.id('reply').textContent===literal&&f.wire.length===1&&f.id('play').disabled,'optimistic completion or literal missing');
  check(!f.walk(f.id('reply')).some(e=>['img','script','a'].includes(e.tag)),'literal became markup');
  f.paint();const ack=f.last();
  check(eq(Object.keys(ack).sort(),['characters','game_generation','generation','panel','request','scope','type'])&&ack.type==='studio-word-game-displayed'&&ack.characters===literal.length&&ack.panel===initial.panel&&ack.request===initial.request,'exact display ACK');
  f.api.receive(f.reply(initial,'Duplicate',1));f.paint();check(f.wire.length===2&&f.id('reply').textContent===literal,'duplicate reply replaced or ACKed');
  f.api.receive(f.result(initial));check(!f.id('play').disabled&&!f.id('stop').disabled&&f.id('status').textContent.includes('Round 0 of 8'),'verified first step missing');
  const before=f.wire.length;f.id('input').value='apple and send';f.id('form').submit();f.id('input').value='naïve';f.id('form').submit();
  check(f.wire.length===before&&f.id('status').textContent.includes('2 to 24'),'invalid/mixed word sent');
  f.id('input').value='nest';f.id('form').submit();const step=f.last();
  check(step.command==='Game word nest'&&step.panel===initial.panel&&step.request!==initial.request&&step.generation===initial.generation&&f.id('input').value===''&&!f.id('reply').textContent,'exact sequential input/clear');
  f.complete(step,'Tiger. Your turn: R.',2,true,1);check(f.id('reply').textContent==='Tiger. Your turn: R.'&&f.id('status').textContent.includes('Round 1 of 8'),'second step missing');
  f.id('stop').click();const stop=f.last();check(stop.command==='Game stop'&&stop.panel===initial.panel,'explicit stop missing');
  f.complete(stop,'Okay, let’s leave it there.'.replace('’',"'"),3,false,0);check(f.id('play').disabled&&f.id('stop').disabled&&!f.id('start').disabled&&f.id('status').textContent==='Game is not running.','stop restarted');

  // Same host scope/generation, new panel after explicit clear. Old panel
  // retirement cannot erase the new game or trigger a stale ACK.
  f.id('close').click();const close=f.last();check(close.type==='studio-word-game-retire'&&close.panel===initial.panel&&!f.id('reply').textContent,'clear retained words');
  const fresh=f.start();check(fresh.panel!==initial.panel,'panel nonce reused');
  f.api.receive(f.retire(initial));f.api.receive(f.reply(initial,'Stale',4));f.complete(fresh,'Moon. Your turn: N.',4,true,0);
  check(!f.id('play').disabled,'stale retirement erased new game');
  f.id('input').value='nest';f.id('form').submit();const pending=f.last();f.api.receive(f.reply(pending,'Tiger.',5));f.hidden(true);f.paint();
  check(f.root.hidden&&!f.id('reply').textContent&&!f.id('input').value&&f.last().type==='studio-word-game-retire'&&f.last().panel===fresh.panel,'hidden retained literal or failed retire');
  f.api.receive(f.result(pending,5,true,1));f.hidden(false);
  check(!f.root.hidden&&f.id('play').disabled&&!f.id('reply').textContent,'hidden state automatically restored');

  f=fixture(source);const a=f.start();f.complete(a);f.id('input').value='nest';f.id('form').submit();const b=f.last();
  f.api.receive(f.reply(b,'Tiger.',2));f.state({scope,generation:generation+1});f.paint();
  check(f.last().type==='studio-word-game-retire'&&f.last().generation===generation&&!f.id('reply').textContent&&f.id('play').disabled,'ordinary generation change retained pending');
  f.api.receive(f.reply(b,'Stale',2));check(!f.id('reply').textContent,'old generation reappeared');
  const c=f.start();f.complete(c,'Moon.',3);f.state(null);
  check(f.root.hidden&&!f.id('reply').textContent&&f.last().type==='studio-word-game-retire','mute/normal/end eligibility retained state');
  f.state({scope:scope+1,generation:generation+1});check(!f.root.hidden&&f.id('play').disabled,'new scope restored old chain');

  f=fixture(source);const t=f.start();f.api.receive(f.reply(t,'Moon.',1));f.expire();f.paint();
  check(!f.id('reply').textContent&&f.last().type==='studio-word-game-retire'&&f.id('play').disabled,'timeout leaked pending or ACKed');
  f.api.receive(f.result(t));check(f.id('play').disabled,'late result reopened timeout');

  for(const bad of [{extra:'unexpected'},{game_generation:0},{game_generation:1.5},{text:'x'.repeat(421)},{text:'bad\ncontrol'}]){
    f=fixture(source);const k=f.start();f.api.receive(f.reply(k,'Moon.',1,bad));f.paint();
    check(!f.id('reply').textContent&&f.last().type==='studio-word-game-retire','malformed reply accepted');
  }
  f=fixture(source);const invisible=f.start();f.api.receive(f.reply(invisible,'Moon.'));f.id('reply').hidden=true;f.paint();check(f.last().type==='studio-word-game-retire'&&!f.id('reply').textContent,'unrendered literal ACKed');
  f=fixture(source);const k=f.start();f.api.receive(f.reply(k,'Moon.'));f.paint();f.api.receive(f.result(k,1,true,8));
  check(!f.id('reply').textContent&&f.id('play').disabled&&f.last().type==='studio-word-game-retire','impossible rounds accepted');

  f=fixture(source,{nonce:()=> 'a'.repeat(24)});f.start();
  check(!f.wire.some(v=>v.type==='studio-word-game-turn'),'duplicate panel/request nonce sent');
  f=fixture(source,{failSend:true});f.start();check(f.id('play').disabled&&!f.id('reply').textContent,'failed send enabled game');
  f=fixture(source);const e=f.start();f.complete(e);f.end();
  check(f.root.hidden&&!f.id('reply').textContent&&f.last().type==='studio-word-game-retire','pagehide failed clear');
  f.state({scope,generation});check(f.root.hidden,'ended panel reopened');
  check(!/localStorage|sessionStorage|WebSocket|fetch\s*\(/.test(source),'standalone panel acquires transport/storage');
  return {closed_wire:true,explicit_opt_in:true,exact_literal_display_ack:true,sequential_generation:true,
    stale_panel_retirement_refused:true,ordinary_mute_hidden_end_retire:true,invalid_input_local:true,
    timeouts_no_replay:true,no_transport_storage:true,evidence:'isolated deterministic DOM/V8; not browser or runtime'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const source=readFileSync(new URL('../prototype/imperium/pilot/voice_lab/company_game_panel.js',import.meta.url),'utf8');
  console.log(JSON.stringify(run(source)));
}
