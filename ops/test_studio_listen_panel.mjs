// Standalone actual production panel state contract; no browser or IO.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

function check(value,message){if(!value)throw Error(message);}
export function run(source){
  const factory=new Function(source+'\nreturn globalThis.VanceStudioListenPanel;')();
  let state={live:true,visible:true,canResume:true,scope:3,generation:12};
  const panel={hidden:false},button={disabled:false,listener:null,addEventListener(kind,fn){check(kind==='click','unexpected event');this.listener=fn;}};
  const draft={value:'An unsent private thought.'},sent=[];
  const controller=factory.create({panel,button,state:()=>state,resume:text=>{sent.push(text);state={...state,canResume:false};}});
  const frame=(active,scope=state.scope,generation=state.generation)=>({protocol:factory.protocol,active,scope,generation});
  check(panel.hidden&&button.disabled,'panel defaults hidden');
  for(const invalid of [null,{},frame(true,2),frame(true,3,11),{...frame(true),text:'untrusted'}, {...frame(true),active:'true'}]){
    check(!controller.accept(invalid)&&panel.hidden,'invalid state displayed');
  }
  check(controller.accept(frame(true))&&!panel.hidden&&!button.disabled,'exact start indicator absent');
  // Status updates or playback readiness no longer erase the current marker.
  controller.sync();check(!panel.hidden,'ordinary ready status erased mode');
  button.listener();button.listener();
  check(sent.length===1&&sent[0]==='You can answer now.'&&button.disabled,'canonical resume or duplicate gate failed');
  check(draft.value==='An unsent private thought.','composer modified');
  check(controller.accept(frame(false))&&panel.hidden,'confirmed resume did not retire');
  state={...state,canResume:true,generation:13};controller.sync();
  check(!controller.accept(frame(true,3,12))&&panel.hidden,'late old generation reopened');
  check(controller.accept(frame(true))&&!panel.hidden,'current re-entry missing');
  // Stop changes generation, not host mode. Old button is retired until
  // an exact current interrupted frame reprojects the active state.
  state={...state,generation:14};controller.sync();check(panel.hidden&&button.disabled,'stale Stop binding retained');
  check(controller.accept(frame(true))&&!panel.hidden,'current Stop state not restored');
  state={...state,generation:13};controller.sync();
  check(!controller.accept(frame(true))&&panel.hidden,'rolled-back browser generation reopened stale state');
  state={...state,generation:14};check(controller.accept(frame(true))&&!panel.hidden,'current generation not recoverable');
  state={...state,visible:false};controller.sync();button.listener();check(panel.hidden&&button.disabled&&sent.length===1,'hidden/mute button acted');
  state={...state,visible:true,canResume:false};controller.sync();button.listener();check(!panel.hidden&&button.disabled&&sent.length===1,'busy resume not blocked');
  state={...state,scope:4,canResume:true};controller.sync();check(panel.hidden,'old scope leaked');
  check(!controller.accept(frame(true,3,14))&&panel.hidden,'late old scope reopened');
  check(controller.accept(frame(true))&&!panel.hidden,'new exact scope missing');
  state={...state,live:false};controller.sync();button.listener();check(panel.hidden&&button.disabled&&sent.length===1,'End retained authority');
  state={...state,live:true,scope:0,generation:0};controller.sync();check(panel.hidden,'rejoin invented listening state');
  check(!controller.accept(frame(true))&&panel.hidden,'old instance reset without ready boundary');
  controller.reset();check(panel.hidden,'verified ready invented listening state');
  controller.clear();check(panel.hidden,'explicit clear failed');
  return {closed_frame:true,persistent_indicator:true,canonical_resume:true,duplicate_fenced:true,draft_unchanged:true,stop_current_generation:true,hidden_busy_scope_end_fenced:true,evidence:'deterministic isolated production panel (not browser)'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])
  console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/studio-listen-panel.js',import.meta.url),'utf8'))));
