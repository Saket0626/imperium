// Exact UTC metadata, sensitive title redaction and partial coverage in Activity.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const assert=(ok,msg)=>{if(!ok)throw Error(msg);};
const block=(source,a,b)=>{const start=source.indexOf(a),end=source.indexOf(b,start);assert(start>=0&&end>start,'missing actual source '+a);return source.slice(start,end);};
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attributes={};this._text='';}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(x=>x.textContent).join(' ');}
  set innerHTML(_){throw Error('Calendar data rendered as HTML');}
  append(...v){this.children.push(...v);}
  replaceChildren(...v){this._text='';this.children=v;}
  setAttribute(k,v){this.attributes[k]=v;}
  scrollIntoView(){}
}
export function run(source){
  const node=block(source,'  const node =','  function stopMicCheck()'),renderer=block(source,'  function providerReadPreview(','  function scheduleRefresh()'),directory=block(source,'  const directoryStateLabels=','  function renderDirectoryFallback('),guide=block(source,'  function closeConnectionGuide()','  const setupNeeded=');
  const document={createElement:tag=>new Element(tag)},ids=Object.fromEntries(['studio-connection-guide','studio-connection-guide-title','studio-connection-guide-body'].map(id=>[id,new Element('div')]));
  const s=new Function('document','ids',`${node}\nconst formatDate=v=>String(v),operationLabel=v=>String(v),stateLabel=v=>String(v);\n${renderer}\n${directory}\nconst $=id=>ids[id],text=(id,v)=>$(id).textContent=v;let ready=true,muted=false,ended=false,directoryVisibility='normal',connectionSelection=null,guideSelection=null;const clearReadTargets=()=>{},clearConnectionReview=()=>{},renderConnectionControls=()=>{};\n${guide}\nreturn {providerReadPreview,directoryProjection,openConnectionGuide,connectionBadgeId};`)(document,ids);
  const cal={calendar_id:'AAMkCalendarFixture+/==',name:'Study <img src=x> calendar',is_default:false,is_shared_with_me:false};
  const meta={calendar_id:cal.calendar_id,calendar:cal,event_metadata_retrieved:false,bodies_retrieved:false,attendees_retrieved:false,joins_retrieved:false,availability_verified:false,recipient_authorized:false,auto_import:false};
  const name='Meeting <script>literal</script> 📚',subject={text:name,characters:[...name].length,truncated:false};
  const utc=date_time=>({date_time,time_zone:'UTC'});
  const row={event_id:'EventFixture_1==',subject,subject_redacted:false,start:utc('2026-11-28T08:00:00.1234567'),end:utc('2026-11-28T09:00:00.1234568'),is_all_day:false,is_cancelled:false,show_as:'busy',event_type:'occurrence',sensitivity:'normal'};
  const privateRow={...row,event_id:'EventFixture_2==',subject:null,subject_redacted:true,is_all_day:true,is_cancelled:true,show_as:'free',event_type:'exception',sensitivity:'private'};
  const coverage={scope:'calendar-view-basic-event-metadata-in-exact-window',pages:1,order:'provider-returned',continuation_reported:true,atomic_snapshot:false,includes_bodies:false,includes_attendees:false,includes_joins:false,recurrence_expanded_locally:false,availability_verified:false,response_time_zone:'UTC',all_day_local_dates_inferred:false};
  const data={...meta,calendar_after:cal,event_metadata_retrieved:true,events:[row,privateRow],event_count:2,coverage,complete:false,partial_reason:'additional-page-reported',start_at:'2026-11-28T00:00:00-06:00',end_at:'2026-11-29T00:00:00-06:00',max_results:2};
  const preview=(operation,data,verified=true)=>s.providerReadPreview({operation,provider:'outlook-calendar',verified,retrieved_at:'2026-11-28T12:00:00Z',data},operation),read=d=>preview('outlook-calendar.events.list',d);
  const metadata=preview('outlook-calendar.calendar.get',meta),page=read(data),walk=e=>[e,...e.children.flatMap(walk)];
  assert(metadata&&metadata.textContent.includes(cal.name)&&metadata.textContent.includes('events were not retrieved'),'metadata preview missing');
  assert(page&&page.textContent.includes(name)&&page.textContent.includes('08:00:00.1234567 UTC')&&page.textContent.includes('09:00:00.1234568 UTC'),'exact UTC precision or literal title missing');
  assert(page.textContent.includes('Subject withheld')&&page.textContent.includes('cancelled')&&page.textContent.includes('local date not inferred'),'sensitive/cancelled/all-day state missing');
  assert(page.textContent.includes('additional page reported and not retrieved')&&page.textContent.includes('not a verified schedule or availability calculation'),'partial no-availability disclosure missing');
  assert(![...walk(metadata),...walk(page)].some(x=>['img','script','svg','a','button'].includes(x.tag)),'provider data became active markup/work');
  for(const change of [{availability_verified:true},{includes_bodies:true},{includes_attendees:true},{includes_joins:true},{atomic_snapshot:true},{all_day_local_dates_inferred:true},{pages:2}])assert(read({...data,coverage:{...coverage,...change}})===null,'forged coverage accepted');
  const invalidRows=[{...privateRow,subject},{...row,start:utc('2026-11-28T09:00:00.1234569')},{...row,start:utc('2026-02-30T08:00:00')},{...row,start:{...row.start,time_zone:'Central Standard Time'}},{...row,event_type:'seriesMaster'},{...row,organizer:'private'}];
  for(const bad of invalidRows)assert(read({...data,events:[row,{...bad,event_id:'EventFixture_3=='}]})===null,'invalid row accepted '+JSON.stringify(bad));
  assert(read({...data,events:[{...row,start:utc('2026-11-29T06:00:00'),end:utc('2026-11-29T06:00:00')}],event_count:1})===null,'outside exact window accepted');
  assert(read({...data,complete:true})===null&&preview('outlook-calendar.events.list',data,false)===null,'false complete/unverified result');
  assert(preview('outlook-calendar.calendar.get',{...meta,events:[]})===null,'forged metadata operation content');
  const entry={namespace:'outlook-calendar-read',label:'Outlook Calendar',group:'work',summary:'Exact calendar metadata and bounded events',mark:'OC',authorization:'connected',apps:[{id:'outlook-calendar',label:'Outlook Calendar',authorization:'connected'}],removable:true,setup_guide:'outlook-calendar'};
  const directoryFor=visibility=>({connection_directory:{version:'vance-connections-v1',visibility,groups:[{id:'work',label:'Work & planning'}],entries:[entry]}});
  const projected=s.directoryProjection(directoryFor('normal')).entries[0];assert(projected.setup_guide==='outlook-calendar'&&s.connectionBadgeId('outlook-calendar')==='studio-outlook-calendar','wrong exact guide/badge');
  s.openConnectionGuide(projected);const content=ids['studio-connection-guide-body'].textContent;
  assert(content.includes('vance-outlook-calendar-setup.ps1')&&content.includes('-DiscoverCalendars')&&content.includes('-ExactCalendarIds')&&content.includes('Calendars.ReadBasic'),'exact setup guide missing');
  for(const visibility of ['private','offline','unavailable'])assert(s.directoryProjection(directoryFor(visibility)).entries.length===0,'private directory displayed');
  return {metadata_only:true,precise_utc:true,sensitive_subject_redacted:true,partial_no_availability:true,literal_inert:true,coverage_and_window_guards:true,closed_guide:true,private_offline_hidden:true,evidence:'production JS deterministic DOM, no carrier/provider/browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'))));
