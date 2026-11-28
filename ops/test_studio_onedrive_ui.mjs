// Strict inert OneDrive Activity preview and local-only setup guide.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(ok,msg)=>{if(!ok)throw Error(msg);};
const block=(source,a,b)=>{const start=source.indexOf(a),end=source.indexOf(b,start);check(start>=0&&end>start,'missing actual source '+a);return source.slice(start,end);};
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attributes={};this._text='';}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(x=>x.textContent).join(' ');}
  set innerHTML(_){throw Error('OneDrive source rendered as markup');}
  append(...v){this.children.push(...v);}
  replaceChildren(...v){this._text='';this.children=v;}
  setAttribute(k,v){this.attributes[k]=v;}
  scrollIntoView(){}
}
export function run(source){
  const node=block(source,'  const node =','  function stopMicCheck()'),renderer=block(source,'  function providerReadPreview(','  function scheduleRefresh()'),directory=block(source,'  const directoryStateLabels=','  function renderDirectoryFallback('),guide=block(source,'  function closeConnectionGuide()','  const setupNeeded=');
  const document={createElement:tag=>new Element(tag)},ids=Object.fromEntries(['studio-connection-guide','studio-connection-guide-title','studio-connection-guide-body'].map(id=>[id,new Element('div')]));
  const s=new Function('document','ids',`${node}\nconst formatDate=v=>String(v),operationLabel=v=>String(v),stateLabel=v=>String(v);\n${renderer}\n${directory}\nconst $=id=>ids[id],text=(id,v)=>$(id).textContent=v;let ready=true,muted=false,ended=false,directoryVisibility='normal',connectionSelection=null,guideSelection=null;const clearReadTargets=()=>{},clearConnectionReview=()=>{},renderConnectionControls=()=>{};\n${guide}\nreturn {providerReadPreview,directoryProjection,openConnectionGuide,connectionBadgeId};`)(document,ids);
  const itemId='0123ExactFolder',childId='0123ChildFile',driveId='b!ExactFixtureOwnedDrive',subject='11111111-1234-4abc-8def-111111111111',stamp='2026-11-28T12:00:00.1234567Z';
  const label=text=>({text,characters:[...text].length,truncated:false});
  const item={item_id:itemId,drive_id:driveId,kind:'folder',name:label('Folder <img src=x>'),size_bytes:'123',modified_at:stamp,child_count:4};
  const meta={item_id:itemId,drive_id:driveId,microsoft_subject:subject,drive:{drive_id:driveId,drive_type:'business',owner_subject:subject},item,children_retrieved:false,contents_retrieved:false,remote_items_retrieved:false,download_links_retrieved:false,recipient_authorized:false,auto_import:false};
  const row={item_id:childId,drive_id:driveId,parent_item_id:itemId,kind:'file',name:label('File <script>literal</script> 📚'),size_bytes:'9007199254740993',modified_at:stamp,child_count:null};
  const coverage={scope:'immediate-visible-file-folder-metadata-in-exact-folder',pages:1,order:'provider-returned',continuation_reported:true,atomic_snapshot:false,includes_contents:false,includes_remote_items:false,includes_links:false,recursive:false,total_verified:false};
  const data={...meta,children_retrieved:true,items:[row],item_count:1,max_results:2,coverage,complete:false,partial_reason:'additional-page-reported'};
  const preview=(operation,data,verified=true)=>s.providerReadPreview({operation,provider:'onedrive',verified,retrieved_at:stamp,data},operation),read=d=>preview('onedrive.folder.list',d),walk=e=>[e,...e.children.flatMap(walk)];
  const metadata=preview('onedrive.item.get',meta),page=read(data);
  check(metadata&&metadata.textContent.includes(item.name.text)&&metadata.textContent.includes('no folder children retrieved'),'missing metadata-only evidence');
  check(page&&page.textContent.includes(row.name.text)&&page.textContent.includes('9007199254740993 bytes')&&page.textContent.includes(stamp)&&page.textContent.includes('reported another page')&&page.textContent.includes('Not a verified folder total'),'exact literal partial evidence missing');
  check(![...walk(metadata),...walk(page)].some(x=>['img','script','svg','a','button'].includes(x.tag)),'active provider content');
  for(const change of [{atomic_snapshot:true},{includes_contents:true},{includes_remote_items:true},{includes_links:true},{recursive:true},{total_verified:true},{pages:2}])check(read({...data,coverage:{...coverage,...change}})===null,'false coverage');
  for(const change of [{parent_item_id:childId},{drive_id:'OtherDrive'},{item_id:itemId},{item_id:'root'},{child_count:0},{modified_at:'2026-02-30T12:00:00Z'},{size_bytes:9007199254740993},{size_bytes:'01'},{size_bytes:'9223372036854775808'},{downloadUrl:'private'},{name:{...row.name,characters:1}}])check(read({...data,items:[{...row,...change}]})===null,'bad child '+JSON.stringify(change));
  for(const change of [{drive:{...meta.drive,owner_subject:'other'}},{complete:true},{item_count:2},{max_results:26},{items:[row,row],item_count:2},{download_links_retrieved:true}])check(read({...data,...change})===null,'forged evidence');
  check(preview('onedrive.folder.list',data,false)===null&&preview('onedrive.item.get',{...meta,items:[]})===null,'unverified/mixed mode');
  const entry={namespace:'onedrive-read',label:'OneDrive',group:'work',summary:'Exact owned file/folder metadata and bounded folder page',mark:'OD',authorization:'connected',apps:[{id:'onedrive',label:'OneDrive',authorization:'connected'}],removable:true,setup_guide:'onedrive'};
  const dir=visibility=>({connection_directory:{version:'vance-connections-v1',visibility,groups:[{id:'work',label:'Work & planning'}],entries:[entry]}});
  const projected=s.directoryProjection(dir('normal')).entries[0];check(projected.setup_guide==='onedrive'&&s.connectionBadgeId('onedrive')==='studio-onedrive','wrong guide/badge');
  s.openConnectionGuide(projected);const content=ids['studio-connection-guide-body'].textContent;
  check(content.includes('vance-onedrive-setup.ps1')&&content.includes('-ExactItemIds')&&content.includes('Files.Read')&&content.includes('http://localhost/vance-onedrive'),'exact setup missing');
  for(const scope of ['private','offline','unavailable'])check(s.directoryProjection(dir(scope)).entries.length===0,'private directory displayed');
  return {metadata_only:true,literal_inert:true,precise_time_and_size:true,partial_coverage:true,forged_evidence_refused:true,guide:true,privacy:true,evidence:'production JS deterministic DOM, no carrier/provider/browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'))));
