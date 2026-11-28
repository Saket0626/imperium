// Exact production speech-confirmed branch, source-only event contract.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const check=(condition,label)=>{if(!condition)throw new Error(label);};
export function run(source){
  const start=source.indexOf("if(value.type==='speech-confirmed'){");
  const end=source.indexOf("if(value.type==='watch-ended')",start);
  check(start>=0&&end>start,'production event branch changed');
  const branch=source.slice(start,end);
  if(!branch.includes('post_drain_review'))return {skipped:true,reason:'rejected candidate requires isolated research patch'};
  const simulate=new Function('input','value',`
    let wireCapture={id:'current',watch:true,auto:true},generation=7;
    let pending=input.pending??false,companyMuted=input.muted??false,browserMute=input.browserMute??false;
    let priorityPending=input.priority??null,transcribing=false,hadSpeech=false,voicedMs=0,silenceMs=100,lastVoice=null;
    const events=[],element={disabled:true},sample={},speechSynthesis={speaking:!!input.installed},performance={now:()=>42};
    const replyIsPlaying=()=>!!input.playing,workAudioActive=()=>!!input.work;
    const send=value=>events.push(value),beginWatch=()=>events.push({type:'new-watch'});
    const stopSpeaking=(...args)=>{events.push({type:'stop-speaking',args});return true;};
    const el=()=>element,status=text=>events.push({type:'status',text}),metrics=()=>events.push({type:'metrics'});
    function handle(value){${branch}}
    handle(value);
    return {wireCapture,events,transcribing,hadSpeech,voicedMs,silenceMs,finishEnabled:!element.disabled,sample};
  `);
  const event={type:'speech-confirmed',capture:'current',generation:7,review_required:true,post_drain_review:true,source_samples:32000};
  const accepted=simulate({},event);
  check(accepted.wireCapture.confirmed===true&&!accepted.wireCapture.watch&&!accepted.wireCapture.auto,'manual-only capture');
  check(accepted.transcribing&&accepted.hadSpeech&&accepted.finishEnabled&&accepted.silenceMs===0,'capture remains available');
  check(accepted.events.every(e=>e.type==='status'),'no stop/ack/work/submit event');
  check(Object.keys(accepted.sample).length===0,'no completed reply stop metrics');
  for(const input of [{pending:true},{playing:true},{work:true},{installed:true},{muted:true},{browserMute:true},{priority:'pending'}]){
    const stale=simulate(input,event);
    check(stale.events.some(e=>e.type==='mic-cancel'&&e.capture==='current'),'stale recovery cancels capture');
    check(stale.events.every(e=>['mic-cancel','new-watch'].includes(e.type)),'stale recovery never stops output');
  }
  for(const staleEvent of [{...event,generation:6},{...event,capture:'old'}]){
    check(simulate({},staleEvent).events.length===0,'old recovery ignored');
  }
  const bad=simulate({},{...event,review_required:false});
  check(bad.events.some(e=>e.type==='mic-cancel')&&!bad.transcribing,'no unreviewed recovery');
  const ordinary=simulate({playing:true},{...event,post_drain_review:undefined,review_required:false});
  check(ordinary.events.some(e=>e.type==='stop-speaking')&&ordinary.wireCapture.auto,'ordinary interruption unchanged');
  return {cases:12,exact_source:true,manual_recovery_only:true,stale_cancel_never_stops:true,ordinary_unchanged:true};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const source=readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8');
  console.log(JSON.stringify(run(source),null,2));
}
