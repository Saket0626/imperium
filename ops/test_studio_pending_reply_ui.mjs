// Actual presentation-only pending reply block, deterministic DOM/authority seams.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(v,m)=>{if(!v)throw Error(m);};
const section=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i);check(i>=0&&j>i,'missing '+a);return s.slice(i,j);};
class Element{
  constructor(){this.hidden=false;this.disabled=false;this.textContent='';this.value='';this.focused=false;this.events=[];}
  dispatchEvent(event){this.events.push(event.type);}focus(){this.focused=true;}setSelectionRange(a,b){this.selection=[a,b];}
}
const request='a'.repeat(24),other='b'.repeat(24),text='Think over this literal message. — Å';
function fixture(source){
  const ids={};for(const id of ['studio-room','studio-pending-reply','studio-pending-phase','studio-pending-stop','studio-pending-correct','text'])ids[id]=new Element();
  ids['studio-pending-reply'].hidden=true;
  const document={hidden:false},block=section(source,'// Presentation only, outside the conversation log.','function entry(');
  const api=new Function('document','ids',`let generation=3,companyScope=0,connected=true,closed=false,pending=false,companyMuted=false,browserMute=false,priorityPending=null,submittedRequest=null,pendingReplyPresentation=null,pendingReplyRetiredRequest=null,crew=true;const el=id=>ids[id],ws={readyState:1},WebSocket={OPEN:1};let stops=0;const crewContactCurrent=()=>crew;class Event{constructor(type){this.type=type;}}function stopSpeaking(){stops++;pending=false;submittedRequest=null;clearPendingReply();}
    ${block}
    return {start(request,text,begin=true){pending=true;submittedRequest={id:request};if(begin)beginPendingReply(text);},frame(value,phase){pendingReplyFrame(value,phase);},turn(request,g){generation=g;pendingReplyFrame({request,generation:g},'preparing');},correct(){return stopPendingReply(true);},stop(){return stopPendingReply();},key:pendingReplyKey,clear:clearPendingReply,render:renderPendingReply,stops:()=>stops,state:()=>pendingReplyPresentation,set(v){if(Object.hasOwn(v,'scope'))companyScope=v.scope;if(Object.hasOwn(v,'hidden'))document.hidden=v.hidden;if(Object.hasOwn(v,'closed'))closed=v.closed;if(Object.hasOwn(v,'muted'))companyMuted=v.muted;if(Object.hasOwn(v,'priority'))priorityPending=v.priority;if(Object.hasOwn(v,'transport'))ws.readyState=v.transport;if(Object.hasOwn(v,'pending'))pending=v.pending;if(Object.hasOwn(v,'crew'))crew=v.crew;renderPendingReply();}};`)(document,ids);
  return {api,panel:ids['studio-pending-reply'],phase:ids['studio-pending-phase'],composer:ids.text,stop:ids['studio-pending-stop'],correct:ids['studio-pending-correct']};
}
export function run(source,html,css){
  const f=fixture(source),{api,panel,phase,composer}=f;
  check(panel.hidden&&api.stops()===0,'auto status/action');api.start(request,text);check(!panel.hidden&&phase.textContent==='Waiting for the session…','immediate request not shown');
  api.frame({request:other,generation:3},'long');check(phase.textContent==='Waiting for the session…','wrong request advanced');
  api.turn(request,4);check(phase.textContent==='Preparing a reply…'&&api.state().generation===4,'exact accepted turn missing');
  api.frame({request,generation:3},'long');check(phase.textContent==='Preparing a reply…','stale generation advanced');
  api.frame({request,generation:4},'long');check(phase.textContent==='Still waiting for a reply…','real host progress missing');
  api.frame({request,generation:4},'checking');check(phase.textContent==='Checking saved status…','exact status preparation not reflected');
  check(api.correct()&&api.stops()===1&&panel.hidden&&composer.value===text&&composer.focused&&composer.events.join()==='input'&&api.state()===null,'correction not exact prefill/retire');
  check(!api.correct()&&api.stops()===1,'stale correction repeated stop');api.frame({request,generation:4},'long');check(panel.hidden,'late progress resurrected');
  api.start(other,'Existing submitted message');composer.value='Unsent draft';check(api.correct()&&composer.value==='Unsent draft','correction overwrote draft');
  api.start(request,null,false);api.turn(request,5);composer.value='';check(!panel.hidden&&api.correct()&&composer.value===''&&composer.focused,'voice correction invented transcript');
  api.start(request,text);let prevented=0;const press=changes=>api.key({key:'Escape',isComposing:false,keyCode:27,repeat:false,preventDefault(){prevented++;},...changes});press({isComposing:true});press({keyCode:229});press({repeat:true});press({key:'Enter'});check(prevented===0&&!panel.hidden,'IME/repeat/other key cancelled');press({});check(prevented===1&&panel.hidden,'scoped Escape did not stop');
  for(const state of [{scope:1},{hidden:true},{closed:true},{muted:true},{priority:'mute'},{transport:3},{pending:false}]){const g=fixture(source);g.api.start(request,text);g.api.set(state);check(g.panel.hidden&&g.api.state()===null&&!g.api.stop(),'lifecycle retained pending reply');}
  const superseded=fixture(source);superseded.api.start(request,text);superseded.api.turn(request,4);superseded.api.start(other,'new');superseded.api.frame({request,generation:4},'long');check(superseded.phase.textContent==='Waiting for the session…'&&superseded.api.state().request===other,'old request affected new wait');
  const hidden=fixture(source);hidden.api.start(request,text);hidden.api.set({hidden:true});hidden.api.set({hidden:false});hidden.api.turn(request,4);check(hidden.panel.hidden&&hidden.api.state()===null,'hidden retirement rearmed delayed host ACK');hidden.api.start(other,null,false);hidden.api.turn(other,5);check(!hidden.panel.hidden&&hidden.phase.textContent==='Preparing a reply…','fresh voice turn blocked by old retired request');
  const privateTurn=fixture(source);privateTurn.api.start(request,text);privateTurn.api.set({scope:1});privateTurn.api.turn(request,4);check(privateTurn.panel.hidden&&privateTurn.api.state()===null,'scope retirement rearmed delayed old ACK');
  const block=section(source,'// Presentation only, outside the conversation log.','function entry(');check(!block.includes('setTimeout')&&!block.includes('setInterval')&&!block.includes('send({')&&!block.includes('localStorage')&&!block.includes('entry('),'fake progress or extra authority/data path');
  const submit=section(source,'function submitText(','// Only actual installed local voice descriptors');check(submit.indexOf('beginPendingReply(')<submit.indexOf("send({type:'text'"),'pending presentation not bound before send');
  const visibilityBoundary=section(source,"document.addEventListener('visibilitychange'","el('export').onclick");
  check(section(source,'function cancelCapture(','function audioPacket(').includes('clearPendingReply()')&&section(source,'function stopSpeaking(','function speak(').includes('clearPendingReply()')&&source.includes("pendingReplyFrame(value,'long')")&&source.includes('clearPendingReply();pending=false;reply=value.text')&&visibilityBoundary.includes('retireReplyCopy()')&&visibilityBoundary.includes('clearPendingReply()')&&visibilityBoundary.includes('clearOfflineReference()')&&visibilityBoundary.includes('window.VanceStudio?.clearTransientRead?.()'),'actual lifecycle/progress/response fence missing');
  check(source.includes('generation>pendingReplyPresentation.generation'),'older interruption could retire accepted newer pending request');
  check(html.indexOf('id="studio-pending-reply"')>html.indexOf('id="thread"')&&html.includes('External work is not cancelled.')&&css.includes('.pending-reply-controls button { min-height:44px;')&&!css.includes('pending-reply-mark { animation'),'accessible static status/action surface missing');
  check(source.includes("el('text').addEventListener('keydown',pendingReplyKey)")&&source.includes("el('studio-pending-reply').addEventListener('keydown',pendingReplyKey)")&&!source.includes("document.addEventListener('keydown',pendingReplyKey)"),'Escape not locally scoped');
  return {immediate_pending:true,exact_host_phase:true,no_counter_or_timer:true,correction_copy_only:true,no_draft_overwrite:true,voice_no_invented_transcript:true,scoped_escape_ime:true,scope_mute_hidden_end:true,stale_and_delayed_retired_ack_refused:true,fresh_voice_after_retirement:true,no_pseudo_message_or_authority:true,evidence:'production JS deterministic DOM, not actual browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');console.log(JSON.stringify(run(source('voice.js'),source('index.html'),source('studio.css'))));}
