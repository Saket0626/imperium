// Exact owner lead intake/transport in deterministic isolated DOM.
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
  leads:[{workflow_id:'owner-workflow',lead_label:'…123456',saved_qualification:'qualified',saved_stage:'followup_proposed',updated_at:stamp,manageable:false,followup_eligible:false,
    linked_action:{kind:'followup',state:'proposed',phase:'ready',task_label:'…abcdef',original_due_at:stamp,current_workflow_revision:false}}],
  coverage:{scope:'owner-entered-local-journal',workflow_candidates:1,lead_candidates:1,omitted_workflows:0,omitted_leads:0,more_workflows:false,more_leads:false}};
function fixture(source){
  const ids={};for(const id of ['studio-room','studio-lead-queue-control','studio-lead-queue-open','studio-lead-queue-refresh','studio-lead-queue-close','studio-lead-queue-panel','studio-lead-queue-status','studio-lead-queue-content'])ids[id]=new Element();
  ids['studio-lead-queue-panel'].hidden=true;
  const document={hidden:false,createElement:tag=>new Element(tag)};
  const node=section(source,'  const node =','  function stopMicCheck()');
  const block=section(source,'  // The lead journal is a separate','  // Explicit saved daily briefing stop.');
  const view=new Function('document','ids',`const $=id=>ids[id],text=(id,v)=>$(id).textContent=v,button=(id,fn)=>$(id).onclick=fn; ${node}
    let leadQueueAvailable=true,ready=true,ended=false,muted=false,latestScope=4,leadQueueSelection=null,leadQueueTimer=null,leadIntakeSelection=null,leadIntakeTimer=null,leadLifecycleSelection=null,leadLifecycleTimer=null,leadFollowupPanel=null,leadFollowupBinding=null,leadLifecycleRequest=null,leadLifecycleBinding=null;
    let scope=4,generation=7,idle=true,nonce=0,timer=null;const requests=[],intakeRequests=[];const leadIntakeRequest=value=>{intakeRequests.push(value);return true;},leadIntakeBinding=()=>idle?{scope,generation}:null;
    const connectionNonce=()=>String(++nonce).padStart(24,'0'),leadQueueRequest=value=>{requests.push(value);return true;},leadQueueBinding=()=>idle?{scope,generation}:null;
    const setTimeout=fn=>{timer=fn;return 1;},clearTimeout=()=>{timer=null;};
    ${block}
    syncLeadQueueControls();return {requests,intakeRequests,readLeadQueue,readLeadIntake,leadQueueProjection,state(v){if(Object.hasOwn(v,'available'))leadQueueAvailable=v.available;if(Object.hasOwn(v,'scope')){scope=v.scope;latestScope=v.scope;}if(Object.hasOwn(v,'generation'))generation=v.generation;if(Object.hasOwn(v,'idle'))idle=v.idle;if(Object.hasOwn(v,'muted'))muted=v.muted;if(Object.hasOwn(v,'ended'))ended=v.ended;syncLeadQueueControls();},expire(){timer?.();}};`)(document,ids);
  return {ids,view};
}
function wireFixture(voice){
  const block=section(voice,'function leadQueueBinding()','window.VanceStudio?.setMediaIdle');
  const wire=[];let request,binding;
  const window={VanceStudio:{setLeadIntake:(r,b)=>{request=r;binding=b;}}};
  const api=new Function('window','wire',`const document={hidden:false};let studioLocalReview=true,studioLeadQueueAvailable=true,studioOwnerOffline=false,studioCompanyActive=false,connected=true,closed=false,companyMuted=false,browserMute=false,priorityPending=null,pending=false,stream=null,micStarting=false,transcribing=false,finishing=false,awaitingTranscript=null,transcriptReview=null,companyScope=4,generation=7,playing=false;const WebSocket={OPEN:1},ws={readyState:1};const replyIsPlaying=()=>playing,send=value=>wire.push(value);
  ${block}
  return {state(v){if(Object.hasOwn(v,'available'))studioLeadQueueAvailable=v.available;if(Object.hasOwn(v,'review'))studioLocalReview=v.review;if(Object.hasOwn(v,'hidden'))document.hidden=v.hidden;if(Object.hasOwn(v,'offline'))studioOwnerOffline=v.offline;if(Object.hasOwn(v,'private'))studioCompanyActive=v.private;if(Object.hasOwn(v,'pending'))pending=v.pending;if(Object.hasOwn(v,'muted'))companyMuted=v.muted;if(Object.hasOwn(v,'transcript'))transcriptReview=v.transcript;if(Object.hasOwn(v,'closed'))closed=v.closed;}};`)(window,wire);
  return {request,binding,api,wire};
}
export function run(source,voice){
  const {ids,view}=fixture(source),content=ids['studio-lead-queue-content'];
  const walk=e=>[e,...e.children.flatMap(walk)],byText=(e,label)=>walk(e).find(x=>x.tag==='button'&&x.textContent===label);
  const open=()=>{ids['studio-lead-queue-open'].click();const r=view.requests.at(-1);view.readLeadQueue({type:'studio-lead-queue',...r,page});};
  open();check(!view.intakeRequests.length,'automatic intake request');
  const enter=()=>{byText(content,'Add owner lead').click();const inputs=walk(content).filter(x=>x.tag==='input');check(inputs.length===3,'exact entry fields missing');inputs[0].value='Name <img src=x>';inputs[1].value='OWNER@EXAMPLE.TEST';inputs[2].value='Need <script>literal</script>';byText(content,'Review fields').click();return view.intakeRequests.at(-1);};
  let r=enter(),proof={version:'studio-lead-intake-v1',scope,generation,workflow_id:'owner-workflow',revision:2,fields:{...r.fields,email:r.fields.email.toLowerCase()},expires_at:1795896000,digest:'b'.repeat(64)};
  check(r.operation==='preview'&&r.fields.name==='Name <img src=x>'&&r.fields.email==='OWNER@EXAMPLE.TEST'&&!byText(content,'Save local lead'),'entry auto-confirmed');
  view.readLeadIntake({type:'studio-lead-intake-preview',request:'0'.repeat(24),scope,generation,preview:proof});check(!byText(content,'Save local lead'),'wrong nonce admitted');
  view.readLeadIntake({type:'studio-lead-intake-preview',request:r.request,scope,generation,preview:{...proof,fields:{...proof.fields,email:'wrong@example.test'}}});check(!byText(content,'Save local lead')&&!content.textContent.includes('Need <script>'),'wrong field accepted/retained');
  r=enter();proof={...proof,fields:{...r.fields,email:r.fields.email.toLowerCase()}};view.readLeadIntake({type:'studio-lead-intake-preview',request:r.request,scope,generation,preview:proof});
  check(content.textContent.includes(proof.fields.name)&&content.textContent.includes(proof.fields.email)&&content.textContent.includes(proof.fields.need)&&!walk(content).some(x=>['img','script','a'].includes(x.tag)),'literal exact review missing');
  byText(content,'Cancel').click();check(view.intakeRequests.at(-1).operation==='retire'&&!content.textContent.includes(proof.fields.email),'cancel retained contact');
  r=enter();view.readLeadIntake({type:'studio-lead-intake-preview',request:r.request,scope,generation,preview:proof});const save=byText(content,'Save local lead');save.click();const confirm=view.intakeRequests.at(-1);save.click();check(view.intakeRequests.at(-1)===confirm&&confirm.operation==='confirm'&&confirm.preview_request===r.request&&confirm.digest===proof.digest&&!Object.hasOwn(confirm,'fields'),'confirm replay or raw fields');
  view.readLeadIntake({type:'studio-lead-intake-result',request:confirm.request,scope,generation,result:{status:'saved',lead_label:'…123456',qualification:'needs_information'}});check(ids['studio-lead-queue-status'].textContent.includes('Local lead …123456 saved')&&ids['studio-lead-queue-status'].textContent.includes('No message sent')&&!content.textContent.includes(proof.fields.email),'generic receipt missing or raw content retained');
  r=enter();view.readLeadIntake({type:'studio-lead-intake-preview',request:r.request,scope,generation,preview:proof});view.state({muted:true});check(!content.textContent.includes(proof.fields.email)&&ids['studio-lead-queue-panel'].hidden,'mute retained raw');
  const wire=wireFixture(voice),good={operation:'preview',scope,generation,request:'1'.repeat(24),workflow_id:'owner-workflow',revision:2,fields:{name:'Owner'}};
  check(wire.request(good)&&wire.wire[0].type==='studio-lead-intake-preview'&&wire.wire[0].fields.name==='Owner','actual preview wire missing');
  check(wire.request({operation:'confirm',scope,generation,request:'2'.repeat(24),preview_request:good.request,digest:'b'.repeat(64)})&&!Object.hasOwn(wire.wire[1],'fields'),'actual confirm wire missing');
  for(const bad of [{...good,scope:99},{...good,request:'bad'},{...good,revision:0},{...good,fields:{recipient:'x'}},{...good,fields:{}},{...good,fields:{need:'x'.repeat(2001)}}])check(!wire.request(bad),'invalid wire admitted');
  for(const state of [{review:false},{hidden:true},{private:true},{offline:true},{muted:true},{pending:true},{closed:true}]){const f=wireFixture(voice);f.api.state(state);check(!f.request(good),'blocked wire admitted');}
  return {exact_review:true,no_auto_confirm:true,normalized_email:true,literal_inert:true,no_duplicate_save:true,raw_fields_purged:true,generic_local_receipt:true,scope_nonce_wire:true,evidence:'production JS deterministic DOM/wire; not actual browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'),readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8'))));
