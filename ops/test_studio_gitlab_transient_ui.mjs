// Closed, exact transient GitLab metadata schema in real Studio controller source.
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
const action_id='a'.repeat(32),digest='b'.repeat(64),scope=3,generation=6,operation='gitlab.issues.list',stamp='2026-11-28T12:00:00.123Z';
const label=text=>({text,characters:Array.from(text).length,truncated:false});
const project={name:label('Private project <img src=x>'),archived:false,last_activity_at:stamp};
const issue={title:label('Private issue <script>literal</script>'),state:'opened',due_at:'2026-12-03',updated_at:stamp};
const coverage={scope:'one-bounded-first-page-of-regular-nonconfidential-issues-in-exact-member-project',pages:1,order:'provider-returned',continuation_reported:true,total_verified:false,atomic_snapshot:false,includes_body:false,includes_comments:false,includes_links:false,includes_confidential:false};
const projection={metadata_retention:'transient-only',project,issues_retrieved:true,issues:[issue],issue_count:1,max_results:2,coverage,complete:false,partial_reason:'additional-page-reported'};
const audit={provider:'gitlab',operation,verified:true,retrieved_at:'2026-11-28T12:00:00+00:00',provider_metadata_persisted:false};
const review={action_id,digest,operation,state:'verified',verified:true,result:audit};
const frame={type:'studio-transient-read',scope,generation,action_id,digest,operation,ttl_ms:25000,projection};
function fixture(source){
  const ids={};for(const id of ['studio-room','studio-transient-read','studio-transient-content','studio-transient-close','studio-transient-title'])ids[id]=new Element();ids['studio-transient-read'].hidden=true;
  const document={hidden:false,createElement:tag=>new Element(tag)},block=section(source,'  // Transient-only Classroom presentation.','  function clearReview()'),node=section(source,'  const node =','  function stopMicCheck()');
  const api=new Function('document','ids','review',`const $=id=>ids[id],button=(id,fn)=>$(id).addEventListener('click',fn);${node}
    let transientBinding=null,transientTimer=null,retired=0,timer=null,ready=true,ended=false,muted=false,localReview=true,directoryVisibility='normal',directoryEntries=[{namespace:'gitlab-read',authorization:'connected'},{namespace:'microsoft-onenote-read',authorization:'connected'}],latestScope=3,latestTurnGeneration=6,currentReview=review;const transientRetire=()=>retired++,clearTimeout=()=>{timer=null},setTimeout=fn=>{timer=fn;return 1;};
    ${block} return {beginTransientRead,readTransientFrame,clearTransientRead,gitlabProjection,transientAudit,expired(){timer?.();},retired:()=>retired,state(v){if(Object.hasOwn(v,'muted'))muted=v.muted;if(Object.hasOwn(v,'visibility'))directoryVisibility=v.visibility;if(Object.hasOwn(v,'hidden'))document.hidden=v.hidden;if(Object.hasOwn(v,'generation'))latestTurnGeneration=v.generation;if(Object.hasOwn(v,'review'))currentReview=v.review;if(Object.hasOwn(v,'entries'))directoryEntries=v.entries;}};`)(document,ids,review);
  return {api,panel:ids['studio-transient-read'],content:ids['studio-transient-content'],title:ids['studio-transient-title'],close:ids['studio-transient-close']};
}
export function run(source,voice){
  const {api,panel,content,title,close}=fixture(source);
  check(api.gitlabProjection(projection,operation)===projection&&api.transientAudit(audit,operation),'valid page/audit rejected');
  const meta={metadata_retention:'transient-only',project,issues_retrieved:false};
  check(api.gitlabProjection(meta,'gitlab.project.get')===meta,'project metadata rejected');
  check(api.gitlabProjection({...meta,project:{...project,last_activity_at:null,name:label('')}},'gitlab.project.get'),'null time and untitled metadata rejected');
  check(api.gitlabProjection({...projection,issue_count:0,issues:[],coverage:{...coverage,continuation_reported:false},partial_reason:'bounded-first-page-only'},operation),'valid zero page rejected');
  for(const state of ['closed','locked'])check(api.gitlabProjection({...projection,issues:[{...issue,state,due_at:null}]},operation),'valid alternate state rejected');
  check(api.gitlabProjection({...projection,issues:[{...issue,due_at:stamp}]},operation),'UTC due rejected');
  for(const bad of [{...projection,project:{...project,archived:true}},{...projection,project:{...project,project_id:'private'}},{...projection,issues:[{...issue,issue_id:'private'}]},{...projection,issues:[{...issue,body:'private'}]},{...projection,issues:[{...issue,confidential:true}]},{...projection,issues:[{...issue,state:'done'}]},{...projection,issues:[{...issue,due_at:'2026-02-30'}]},{...projection,issues:[{...issue,due_at:'tomorrow'}]},{...projection,issues:[{...issue,updated_at:null}]},{...projection,issues_retrieved:false},{...projection,complete:true},{...projection,issue_count:2},{...projection,max_results:0},{...projection,coverage:{...coverage,includes_confidential:true}},{...projection,coverage:{...coverage,includes_body:true}},{...projection,coverage:{...coverage,total_verified:true}},{...projection,partial_reason:'bounded-first-page-only'},{...projection,content:'private'},{...projection,project:{...project,name:{...project.name,characters:100}}}])check(api.gitlabProjection(bad,operation)===null,'unsafe GitLab projection admitted');
  check(!api.transientAudit({...audit,count:1},operation)&&!api.transientAudit({...audit,provider:'microsoft-onenote'},operation)&&!api.transientAudit({...audit,provider_metadata_persisted:true},operation),'non-generic or foreign audit accepted');
  api.readTransientFrame(frame);check(panel.hidden,'unapproved view displayed');api.beginTransientRead(review);api.readTransientFrame({...frame,operation:'onenote.pages.list'});check(panel.hidden,'cross-provider frame admitted');
  api.state({review:{...review,state:'running'}});api.readTransientFrame(frame);check(panel.hidden,'uncommitted view shown');api.state({review});api.readTransientFrame(frame);
  check(!panel.hidden&&title.textContent==='GitLab'&&content.textContent.includes(project.name.text)&&content.textContent.includes(issue.title.text)&&content.textContent.includes(issue.due_at)&&content.textContent.includes('Another page reported')&&content.textContent.includes('not a complete inventory'),'literal GitLab page/coverage missing');
  const walk=e=>[e,...e.children.flatMap(walk)];check(!walk(content).some(e=>['img','script','a','input','button','pre'].includes(e.tag)),'content became markup/control');
  const prior=content.textContent;api.readTransientFrame({...frame,projection:{...projection,project:{...project,name:label('changed')}}});check(content.textContent===prior,'duplicate replaced literal');close.click();check(panel.hidden&&!content.children.length&&title.textContent==='Temporary read','close retained literal/title');
  api.readTransientFrame(frame);check(panel.hidden,'late duplicate reopened');api.beginTransientRead(review);api.readTransientFrame(frame);api.readTransientFrame({type:'studio-transient-retired',scope,generation,action_id,digest});check(panel.hidden&&!content.children.length,'host retirement retained literal');
  api.beginTransientRead(review);api.readTransientFrame(frame);api.expired();check(panel.hidden&&!content.children.length,'TTL retained result');
  api.state({entries:[{namespace:'microsoft-onenote-read',authorization:'connected'}]});api.beginTransientRead(review);api.readTransientFrame(frame);check(panel.hidden,'foreign connected provider authorized GitLab view');
  check(source.includes('transientOperation(value.operation)')&&source.includes('transientAudit(v.result,v.operation)'),'generic-only Activity guard missing');
  const directory=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback(');
  check(directory.includes("'gitlab'")&&directory.includes("'gitlab-read':'provider-policy-and-admission'")&&directory.includes("command:null")&&directory.includes("There is no runnable live setup command")&&voice.includes("'gitlab-read'"),'restricted card or guide missing');
  return {closed_project_issue_schema:true,bounded_nonconfidential_metadata:true,generic_audit:true,cross_provider_refused:true,literal_inert:true,one_use_ttl_retire:true,no_content_write_copy:true,restricted_guide:true,evidence:'production JS deterministic DOM; not browser or provider'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');console.log(JSON.stringify(run(source('studio.js'),source('voice.js'))));}
