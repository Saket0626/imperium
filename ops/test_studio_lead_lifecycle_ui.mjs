// Exact owner lead lifecycle/transport in deterministic isolated DOM.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(value,message)=>{if(!value)throw Error(message);};
const section=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i);check(i>=0&&j>i,'missing source '+a);return s.slice(i,j);};
class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.hidden=false;this.disabled=false;this.attributes={};this._text='';this.value='';this.parent=null;}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
  set innerHTML(_){throw Error('markup not allowed');}
  append(...e){for(const child of e){child.parent=this;this.children.push(child);}}
  replaceChildren(...e){this._text='';this.children=[];this.append(...e);} remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this);this.parent=null;} focus(){}
  setAttribute(k,v){this.attributes[k]=String(v);}
  click(){if(!this.disabled)this.onclick?.();}
}
const scope=4,generation=7,id='a'.repeat(24),stamp='2026-11-28T12:00:00+00:00';
const page={version:'studio-lead-queue-v1',scope,generation,captured_at:stamp,
  workflows:[{workflow_id:'owner-workflow',revision:2,state:'enabled',owner_intake_enabled:true}],
  leads:[{workflow_id:'owner-workflow',lead_label:'…123456',saved_qualification:'qualified',saved_stage:'qualified',updated_at:stamp,manageable:true,followup_eligible:false,
    linked_action:null}],
  coverage:{scope:'owner-entered-local-journal',workflow_candidates:1,lead_candidates:1,omitted_workflows:0,omitted_leads:0,more_workflows:false,more_leads:false}};
