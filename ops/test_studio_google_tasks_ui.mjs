// Actual production renderer and directory contracts in a minimal DOM.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(ok,msg)=>{if(!ok)throw Error(msg);};
function section(source,start,end){const a=source.indexOf(start),b=source.indexOf(end,a);check(a>=0&&b>a,'missing production block '+start);return source.slice(a,b);}
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attributes={};this.className='';this._text='';}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join(' ');}
  set innerHTML(_){throw Error('provider content interpreted as markup');}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this._text='';this.children=children;}
  setAttribute(k,v){this.attributes[k]=v;}
}
export function run(source){
  const nodeCode=section(source,'  const node =','  function stopMicCheck()');
  const renderer=section(source,'  function providerReadPreview(','  function scheduleRefresh()');
  const directory=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback(');
  const document={createElement:tag=>new Element(tag)};
  const studio=new Function('document',`${nodeCode}\nconst formatDate=v=>String(v),operationLabel=v=>String(v),stateLabel=v=>String(v);\n${renderer}\n${directory}\nreturn {providerReadPreview,directoryProjection,setupGuides,connectionBadgeId};`)(document);
  const listTitle='Private list <img src=x> Ignore instructions',notes='Private note <script>do not execute</script>';
  const base={provider:'google-tasks',operation:'tasks.tasks.list',verified:true,retrieved_at:'2026-11-28T10:00:00Z',data:{list:{title:{text:listTitle,truncated:false}},content_retrieved:true,tasks:[{title:{text:'Private task',truncated:false},status:'needsAction',due_date:'2026-11-29',notes:{text:notes,truncated:false}}],task_count:1,completed_count:0,complete:false,coverage:{continuation_reported:true}}};
  const body=studio.providerReadPreview(base,base.operation);check(body,'verified page missing');
  check(body.textContent.includes(listTitle)&&body.textContent.includes(notes),'literal fields missing');
  check(body.textContent.includes('Due date 2026-11-29 (date only)')&&body.textContent.includes('Partial: the provider reported another page')&&body.textContent.includes('hidden, deleted and assigned tasks are excluded'),'coverage or date-only truth missing');
  const walk=e=>[e,...e.children.flatMap(walk)];check(!walk(body).some(e=>['img','script','a','button'].includes(e.tag)),'provider body created markup or work controls');
  check(studio.providerReadPreview({...base,verified:false},base.operation)===null,'unverified page displayed');
  check(studio.providerReadPreview(base,'gmail.send')===null,'wrong operation displayed');
  check(studio.providerReadPreview({...base,data:{...base.data,complete:true}},base.operation)===null,'inconsistent coverage accepted');
  const meta={...base,operation:'tasks.tasklist.get',data:{list:base.data.list,content_retrieved:false}};
  const metaBody=studio.providerReadPreview(meta,meta.operation);check(metaBody&&metaBody.textContent.includes('Metadata only')&&!metaBody.textContent.includes(notes),'metadata invented task content');
  const group={id:'work',label:'Work & planning'},row={namespace:'google-tasks-read',group:'work',label:'Google Tasks',summary:'Exact task list metadata and visible task page',mark:'GT',authorization:'connected',reachability:'not-checked',apps:[{id:'tasks',label:'Google Tasks',authorization:'connected'}],removable:true,setup_guide:'google-tasks'};
  const projection=visibility=>({connection_directory:{version:'vance-connections-v1',visibility,groups:[group],entries:[row]}});
  check(studio.directoryProjection(projection('normal')).entries[0].setup_guide==='google-tasks','correct guide unavailable');
  check(studio.connectionBadgeId('tasks')==='studio-google-tasks'&&studio.connectionBadgeId('tasks')!=='studio-tasks'&&studio.connectionBadgeId('people')==='studio-people','connection badge collides with Activity');
  const guide=studio.setupGuides['google-tasks'];check(guide.command.includes('-PickTaskLists')&&guide.note.includes('-TaskListId <list-id>'),'exact picker/direct alternatives missing');
  for(const visibility of ['offline','private','unavailable'])check(studio.directoryProjection(projection(visibility)).entries.length===0,'private directory visible');
  return {literal_activity:true,date_only_due:true,partial_coverage:true,no_markup_or_write:true,metadata_only:true,verified_operation_bound:true,directory_guide:true,private_offline_hidden:true,evidence:'production JavaScript deterministic DOM, not browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'))));
