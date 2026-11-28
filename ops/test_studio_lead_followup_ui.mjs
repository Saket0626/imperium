// Isolated actual source lead-follow-up controller in deterministic DOM/wire.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(v,m)=>{if(!v)throw Error(m);};
const section=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i);check(i>=0&&j>i,'missing source '+a);return s.slice(i,j);};
class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.parent=null;this.attributes={};this.events={};this.hidden=false;this._text='';this.value='';this.root=false;}
  set textContent(v){this._text=String(v);this.replaceChildren();}get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
  set innerHTML(_){throw Error('unsafe markup');}
  append(...items){for(const e of items){e.parent=this;this.children.push(e);}}
  replaceChildren(...items){for(const e of this.children)e.parent=null;this.children=[];if(items.length)this._text='';this.append(...items);}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this);this.parent=null;}
  get isConnected(){return this.root||!!this.parent?.isConnected;}
  closest(){for(let p=this;p;p=p.parent)if(p.hidden||p.attributes['aria-hidden']==='true')return p;return null;}
  setAttribute(k,v){this.attributes[k]=String(v);}addEventListener(k,fn){this.events[k]=fn;}focus(){}click(){this.onclick?.();}
  fire(k){let prevented=false;this.events[k]?.({preventDefault(){prevented=true;}});return prevented;}
}
const walk=e=>[e,...e.children.flatMap(walk)],find=(e,label)=>walk(e).find(x=>x.tag==='button'&&x.textContent===label);
const scope=4,generation=7,stamp='2026-11-28T12:00:00+00:00',queue={},workflow={workflow_id:'owner-workflow',revision:2};
const item={workflow_id:workflow.workflow_id,lead_label:'…123456',updated_at:stamp,linked_action:null,followup_eligible:true};
const recipient='owner@example.test',subject='Synthetic <img src=x>',body='Hello,\n\nLiteral <script>text</script> — ñ.\nThanks.',literal=`To: ${recipient}\nSubject: ${subject}\n\n${body}`;
const base={version:'studio-lead-followup-draft-v1',effect:'local-draft-only',scope,generation,workflow_id:workflow.workflow_id,lead_label:item.lead_label,updated_at:stamp,revision:2,recipient,expires_at:1795896000};
const entry={...base,phase:'entry',subject:null,body:null,digest:'a'.repeat(64)},review={...base,phase:'review',subject,body,digest:'b'.repeat(64)},release={status:'draft-ready',effect:'local-draft-only',recipient,subject,body};

function fixture(source){
  const root=new Element();root.root=true;const row=new Element('li');root.append(row);
  const document={hidden:false,visibilityState:'visible',createElement:tag=>new Element(tag)};
  const window={};new Function('window',source)(window);
  let current=true,counter=0,copy=async text=>{writes.push(text);},timerCounter=0;const requests=[],writes=[],notices=[],timers=new Map();
  const panel=window.VanceLeadFollowupPanel.create({document,send:v=>{requests.push(v);return true;},current:s=>current&&s.queue===queue&&s.scope===scope&&s.generation===generation,nonce:()=>String(++counter).padStart(24,'0'),clipboard:()=>copy,notice:v=>notices.push(v),setTimer:fn=>{timers.set(++timerCounter,fn);return timerCounter;},clearTimer:id=>timers.delete(id)});
  const show=(v,kind)=>{const req=requests.at(-1);return panel.receive({type:'studio-lead-followup-'+kind,request:req.request,scope,generation,[kind==='result'?'result':'view']:v});};
  const begin=()=>{check(panel.open(row,item,workflow,queue,{scope,generation}),'eligible target did not open');return requests.at(-1);};
  const fill=()=>{const input=walk(row).find(e=>e.tag==='input'),textarea=walk(row).find(e=>e.tag==='textarea');check(input&&textarea,'entry controls missing');input.value=subject;textarea.value=body;find(row,'Review draft').click();check(input.value===''&&textarea.value==='','detached fields retained');return requests.at(-1);};
  const toReview=()=>{const first=begin();show(entry,'inspect');const second=fill();show(review,'review');return {first,second};};
  return {row,panel,requests,writes,notices,document,begin,fill,toReview,show,setCurrent:v=>current=v,setClipboard:v=>copy=v,expire(){const fn=[...timers.values()].at(-1);fn?.();}};
}

