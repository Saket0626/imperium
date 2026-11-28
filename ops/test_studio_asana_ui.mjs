// Strict inert Asana Activity preview and local-only setup guide.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(ok,msg)=>{if(!ok)throw Error(msg);};
const block=(source,a,b)=>{const start=source.indexOf(a),end=source.indexOf(b,start);check(start>=0&&end>start,'missing actual source '+a);return source.slice(start,end);};
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attributes={};this._text='';}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(x=>x.textContent).join(' ');}
  set innerHTML(_){throw Error('Asana source rendered as markup');}
  append(...v){this.children.push(...v);}
  replaceChildren(...v){this._text='';this.children=v;}
  setAttribute(k,v){this.attributes[k]=v;}
  scrollIntoView(){}
}
export function run(source){
  const node=block(source,'  const node =','  function stopMicCheck()'),renderer=block(source,'  function providerReadPreview(','  function scheduleRefresh()'),directory=block(source,'  const directoryStateLabels=','  function renderDirectoryFallback('),guide=block(source,'  function closeConnectionGuide()','  const setupNeeded=');
  const document={createElement:tag=>new Element(tag)},ids=Object.fromEntries(['studio-connection-guide','studio-connection-guide-title','studio-connection-guide-body'].map(id=>[id,new Element('div')]));
  const s=new Function('document','ids',`${node}\nconst formatDate=v=>String(v),operationLabel=v=>String(v),stateLabel=v=>String(v);\n${renderer}\n${directory}\nconst $=id=>ids[id],text=(id,v)=>$(id).textContent=v;let ready=true,muted=false,ended=false,directoryVisibility='normal',connectionSelection=null,guideSelection=null;const clearReadTargets=()=>{},clearConnectionReview=()=>{},renderConnectionControls=()=>{};\n${guide}\nreturn {providerReadPreview,directoryProjection,openConnectionGuide,connectionBadgeId};`)(document,ids);
  const projectId='4444444444444444',taskId='6666666666666666',workspaceId='2222222222222222',stamp='2026-11-28T14:32:03.123456789Z';
  const label=text=>({text,characters:[...text].length,truncated:false});
  const p={project_id:projectId,workspace_id:workspaceId,name:label('Project <img src=x>'),archived:false,due_date:'2026-12-01',updated_at:stamp};
  const meta={project_id:projectId,asana_workspace_id:workspaceId,project:p,task_metadata_retrieved:false,descriptions_retrieved:false,comments_retrieved:false,assignees_retrieved:false,links_retrieved:false,recipient_authorized:false,auto_import:false};
  const row={task_id:taskId,title:label('Task <script>literal</script> 📚'),project_id:projectId,workspace_id:workspaceId,completed:false,due_date:'2026-12-02',updated_at:stamp};
  const coverage={scope:'visible-task-metadata-in-exact-project',pages:1,order:'provider-returned',continuation_reported:true,atomic_snapshot:false,includes_descriptions:false,includes_comments:false,includes_assignees:false,includes_links:false,total_project_tasks_verified:false};
  const data={...meta,task_metadata_retrieved:true,tasks:[row],task_count:1,max_results:2,coverage,complete:false,partial_reason:'additional-page-reported'};
  const preview=(operation,data,verified=true)=>s.providerReadPreview({operation,provider:'asana',verified,retrieved_at:stamp,data},operation),read=d=>preview('asana.tasks.list',d),walk=e=>[e,...e.children.flatMap(walk)];
  const metadata=preview('asana.project.get',meta),page=read(data);
  check(metadata&&metadata.textContent.includes(p.name.text)&&metadata.textContent.includes('no tasks retrieved'),'missing metadata-only evidence');
  check(page&&page.textContent.includes(row.title.text)&&page.textContent.includes(row.due_date)&&page.textContent.includes(stamp)&&page.textContent.includes('reported another page')&&page.textContent.includes('Not a total project task count'),'literal partial evidence missing');
  check(![...walk(metadata),...walk(page)].some(x=>['img','script','svg','a','button'].includes(x.tag)),'active provider content');
  for(const change of [{atomic_snapshot:true},{includes_descriptions:true},{includes_comments:true},{includes_assignees:true},{includes_links:true},{total_project_tasks_verified:true},{pages:2}])check(read({...data,coverage:{...coverage,...change}})===null,'false coverage');
  for(const change of [{project_id:taskId},{workspace_id:taskId},{completed:1},{due_date:'2026-02-30'},{updated_at:'2026-02-30T14:32:03Z'},{description:'private'},{title:{...row.title,characters:1}},{task_id:'0'}])check(read({...data,tasks:[{...row,...change}]})===null,'bad task '+JSON.stringify(change));
  for(const change of [{project_id:'0'},{complete:true},{task_count:2},{max_results:26},{tasks:[row,row],task_count:2},{links_retrieved:true}])check(read({...data,...change})===null,'forged evidence');
  check(preview('asana.tasks.list',data,false)===null&&preview('asana.project.get',{...meta,tasks:[]})===null,'unverified/mixed mode');
  const entry={namespace:'asana-read',label:'Asana',group:'work',summary:'Exact project and bounded task metadata',mark:'A',authorization:'connected',apps:[{id:'asana',label:'Asana',authorization:'connected'}],removable:true,setup_guide:'asana'};
  const dir=visibility=>({connection_directory:{version:'vance-connections-v1',visibility,groups:[{id:'work',label:'Work & planning'}],entries:[entry]}});
  const projected=s.directoryProjection(dir('normal')).entries[0];check(projected.setup_guide==='asana'&&s.connectionBadgeId('asana')==='studio-asana','wrong guide/badge');
  s.openConnectionGuide(projected);const content=ids['studio-connection-guide-body'].textContent;
  check(content.includes('vance-asana-setup.ps1')&&content.includes('-DiscoverProjects')&&content.includes('-ExactProjectIds')&&content.includes('http://localhost:3334/oauth/callback'),'exact setup missing');
  for(const scope of ['private','offline','unavailable'])check(s.directoryProjection(dir(scope)).entries.length===0,'private directory displayed');
  return {metadata_only:true,literal_inert:true,precise_time_and_date:true,partial_coverage:true,forged_evidence_refused:true,guide:true,privacy:true,evidence:'production JS deterministic DOM, no carrier/provider/browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'))));
