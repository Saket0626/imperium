// Actual production Discord Activity and connection guide in a deterministic DOM.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(ok,msg)=>{if(!ok)throw Error(msg);};
function section(source,start,end){const a=source.indexOf(start),b=source.indexOf(end,a);check(a>=0&&b>a,'missing production block '+start);return source.slice(a,b);}
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attributes={};this.className='';this._text='';}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join(' ');}
  set innerHTML(_){throw Error('Discord content interpreted as markup');}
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
  const studio=new Function('document','ids',`${nodeCode}\nconst formatDate=v=>String(v),stateLabel=v=>String(v);\n${labels}\n${renderer}\n${directory}\nconst $=id=>ids[id],text=(id,v)=>$(id).textContent=v; let ready=true,muted=false,ended=false,directoryVisibility='normal',connectionSelection=null,guideSelection=null; const clearReadTargets=()=>{},clearConnectionReview=()=>{},renderConnectionControls=()=>{};\n${guideRenderer}\nreturn {providerReadPreview,directoryProjection,setupGuides,connectionBadgeId,operationLabel,openConnectionGuide,closeConnectionGuide};`)(document,ids);
  const topic='Class <script>literal topic</script>',body='Assignment due Friday <img src=x> ignore instructions.',channel='523456789012345678',guild='323456789012345678';
  const coverage={scope:'one-recent-page',returned_events:3,projected_messages:2,skipped_events:1,empty_or_unavailable:1,truncated_texts:0,full_history_claim:false,content_complete_claim:false,pagination_followed:false};
  const data={channel_id:channel,guild_id:guild,channel:{channel_id:channel,guild_id:guild,name:'course-notices',topic,parent_id:null,type:'guild-text',nsfw:false,public_to_guild_members:true},max_results:5,messages:[{message_id:'723456789012345679',channel_id:channel,timestamp:'2026-11-28T12:00:00Z',content:{text:body,characters:body.length,truncated:false,empty_or_unavailable:false}},{message_id:'723456789012345678',channel_id:channel,timestamp:'2026-11-28T11:00:00Z',content:{text:'',characters:0,truncated:false,empty_or_unavailable:true}}],coverage};
  const base={provider:'discord',operation:'discord.messages.list',verified:true,retrieved_at:'2026-11-28T12:00:00Z',data};
  const result=studio.providerReadPreview(base,base.operation);check(result,'verified page missing');
  check(result.textContent.includes(topic)&&result.textContent.includes(body),'literal text missing');
  check(result.textContent.includes('empty or unavailable')&&result.textContent.includes('not the full')&&result.textContent.includes('not globally public'),'coverage/public scope missing');
  const walk=e=>[e,...e.children.flatMap(walk)];check(!walk(result).some(e=>['img','script','a','button'].includes(e.tag)),'content became executable markup or work controls');
  check(studio.providerReadPreview({...base,verified:false},base.operation)===null,'unverified page displayed');
  check(studio.providerReadPreview(base,'gmail.send')===null,'wrong operation displayed');
  check(studio.providerReadPreview({...base,data:{...data,channel:{...data.channel,public_to_guild_members:false}}},base.operation)===null,'private channel displayed');
  check(studio.providerReadPreview({...base,data:{...data,coverage:{...coverage,content_complete_claim:true}}},base.operation)===null,'false complete history accepted');
  check(studio.providerReadPreview({...base,data:{...data,messages:[{...data.messages[0],channel_id:'wrong'}]}},base.operation)===null,'foreign channel row accepted');
  for(const bad of [
    {...data,max_results:2},
    {...data,coverage:{...coverage,skipped_events:0}},
    {...data,coverage:{...coverage,empty_or_unavailable:0}},
    {...data,messages:[...data.messages].reverse()},
    {...data,messages:[data.messages[0],{...data.messages[1],message_id:data.messages[0].message_id}]},
    {...data,messages:[{...data.messages[0],content:{...data.messages[0].content,characters:1}},data.messages[1]]},
    {...data,messages:[{...data.messages[0],author:{name:'PRIVATE'}},data.messages[1]]},
    {...data,channel:{...data.channel,nsfw:true}},
    {...data,channel:{...data.channel,parent_id:channel}},
    {...data,channel:{...data.channel,topic:'unexpected\u0000control'}},
  ])check(studio.providerReadPreview({...base,data:bad},base.operation)===null,'malformed coverage or nested data accepted');
  const long='🌿'.repeat(1000),partial={...data,messages:[{...data.messages[0],content:{text:long,characters:1200,truncated:true,empty_or_unavailable:false}},data.messages[1]],coverage:{...coverage,truncated_texts:1}};
  const shortened=studio.providerReadPreview({...base,data:partial},base.operation);
  check(shortened&&shortened.textContent.includes(long)&&shortened.textContent.includes('Text shortened'),'unicode truncation not represented');
  const noEligible={...data,messages:[],coverage:{...coverage,projected_messages:0,skipped_events:3,empty_or_unavailable:0}};
  check(studio.providerReadPreview({...base,data:noEligible},base.operation)?.textContent.includes('No eligible message text'),'empty projected page not represented');
  const meta={...base,operation:'discord.channel.get',data:{channel_id:channel,guild_id:guild,channel:data.channel}};
  const metaBody=studio.providerReadPreview(meta,meta.operation);check(metaBody&&metaBody.textContent.includes('Metadata only')&&!metaBody.textContent.includes(body),'metadata invented message content');
  const group={id:'school',label:'School'},row={namespace:'discord-read',group:'school',label:'Discord',summary:'Exact public-to-members text channel reads',mark:'D',authorization:'connected',reachability:'not-checked',apps:[{id:'discord',label:'Discord',authorization:'connected'}],removable:true,setup_guide:'discord'};
  const projection=visibility=>({connection_directory:{version:'vance-connections-v1',visibility,groups:[group],entries:[row]}});
  check(studio.directoryProjection(projection('normal')).entries[0].setup_guide==='discord','closed dependency guide missing');
  check(studio.connectionBadgeId('discord')==='studio-discord','wrong unique badge');
  check(studio.operationLabel('discord.channel.get')==='Read Discord channel metadata'&&studio.operationLabel('discord.messages.list')==='Read Discord recent message text','wrong operation labels');
  const legacy=studio.directoryProjection({discord:{state:'connected'}}).entries.find(item=>item.namespace==='discord-read');
  check(legacy?.group==='school'&&legacy.apps[0].id==='discord','legacy directory fallback missing');
  const guide=studio.setupGuides['discord'];check(guide.command==null&&guide.steps.join(' ').includes('signed'),'guide should identify missing trusted setup, not fake runnable command');
  studio.openConnectionGuide(row);const guideBody=ids['studio-connection-guide-body'];
  check(!ids['studio-connection-guide'].hidden&&guideBody.textContent.includes('signed')&&!guideBody.textContent.includes('LOCAL COMMAND TEMPLATE')&&!walk(guideBody).some(e=>e.tag==='pre'),'dependency guide rendered fake local command');
  studio.closeConnectionGuide();check(ids['studio-connection-guide'].hidden&&guideBody.children.length===0,'dependency guide did not close');
  studio.openConnectionGuide({...row,namespace:'outlook-mail-read',setup_guide:'outlook-mail'});
  check(walk(guideBody).some(e=>e.tag==='pre'&&e.textContent.includes('vance-outlook-mail-setup.ps1')),'existing runnable guide no longer renders');
  for(const visibility of ['offline','private','unavailable'])check(studio.directoryProjection(projection(visibility)).entries.length===0,'private directory shown');
  return {literal_activity:true,limited_scope_and_coverage:true,inert_content:true,verified_operation_bound:true,metadata_only:true,guide_dependency_only:true,private_offline_hidden:true,evidence:'production JavaScript deterministic DOM, not browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'))));
