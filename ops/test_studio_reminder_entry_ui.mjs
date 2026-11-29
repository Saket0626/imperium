// Actual reminder form controller plus exact transport in deterministic DOM.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(v,m)=>{if(!v)throw Error(m);};
const section=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i);check(i>=0&&j>i,'missing source '+a);return s.slice(i,j);};
class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.parent=null;this.attributes={};this.events={};this.hidden=false;this.disabled=false;this._text='';this.value='';this.root=false;}
  set textContent(v){this._text=String(v);this.replaceChildren();}get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
  set innerHTML(_){throw Error('unsafe markup');}append(...items){for(const e of items){e.parent=this;this.children.push(e);}}
  replaceChildren(...items){for(const e of this.children)e.parent=null;this.children=[];if(items.length)this._text='';this.append(...items);}
  get isConnected(){return this.root||!!this.parent?.isConnected;}closest(){for(let p=this;p;p=p.parent)if(p.hidden||p.attributes['aria-hidden']==='true')return p;return null;}
  setAttribute(k,v){this.attributes[k]=String(v);}addEventListener(k,fn){this.events[k]=fn;}focus(){}click(){if(!this.disabled)this.onclick?.();}fire(k){this.events[k]?.({});}
}
const walk=e=>[e,...e.children.flatMap(walk)],find=(e,label)=>walk(e).find(x=>x.tag==='button'&&x.textContent===label);
const scope=4,generation=7,zone='America/Chicago',day='2026-11-01',clock='01:30',literal='Fixture <img src=x> "literal"\nPath C:\\notes — ñ.';
const first={choice:'first',instant:'2026-11-01T01:30:00-05:00',utc:'2026-11-01T06:30:00+00:00',available:true};
const second={choice:'second',instant:'2026-11-01T01:30:00-06:00',utc:'2026-11-01T07:30:00+00:00',available:true};
const base={version:'studio-reminder-time-v1',timezone:zone,date:day,time:clock,choices:[first,second]},ambiguous={...base,status:'ambiguous',selected:null};
const command=`Create local reminder at ${second.instant} in ${zone} with exact text ${JSON.stringify(literal)}`;

function fixture(source){
  const root=new Element('section');root.root=true;root.hidden=true;const document={hidden:false,visibilityState:'visible',createElement:tag=>new Element(tag)};const window={};new Function('window',source)(window);
  let current=true,allowSubmit=true,counter=0,timerCount=0;const requests=[],submits=[],states=[],timers=new Map();
  const panel=window.VanceReminderEntryPanel.create({document,root,current:s=>current&&s.scope===scope&&s.generation===generation&&s.zone===zone,nonce:()=>String(++counter).padStart(24,'0'),checkTime:v=>{requests.push(v);return true;},submit:v=>{if(!allowSubmit)return false;submits.push(v);return true;},onState:v=>states.push(v),setTimer:fn=>{timers.set(++timerCount,fn);return timerCount;},clearTimer:id=>timers.delete(id)});
  const begin=(date=day,time=clock,text=literal)=>{check(panel.open(zone,{scope,generation}),'form not opened');const inputs=walk(root).filter(x=>x.tag==='input'),area=walk(root).find(x=>x.tag==='textarea');check(inputs.length===2&&area,'form fields missing');inputs[0].value=date;inputs[1].value=time;area.value=text;find(root,'Check time').click();return {date:inputs[0],clock:inputs[1],text:area};};
  const show=(view,request=requests.at(-1))=>panel.receive({type:'studio-reminder-time-check',request:request.request,scope,generation,view});
  const choose=()=>{show(ambiguous);find(root,'Second occurrence · UTC-06:00 · 07:30 UTC').click();show({...base,status:'ready',selected:second});};
  return {root,panel,document,requests,submits,states,begin,show,choose,setCurrent:v=>current=v,setSubmit:v=>allowSubmit=v,expire(){[...timers.values()].at(-1)?.();}};
}

