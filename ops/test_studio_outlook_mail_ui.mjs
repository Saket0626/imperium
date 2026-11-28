// Exact production Outlook preview and directory, deterministic DOM only.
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
  const labels=section(source,'  function operationLabel(','  function stateLabel(');
  const directory=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback(');
  const document={createElement:tag=>new Element(tag)};
  const studio=new Function('document',`${nodeCode}\nconst formatDate=v=>String(v),stateLabel=v=>String(v);\n${labels}\n${renderer}\n${directory}\nreturn {providerReadPreview,directoryProjection,setupGuides,connectionBadgeId,operationLabel};`)(document);
  const folder='Private <img src=x> folder', subject='Private subject <script>do not run</script>',name='Private <img src=y> sender',address='private-sender@example.test';
  const flags={bodies_retrieved:false,attachments_retrieved:false,recipient_lists_retrieved:false,sender_identity_verified:false,recipient_authorized:false,auto_import:false};
  const folderId='AAMkFolderFixture+/==',before={folder_id:folderId,parent_folder_id:'ParentFolder123',display_name:folder,is_hidden:false,total_item_count:10,unread_item_count:4,child_folder_count:1};
  const coverage={scope:'basic-message-metadata-in-exact-selected-folder',pages:1,order:'receivedDateTime desc',continuation_reported:true,atomic_snapshot:false,message_id_type:'immutable-preference-requested',includes_bodies:false,includes_attachments:false,includes_recipient_lists:false};
  const base={provider:'outlook-mail',operation:'outlook.messages.list',verified:true,retrieved_at:'2026-11-28T12:00:00Z',data:{...flags,folder_id:folderId,folder:before,folder_after:{...before,total_item_count:11,unread_item_count:5},message_metadata_retrieved:true,max_results:5,messages:[{message_id:'Message123',parent_folder_id:folderId,subject:{text:subject,characters:[...subject].length,truncated:false},from:{display_name:name,address},received_at:'2026-11-28T12:00:00Z',is_read:false,is_draft:false}],message_count:1,unread_count:1,folder_counts_changed:true,complete:false,partial_reason:'additional-page-reported',coverage}};
  const body=studio.providerReadPreview(base,base.operation);check(body,'verified page missing');
  const text=body.textContent;
  for(const literal of [folder,subject,name,address])check(text.includes(literal),'literal metadata missing');
  check(text.includes('Partial')&&text.includes('not an atomic snapshot')&&text.includes('No message bodies')&&text.includes('not verified sender identity'),'coverage/authority disclosure missing');
  check(text.includes('Before read: 10 total items · 4 unread · 1 child folder')&&text.includes('After read: 11 total items · 5 unread')&&text.includes('Counts changed during read')&&text.includes('1 message · 1 unread'),'exact count observations missing');
  const walk=e=>[e,...e.children.flatMap(walk)];check(!walk(body).some(e=>['img','script','a','button'].includes(e.tag)),'provider content became markup or controls');
  check(studio.providerReadPreview({...base,verified:false},base.operation)===null,'unverified read displayed');
  check(studio.providerReadPreview(base,'gmail.send')===null,'wrong operation displayed');
  check(studio.providerReadPreview({...base,data:{...base.data,bodies_retrieved:true}},base.operation)===null,'broader read projected');
  check(studio.providerReadPreview({...base,data:{...base.data,complete:true}},base.operation)===null,'inconsistent coverage accepted');
  for(const change of [{message_count:2},{unread_count:0},{folder_counts_changed:false},{max_results:0},{coverage:{...coverage,includes_bodies:true}},{messages:[{...base.data.messages[0],body:'private body'}]},{messages:[{...base.data.messages[0],parent_folder_id:'OtherFolder'}]}])check(studio.providerReadPreview({...base,data:{...base.data,...change}},base.operation)===null,'invalid count, coverage, body or foreign folder accepted');
  const nullable={...base,data:{...base.data,messages:[{...base.data.messages[0],subject:null,from:null}]}};
  const nullBody=studio.providerReadPreview(nullable,base.operation);check(nullBody&&nullBody.textContent.includes('(Subject not returned)')&&nullBody.textContent.includes('Sender header not returned'),'null headers invented values');
  const meta={...base,operation:'outlook.folder.get',data:{...flags,folder_id:folderId,folder:base.data.folder,message_metadata_retrieved:false}};
  const metaBody=studio.providerReadPreview(meta,meta.operation);check(metaBody&&metaBody.textContent.includes('Folder counts can include non-message items')&&!metaBody.textContent.includes(subject),'metadata invented messages');
  check(studio.providerReadPreview({...meta,data:{...meta.data,messages:[]}},meta.operation)===null,'metadata receipt includes message data');
  const group={id:'work',label:'Work & planning'},row={namespace:'outlook-mail-read',group:'work',label:'Outlook Mail',summary:'Exact folder counts and basic message metadata',mark:'OM',authorization:'connected',reachability:'not-checked',apps:[{id:'outlook',label:'Outlook Mail',authorization:'connected'}],removable:true,setup_guide:'outlook-mail'};
  const projection=visibility=>({connection_directory:{version:'vance-connections-v1',visibility,groups:[group],entries:[row]}});
  check(studio.directoryProjection(projection('normal')).entries[0].setup_guide==='outlook-mail','closed guide missing');
  check(studio.connectionBadgeId('outlook')==='studio-outlook','wrong unique badge');
  const guide=studio.setupGuides['outlook-mail'];check(guide.command.includes('vance-outlook-mail-setup.ps1')&&guide.command.includes('-ClientId <public-guid> -TenantId consumer -DiscoverFolders')&&guide.note.includes('-ExactFolderIds')&&guide.steps.join(' ').includes('User.Read and Mail.ReadBasic')&&guide.intro.includes('does not read messages'),'closed setup guide missing');
  check(studio.directoryProjection({outlook_mail:{state:'connected'}}).entries.some(x=>x.namespace==='outlook-mail-read'&&x.authorization==='connected'),'legacy Outlook fallback missing');
  check(studio.operationLabel('outlook.folder.get')==='Read Outlook Mail folder metadata'&&studio.operationLabel('outlook.messages.list')==='Read Outlook Mail message metadata page','operation labels missing');
  for(const visibility of ['offline','private','unavailable'])check(studio.directoryProjection(projection(visibility)).entries.length===0,'private directory shown');
  return {literal_activity:true,no_metadata_markup:true,coverage_and_no_body:true,verified_operation_bound:true,metadata_only:true,guide:true,private_offline_hidden:true,evidence:'production JavaScript deterministic DOM, not browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'))));
