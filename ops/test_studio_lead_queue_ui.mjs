// Actual Studio lead inspector/transport in deterministic isolated DOM.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(value,message)=>{if(!value)throw Error(message);};
const section=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i);check(i>=0&&j>i,'missing source '+a);return s.slice(i,j);};
class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.hidden=false;this.disabled=false;this.attributes={};this._text='';}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
  set innerHTML(_){throw Error('markup not allowed');}
  append(...e){this.children.push(...e);}
  replaceChildren(...e){this._text='';this.children=e;}
  setAttribute(k,v){this.attributes[k]=String(v);}
  click(){if(!this.disabled)this.onclick?.();}
}
const scope=4,generation=7,id='a'.repeat(24),stamp='2026-11-28T12:00:00+00:00';
const page={version:'studio-lead-queue-v1',scope,generation,captured_at:stamp,
  workflows:[{workflow_id:'owner-workflow',revision:2,state:'disabled',owner_intake_enabled:false}],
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
    let leadQueueAvailable=true,ready=true,ended=false,muted=false,latestScope=4,leadQueueSelection=null,leadQueueTimer=null,leadIntakeSelection=null,leadIntakeTimer=null,leadIntakeRequest=null,leadIntakeBinding=null,leadLifecycleSelection=null,leadLifecycleTimer=null,leadFollowupPanel=null,leadFollowupBinding=null,leadLifecycleRequest=null,leadLifecycleBinding=null;
    let leadOutcomePanel=null,scope=4,generation=7,idle=true,nonce=0,timer=null;const requests=[];
    const connectionNonce=()=>String(++nonce).padStart(24,'0'),leadQueueRequest=value=>{requests.push(value);return true;},leadQueueBinding=()=>idle?{scope,generation}:null;
    const setTimeout=fn=>{timer=fn;return 1;},clearTimeout=()=>{timer=null;};
    ${block}
    syncLeadQueueControls();return {requests,readLeadQueue,leadQueueProjection,state(v){if(Object.hasOwn(v,'available'))leadQueueAvailable=v.available;if(Object.hasOwn(v,'scope')){scope=v.scope;latestScope=v.scope;}if(Object.hasOwn(v,'generation'))generation=v.generation;if(Object.hasOwn(v,'idle'))idle=v.idle;if(Object.hasOwn(v,'muted'))muted=v.muted;if(Object.hasOwn(v,'ended'))ended=v.ended;syncLeadQueueControls();},expire(){timer?.();}};`)(document,ids);
  return {ids,view};
}
function wireFixture(voice){
  const block=section(voice,'function leadQueueBinding()','window.VanceStudio?.setMediaIdle');
  const wire=[];let request,binding;
  const window={VanceStudio:{setLeadQueue:(r,b)=>{request=r;binding=b;}}};
  const api=new Function('window','wire',`let studioLeadQueueAvailable=true,studioOwnerOffline=false,studioCompanyActive=false,connected=true,closed=false,companyMuted=false,browserMute=false,priorityPending=null,pending=false,stream=null,micStarting=false,transcribing=false,finishing=false,awaitingTranscript=null,transcriptReview=null,companyScope=4,generation=7,playing=false;const WebSocket={OPEN:1},ws={readyState:1};const replyIsPlaying=()=>playing,send=value=>wire.push(value);
  ${block}
  return {state(v){if(Object.hasOwn(v,'available'))studioLeadQueueAvailable=v.available;if(Object.hasOwn(v,'offline'))studioOwnerOffline=v.offline;if(Object.hasOwn(v,'private'))studioCompanyActive=v.private;if(Object.hasOwn(v,'pending'))pending=v.pending;if(Object.hasOwn(v,'muted'))companyMuted=v.muted;if(Object.hasOwn(v,'transcript'))transcriptReview=v.transcript;if(Object.hasOwn(v,'closed'))closed=v.closed;}};`)(window,wire);
  return {request,binding,api,wire};
}
export function run(source,voice){
  const {ids,view}=fixture(source),panel=ids['studio-lead-queue-panel'],content=ids['studio-lead-queue-content'];
  check(panel.hidden&&view.requests.length===0&&!ids['studio-lead-queue-open'].disabled,'inspection auto-started');
  const selection={scope,generation};
  check(view.leadQueueProjection(page,selection)===page,'valid projection rejected');
  for(const bad of [
    {...page,scope:5},{...page,generation:8},
    {...page,workflows:[{...page.workflows[0],owner_intake_enabled:true}]},
    {...page,workflows:[{...page.workflows[0],workflow_id:'<img>'}]},
    {...page,leads:[{...page.leads[0],lead_label:'a'.repeat(32)}]},
    {...page,leads:[{...page.leads[0],email:'private@example.test'}]},
    {...page,leads:[{...page.leads[0],workflow_id:'foreign'}]},
    {...page,leads:[{...page.leads[0],linked_action:{...page.leads[0].linked_action,body:'secret'}}]},
    {...page,coverage:{...page.coverage,more_leads:true}},
    {...page,coverage:{...page.coverage,omitted_leads:1}},
  ])check(view.leadQueueProjection(bad,selection)===null,'invalid projection shown');
  ids['studio-lead-queue-open'].click();let first=view.requests[0];
  check(first.scope===scope&&first.generation===generation&&first.request.length===24&&!panel.hidden,'exact explicit request missing');
  view.readLeadQueue({...first,request:'f'.repeat(24),page});check(content.children.length===0,'wrong nonce displayed');
  view.readLeadQueue({...first,page});check(content.textContent.includes('1 workflow shown · 1 owner-entered lead shown')&&content.textContent.includes('owner-workflow')&&content.textContent.includes('…123456')&&content.textContent.includes('Review needed')&&content.textContent.includes('Older workflow revision')&&content.textContent.includes('not a new delivery'),'literal saved statuses missing');
  const walk=e=>[e,...e.children.flatMap(walk)];
  check(!walk(content).some(e=>['button','a','img','script'].includes(e.tag)),'projected content gained work controls');
  const saved=content.textContent;view.readLeadQueue({...first,page:{...page,leads:[]}});check(content.textContent===saved,'duplicate same nonce changed projection');
  ids['studio-lead-queue-refresh'].click();const second=view.requests[1];check(content.children.length===0&&second.request!==first.request,'refresh retained old data');
  view.readLeadQueue({...first,page});check(content.children.length===0,'stale refresh rendered');
  view.expire();view.readLeadQueue({...second,page});check(content.children.length===0,'late timed-out frame rendered');
  ids['studio-lead-queue-refresh'].click();const third=view.requests[2];
  const lead=page.leads[0], leads=[
    lead,
    {...lead,lead_label:'…aaaaaa',linked_action:null,manageable:true,saved_qualification:'needs_information',saved_stage:'needs_information'},
    {...lead,lead_label:'…bbbbbb',linked_action:null,manageable:true,followup_eligible:true,saved_stage:'qualified'},
    {...lead,lead_label:'…cccccc',linked_action:{state:'unavailable'}}
  ];
  view.readLeadQueue({...third,page:{...page,leads,coverage:{...page.coverage,lead_candidates:4}}});
  const titles=content.children.filter(e=>e.tag==='h4').map(e=>e.textContent);
  check(titles.slice(-4).join('|')==='Check the outcome|Ready to draft a follow-up|Needs more information|Other saved leads','triage group order');
  for(const [heading,label] of [['Check the outcome','…cccccc'],['Ready to draft a follow-up','…bbbbbb'],['Needs more information','…aaaaaa'],['Other saved leads','…123456']]){
    const index=content.children.findIndex(e=>e.textContent===heading);
    check(content.children[index+1].children.length===1&&content.children[index+1].textContent.includes(label),'wrong triage membership');
  }
  view.state({generation:8});
  check(panel.hidden&&content.children.length===0,'turn change retained owner journal');
  view.state({available:false});check(ids['studio-lead-queue-control'].hidden,'private/offline availability leaked');
  view.state({available:true,muted:true});check(ids['studio-lead-queue-control'].hidden,'muted inspector visible');
  view.state({muted:false,ended:true});check(ids['studio-lead-queue-control'].hidden,'ended inspector visible');
  const wire=wireFixture(voice),good={scope,generation,request:id};
  check(wire.request(good)&&JSON.stringify(wire.wire[0])===JSON.stringify({type:'studio-lead-queue',request:id,scope,generation}),'incorrect wire shape');
  for(const bad of [{...good,scope:5},{...good,generation:8},{...good,request:'bad'}])check(!wire.request(bad),'wrong wire admitted');
  for(const state of [{available:false},{offline:true},{private:true},{pending:true},{muted:true},{transcript:'review'},{closed:true}]){const f=wireFixture(voice);f.api.state(state);check(f.binding()===null&&!f.request(good)&&!f.wire.length,'blocked wire admitted');}
  check(source.includes("if(document.hidden){stopChecks();clearReadTargets();clearLeadQueue();clearBriefingControls();clearTransientRead();}")&&voice.includes("clearReadTargets?.();window.VanceStudio?.clearLeadQueue?.();")&&source.includes("else if(value.type==='studio-lead-queue'){readLeadQueue(value);}"),'lifecycle fence missing');
  return {explicit_read_only:true,strict_projection:true,masked_ids:true,nonce_scope_generation:true,duplicate_expiry_refresh:true,privacy_turn_mute_end:true,actual_wire:true,evidence:'production JS deterministic DOM/wire; not browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'),readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8'))));
