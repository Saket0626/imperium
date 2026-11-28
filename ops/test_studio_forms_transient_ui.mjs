// Closed, exact transient Google Forms metadata schema in real Studio controller source.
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
const action_id='a'.repeat(32),digest='b'.repeat(64),scope=3,generation=6,operation='forms.form.get',stamp='2026-11-28T12:00:00.123Z';
const label=text=>({text,characters:Array.from(text).length,truncated:false});
const form={title:label('Private form <img src=x>'),document_title:label('Private document <script>literal</script>'),published:true,accepting_responses:false};
const projection={metadata_retention:'transient-only',form,ownership_verified:false,responses_retrieved:false};
const audit={provider:'google-forms',operation,verified:true,retrieved_at:'2026-11-28T12:00:00+00:00',provider_metadata_persisted:false};
const review={action_id,digest,operation,state:'verified',verified:true,result:audit};
const frame={type:'studio-transient-read',scope,generation,action_id,digest,operation,ttl_ms:25000,projection};
function fixture(source){
  const ids={};for(const id of ['studio-room','studio-transient-read','studio-transient-content','studio-transient-close','studio-transient-title'])ids[id]=new Element();ids['studio-transient-read'].hidden=true;
  const document={hidden:false,createElement:tag=>new Element(tag)},block=section(source,'  // Transient-only Classroom presentation.','  function clearReview()'),node=section(source,'  const node =','  function stopMicCheck()');
  const api=new Function('document','ids','review',`const $=id=>ids[id],button=(id,fn)=>$(id).addEventListener('click',fn);${node}
    let transientBinding=null,transientTimer=null,retired=0,timer=null,ready=true,ended=false,muted=false,localReview=true,directoryVisibility='normal',directoryEntries=[{namespace:'google-forms-read',authorization:'connected'},{namespace:'microsoft-onenote-read',authorization:'connected'}],latestScope=3,latestTurnGeneration=6,currentReview=review;const transientRetire=()=>retired++,clearTimeout=()=>{timer=null},setTimeout=fn=>{timer=fn;return 1;};
    ${block} return {beginTransientRead,readTransientFrame,clearTransientRead,formsProjection,transientAudit,expired(){timer?.();},retired:()=>retired,state(v){if(Object.hasOwn(v,'muted'))muted=v.muted;if(Object.hasOwn(v,'visibility'))directoryVisibility=v.visibility;if(Object.hasOwn(v,'hidden'))document.hidden=v.hidden;if(Object.hasOwn(v,'generation'))latestTurnGeneration=v.generation;if(Object.hasOwn(v,'review'))currentReview=v.review;if(Object.hasOwn(v,'entries'))directoryEntries=v.entries;}};`)(document,ids,review);
  return {api,panel:ids['studio-transient-read'],content:ids['studio-transient-content'],title:ids['studio-transient-title'],close:ids['studio-transient-close']};
}
export function run(source,voice){
  const {api,panel,content,title,close}=fixture(source);
  check(api.formsProjection(projection,operation)===projection&&api.transientAudit(audit,operation),'valid form/audit rejected');
  const unknown={...projection,form:{title:label(''),document_title:null,published:null,accepting_responses:null}};
  check(api.formsProjection(unknown,operation)===unknown,'blank/omitted/unknown fields rejected');
  for(const flags of [{published:true,accepting_responses:true},{published:false,accepting_responses:false},{published:null,accepting_responses:true},{published:true,accepting_responses:null}])check(api.formsProjection({...projection,form:{...form,...flags}},operation),'valid flag combination rejected');
  for(const bad of [{...projection,ownership_verified:true},{...projection,responses_retrieved:true},{...projection,form:{...form,form_id:'private'}},{...projection,form:{...form,questions:[]}},{...projection,form:{...form,link:'x'}},{...projection,form:{...form,title:null,document_title:null}},{...projection,form:{...form,published:false,accepting_responses:true}},{...projection,form:{...form,published:'false'}},{...projection,form:{...form,accepting_responses:0}},{...projection,form:{...form,title:{...form.title,characters:100}}},{...projection,content:'private'}])check(api.formsProjection(bad,operation)===null,'unsafe Forms projection admitted');
  check(!api.transientAudit({...audit,count:1},operation)&&!api.transientAudit({...audit,provider:'gitlab'},operation)&&!api.transientAudit({...audit,provider_metadata_persisted:true},operation),'non-generic or foreign audit accepted');
  api.readTransientFrame(frame);check(panel.hidden,'unapproved view displayed');api.beginTransientRead(review);api.readTransientFrame({...frame,operation:'onenote.pages.list'});check(panel.hidden,'cross-provider frame admitted');
  api.state({review:{...review,state:'running'}});api.readTransientFrame(frame);check(panel.hidden,'uncommitted view shown');api.state({review});api.readTransientFrame(frame);
  check(!panel.hidden&&title.textContent==='Google Forms'&&content.textContent.includes(form.title.text)&&content.textContent.includes(form.document_title.text)&&content.textContent.includes('Publication: Published')&&content.textContent.includes('Response acceptance: Not accepting responses')&&content.textContent.includes('not verified ownership'),'literal Forms metadata/flags missing');
  const walk=e=>[e,...e.children.flatMap(walk)];check(!walk(content).some(e=>['img','script','a','input','button','pre'].includes(e.tag)),'content became markup/control');
  const prior=content.textContent;api.readTransientFrame({...frame,projection:unknown});check(content.textContent===prior,'duplicate replaced literal');close.click();check(panel.hidden&&!content.children.length&&title.textContent==='Temporary read','close retained literal/title');
  api.readTransientFrame(frame);check(panel.hidden,'late duplicate reopened');api.beginTransientRead(review);api.readTransientFrame({...frame,projection:unknown});check(content.textContent.includes('(Blank title)')&&content.textContent.includes('Document title Not reported')&&content.textContent.includes('Publication: Not reported')&&content.textContent.includes('Response acceptance: Not reported'),'unknown conflated with false/blank');
  api.readTransientFrame({type:'studio-transient-retired',scope,generation,action_id,digest});check(panel.hidden&&!content.children.length,'host retirement retained literal');
  api.beginTransientRead(review);api.readTransientFrame(frame);api.expired();check(panel.hidden&&!content.children.length,'TTL retained result');
  api.state({entries:[{namespace:'microsoft-onenote-read',authorization:'connected'}]});api.beginTransientRead(review);api.readTransientFrame(frame);check(panel.hidden,'foreign connected provider authorized Forms view');
  check(source.includes('transientOperation(value.operation)')&&source.includes('transientAudit(v.result,v.operation)'),'generic-only Activity guard missing');
  const directory=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback(');
  check(directory.includes("'google-forms'")&&directory.includes("'google-forms-read':'provider-policy-and-admission'")&&directory.includes("command:null")&&directory.includes("There is no runnable live setup command")&&voice.includes("'google-forms-read'"),'restricted card or guide missing');
  return {closed_form_schema:true,unknown_blank_distinct:true,response_acceptance_truthful:true,ownership_not_inferred:true,generic_audit:true,cross_provider_refused:true,literal_inert:true,one_use_ttl_retire:true,no_body_write_copy:true,restricted_guide:true,evidence:'production JS deterministic DOM; not browser or provider'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');console.log(JSON.stringify(run(source('studio.js'),source('voice.js'))));}