function wireFixture(voice){
  const block=section(voice,'function leadQueueBinding()','function briefingBinding()'),wire=[];let request,binding,clipboard;
  const window={VanceStudio:{setLeadFollowup:(r,b,c)=>{request=r;binding=b;clipboard=c;}}};
  const api=new Function('window','wire',`const document={hidden:false},navigator={clipboard:{writeText:async text=>wire.push({clipboard:text})}};let studioLocalReview=true,studioLeadQueueAvailable=true,studioOwnerOffline=false,studioCompanyActive=false,connected=true,closed=false,companyMuted=false,browserMute=false,priorityPending=null,pending=false,stream=null,micStarting=false,transcribing=false,finishing=false,awaitingTranscript=null,transcriptReview=null,companyScope=4,generation=7,playing=false;const WebSocket={OPEN:1},ws={readyState:1};const replyIsPlaying=()=>playing,send=value=>wire.push(value);${block}
    return {state(v){if(Object.hasOwn(v,'review'))studioLocalReview=v.review;if(Object.hasOwn(v,'hidden'))document.hidden=v.hidden;if(Object.hasOwn(v,'offline'))studioOwnerOffline=v.offline;if(Object.hasOwn(v,'private'))studioCompanyActive=v.private;if(Object.hasOwn(v,'pending'))pending=v.pending;if(Object.hasOwn(v,'muted'))companyMuted=v.muted;if(Object.hasOwn(v,'closed'))closed=v.closed;}};`)(window,wire);
  return {request,binding,clipboard,api,wire};
}