function wireFixture(voice){
  const block=section(voice,'function reminderEntryBinding()','window.VanceStudio?.setMemory'),wire=[],turns=[];let request,binding,submit;const window={VanceStudio:{setReminderEntry:(r,b,s)=>{request=r;binding=b;submit=s;}}};
  const api=new Function('window','wire','turns',`const document={hidden:false};let studioReminderAvailable=true,studioLocalReview=true,studioCompanyActive=false,connected=true,closed=false,companyMuted=false,browserMute=false,priorityPending=null,pending=false,stream=null,micStarting=false,transcribing=false,finishing=false,awaitingTranscript=null,transcriptReview=null,companyScope=4,generation=7,playing=false;const WebSocket={OPEN:1},ws={readyState:1};const replyIsPlaying=()=>playing,send=value=>wire.push(value),crewContactCurrent=()=>true,composer={value:''},sender={disabled:false},el=id=>id==='text'?composer:sender,submitText=text=>turns.push(text);${block}
  return {state(v){if(Object.hasOwn(v,'hidden'))document.hidden=v.hidden;if(Object.hasOwn(v,'review'))studioLocalReview=v.review;if(Object.hasOwn(v,'private'))studioCompanyActive=v.private;if(Object.hasOwn(v,'pending'))pending=v.pending;if(Object.hasOwn(v,'muted'))companyMuted=v.muted;if(Object.hasOwn(v,'closed'))closed=v.closed;if(Object.hasOwn(v,'composer'))composer.value=v.composer;}};`)(window,wire,turns);return {request,binding,submit,api,wire,turns};
}