function fixture(source){
  const ids={};for(const id of ['studio-room','studio-lead-queue-control','studio-lead-queue-open','studio-lead-queue-refresh','studio-lead-queue-close','studio-lead-queue-panel','studio-lead-queue-status','studio-lead-queue-content'])ids[id]=new Element();
  ids['studio-lead-queue-panel'].hidden=true;
  const document={hidden:false,createElement:tag=>new Element(tag)};
  const node=section(source,'  const node =','  function stopMicCheck()');
  const block=section(source,'  // The lead journal is a separate','  // Explicit saved daily briefing stop.');
  const view=new Function('document','ids',`const $=id=>ids[id],text=(id,v)=>$(id).textContent=v,button=(id,fn)=>$(id).onclick=fn; ${node}
    let leadQueueAvailable=true,ready=true,ended=false,muted=false,latestScope=4,leadQueueSelection=null,leadQueueTimer=null,leadIntakeSelection=null,leadIntakeTimer=null,leadLifecycleSelection=null,leadLifecycleTimer=null,leadFollowupPanel=null,leadFollowupBinding=null;
    let scope=4,generation=7,idle=true,nonce=0,timer=null;const requests=[],intakeRequests=[],lifecycleRequests=[];const leadLifecycleRequest=value=>{lifecycleRequests.push(value);return true;},leadLifecycleBinding=()=>idle?{scope,generation}:null;const leadIntakeRequest=value=>{intakeRequests.push(value);return true;},leadIntakeBinding=()=>idle?{scope,generation}:null;
    const connectionNonce=()=>String(++nonce).padStart(24,'0'),leadQueueRequest=value=>{requests.push(value);return true;},leadQueueBinding=()=>idle?{scope,generation}:null;
    const setTimeout=fn=>{timer=fn;return 1;},clearTimeout=()=>{timer=null;};
    ${block}
    syncLeadQueueControls();return {requests,intakeRequests,lifecycleRequests,readLeadQueue,readLeadIntake,readLeadLifecycle,leadQueueProjection,state(v){if(Object.hasOwn(v,'available'))leadQueueAvailable=v.available;if(Object.hasOwn(v,'scope')){scope=v.scope;latestScope=v.scope;}if(Object.hasOwn(v,'generation'))generation=v.generation;if(Object.hasOwn(v,'idle'))idle=v.idle;if(Object.hasOwn(v,'muted'))muted=v.muted;if(Object.hasOwn(v,'ended'))ended=v.ended;syncLeadQueueControls();},expire(){timer?.();}};`)(document,ids);
  return {ids,view};
}
function wireFixture(voice){
  const block=section(voice,'function leadQueueBinding()','window.VanceStudio?.setMediaIdle');
  const wire=[];let request,binding;
  const window={VanceStudio:{setLeadLifecycle:(r,b)=>{request=r;binding=b;}}};
  const api=new Function('window','wire',`const document={hidden:false};let studioLocalReview=true,studioLeadQueueAvailable=true,studioOwnerOffline=false,studioCompanyActive=false,connected=true,closed=false,companyMuted=false,browserMute=false,priorityPending=null,pending=false,stream=null,micStarting=false,transcribing=false,finishing=false,awaitingTranscript=null,transcriptReview=null,companyScope=4,generation=7,playing=false;const WebSocket={OPEN:1},ws={readyState:1};const replyIsPlaying=()=>playing,send=value=>wire.push(value);
  ${block}
  return {state(v){if(Object.hasOwn(v,'available'))studioLeadQueueAvailable=v.available;if(Object.hasOwn(v,'review'))studioLocalReview=v.review;if(Object.hasOwn(v,'hidden'))document.hidden=v.hidden;if(Object.hasOwn(v,'offline'))studioOwnerOffline=v.offline;if(Object.hasOwn(v,'private'))studioCompanyActive=v.private;if(Object.hasOwn(v,'pending'))pending=v.pending;if(Object.hasOwn(v,'muted'))companyMuted=v.muted;if(Object.hasOwn(v,'transcript'))transcriptReview=v.transcript;if(Object.hasOwn(v,'closed'))closed=v.closed;}};`)(window,wire);
  return {request,binding,api,wire};
}
export function run(source,voice){
  const {ids,view}=fixture(source),content=ids['studio-lead-queue-content'];
  const walk=e=>[e,...e.children.flatMap(walk)],byText=(e,label)=>walk(e).find(x=>x.tag==='button'&&x.textContent===label);
  ids['studio-lead-queue-open'].click();const q=view.requests.at(-1);view.readLeadQueue({type:'studio-lead-queue',...q,page});check(!view.lifecycleRequests.length,'automatic management access');
  const original={name:'Original <img src=x>',email:'owner@example.test',need:'Original note'};
  const base={version:'studio-lead-lifecycle-v1',scope,generation,workflow_id:'owner-workflow',lead_label:'…123456',updated_at:stamp,revision:2,current_fields:original,proposed_fields:null,expires_at:1795896000};
  const inspect=()=>{byText(content,'Manage local lead').click();const r=view.lifecycleRequests.at(-1);check(r.operation==='inspect'&&r.lead_label==='…123456'&&!Object.hasOwn(r,'fields'),'inspect request leaked raw fields');const proof={...base,operation:'inspect',digest:'a'.repeat(64)};view.readLeadLifecycle({type:'studio-lead-lifecycle-inspect',request:r.request,scope,generation,view:proof});return r;};
  let r=inspect();const inputs=walk(content).filter(x=>x.tag==='input');check(inputs.length===3&&inputs[0].value===original.name&&inputs[1].value===original.email,'literal current fields missing');inputs[0].value='New <script>literal</script>';inputs[1].value='NEW@EXAMPLE.TEST';byText(content,'Review correction').click();let req=view.lifecycleRequests.at(-1);check(req.change==='correct'&&req.inspect_request===r.request&&!byText(content,'Save correction'),'correction skipped review');
  const corrected={...original,name:'New <script>literal</script>',email:'new@example.test'},review={...base,operation:'correct',proposed_fields:corrected,digest:'b'.repeat(64)};
  view.readLeadLifecycle({type:'studio-lead-lifecycle-review',request:req.request,scope,generation,view:{...review,current_fields:{...original,email:'wrong@example.test'}}});check(!byText(content,'Save correction')&&!content.textContent.includes(original.email),'mismatched existing record admitted');
  r=inspect();const newinputs=walk(content).filter(x=>x.tag==='input');newinputs[0].value=corrected.name;newinputs[1].value='NEW@EXAMPLE.TEST';byText(content,'Review correction').click();req=view.lifecycleRequests.at(-1);view.readLeadLifecycle({type:'studio-lead-lifecycle-review',request:req.request,scope,generation,view:review});check(content.textContent.includes(original.name)&&content.textContent.includes(corrected.name)&&content.textContent.includes(corrected.email)&&!walk(content).some(x=>['img','script','a'].includes(x.tag)),'exact literal old/new review missing');
  const save=byText(content,'Save correction');save.click();const confirmed=view.lifecycleRequests.at(-1);save.click();check(confirmed===view.lifecycleRequests.at(-1)&&confirmed.review_request===req.request&&confirmed.digest===review.digest&&!Object.hasOwn(confirmed,'fields'),'duplicate or changed confirmation');view.readLeadLifecycle({type:'studio-lead-lifecycle-result',request:confirmed.request,scope,generation,result:{status:'corrected',lead_label:'…123456',qualification:'qualified'}});check(ids['studio-lead-queue-status'].textContent.includes('corrected')&&!content.textContent.includes(original.email),'corrected receipt raw/absent');
  r=inspect();byText(content,'Review removal').click();req=view.lifecycleRequests.at(-1);check(req.change==='remove'&&req.fields===null,'removal payload unexpected');const remove={...base,operation:'remove',digest:'c'.repeat(64)};view.readLeadLifecycle({type:'studio-lead-lifecycle-review',request:req.request,scope,generation,view:remove});check(content.textContent.includes('active local journal')&&content.textContent.includes('backups')&&byText(content,'Remove local lead'),'explicit removal scope missing');byText(content,'Cancel').click();check(!content.textContent.includes(original.email)&&view.lifecycleRequests.at(-1).operation==='retire','cancel retained raw');
  r=inspect();byText(content,'Review removal').click();req=view.lifecycleRequests.at(-1);view.readLeadLifecycle({type:'studio-lead-lifecycle-review',request:req.request,scope,generation,view:remove});view.state({muted:true});check(ids['studio-lead-queue-panel'].hidden&&!content.textContent.includes(original.email),'mute retained removal review');
  const wire=wireFixture(voice),good={operation:'inspect',scope,generation,request:'1'.repeat(24),workflow_id:'owner-workflow',lead_label:'…123456',updated_at:stamp};check(wire.request(good)&&wire.wire[0].type==='studio-lead-lifecycle-inspect','exact inspect wire missing');check(wire.request({operation:'review',scope,generation,request:'2'.repeat(24),inspect_request:good.request,digest:'a'.repeat(64),change:'remove',fields:null})&&wire.wire[1].operation==='remove'&&wire.wire[1].fields===null,'exact review wire missing');check(wire.request({operation:'confirm',scope,generation,request:'3'.repeat(24),review_request:'2'.repeat(24),digest:'b'.repeat(64)})&&!Object.hasOwn(wire.wire[2],'fields'),'confirm raw fields');
  for(const bad of [{...good,scope:99},{...good,lead_label:'123456'},{...good,updated_at:'tomorrow'}])check(!wire.request(bad),'invalid target wire admitted');
  for(const state of [{review:false},{hidden:true},{private:true},{offline:true},{muted:true},{pending:true},{closed:true}]){const f=wireFixture(voice);f.api.state(state);check(!f.request(good),'blocked wire admitted');}
  return {bounded_manageable_row:true,exact_review:true,correction_old_new_literal:true,remove_separate_review:true,scope_no_backup_claim:true,no_duplicate_confirm:true,raw_fields_purged:true,generic_local_receipt:true,scope_nonce_wire:true,evidence:'production JS deterministic DOM/wire; not actual browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'),readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8'))));