export async function run(source,studio,voice,html,css){
  const cases=[];
  const f=fixture(source);check(!f.requests.length&&!f.writes.length&&!f.panel.active(),'auto opened');
  check(!f.panel.open(f.row,{...item,followup_eligible:false},workflow,queue,{scope,generation})&&!f.requests.length,'disallowed row opened');
  const first=f.begin();check(Object.keys(first).sort().join(',')==='generation,lead_label,operation,request,scope,updated_at,workflow_id','inspect included private payload');
  f.panel.receive({type:'studio-lead-followup-inspect',request:'0'.repeat(24),scope,generation,view:entry});check(!find(f.row,'Review draft'),'wrong nonce accepted');
  f.show(entry,'inspect');check(f.row.textContent.includes(recipient)&&f.row.textContent.includes('no message will be sent'),'exact recipient/disclosure missing');
  const second=f.fill();check(second.operation==='review'&&second.inspect_request===first.request&&second.subject===subject&&second.body===body&&!Object.hasOwn(second,'recipient'),'compose payload changed or recipient authority leaked');
  f.show({...review,body:'wrong'},'review');check(!f.panel.active()&&!f.writes.length,'mismatched literal review admitted');cases.push('exact-entry-and-mismatch');

  const {second:reviewReq}=f.toReview();const view=f.row.children[0];check(view.textContent.includes(literal)&&!walk(view).some(e=>['a','img','script'].includes(e.tag))&&view.fire('copy'),'literal review or pre-release copy fence missing');
  const copy=find(f.row,'Copy draft');copy.click();const request=f.requests.at(-1);copy.click();check(f.requests.at(-1)===request&&request.operation==='release'&&request.review_request===reviewReq.request&&request.digest===review.digest&&Object.keys(request).sort().join(',')==='digest,generation,operation,request,review_request,scope'&&!f.writes.length,'copy before exact release or duplicate request');
  const frame={type:'studio-lead-followup-result',request:request.request,scope,generation,result:release};await f.panel.receive({...frame,request:'0'.repeat(24)});check(!f.writes.length,'wrong release nonce admitted');await f.panel.receive(frame);await f.panel.receive(frame);
  check(f.writes.length===1&&f.writes[0]===literal&&!f.panel.active()&&!f.row.children.length&&f.notices.at(-1)==='Copied local draft. Nothing was sent or saved in VANCE.','exact released copy or truthful acknowledgement missing');cases.push('exact-one-use-copy');

  for(const [name,api,expected] of [['unavailable',null,'unavailable'],['blocked',async()=>{throw Error('denied');},'blocked']]){
    const g=fixture(source);g.toReview();g.setClipboard(api);find(g.row,'Copy draft').click();const req=g.requests.at(-1);await g.show(release,'result');
    const panel=g.row.children[0];check(panel.textContent.includes(expected)&&panel.textContent.includes(literal)&&!panel.fire('copy')&&!g.writes.length&&!find(g.row,'Copy draft'),'honest manual fallback missing '+name);
    await g.panel.receive({type:'studio-lead-followup-result',request:req.request,scope,generation,result:release});check(!g.writes.length&&g.row.children[0]===panel,'fallback replay attempted');
    g.panel.retire();check(!g.row.children.length,'manual fallback retained raw');cases.push('manual-'+name);
  }
  for(const change of ['hidden','scope','retire']){
    const g=fixture(source);g.toReview();find(g.row,'Copy draft').click();if(change==='hidden'){g.document.hidden=true;g.document.visibilityState='hidden';g.panel.sync();}else if(change==='scope'){g.setCurrent(false);g.panel.sync();}else g.panel.retire();
    await g.show(release,'result');check(!g.writes.length&&!g.panel.active()&&!g.row.children.length,'stale release copied after '+change);cases.push('stale-'+change);
  }
  const denied=fixture(source);denied.toReview();find(denied.row,'Copy draft').click();await denied.show({status:'changed'},'result');check(!denied.writes.length&&!denied.panel.active()&&denied.notices.at(-1).includes('Nothing was copied'),'host denial claimed copy');cases.push('denied-release');
  const corrupt=fixture(source);corrupt.toReview();find(corrupt.row,'Copy draft').click();await corrupt.show({...release,recipient:'wrong@example.test'},'result');check(!corrupt.writes.length&&!corrupt.panel.active(),'changed recipient copied');cases.push('changed-release');
  const timeout=fixture(source);timeout.toReview();find(timeout.row,'Copy draft').click();const request2=timeout.requests.at(-1);timeout.expire();await timeout.panel.receive({type:'studio-lead-followup-result',request:request2.request,scope,generation,result:release});check(!timeout.writes.length&&!timeout.panel.active()&&timeout.notices.at(-1).includes('Nothing was copied'),'late release after timeout');cases.push('timeout');
  let finish,invoked=0;const late=fixture(source);late.toReview();find(late.row,'Copy draft').click();late.setClipboard(text=>{check(text===literal,'late copy text changed');invoked++;return new Promise(r=>finish=r);});const writing=late.show(release,'result');check(invoked===1&&late.panel.busy(),'clipboard call not initiated');late.setCurrent(false);late.panel.sync();finish();await writing;
  check(!late.panel.active()&&!late.row.children.length&&!late.notices.length&&invoked===1,'late clipboard completion rearmed or claimed outcome');cases.push('late-clipboard-completion');
  if(voice!==undefined){
    const w=wireFixture(voice),inspect={operation:'inspect',scope,generation,request:'1'.repeat(24),workflow_id:workflow.workflow_id,lead_label:item.lead_label,updated_at:stamp};
    check(w.request(inspect)&&w.wire[0].type==='studio-lead-followup-inspect'&&!Object.hasOwn(w.wire[0],'recipient'),'exact inspect transport missing');
    const compose={operation:'review',scope,generation,request:'2'.repeat(24),inspect_request:inspect.request,digest:entry.digest,subject,body};
    check(w.request(compose)&&JSON.stringify(w.wire[1])===JSON.stringify({type:'studio-lead-followup-review',request:compose.request,scope,generation,digest:entry.digest,inspect_request:inspect.request,subject,body}),'exact literal review transport missing');
    check(w.request({operation:'release',scope,generation,request:'3'.repeat(24),review_request:compose.request,digest:review.digest})&&Object.keys(w.wire[2]).sort().join(',')==='digest,generation,request,review_request,scope,type','release transport carried literal or wrong proof');
    for(const bad of [{...inspect,scope:99},{...inspect,lead_label:'full-id'},{...compose,subject:'Subject\nBcc: bad'},{...compose,body:''},{...compose,inspect_request:compose.request}])check(!w.request(bad),'invalid transport admitted');
    for(const state of [{review:false},{hidden:true},{offline:true},{private:true},{pending:true},{muted:true},{closed:true}]){const other=wireFixture(voice);other.api.state(state);check(!other.request(inspect)&&!other.wire.length,'blocked scope sent');}
    check(typeof w.clipboard()==='function'&&w.wire.length===3,'clipboard getter performed write');
    const queue=section(studio,'  // The lead journal is a separate','  // Explicit saved daily briefing stop.');
    check(queue.includes("row.followup_eligible&&(!row.manageable||row.saved_qualification!=='qualified'||row.saved_stage!=='qualified')")&&queue.includes("item.followup_eligible&&leadFollowupPanel")&&queue.includes('leadFollowupPanel?.retire()')&&queue.includes('leadFollowupPanel?.sync()'),'closed eligibility/lifecycle missing from actual queue');
    check(studio.includes("else if(['studio-lead-followup-inspect','studio-lead-followup-review','studio-lead-followup-result','studio-lead-followup-retired'].includes(value.type))")&&voice.includes("if(['studio-lead-followup-inspect','studio-lead-followup-review','studio-lead-followup-result','studio-lead-followup-retired'].includes(value.type))")&&html.includes('src="/lead-followup-panel.js"')&&css.includes('.lead-followup-literal { white-space:pre-wrap;'),'actual script/receive/literal layout missing');cases.push('actual-transport-and-queue-source');
  }
  return {cases,exact_source:true,actual_clipboard:false,evidence:'deterministic DOM/wire with actual release controller; not Chromium/OS clipboard'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');console.log(JSON.stringify(await run(source('lead-followup-panel.js'),source('studio.js'),source('voice.js'),source('index.html'),source('studio.css')),null,2));}