export function run(source,studio,voice,html,css){
  const cases=[],f=fixture(source);check(!f.requests.length&&!f.submits.length&&f.root.hidden,'form auto-operated');const fields=f.begin(),r=f.requests.at(-1);
  check(Object.keys(r).sort().join(',')==='choice,clock,date,generation,request,scope'&&r.choice===null&&!f.submits.length,'time check sent literal or auto-submitted');
  f.panel.receive({type:'studio-reminder-time-check',request:'0'.repeat(24),scope,generation,view:ambiguous});check(!find(f.root,'Request exact review')&&!find(f.root,'Second occurrence · UTC-06:00 · 07:30 UTC'),'wrong nonce accepted');
  f.show(ambiguous);check(f.root.textContent.includes('occurs twice')&&find(f.root,'First occurrence · UTC-05:00 · 06:30 UTC')&&find(f.root,'Second occurrence · UTC-06:00 · 07:30 UTC')&&!find(f.root,'Request exact review'),'ambiguous time guessed');
  find(f.root,'Second occurrence · UTC-06:00 · 07:30 UTC').click();check(f.requests.at(-1).choice==='second'&&!f.submits.length,'fold selection not explicit');
  f.show({...base,status:'ready',selected:second});check(f.root.textContent.includes(literal)&&f.root.textContent.includes('UTC-06:00')&&f.root.textContent.includes(second.utc)&&f.root.textContent.includes('real local chat turn')&&f.root.textContent.includes('must still approve')&&!walk(f.root).some(x=>['img','script','a'].includes(x.tag)),'exact preview or review distinction missing');
  const submit=find(f.root,'Request exact review');submit.click();submit.click();check(f.submits.length===1&&f.submits[0]===command&&f.root.hidden&&fields.text.value===''&&f.states.at(-1)===false,'exact owner request or one-use clearing failed');cases.push('explicit-second-fold-exact-turn');
  const gap=fixture(source);gap.begin('2027-03-14','02:30');gap.show({...base,date:'2027-03-14',time:'02:30',status:'nonexistent',choices:[],selected:null});check(gap.root.textContent.includes('does not exist')&&!find(gap.root,'Request exact review')&&!gap.submits.length,'nonexistent time created request');cases.push('nonexistent-clarification');
  const corrupt=fixture(source);corrupt.begin();corrupt.show({...base,status:'ready',choices:[{...first,choice:'only',utc:'2026-11-01T07:30:00+00:00'}],selected:{...first,choice:'only',utc:'2026-11-01T07:30:00+00:00'}});check(!find(corrupt.root,'Request exact review')&&!corrupt.submits.length,'wrong UTC offset admitted');cases.push('malformed-time-refused');
  const changed=fixture(source),input=changed.begin(),old=changed.requests.at(-1);input.text.value='Changed literal';input.text.fire('input');changed.show(ambiguous,old);check(!find(changed.root,'Request exact review')&&!find(changed.root,'Second occurrence · UTC-06:00 · 07:30 UTC'),'stale preview after edit');cases.push('changed-input-retirement');
  const blocked=fixture(source);blocked.begin();blocked.choose();blocked.setSubmit(false);find(blocked.root,'Request exact review').click();check(!blocked.submits.length&&!blocked.root.hidden&&blocked.root.textContent.includes('not submitted'),'blocked composer lost or sent request');cases.push('nonempty-composer-blocked');
  for(const mode of ['hidden','scope','timeout']){const g=fixture(source);const fields=g.begin();const req=g.requests.at(-1);if(mode==='hidden'){g.document.hidden=true;g.panel.sync();}else if(mode==='scope'){g.setCurrent(false);g.panel.sync();}else g.expire();g.show(ambiguous,req);check(!g.submits.length&&!find(g.root,'Request exact review')&&!find(g.root,'Second occurrence · UTC-06:00 · 07:30 UTC'),'late frame after '+mode);if(mode!=='timeout')check(g.root.hidden&&fields.text.value==='','hidden scope retained literal');cases.push('late-'+mode);}
  const w=wireFixture(voice),good={scope,generation,request:'1'.repeat(24),date:day,clock,choice:null};check(w.request(good)&&JSON.stringify(w.wire[0])===JSON.stringify({type:'studio-reminder-time-check',request:good.request,scope,generation,date:day,clock,choice:null}),'closed time-check transport missing');
  for(const bad of [{...good,scope:9},{...good,generation:9},{...good,clock:'24:00'},{...good,choice:'third'},{...good,request:'x'}])check(!w.request(bad),'invalid wire admitted');
  w.api.state({composer:'Unsent draft'});check(!w.submit(command)&&!w.turns.length,'ordinary composer overwritten');w.api.state({composer:''});check(w.submit(command)&&w.turns[0]===command&&w.wire.length===1,'actual owner text route not used');
  for(const state of [{hidden:true},{review:false},{private:true},{pending:true},{muted:true},{closed:true}]){const g=wireFixture(voice);g.api.state(state);check(!g.request(good)&&!g.submit(command)&&!g.turns.length,'blocked scope sent');}
  const lifecycle=studio.split(/\r?\n/).find(line=>line.includes("document.addEventListener('visibilitychange'")&&line.includes('clearReminderEntry()'))||'';
  const boundary=lifecycle.indexOf('}syncReminderEntry();'),hide=lifecycle.slice(0,boundary),show=lifecycle.slice(boundary);
  check(studio.includes('reminderEntryPanel?.receive(value)')&&boundary>0&&hide.includes('if(document.hidden)')&&['clearReminderEntry()','conversationActivityPanel?.clear()','recentDialoguePanel?.clear()','clearNwsPublicForecast()','clearTasksCreateEntry()','clearTasksCreateRecovery()','clearCalendarEntry()','clearCalendarOutcomeCheck()'].every(x=>hide.includes(x))&&['syncReminderEntry()','conversationActivityPanel?.sync()','recentDialoguePanel?.sync()','syncNwsPublicForecast()','syncTasksCreateEntry()','syncCalendarEntry()'].every(x=>show.includes(x))&&voice.includes('window.VanceStudio?.clearReminderEntry?.()')&&html.includes('src="/reminder-entry-panel.js"')&&css.includes('.reminder-entry-text { white-space:pre-wrap;'),'actual lifecycle/script/literal CSS missing');cases.push('exact-wire-and-actual-text-turn');
  return {cases,exact_source:true,evidence:'deterministic DOM/wire; not actual browser, model or schedule'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');console.log(JSON.stringify(run(source('reminder-entry-panel.js'),source('studio.js'),source('voice.js'),source('index.html'),source('studio.css')),null,2));}
