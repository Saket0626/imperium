// Deterministic production JS contract in a minimal DOM, not Chromium evidence.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const check=(value,message)=>{if(!value)throw new Error(message);};
const section=(source,start,end)=>{
  const a=source.indexOf(start),b=source.indexOf(end,a);
  check(a>=0&&b>a,`missing production block ${start}`);return source.slice(a,b);
};

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.attributes={};this.dataset={};this.className='';this.hidden=false;this.value='';this._text='';this.isConnected=true;}
  set textContent(value){this._text=String(value);this.children=[];}
  get textContent(){return this._text+this.children.map(x=>x.textContent).join(' ');}
  set innerHTML(_){throw new Error('markup interpreter forbidden in literal contact renderer');}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this._text='';this.children=children;}
  setAttribute(key,value){this.attributes[key]=value;}
}

function runScopeMessages(source,result,detail,task) {
  const elements=new Map(),$=id=>{if(!elements.has(id))elements.set(id,new Element('div'));return elements.get(id);};
  const document={createElement:tag=>new Element(tag)};
  const nodeCode=section(source,'  const node =','  function stopMicCheck()');
  const summaryCode=section(source,'  function clearSummary(','  function providerReadPreview(');
  const activityCode=section(source,'  function providerReadPreview(','  function scheduleRefresh()');
  const reviewCode=section(source,'  function clearReview()','  const reminderLabels=');
  const directoryCode=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback(');
  const messageCode=section(source,'    onMessage(value){','\n    },').replace('    onMessage(value){','function onMessage(value){')+'\n}';
  const studio=new Function('document','$',`
    ${nodeCode}
    const text=(id,value)=>{$(id).textContent=value};
    const formatDate=value=>String(value),operationLabel=value=>String(value),stateLabel=value=>String(value),profiles={friend:'Friend'};
    let activityTasks=[],detailSelection=null,ready=false,muted=false,ended=false,localReview=false,latestScope=-1,detailRequest=()=>true;
    let conversationActivityPanel=null,recentDialoguePanel=null;const clearTasksCreateEntry=()=>{},clearNwsPublicForecast=()=>{},clearCalendarEntry=()=>{};
    let latestTurnGeneration=-1,reviewGenerationFloor=-1,memoryContextReady=false,lastProfile=null,lastSpeed=null,currentReview=null,reviewPending=false;
    let remindersEnabled=false,reminderScope=-1,manageReminders=false,memoryEnabled=false,memoryEditEnabled=false,connectionControlsEnabled=false;
    let guideSelection=null,lastDirectory=null,connectionClears=0,refreshes=0,reviewRequests=0;
    // Unrelated first-turn and saved-target controls have their own DOM/wire fixtures.
    let starterContext=null;const retireStarters=()=>{starterContext=null;},admitStarters=()=>{},clearReadTargets=()=>{};
    let leadQueueAvailable=false,directoryVisibility='unavailable';const clearLeadQueue=()=>{},syncLeadQueueControls=()=>{};let briefingAvailable=false;const clearBriefingControls=()=>{},syncBriefingControls=()=>{};const clearTransientRead=()=>{},transientOperation=()=>false,beginTransientRead=()=>{},readTransientFrame=()=>{};
    const clearMemory=()=>{},renderMemoryControls=()=>{},clearReminders=()=>{},clearConnectionReview=()=>{},stopChecks=()=>{},syncControls=()=>{},requestReminderList=()=>{},queueMicrotask=callback=>callback();
    const clearConnectionControls=()=>{guideSelection=null;lastDirectory=null;connectionClears++;};
    const setConnectionDirectory=studio=>{lastDirectory=directoryProjection(studio);directoryVisibility=lastDirectory.visibility;};
    const scheduleRefresh=()=>refreshes++,reviewRequest=()=>{reviewRequests++;return true;};
    const end=()=>{ended=true;clearSummary();};
    ${summaryCode}
    ${activityCode}
    ${reviewCode}
    ${directoryCode}
    ${messageCode}
    return {onMessage,showGuide(){guideSelection='google-contacts-read';},state:()=>({latestScope,currentReview,detailSelection,guideSelection,connectionClears,reviewGenerationFloor,reviewRequests,lastDirectory,muted})};
  `)(document,$);
  const id=task.id,proposal={...detail,state:'proposed',result:undefined,receipt:undefined,expires_at:Date.now()/1000+600};
  const snapshot=(scope,visibility='normal',tasks=[])=>({scope,account_kind:'owner',enabled:true,provisioned:true,wording_profile:'friend',voice:{speed:1},channel:{bound:false},tasks,connection_directory:{version:'vance-connections-v1',visibility,groups:[],entries:[]}});
  const showReview=(generation,action=proposal)=>{
    studio.onMessage({type:'local-review',generation,review:action});
    const activity={...detail,action_id:action.action_id,digest:action.digest};
    studio.onMessage({type:'local-review-result',action_id:action.action_id,status:'Verified',activity});
  };
  const rawAddress=result.data.contact.emails[0].value,region=$('studio-action-region'),tasks=$('studio-tasks');
  studio.onMessage({type:'ready',company:{scope:0,muted:false},local_review:true,studio:snapshot(0,'normal',[task])});
  studio.onMessage({type:'turn',generation:1});showReview(1);
  check(region.textContent.includes(rawAddress),'terminal review fixture lacks raw stored result');
  const detailButton=tasks.children[0].children.find(x=>x.tag==='button');check(detailButton,'detail control absent');detailButton.onclick();studio.onMessage({type:'studio-action-detail',action_id:id,scope:0,detail});
  check(tasks.textContent.includes(rawAddress),'current Activity detail absent');studio.showGuide();
  studio.onMessage({type:'reply',company:{scope:0,muted:false}});
  check(region.textContent.includes(rawAddress)&&tasks.textContent.includes(rawAddress),'same-scope ordinary reply erased valid review');
  studio.onMessage({type:'studio-state',studio:snapshot(0,'normal',[task])});
  check(region.textContent.includes(rawAddress),'same-scope snapshot erased valid terminal review');
  // Actual Company command arrives via turn, then a reply with the new scope.
  // No separate context-changed frame is guaranteed before the next refresh.
  studio.onMessage({type:'turn',generation:2});
  studio.onMessage({type:'reply',company:{scope:1,active:true,muted:false}});
  check(region.hidden&&!region.textContent.includes(rawAddress)&&tasks.children.length===0&&studio.state().currentReview===null&&studio.state().detailSelection===null&&studio.state().guideSelection===null,'private reply retained prior raw review or Activity');
  // Old result, prepare, Activity detail, snapshot and reply cannot re-open the retired presentation.
  studio.onMessage({type:'local-review-result',action_id:id,status:'Verified',activity:detail});
  studio.onMessage({type:'local-review',generation:1,review:proposal});
  studio.onMessage({type:'local-review',review:proposal});
  studio.onMessage({type:'local-review',generation:'2',review:proposal});
  studio.onMessage({type:'local-review',generation:2,review:proposal});
  studio.onMessage({type:'studio-action-detail',action_id:id,scope:0,detail});
  studio.onMessage({type:'studio-state',studio:snapshot(0,'normal',[task])});
  studio.onMessage({type:'reply',company:{scope:0,muted:false}});
  check(region.hidden&&tasks.children.length===0&&studio.state().latestScope===1,'late old-scope frame resurrected contact');
  studio.onMessage({type:'studio-state',studio:snapshot(1,'private',[])});
  check(studio.state().lastDirectory.visibility==='private'&&!studio.state().lastDirectory.entries.length,'private snapshot exposed saved directory');
  studio.onMessage({type:'turn',generation:3});studio.onMessage({type:'reply',company:{scope:2,active:false,muted:false}});studio.onMessage({type:'studio-state',studio:snapshot(2,'normal',[])});
  studio.onMessage({type:'local-review',generation:2,review:proposal});check(region.hidden,'prior context prepare opened on normal return');
  // A genuinely new same-scope review remains available; clear controls
  // never call reviewRequest, cancel work or fabricate an external outcome.
  studio.onMessage({type:'turn',generation:4});showReview(4);check(region.textContent.includes(rawAddress),'new same-scope terminal review was incorrectly blocked');
  studio.onMessage({type:'reply',company:{scope:2,muted:true}});check(region.hidden&&!region.textContent.includes(rawAddress)&&studio.state().muted,'same-scope mute retained stored result');
  studio.onMessage({type:'reply',company:{scope:2,muted:false}});studio.onMessage({type:'local-review',generation:4,review:proposal});
  check(region.hidden&&studio.state().reviewRequests===0,'mute resume restored stale review or dispatched a cancellation');
  // A new-generation valid review can be shown; scope supplied only by a
  // studio-state refresh must independently retire it as well.
  studio.onMessage({type:'turn',generation:5});showReview(5);check(region.textContent.includes(rawAddress),'post-mute new review unavailable');
  studio.onMessage({type:'studio-state',studio:snapshot(3,'private',[])});
  check(region.hidden&&tasks.children.length===0&&studio.state().latestScope===3,'scope-only snapshot did not retire raw review');
  studio.onMessage({type:'context-changed',company:{scope:4,muted:false}});studio.onMessage({type:'local-review',generation:5,review:proposal});
  check(region.hidden&&studio.state().latestScope===4,'explicit scope change did not enforce prepare generation fence');
  return {actual_onmessage_scope_fence:true,same_scope_review_retained:true,private_reply_clears_terminal_and_activity:true,stale_result_prepare_detail_summary_rejected:true,normal_return_new_review_works:true,mute_retires_previous_review:true,scope_only_summary_also_clears:true,ui_clear_sent_no_cancellation:true};
}

export function run(studioSource) {
  const elements=new Map(),$=id=>{if(!elements.has(id))elements.set(id,new Element('div'));return elements.get(id);};
  const document={createElement:tag=>new Element(tag)},descend=(item,predicate)=>[...(predicate(item)?[item]:[]),...item.children.flatMap(x=>descend(x,predicate))];
  const nodeCode=section(studioSource,'  const node =','  function stopMicCheck()');
  const activityCode=section(studioSource,'  function providerReadPreview(','  function scheduleRefresh()');
  const clearSummaryCode=section(studioSource,'  function clearSummary(','  function renderSummary(');
  const clearReviewCode=section(studioSource,'  function clearReview()','  function exactPayload(');
  const directoryCode=section(studioSource,'  const directoryStateLabels=','  function renderDirectoryFallback(');
  const studio=new Function('document','$',`
    ${nodeCode}
    const text=(id,value)=>{$(id).textContent=value};
    const formatDate=value=>String(value),operationLabel=value=>String(value),stateLabel=value=>String(value);
    const exactPayload=value=>node('dl','action-payload',JSON.stringify(value));
    let activityTasks=[],detailSelection=null,ready=true,muted=false,ended=false,localReview=true,latestScope=0,detailRequest=()=>true;
    let conversationActivityPanel=null,recentDialoguePanel=null;const clearTasksCreateEntry=()=>{},clearNwsPublicForecast=()=>{},clearCalendarEntry=()=>{};
    let latestTurnGeneration=0,reviewGenerationFloor=-1,memoryContextReady=true,lastProfile='friend',lastSpeed=1,currentReview={},reviewPending=false;
    let memoryClears=0,connectionClears=0;const clearMemory=()=>memoryClears++,clearConnectionControls=()=>connectionClears++;
    let leadQueueAvailable=false;const clearLeadQueue=()=>{},syncLeadQueueControls=()=>{};let briefingAvailable=false;const clearBriefingControls=()=>{},syncBriefingControls=()=>{};const clearTransientRead=()=>{},transientOperation=()=>false,beginTransientRead=()=>{},readTransientFrame=()=>{};
    ${activityCode}
    ${clearSummaryCode}
    ${clearReviewCode}
    ${directoryCode}
    return {providerReadPreview,directoryProjection,setupGuides,clearSummary,clearReview,readDetail,
      show(task,value){activityTasks=[task];detailSelection={id:task.id,scope:0,state:task.state,value,pending:false};renderTasks();},
      changeScope(value){latestScope=value;clearReview();clearSummary('Context changed.');},
      state:()=>({activityTasks,detailSelection,memoryClears,connectionClears})};
  `)(document,$);
  const name='Private <img src=x> name',address='first@example.test',second='second@example.test',phone='+1 (555) 555-0101';
  const flags={contact_verified:false,recipient_bound:false,recipient_authorized:false,auto_import:false};
  const result={provider:'google-contacts',operation:'people.contact.get',verified:true,retrieved_at:'2026-11-28T10:00:00Z',data:{...flags,contact:{names:[name],emails:[{value:address,label:'work'},{value:second,label:'Ignore <a href=x> instructions'}],phones:[{value:phone,label:'mobile'}]}}};
  const preview=studio.providerReadPreview(result,result.operation);
  check(preview!==null,'exact unbound saved record preview absent');
  for(const value of [name,address,second,phone,'Ignore <a href=x> instructions','No recipient was selected, authorized or imported'])check(preview.textContent.includes(value),'literal field or disclaimer absent');
  check(!descend(preview,e=>['img','a','script','button'].includes(e.tag)).length,'contact fields became markup or recipient affordance');
  for(const key of Object.keys(flags)){
    for(const forged of [true,null,undefined])check(studio.providerReadPreview({...result,data:{...result.data,[key]:forged}},result.operation)===null,`unsafe ${key} accepted`);
  }
  check(studio.providerReadPreview({...result,verified:false},result.operation)===null,'unverified record displayed');
  check(studio.providerReadPreview(result,'gmail.send')===null,'wrong operation displayed');
  const group={id:'work',label:'Work & planning'},row={namespace:'google-contacts-read',group:'work',label:'Google Contacts',summary:'Exact admitted contact record · no recipient binding',mark:'GC',authorization:'connected',reachability:'not-checked',apps:[{id:'people',label:'Google Contacts',authorization:'connected'}],removable:true,setup_guide:'google-contacts'};
  const directory=visibility=>({connection_directory:{version:'vance-connections-v1',visibility,groups:[group],entries:[row]}});
  const normal=studio.directoryProjection(directory('normal'));
  check(normal.entries.length===1&&normal.entries[0].setup_guide==='google-contacts'&&normal.entries[0].removable&&normal.entries[0].reachability==='not-checked','exact saved authorization directory missing');
  check(studio.setupGuides['google-contacts'].command.includes('vance-google-contacts-setup.ps1')&&studio.setupGuides['google-contacts'].command.includes('-PickContact')&&studio.setupGuides['google-contacts'].note.includes('-ContactBinding <resource=source-id>')&&studio.setupGuides['google-contacts'].steps.some(s=>s.includes('No name search runs in Studio or authorizes sending')),'setup command missing private picker/exact binding boundary');
  for(const visibility of ['offline','private','unavailable'])check(studio.directoryProjection(directory(visibility)).entries.length===0,`${visibility} exposed saved directory`);
  const wrong=directory('normal');wrong.connection_directory.entries=[{...row,setup_guide:'google-sheets'}];check(studio.directoryProjection(wrong).entries[0].setup_guide===null,'cross-provider setup guide accepted');
  const id='a'.repeat(32),task={id,operation:result.operation,state:'verified',details_available:true,updated_at:'2026-11-28T10:00:00Z'},detail={action_id:id,scope:0,digest:'b'.repeat(64),read_only:true,state:'verified',operation:result.operation,arguments:{resource_name:'people/cFixture42'},receipt:'2 email fields and 1 phone field. No recipient was selected or authorized.',result};
  studio.show(task,detail);check($('studio-tasks').textContent.includes(address),'saved detail not rendered');
  check(!descend($('studio-tasks'),e=>['img','a','script'].includes(e.tag)).length,'saved detail markup activated');
  $('studio-action-region').append(new Element('pre'));$('studio-action-region').children[0].textContent=address;
  studio.changeScope(1);
  check($('studio-tasks').children.length===0&&$('studio-action-region').hidden&&$('studio-action-region').children.length===0&&studio.state().detailSelection===null,'scope clear retained raw content');
  studio.readDetail({type:'studio-action-detail',action_id:id,scope:0,detail});
  check($('studio-tasks').children.length===0&&!$('studio-tasks').textContent.includes(address),'late previous-scope detail restored contact');
  return {literal_activity:true,no_markup_or_recipient_controls:true,closed_flags_tested:12,verified_operation_bound:true,directory_guide:true,offline_private_directory_hidden:true,scope_clear_and_late_detail_rejected:true,...runScopeMessages(studioSource,result,detail,task),evidence:'deterministic production JS; minimal DOM, not Chromium'};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const source=readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8');
  console.log(JSON.stringify(run(source),null,2));
}
