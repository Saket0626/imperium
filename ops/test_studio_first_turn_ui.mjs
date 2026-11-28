// Production starter projection and interaction in a minimal deterministic DOM.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(condition,message)=>{if(!condition)throw Error(message);};
const section=(source,start,end)=>{const a=source.indexOf(start),b=source.indexOf(end,a);check(a>=0&&b>a,'missing production source '+start);return source.slice(a,b);};
class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.hidden=false;this.disabled=false;this.value='';this._text='';this.attributes={};this.listeners={};this.events=[];this.focused=false;}
  set textContent(value){this._text=String(value);this.children=[];}
  get textContent(){return this._text+this.children.map(child=>child.textContent).join(' ');}
  get childElementCount(){return this.children.length;}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this._text='';this.children=children;}
  setAttribute(key,value){this.attributes[key]=String(value);}
  addEventListener(name,callback){this.listeners[name]=callback;}
  dispatchEvent(event){this.events.push(event.type);this.listeners[event.type]?.(event);}
  click(){this.listeners.click?.({});}
  focus(){this.focused=true;}
  setSelectionRange(start,end){this.selection=[start,end];}
}
function fixture(source){
  const ids={};
  for(const id of ['studio-room','send','text','thread','studio-action-region','work-progress','transcript-shadow','partial','studio-starters','studio-starter-list'])ids[id]=new Element();
  for(const id of ['studio-action-region','work-progress','transcript-shadow','studio-starters'])ids[id].hidden=true;
  const document={hidden:false,createElement:tag=>new Element(tag)};
  class Event{constructor(type,options){this.type=type;this.bubbles=options?.bubbles===true;}}
  const code=section(source,'  const starterExamples=','  function styleControl(');
  const node=section(source,'  const node =','  function stopMicCheck()');
  const view=new Function('document','Event','ids',`const $=id=>ids[id];${node}\nlet ready=false, ended=false, muted=false, latestScope=-1, starterIdle=null, starterContext=null, startersRetired=false;\n${code}\nreturn {starterProjection,starterVisible,admitStarters,syncStarters,retireStarters,state(value){if(Object.hasOwn(value,'ready'))ready=value.ready;if(Object.hasOwn(value,'ended'))ended=value.ended;if(Object.hasOwn(value,'muted'))muted=value.muted;if(Object.hasOwn(value,'scope'))latestScope=value.scope;if(Object.hasOwn(value,'idle'))starterIdle=()=>value.idle;syncStarters();}};`)(document,Event,ids);
  return {ids,document,view};
}
const ready=(options={})=>({type:'ready',company:{active:false,scope:4},studio:{scope:4,enabled:true,account_kind:'owner'},local_reminders:true,...options});
export function run(source,voice,html,css){
  const normal=fixture(source),{ids,view,document}=normal;
  check(ids['studio-starters'].hidden,'connecting shows starters');
  const projection=view.starterProjection(ready());
  check(projection.mode==='normal'&&projection.examples.map(x=>x.title).join('|')==='Think it through|Draft a message|Make a reminder','normal examples incorrect');
  const fallback=view.starterProjection(ready({local_reminders:false}));
  check(fallback.examples[2].prompt==='What time is it?','unavailable reminder advertised');
  const offline=view.starterProjection(ready({studio:{scope:4,enabled:true,account_kind:'owner',offline:true},local_reminders:false}));
  check(offline.mode==='offline'&&offline.examples[2].prompt==='What time is it?','offline examples infer connected service');
  const company=view.starterProjection(ready({company:{active:true,scope:4,context:'PRIVATE_CONTEXT_LITERAL',muted:false}}));
  check(company.mode==='company'&&company.examples.map(x=>x.prompt).join('|')==='Could you keep me company for a moment?|Short game|Company guide privacy','private examples incorrect');
  check(!JSON.stringify(company).includes('PRIVATE_CONTEXT_LITERAL'),'private name leaked to suggestions');
  for(const bad of [ready({company:{scope:4}}),ready({company:{active:false,scope:3}}),ready({company:{active:true,scope:4,muted:true}}),ready({priority_pending:'pending'}),ready({studio:{scope:4,enabled:false,account_kind:'owner'}}),ready({studio:{scope:4,enabled:true,account_kind:'unknown'}})])check(view.starterProjection(bad)===null,'unsafe starter admission');
  view.state({ready:true,scope:4,idle:false});view.admitStarters(ready());
  check(ids['studio-starters'].hidden,'media busy starter visible');
  view.state({idle:true});check(!ids['studio-starters'].hidden,'authenticated empty starter not offered');
  const cards=ids['studio-starter-list'].children;
  check(cards.length===3&&cards.every(card=>card.tag==='button'&&card.type==='button'),'starter is not a real keyboard button');
  check(cards.every(card=>card.attributes['aria-label']?.startsWith('Copy example to message field:')),'missing accessible action label');
  check(ids.thread.childElementCount===0,'starter inserted into live thread log');
  // A stale DOM click must not overwrite user text or activate while busy.
  ids.text.value='Unsent user-authored content';view.syncStarters();cards[1].click();
  check(ids.text.value==='Unsent user-authored content'&&ids['studio-starters'].hidden,'starter overwrote unsent input');
  ids.text.value='';view.state({idle:false});cards[1].click();check(ids.text.value==='','busy starter filled composer');
  view.state({idle:true});cards[1].click();
  check(ids.text.value===projection.examples[1].prompt&&ids.text.focused&&ids.text.selection[1]===ids.text.value.length,'exact editable prompt or focus missing');
  check(ids.text.events.join(',')==='input'&&ids.thread.childElementCount===0&&ids['studio-starters'].hidden,'starter caused a turn or remains while editing');
  ids.text.value='';view.syncStarters();check(!ids['studio-starters'].hidden,'clear composer does not restore idle examples');
  for(const surface of ['studio-action-region','work-progress','transcript-shadow']){
    ids[surface].hidden=false;view.syncStarters();check(ids['studio-starters'].hidden,'starter overlays '+surface);ids[surface].hidden=true;view.syncStarters();
  }
  ids.partial.textContent='Speech transcript';view.syncStarters();check(ids['studio-starters'].hidden,'starter overlays partial speech');ids.partial.textContent='';
  document.hidden=true;view.syncStarters();check(ids['studio-starters'].hidden,'background page starter visible');document.hidden=false;
  ids.thread.append(new Element());view.syncStarters();check(ids['studio-starters'].hidden,'starter overlays real conversation');ids.thread.replaceChildren();
  view.state({scope:5});check(ids['studio-starters'].hidden,'stale scope visible');
  view.retireStarters();view.state({scope:4,ready:true,idle:true,muted:false,ended:false});view.admitStarters(ready());cards[0].click();
  check(ids['studio-starters'].hidden&&ids['studio-starter-list'].childElementCount===0&&ids.text.value==='','retired starter revived or stale click worked');
  const privateRoom=fixture(source);privateRoom.view.state({ready:true,scope:4,idle:true});privateRoom.view.admitStarters(ready({company:{active:true,scope:4,muted:false}}));
  check(privateRoom.ids['studio-starter-list'].children.length===3&&!privateRoom.ids['studio-starters'].hidden,'private first turn missing');
  privateRoom.view.state({muted:true});check(privateRoom.ids['studio-starters'].hidden,'mute did not hide');
  privateRoom.view.retireStarters();privateRoom.view.state({muted:false,ended:true});check(privateRoom.ids['studio-starters'].hidden&&privateRoom.ids['studio-starter-list'].childElementCount===0,'ended private starter retained');
  check(section(voice,'function submitText(','function loadVoices(').indexOf('retireStarters')<section(voice,'function submitText(','function loadVoices(').indexOf("send({type:'text'"),'typed send does not retire before send');
  check(section(voice,'function clearPrivateMedia(','function requestPriorityMute(').includes('retireStarters'),'privacy controller does not retire');
  check(voice.includes('transcriptReview===null&&!replyIsPlaying()')&&voice.includes('setStarterIdle?.'),'actual transport/media fence missing');
  check(section(source,'  function end(){','  // Capture phase').includes('retireStarters')&&source.includes("button('setup-again'")&&source.includes("$('priority').addEventListener('click',()=>{muted=true;retireStarters()"),'end/priority lifecycle missing');
  check(/id="thread"[^>]+role="log"[^>]*><\/div>\s*<section id="studio-starters"[^>]*hidden/.test(html),'starter is inside live log or not initially hidden');
  check(css.includes('.starter-card')&&css.includes('prefers-reduced-motion:reduce) { .starter-card { transition: none; }')&&css.includes('max-width:550px'),'mobile/reduced-motion styling absent');
  return {normal:true,offline:true,private:true,scope_bound:true,editable_only:true,no_auto_send:true,keyboard_button:true,media_and_composer_fenced:true,retirement_and_stale_click:true,separate_live_log:true,source_mobile_reduced_motion:true,evidence:'production JS deterministic DOM; not actual browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');
  console.log(JSON.stringify(run(source('studio.js'),source('voice.js'),source('index.html'),source('studio.css'))));
}
