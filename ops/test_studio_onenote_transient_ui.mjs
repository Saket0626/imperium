// Closed OneNote transient schema on the existing exact owner UI binding.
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
const action_id='a'.repeat(32),digest='b'.repeat(64),scope=3,generation=6,operation='onenote.pages.list',stamp='2026-11-28T12:00:00.1234567Z';
const label=text=>({text,characters:Array.from(text).length,truncated:false});
const notebook={name:label('Owned notebook <img src=x>'),user_role:'owner',is_shared:false,modified_at:stamp};
const sectionRow={name:label('Private section <b>literal</b>'),modified_at:'2026-11-28T11:00:00-05:00'};
const page={title:label('Private page <script>literal</script>'),modified_at:stamp};
const coverage={scope:'one-bounded-first-page-within-exact-section',pages:1,order:'provider-returned',continuation_reported:true,total_verified:false,atomic_snapshot:false,includes_content:false,includes_previews:false,includes_links:false};
const projection={metadata_retention:'transient-only',notebook,section:sectionRow,pages_retrieved:true,page_metadata:[page],page_count:1,max_results:10,coverage,complete:false,partial_reason:'additional-page-reported'};
const audit={provider:'microsoft-onenote',operation,verified:true,retrieved_at:'2026-11-28T12:00:00+00:00',provider_metadata_persisted:false};
const review={action_id,digest,operation,state:'verified',verified:true,result:audit};
const frame={type:'studio-transient-read',scope,generation,action_id,digest,operation,ttl_ms:25000,projection};
function fixture(source){
  const ids={};for(const id of ['studio-room','studio-transient-read','studio-transient-content','studio-transient-close','studio-transient-title'])ids[id]=new Element();ids['studio-transient-read'].hidden=true;
  const document={hidden:false,createElement:tag=>new Element(tag)},block=section(source,'  // Transient-only Classroom presentation.','  function clearReview()'),node=section(source,'  const node =','  function stopMicCheck()');
  const api=new Function('document','ids','review',`const $=id=>ids[id],button=(id,fn)=>$(id).addEventListener('click',fn);${node}
    let transientBinding=null,transientTimer=null,retired=0,timer=null,ready=true,ended=false,muted=false,localReview=true,directoryVisibility='normal',directoryEntries=[{namespace:'microsoft-onenote-read',authorization:'connected'},{namespace:'google-classroom-read',authorization:'connected'}],latestScope=3,latestTurnGeneration=6,currentReview=review;const transientRetire=()=>retired++,clearTimeout=()=>{timer=null},setTimeout=fn=>{timer=fn;return 1;};
    ${block} return {beginTransientRead,readTransientFrame,clearTransientRead,onenoteProjection,transientAudit,expired(){timer?.();},retired:()=>retired,state(v){if(Object.hasOwn(v,'muted'))muted=v.muted;if(Object.hasOwn(v,'visibility'))directoryVisibility=v.visibility;if(Object.hasOwn(v,'hidden'))document.hidden=v.hidden;if(Object.hasOwn(v,'generation'))latestTurnGeneration=v.generation;if(Object.hasOwn(v,'review'))currentReview=v.review;if(Object.hasOwn(v,'entries'))directoryEntries=v.entries;}};`)(document,ids,review);
  return {api,panel:ids['studio-transient-read'],content:ids['studio-transient-content'],title:ids['studio-transient-title'],close:ids['studio-transient-close']};
}
export function run(source,voice,html){
  const {api,panel,content,title,close}=fixture(source);
  check(api.onenoteProjection(projection,operation)===projection&&api.transientAudit(audit,operation),'valid exact OneNote page/audit rejected');
  const meta={metadata_retention:'transient-only',notebook,pages_retrieved:false};
  check(api.onenoteProjection(meta,'onenote.notebook.get')===meta&&api.onenoteProjection({...meta,section:sectionRow},'onenote.section.get'),'valid notebook/section metadata rejected');
  check(api.onenoteProjection({...meta,notebook:{...notebook,name:label('')}},'onenote.notebook.get'),'untitled notebook rejected');
  for(const bad of [{...projection,notebook:{...notebook,is_shared:true}},{...projection,notebook:{...notebook,user_role:'reader'}},{...projection,notebook:{...notebook,notebook_id:'private'}},{...projection,section:{...sectionRow,section_id:'private'}},{...projection,page_metadata:[{...page,page_id:'private'}]},{...projection,page_metadata:[{...page,body:'private'}]},{...projection,page_metadata:[{...page,link:'private'}]},{...projection,page_count:2},{...projection,coverage:{...coverage,includes_content:true}},{...projection,complete:true},{...projection,partial_reason:null},{...projection,provider_id:'private'},{...projection,notebook:{...notebook,name:{...notebook.name,characters:100}}}])check(api.onenoteProjection(bad,operation)===null,'unsafe OneNote projection admitted');
  check(!api.transientAudit({...audit,count:1},operation)&&!api.transientAudit({...audit,provider:'google-classroom'},operation)&&!api.transientAudit({...audit,provider_metadata_persisted:true},operation),'non-generic or foreign audit accepted');
  api.readTransientFrame(frame);check(panel.hidden,'unapproved view displayed');api.beginTransientRead(review);api.readTransientFrame({...frame,operation:'classroom.course.get'});check(panel.hidden,'cross-provider frame admitted');
  api.state({review:{...review,verified:false}});api.readTransientFrame(frame);check(panel.hidden,'unverified view shown');api.state({review});api.readTransientFrame(frame);
  check(!panel.hidden&&title.textContent==='Microsoft OneNote'&&content.textContent.includes(notebook.name.text)&&content.textContent.includes(sectionRow.name.text)&&content.textContent.includes(page.title.text)&&content.textContent.includes('Another page reported')&&content.textContent.includes('not a complete inventory'),'literal OneNote view missing');
  const walk=e=>[e,...e.children.flatMap(walk)];check(!walk(content).some(e=>['img','script','b','a','input','button','pre'].includes(e.tag)),'OneNote content became markup/control');
  const prior=content.textContent;api.readTransientFrame({...frame,projection:{...projection,notebook:{...notebook,name:label('changed')}}});check(content.textContent===prior,'duplicate replaced literal');close.click();check(panel.hidden&&!content.children.length&&title.textContent==='Temporary read','close retained provider literal/title');
  api.readTransientFrame(frame);check(panel.hidden,'late duplicate reopened');api.beginTransientRead(review);api.readTransientFrame(frame);api.readTransientFrame({type:'studio-transient-retired',scope,generation,action_id,digest});check(panel.hidden&&!content.children.length,'host retirement retained literal');
  api.beginTransientRead(review);api.readTransientFrame(frame);api.expired();check(panel.hidden&&!content.children.length,'TTL retained result');
  api.state({entries:[{namespace:'google-classroom-read',authorization:'connected'}]});api.beginTransientRead(review);api.readTransientFrame(frame);check(panel.hidden,'foreign connected provider authorized OneNote view');
  check(source.includes('transientOperation(value.operation)')&&source.includes('transientAudit(v.result,v.operation)'),'generic-only Activity guard missing');
  const directory=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback(');
  check(directory.includes("'microsoft-onenote'")&&directory.includes("command:null")&&directory.includes("There is no runnable live setup command")&&directory.includes("microsoft-onenote-read"),'restricted guide/card missing');
  check(voice.includes("'microsoft-onenote-read'")&&html.includes('id="studio-transient-title"'),'controller admission/shared panel title missing');
  return {closed_notebook_section_pages:true,exact_owned_unshared:true,generic_audit:true,cross_provider_refused:true,literal_inert:true,one_use_ttl_retire:true,no_copy_or_external_effect:true,restricted_guide:true,evidence:'production JS deterministic DOM; not browser or provider'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');console.log(JSON.stringify(run(source('studio.js'),source('voice.js'),source('index.html'))));}
