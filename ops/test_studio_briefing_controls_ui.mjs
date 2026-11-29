// Actual Studio presentation and closed transport, isolated from any provider.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(v,m)=>{if(!v)throw Error(m);};
const section=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i);check(i>=0&&j>i,'missing '+a);return s.slice(i,j);};
class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.hidden=false;this.disabled=false;this._text='';}
  set textContent(v){this._text=String(v);this.children=[];} get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
  set innerHTML(_){throw Error('nonliteral content');}
  append(...v){this.children.push(...v);} replaceChildren(...v){this._text='';this.children=v;}
  setAttribute(){} addEventListener(_event,fn){this.onclick=fn;} focus(){}
  querySelectorAll(tag){return this.children.flatMap(e=>[...(e.tag===tag?[e]:[]),...e.querySelectorAll(tag)]);}
  click(){if(!this.disabled)this.onclick?.();}
}
const scope=4,generation=7,schedule_id='a'.repeat(32),digest='b'.repeat(64),stamp='2026-11-28T12:00:00+00:00';
const row={schedule_id,local_time:'09:15',timezone:'America/Chicago',enabled:true,next_at:stamp,due:false};
const page={version:'studio-briefing-stop-v1',scope,generation,as_of:stamp,schedules:[row],setup_pending:false,visible_schedule_limit:8};
const proof={scope,generation,schedule:row,digest,expires_at:1795867320};
function fixture(source){
  const ids={};for(const name of ['control','open','panel','refresh','close','status','list','review','review-exact','confirm','cancel'])ids['studio-briefing-'+name]=new Element();ids['studio-room']=new Element();ids['studio-briefing-panel'].hidden=true;
  const doc={hidden:false,createElement:tag=>new Element(tag)},node=section(source,'  const node =','  function stopMicCheck()'),block=section(source,'  // Explicit saved daily briefing stop.','  function syncControls()');
  const api=new Function('document','ids',`const $=id=>ids[id],text=(id,v)=>$(id).textContent=v,button=(id,fn)=>$(id).onclick=fn;${node}
    let briefingAvailable=true,ready=true,ended=false,muted=false,latestScope=4,briefingSelection=null,briefingTimer=null,savedBriefingPanel=null,scope=4,generation=7,idle=true,nonce=0,timer=null;
    const requests=[],connectionNonce=()=>String(++nonce).padStart(24,'0'),briefingRequest=v=>{requests.push(v);return true;},briefingBinding=()=>idle?{scope,generation}:null,setTimeout=fn=>{timer=fn;return 1;},clearTimeout=()=>{timer=null;};
    ${block} syncBriefingControls();return {requests,readBriefing,briefingProjection,expire(){timer?.();},state(v){if(Object.hasOwn(v,'available'))briefingAvailable=v.available;if(Object.hasOwn(v,'generation'))generation=v.generation;if(Object.hasOwn(v,'scope')){scope=v.scope;latestScope=v.scope;}if(Object.hasOwn(v,'muted'))muted=v.muted;if(Object.hasOwn(v,'idle'))idle=v.idle;if(Object.hasOwn(v,'ended'))ended=v.ended;syncBriefingControls();}};`)(doc,ids);
  return {api,element:name=>ids['studio-briefing-'+name]};
}
function wireFixture(voice){
  const wire=[];let request,binding;const window={VanceStudio:{setBriefingControls:(r,b)=>{request=r;binding=b;}}};
  const api=new Function('window','wire',`let studioBriefingAvailable=true,studioOwnerOffline=false,studioCompanyActive=false,connected=true,closed=false,companyMuted=false,browserMute=false,priorityPending=null,pending=false,stream=null,micStarting=false,transcribing=false,finishing=false,awaitingTranscript=null,transcriptReview=null,companyScope=4,generation=7;const WebSocket={OPEN:1},ws={readyState:1},replyIsPlaying=()=>false,send=v=>wire.push(v);
    ${section(voice,'function briefingBinding()','window.VanceStudio?.setMediaIdle')}return {state(v){if(Object.hasOwn(v,'available'))studioBriefingAvailable=v.available;if(Object.hasOwn(v,'offline'))studioOwnerOffline=v.offline;if(Object.hasOwn(v,'private'))studioCompanyActive=v.private;if(Object.hasOwn(v,'pending'))pending=v.pending;if(Object.hasOwn(v,'muted'))companyMuted=v.muted;if(Object.hasOwn(v,'closed'))closed=v.closed;}};`)(window,wire);
  return {request,binding,wire,api};
}
export function run(source,voice){
  const {api,element:e}=fixture(source),last=()=>api.requests.at(-1),click=name=>e(name).click(),frame=(request,kind,fields)=>api.readBriefing({...request,type:'studio-briefing-'+kind,...fields}),select=()=>e('list').querySelectorAll('button')[0].click();
  check(e('panel').hidden&&!api.requests.length&&e('confirm').disabled,'auto read or stop');
  check(api.briefingProjection(page,{scope,generation})===page,'valid page rejected');
  for(const bad of [{...page,scope:9},{...page,schedules:[row,row]},{...page,schedules:[{...row,timezone:'<script>'}]},{...page,schedules:[{...row,local_time:'92:00'}]},{...page,schedules:[{...row,enabled:false}]},{...page,schedules:[{...row,body:'private'}]}])check(api.briefingProjection(bad,{scope,generation})===null,'bad page admitted');
  click('open');const first=last();check(first.operation==='list'&&!e('panel').hidden,'missing explicit read');frame({...first,request:'f'.repeat(24)},'list',{page});check(!e('list').children.length,'wrong response shown');frame(first,'list',{page});
  check(e('list').textContent.includes('09:15')&&e('list').textContent.includes('…aaaaaa')&&!e('list').textContent.includes(schedule_id),'schedule not literal/masked');
  select();const preview=last();check(preview.operation==='preview'&&preview.schedule_id===schedule_id&&e('confirm').disabled,'unconfirmed stop available');frame(preview,'preview',{schedule_id,proof});check(!e('confirm').disabled,'exact stop unavailable');
  click('cancel');check(last().operation==='cancel'&&e('review').hidden&&e('confirm').disabled,'keep did not retire preview');
  select();const stale=last();frame(stale,'preview',{schedule_id,proof:{...proof,schedule:{...row,next_at:'2026-11-29T12:00:00+00:00'}}});check(last().operation==='cancel'&&e('confirm').disabled,'material change admitted');
  select();const fresh=last();frame(fresh,'preview',{schedule_id,proof});click('confirm');const stop=last();check(stop.operation==='confirm'&&stop.schedule_id===schedule_id&&stop.digest===digest&&stop.preview_request===fresh.request&&stop.request!==fresh.request,'confirmation not bound');click('confirm');check(last()===stop,'duplicate confirmation');
  frame(stop,'result',{schedule_id,status:'stopped',page:{...page,schedules:[{...row,enabled:false,next_at:null}]}});check(e('status').textContent.includes('not retracted')&&e('list').textContent.includes('Off')&&!e('list').querySelectorAll('button').length,'stopped receipt inaccurate');
  click('refresh');const again=last();frame(again,'list',{page});select();const re=last();frame(re,'preview',{schedule_id,proof});api.state({generation:8});check(e('panel').hidden&&last().operation==='cancel'&&e('confirm').disabled&&!e('list').children.length,'generation retained private preview');
  api.state({available:false});check(e('control').hidden,'scope availability leaked');api.state({available:true,muted:true});check(e('control').hidden,'mute availability leaked');api.state({muted:false,ended:true});check(e('control').hidden,'ended availability leaked');
  const w=wireFixture(voice),request='1'.repeat(24),preview_request='2'.repeat(24),base={scope,generation,request};check(w.request({...base,operation:'list'}),'valid read rejected');check(w.request({...base,operation:'preview',schedule_id}),'valid review rejected');check(w.request({...base,operation:'confirm',schedule_id,digest,preview_request}),'valid confirmation rejected');
  check(JSON.stringify(w.wire[2])===JSON.stringify({type:'studio-briefing-confirm',request,scope,generation,schedule_id,digest,preview_request}),'wire shape changed');
  for(const bad of [{...base,scope:5},{...base,generation:8},{...base,request:'bad'}])check(!w.request({...bad,operation:'list'}),'bad wire admitted');check(!w.request({...base,operation:'confirm',schedule_id,digest,preview_request:request}),'same nonce allowed');
  for(const state of [{available:false},{offline:true},{private:true},{pending:true},{muted:true},{closed:true}]){const f=wireFixture(voice);f.api.state(state);check(f.binding()===null&&!f.request({...base,operation:'list'}),'blocked wire admitted');}
  check(w.request({operation:'cancel'})&&Object.keys(w.wire.at(-1)).length===1,'ephemeral cancel wire changed');
  return {explicit_read:true,exact_preview:true,second_confirm:true,keep_no_stop:true,stale_refused:true,private_mute_end:true,closed_wire:true,evidence:'production JS deterministic DOM/wire, not browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'),readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8'))));
