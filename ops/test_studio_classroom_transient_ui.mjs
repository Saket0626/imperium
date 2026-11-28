// Production transient-only Classroom renderer, isolated DOM and wire gates.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(v,m)=>{if(!v)throw Error(m);};
const section=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i);check(i>=0&&j>i,'missing '+a);return s.slice(i,j);};
class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.hidden=false;this._text='';this.events={};}
  set textContent(v){this._text=String(v);this.children=[];} get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
  set innerHTML(_){throw Error('unsafe markup');} append(...e){this.children.push(...e);} replaceChildren(...e){this._text='';this.children=e;}
  addEventListener(k,fn){this.events[k]=fn;} click(){this.events.click?.();}
}
const action_id='a'.repeat(32),digest='b'.repeat(64),scope=3,generation=6,operation='classroom.coursework.list',stamp='2026-11-28T12:00:00.123456789Z';
const label=text=>({text,characters:Array.from(text).length,truncated:false});
const course={name:label('Private course <img src=x>'),state:'ACTIVE',updated_at:stamp};
const row={title:label('Private task <script>literal</script>'),state:'PUBLISHED',work_type:'ASSIGNMENT',updated_at:stamp,due_date_utc:'2026-11-29',due_time_utc:'08:30:00Z'};
const coverage={scope:'visible-published-coursework-metadata-for-enrolled-student',pages:1,continuation_reported:true,order:'provider-returned',requested_order:'updateTime desc',atomic_snapshot:false,includes_grades:false,includes_submissions:false,includes_roster:false,includes_descriptions:false,includes_materials:false,includes_answers:false,total_coursework_verified:false,completion_status_verified:false};
const projection={metadata_retention:'transient-only',course,coursework_retrieved:true,coursework:[row],coursework_count:1,max_results:10,coverage,complete:false,partial_reason:'additional-page-reported'};
const audit={provider:'google-classroom',operation,verified:true,retrieved_at:'2026-11-28T12:00:00+00:00',provider_metadata_persisted:false};
const review={action_id,digest,operation,state:'verified',verified:true,result:audit};
const frame={type:'studio-transient-read',scope,generation,action_id,digest,operation,ttl_ms:25000,projection};
function fixture(source){
  const ids={};for(const id of ['studio-room','studio-transient-read','studio-transient-content','studio-transient-close','studio-transient-title'])ids[id]=new Element();ids['studio-transient-read'].hidden=true;
  const document={hidden:false,createElement:tag=>new Element(tag)},block=section(source,'  // Transient-only Classroom presentation.','  function clearReview()'),node=section(source,'  const node =','  function stopMicCheck()');
  const api=new Function('document','ids','review',`const $=id=>ids[id],button=(id,fn)=>$(id).addEventListener('click',fn);${node}
    let transientBinding=null,transientTimer=null,retired=0,timer=null,ready=true,ended=false,muted=false,localReview=true,directoryVisibility='normal',directoryEntries=[{namespace:'google-classroom-read',authorization:'connected'}],latestScope=3,latestTurnGeneration=6,currentReview=review;const transientRetire=()=>retired++,clearTimeout=()=>{timer=null},setTimeout=fn=>{timer=fn;return 1;};
    ${block} return {beginTransientRead,readTransientFrame,clearTransientRead,classroomProjection,transientAudit,expired(){timer?.();},retired:()=>retired,state(v){if(Object.hasOwn(v,'muted'))muted=v.muted;if(Object.hasOwn(v,'visibility'))directoryVisibility=v.visibility;if(Object.hasOwn(v,'hidden'))document.hidden=v.hidden;if(Object.hasOwn(v,'generation'))latestTurnGeneration=v.generation;if(Object.hasOwn(v,'review'))currentReview=v.review;}};`)(document,ids,review);
  return {api,panel:ids['studio-transient-read'],content:ids['studio-transient-content'],close:ids['studio-transient-close']};
}
export function run(source,voice,html,css){
  const f=fixture(source),{api,panel,content}=f;
  check(api.classroomProjection(projection,operation)===projection&&api.transientAudit(audit,operation),'valid exact projection/audit rejected');
  for(const bad of [{...projection,course:{...course,course_id:'private'}},{...projection,coursework:[{...row,work_id:'private'}]},{...projection,coursework:[{...row,due_date_utc:'2026-02-31'}]},{...projection,coursework_count:2},{...projection,coverage:{...coverage,includes_grades:true}},{...projection,complete:true},{...projection,partial_reason:null},{...projection,provider_id:'private'},{...projection,course:{...course,name:{...course.name,characters:100}}}])check(api.classroomProjection(bad,operation)===null,'invalid projection admitted');
  check(api.classroomProjection({metadata_retention:'transient-only',course,coursework_retrieved:false},'classroom.course.get'),'course-only result rejected');
  check(!api.transientAudit({...audit,count:1},operation)&&!api.transientAudit({...audit,provider_metadata_persisted:true},operation),'non-generic audit accepted');
  api.readTransientFrame(frame);check(panel.hidden,'unapproved read displayed');api.beginTransientRead(review);api.readTransientFrame({...frame,digest:'f'.repeat(64)});check(panel.hidden,'wrong exact binding displayed');
  api.state({review:{...review,state:'running',verified:false}});api.readTransientFrame(frame);check(panel.hidden,'pre-commit view shown');api.state({review});api.readTransientFrame(frame);
  check(!panel.hidden&&content.textContent.includes(row.title.text)&&content.textContent.includes(course.name.text)&&content.textContent.includes('Another page reported')&&content.textContent.includes('not a complete inventory'),'literal result/coverage missing');
  const walk=e=>[e,...e.children.flatMap(walk)];check(!walk(content).some(e=>['img','script','a','button','input','pre'].includes(e.tag)),'ephemeral result became markup/link/clipboard control');
  const prior=content.textContent;api.readTransientFrame({...frame,projection:{...projection,course:{...course,name:label('changed')}}});check(content.textContent===prior,'duplicate frame replaced result');
  let prevented=false;panel.events.copy({preventDefault(){prevented=true;}});check(prevented,'copy event not retired');f.close.click();check(panel.hidden&&!content.children.length&&api.retired()===1,'close retained literal');
  api.readTransientFrame(frame);check(panel.hidden,'late duplicate re-opened panel');
  api.beginTransientRead(review);api.readTransientFrame(frame);api.readTransientFrame({type:'studio-transient-retired',scope,generation,action_id,digest});check(panel.hidden&&!content.children.length,'host grant retirement retained literal');
  api.beginTransientRead(review);api.readTransientFrame(frame);api.expired();check(panel.hidden&&!content.children.length,'TTL retained result');
  api.beginTransientRead(review);api.state({hidden:true});api.readTransientFrame(frame);check(panel.hidden,'hidden view admitted');api.state({hidden:false});api.clearTransientRead();
  api.beginTransientRead(review);api.state({generation:7});api.readTransientFrame(frame);check(panel.hidden,'stale turn displayed');
  check(source.includes("if(document.hidden){stopChecks();clearReadTargets();clearLeadQueue();clearBriefingControls();clearTransientRead();}")&&voice.includes("window.VanceStudio?.clearTransientRead?.();")&&voice.includes("send({type:'studio-transient-retire'})")&&voice.includes("value.action_id===studioActionId")&&voice.includes("value.generation===generation"),'actual lifecycle/wire gate missing');
  check(html.includes('id="studio-transient-read"')&&css.includes('user-select:none'),'separate temporary panel missing');
  const directory=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback(');
  check(directory.includes("'google-classroom'")&&directory.includes("command:null")&&directory.includes("There is no runnable live setup command")&&directory.includes("google-classroom-read"),'restricted guide/card missing');
  return {closed_schema:true,generic_durable_audit:true,explicit_exact_approved_view:true,commit_before_display:true,one_use:true,literal_inert:true,no_copy:true,ttl_retire_turn_visibility:true,restricted_guide:true,evidence:'production JS deterministic DOM; not browser or provider'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');console.log(JSON.stringify(run(source('studio.js'),source('voice.js'),source('index.html'),source('studio.css'))));}
