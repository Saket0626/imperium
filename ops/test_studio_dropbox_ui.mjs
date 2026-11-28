// Production Dropbox Activity and directory in a deterministic DOM.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(ok,msg)=>{if(!ok)throw Error(msg);};
function section(source,start,end){const a=source.indexOf(start),b=source.indexOf(end,a);check(a>=0&&b>a,'missing production block '+start);return source.slice(a,b);}
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attributes={};this.className='';this._text='';}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join(' ');}
  set innerHTML(_){throw Error('Dropbox metadata interpreted as markup');}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this._text='';this.children=children;}
  setAttribute(k,v){this.attributes[k]=v;}
  scrollIntoView(){}
}
export function run(source){
  const nodeCode=section(source,'  const node =','  function stopMicCheck()');
  const renderer=section(source,'  function providerReadPreview(','  function scheduleRefresh()');
  const directory=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback(');
  const guideRenderer=section(source,'  function closeConnectionGuide()','  const setupNeeded=');
  const labels=section(source,'  function operationLabel(','  function stateLabel(');
  const document={createElement:tag=>new Element(tag)};
  const ids=Object.fromEntries(['studio-connection-guide','studio-connection-guide-title','studio-connection-guide-body'].map(id=>[id,new Element('div')]));
  const studio=new Function('document','ids',`${nodeCode}\nconst formatDate=v=>String(v),stateLabel=v=>String(v);\n${labels}\n${renderer}\n${directory}\nconst $=id=>ids[id],text=(id,v)=>$(id).textContent=v;let ready=true,muted=false,ended=false,directoryVisibility='normal',connectionSelection=null,guideSelection=null;const clearReadTargets=()=>{},clearConnectionReview=()=>{},renderConnectionControls=()=>{};\n${guideRenderer}\nreturn {providerReadPreview,directoryProjection,setupGuides,connectionBadgeId,operationLabel,openConnectionGuide,closeConnectionGuide};`)(document,ids);
  const parent={item_id:'id:FolderFixture1',kind:'folder',name:'Course <img src=x>',path_lower:'/course <img src=x>',path_display:'/Course <img src=x>'};
  const file={item_id:'id:FileFixture1',kind:'file',name:'Report <svg onload=x> 📚.pdf',path_lower:parent.path_lower+'/report <svg onload=x> 📚.pdf',path_display:parent.path_display+'/Report <svg onload=x> 📚.pdf',size_bytes:1257,revision:'rev1',client_modified:'2026-11-28T12:00:00Z',server_modified:'2026-11-28T12:05:00Z',is_downloadable:true};
  const folder={item_id:'id:FolderFixture2',kind:'folder',name:'Notes',path_lower:parent.path_lower+'/notes',path_display:null};
  const coverage={scope:'direct-children-excluding-mounted-traversal',single_page:true,recursive:false,include_mounted_folders:false,pagination_followed:false,provider_returned:3,projected_entries:2,local_omitted:1,provider_has_more:true,atomic_snapshot:false};
  const data={item_id:parent.item_id,item:parent,max_results:2,entries:[file,folder],coverage,complete:false,partial_reason:'provider-continuation-and-local-limit'};
  const base={provider:'dropbox',operation:'dropbox.folder.list',verified:true,retrieved_at:'2026-11-28T12:10:00Z',data};
  const result=studio.providerReadPreview(base,base.operation);check(result,'verified folder page missing');
  const walk=e=>[e,...e.children.flatMap(walk)];
  check(result.textContent.includes(parent.name)&&result.textContent.includes(file.name)&&result.textContent.includes(file.path_display)&&result.textContent.includes(folder.path_lower),'literal file/folder metadata missing');
  check(result.textContent.includes('1257 bytes')&&result.textContent.includes('rev1')&&result.textContent.includes(file.client_modified)&&result.textContent.includes(file.server_modified)&&result.textContent.includes('downloadability flag'),'file metadata missing');
  check(result.textContent.includes('3 provider entries · 2 shown · 1 omitted')&&result.textContent.includes('reported another page')&&result.textContent.includes('not an atomic snapshot')&&result.textContent.includes('Mounted-folder traversal'),'partial/coverage missing');
  check(result.textContent.includes('No file contents or sharing links')&&!walk(result).some(e=>['img','svg','script','a','button'].includes(e.tag)),'metadata became executable markup or work controls');
  check(studio.providerReadPreview({...base,verified:false},base.operation)===null,'unverified page displayed');
  check(studio.providerReadPreview(base,'dropbox.metadata.get')===null,'wrong operation displayed');
  const badCases=[
    {...data,item_id:'id:Different1'},
    {...data,item:{...parent,kind:'file'}},
    {...data,entries:[{...file,path_lower:'/other/report.pdf'},folder]},
    {...data,entries:[{...file,path_lower:parent.path_lower+'/nested/report.pdf'},folder]},
    {...data,entries:[file,{...folder,item_id:file.item_id}]},
    {...data,entries:[file,{...file,item_id:'id:Different1'}]},
    {...data,entries:[{...file,body:'PRIVATE'},folder]},
    {...data,entries:[{...file,path_display:'/wrong/report.pdf'},folder]},
    {...data,entries:[{...file,is_downloadable:'yes'},folder]},
    {...data,entries:[{...file,size_bytes:-1},folder]},
    {...data,entries:[{...file,revision:'bad\n'},folder]},
    {...data,coverage:{...coverage,provider_returned:41}},
    {...data,coverage:{...coverage,recursive:true}},
    {...data,coverage:{...coverage,include_mounted_folders:true}},
    {...data,coverage:{...coverage,pagination_followed:true}},
    {...data,coverage:{...coverage,local_omitted:0}},
    {...data,coverage:{...coverage,atomic_snapshot:true}},
    {...data,partial_reason:'provider-continuation'},
    {...data,complete:true},
  ];
  for(const bad of badCases)check(studio.providerReadPreview({...base,data:bad},base.operation)===null,'malformed projection accepted: '+JSON.stringify(bad));
  const meta={...base,operation:'dropbox.metadata.get',data:{item_id:file.item_id,item:file,complete:true,partial_reason:null}};
  const metaBody=studio.providerReadPreview(meta,meta.operation);
  check(metaBody&&metaBody.textContent.includes('Metadata only')&&!metaBody.textContent.includes(folder.name),'metadata-only preview invented children');
  check(studio.providerReadPreview({...meta,data:{...meta.data,entries:[]}},meta.operation)===null,'metadata preview accepted extra children');
  const unsafeSize={...meta,data:{...meta.data,item:{...file,size_bytes:2**63,is_downloadable:null}}};
  const sizeBody=studio.providerReadPreview(unsafeSize,unsafeSize.operation);
  check(sizeBody?.textContent.includes('Exact byte count is not representable')&&!sizeBody.textContent.includes(String(2**63)),'rounded uint64 size presented as exact');
  const noMore={...data,complete:true,partial_reason:null,coverage:{...coverage,provider_returned:2,local_omitted:0,provider_has_more:false}};
  check(studio.providerReadPreview({...base,data:noMore},base.operation)?.textContent.includes('reported no additional page'),'bounded complete page missing');
  const empty={...noMore,entries:[],coverage:{...noMore.coverage,provider_returned:0,projected_entries:0}};
  check(studio.providerReadPreview({...base,data:empty},base.operation)?.textContent.includes('No direct child metadata'),'empty page not represented');
  const group={id:'work',label:'Work & planning'},row={namespace:'dropbox-read',group:'work',label:'Dropbox',summary:'Exact file or folder metadata and bounded folder page',mark:'DB',authorization:'connected',reachability:'not-checked',apps:[{id:'dropbox',label:'Dropbox',authorization:'connected'}],removable:true,setup_guide:'dropbox'};
  const projection=visibility=>({connection_directory:{version:'vance-connections-v1',visibility,groups:[group],entries:[row]}});
  check(studio.directoryProjection(projection('normal')).entries[0].setup_guide==='dropbox','closed Dropbox guide missing');
  check(studio.connectionBadgeId('dropbox')==='studio-dropbox','wrong badge');
  check(studio.operationLabel('dropbox.metadata.get')==='Read Dropbox item metadata'&&studio.operationLabel('dropbox.folder.list')==='Read Dropbox folder page','wrong operation labels');
  const legacy=studio.directoryProjection({dropbox:{state:'connected'}}).entries.find(item=>item.namespace==='dropbox-read');
  check(legacy?.group==='work'&&legacy.apps[0].id==='dropbox','legacy directory fallback missing');
  studio.openConnectionGuide(row);const guideBody=ids['studio-connection-guide-body'],template=walk(guideBody).find(e=>e.tag==='pre');
  check(template?.textContent.includes('.\\ops\\vance-dropbox-setup.ps1')&&template.textContent.includes('-CallbackPort 8797 -DiscoverRoot')&&guideBody.textContent.includes('http://localhost:8797/vance-dropbox')&&guideBody.textContent.includes('PKCE')&&guideBody.textContent.includes('no refresh token')&&guideBody.textContent.includes('-ExactItemIds')&&guideBody.textContent.includes('files.metadata.read'),'exact narrow setup guide missing');
  for(const visibility of ['offline','private','unavailable'])check(studio.directoryProjection(projection(visibility)).entries.length===0,'private directory shown');
  return {literal_metadata:true,strict_direct_children_and_partial:true,empty_page:true,exact_size_no_rounding:true,no_markup_or_work_controls:true,verified_operation_bound:true,metadata_only:true,closed_setup_guide:true,private_offline_hidden:true,evidence:'production JavaScript deterministic DOM, not browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'))));
