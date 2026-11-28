// Production Slides Activity preview and closed local setup guide.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(ok,msg)=>{if(!ok)throw Error(msg);};
function section(source,start,end){const a=source.indexOf(start),b=source.indexOf(end,a);check(a>=0&&b>a,'missing source '+start);return source.slice(a,b);}
class Element{
  constructor(tag){this.tag=tag;this.children=[];this.attributes={};this.className='';this._text='';}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join(' ');}
  set innerHTML(_){throw Error('Slides content interpreted as markup');}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this._text='';this.children=children;}
  setAttribute(k,v){this.attributes[k]=v;}
  scrollIntoView(){}
}
export function run(source){
  const nodeCode=section(source,'  const node =','  function stopMicCheck()'),renderer=section(source,'  function providerReadPreview(','  function scheduleRefresh()'),directory=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback('),guide=section(source,'  function closeConnectionGuide()','  const setupNeeded='),labels=section(source,'  function operationLabel(','  function stateLabel(');
  const document={createElement:tag=>new Element(tag)},ids=Object.fromEntries(['studio-connection-guide','studio-connection-guide-title','studio-connection-guide-body'].map(id=>[id,new Element('div')]));
  const s=new Function('document','ids',`${nodeCode}\nconst formatDate=v=>String(v),stateLabel=v=>String(v);\n${labels}\n${renderer}\n${directory}\nconst $=id=>ids[id],text=(id,v)=>$(id).textContent=v;let ready=true,muted=false,ended=false,directoryVisibility='normal',connectionSelection=null,guideSelection=null;const clearReadTargets=()=>{},clearConnectionReview=()=>{},renderConnectionControls=()=>{};\n${guide}\nreturn {providerReadPreview,directoryProjection,setupGuides,connectionBadgeId,operationLabel,openConnectionGuide};`)(document,ids);
  const presentation_id='DeckFixture_A123',page_id='page:Fixture_55',title='Private <img src=x> classroom',text='Text <script>literal</script> 📚\n';
  const summary={presentation_id,title:{text:title,characters:[...title].length,truncated:false},revision_id:null,slide_count:1};
  const slide={page_id,ordinal:1,is_skipped:false};
  const meta={presentation_id,presentation:summary,slides:[slide],coverage:{scope:'title-revision-and-ordered-slide-ids',provider_slide_count:1,projected_slide_ids:1,omitted_slide_ids:0,title_truncated:false,full_deck_claim:false,atomic_snapshot:false,content_requested:false},complete:true,partial_reason:null};
  const part={text,characters:[...text].length,truncated:false},row={shape_id:'shape:Fixture_01',element_ordinal:1,start_index:0,end_index:text.length,text:part};
  const coverage={scope:'direct-top-level-shape-text-runs-only',visual_order_claim:false,full_slide_text_claim:false,notes_comments_styles_links_images_requested:false,nested_or_inherited_text_requested:false,atomic_snapshot:false,elements_returned:1,elements_with_literal_runs:1,elements_without_literal_runs:0,descriptors_returned:1,non_run_descriptors:0,literal_runs_returned:1,projected_runs:1,omitted_runs:0,truncated_runs:0,literal_characters_returned:part.characters,projected_characters:part.characters,omitted_characters:0};
  const page={presentation_id,presentation:summary,page_id,membership:{...slide,slide_count:1,list_sha256:'a'.repeat(64)},page:{page_id,page_type_observed:'SLIDE',membership_verified:true,is_skipped:false,revision_id:null,revision_state:'not-provided',runs:[row],coverage},complete:false,partial_reason:'direct-shape-text-only'};
  const preview=(operation,data,verified=true)=>s.providerReadPreview({operation,provider:'google-slides',verified,retrieved_at:'2026-11-28T10:00:00Z',data},operation);
  const m=preview('slides.presentation.get',meta),p=preview('slides.page.read',page),walk=e=>[e,...e.children.flatMap(walk)];
  check(m&&m.textContent.includes(title)&&m.textContent.includes(page_id)&&m.textContent.includes('Metadata only; no slide text was read'),'metadata preview missing/literal wrong');
  check(p&&p.textContent.includes(text)&&p.textContent.includes('direct top-level shape text only')&&p.textContent.includes('did not provide a revision ID'),'partial direct text missing');
  check(![...walk(m),...walk(p)].some(e=>['img','script','svg','a','button'].includes(e.tag)),'provider content became markup or work control');
  check(preview('slides.page.read',page,false)===null&&s.providerReadPreview({operation:'slides.presentation.get',provider:'google-slides',verified:true,data:page},'slides.page.read')===null,'unverified or wrong operation preview');
  for(const fields of [{full_slide_text_claim:true},{visual_order_claim:true},{atomic_snapshot:true},{notes_comments_styles_links_images_requested:true},{nested_or_inherited_text_requested:true},{projected_runs:2},{omitted_characters:1}])check(preview('slides.page.read',{...page,page:{...page.page,coverage:{...coverage,...fields}}})===null,'forged page coverage '+JSON.stringify(fields));
  const changed={...row,end_index:text.length-1};check(preview('slides.page.read',{...page,page:{...page.page,runs:[changed]}})===null,'wrong UTF16 range accepted');
  check(preview('slides.page.read',{...page,page:{...page.page,page_id:'other:Slide'}})===null,'wrong page identity');
  check(preview('slides.presentation.get',{...meta,coverage:{...meta.coverage,content_requested:true}})===null,'metadata claims content');
  check(preview('slides.page.read',{...page,complete:true})===null,'full-slide completion claim accepted');
  const entry={namespace:'google-slides-read',group:'work',label:'Google Slides',authorization:'connected',summary:'Exact presentation metadata and admitted direct slide text',mark:'GL',apps:[{id:'slides',label:'Google Slides',authorization:'connected'}],removable:true,setup_guide:'google-slides'};
  const projection=visibility=>({connection_directory:{version:'vance-connections-v1',visibility,groups:[{id:'work',label:'Work & planning'}],entries:[entry]}});
  const projected=s.directoryProjection(projection('normal')).entries[0];check(projected.setup_guide==='google-slides'&&s.connectionBadgeId('slides')==='studio-slides','wrong directory guide/ID');
  s.openConnectionGuide(projected);const body=ids['studio-connection-guide-body'].textContent;
  check(body.includes('vance-google-slides-setup.ps1')&&body.includes('-PickPages')&&body.includes('-MetadataOnly')&&body.includes('-PageId')&&body.includes('presentations.readonly'),'closed local setup guide missing');
  for(const v of ['private','offline','unavailable'])check(s.directoryProjection(projection(v)).entries.length===0,'private directory visible');
  return {metadata_only:true,direct_activity:true,markup_inert:true,utf16_and_parent_bound:true,partial_flags:true,verified_operation_bound:true,owner_local_guide:true,private_offline_hidden:true,evidence:'actual production JS deterministic DOM; not Chromium'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio.js',import.meta.url),'utf8'))));
