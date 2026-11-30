// Deterministic production voice-controller repeat handoff and text display.
// No browser rendering, native speech, model, or network.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const slice=(source,start,end)=>{
  const a=source.indexOf(start),b=source.indexOf(end,a);
  assert(a>=0&&b>a,'production voice block missing');
  return source.slice(a,b);
};

export function run(source){
  const cancel=slice(source,'function cancelCapture(','function audioPacket(');
  const submit=slice(source,'function submitText(','function loadVoices(');
  const speech=slice(source,'function speak(','function startCapture(');
  const frames=[],lines=[],statuses=[],retirements={game:0,wait:0};
  const test=new Function('frames','lines','statuses','retirements',`
    const inputs={voice:{value:'local'},speak:{checked:false},neural:{checked:false},finish:{disabled:false}};
    const el=id=>inputs[id]||(inputs[id]={});
    const send=value=>frames.push(value);
    const crewContactCurrent=()=>true,stopStockPreview=()=>{},studioMessage=()=>{},prepareNeuralStream=()=>{};
    const clearTranscriptReview=()=>{},clearWorkProgress=()=>{},shutdownMic=()=>{},replyIsPlaying=()=>false,retireReplyCopy=()=>{};
    const clearPendingReply=()=>{},beginPendingReply=()=>{},taskDateQuestionHandoffCurrent=()=>false,retireFinishWait=()=>{},retireTasksCreateDraftRequest=()=>{};
    const companyGamePanel={retire:()=>{retirements.game++;}},stopWaitAudio=()=>{retirements.wait++;},updateWaitVoice=()=>{};
    // Text-only repeat fixture has no stock selection or optional balance;
    // mirror the production default-off presentation gate.
    const mariusBalanceFor=()=>false,smoothPlaybackFor=()=>false;
    const stopSpeaking=()=>{throw Error('unexpected speech stop')},requestPriorityMute=()=>{throw Error('unexpected mute')};
    let connected=true,browserMute=false,priorityPending=null,micStarting=false,pending=false,studioListenPanel=null;
    let localeSaved=null,localeFingerprint=null,stockPreview=null;
    let submittedRequest={id:'0'.repeat(24)},wireCapture=null,awaitingTranscript=null,finishing=false,transcribing=false;
    let captureId=null,extraSilence=0,preroll=[],voicedMs=0,silenceMs=0,hadSpeech=false,endSpeech=0,turnStart=0;
    const speechSynthesis={speaking:false},window={};const crypto={getRandomValues:value=>value.fill(1)};
    const performance={now:()=>1};
    ${cancel}
    ${submit}
    let playEpoch=0,sample=null,sampleClocks=new Map(),voices=[],neuralKey=null,pronunciationProtocol=false;
    let companyMuted=false,companyScope=0,replyPresentation=true,replyDisplay=true,replyCopyProtocol=false,presentedReply=null,generation=5,closed=false;
    const speechChunks=()=>[],literalAliasPlan=()=>null,codepoints=text=>Array.from(text).length;
    const status=text=>statuses.push(text),document={visibilityState:'visible'},getComputedStyle=()=>({visibility:'visible'});
    const entry=(label,text)=>{const line={textContent:label+': '+text,isConnected:true,getClientRects:()=>[1],closest:()=>null};lines.push(line.textContent);return line;};
    const requestAnimationFrame=callback=>callback();
    ${speech}
    return {submit:message=>{pending=false;submittedRequest={id:'0'.repeat(24)};submitText(message);},speak};
  `)(frames,lines,statuses,retirements);
  test.submit('Could you say that again, please?');
  assert.deepEqual(frames[0],{type:'cancel-reply',request:'0'.repeat(24),next_turn:true});
  assert.equal(frames[1].type,'text');
  test.submit('Repeat that and email Sam');
  assert.deepEqual(frames[2],{type:'cancel-reply',request:'0'.repeat(24)});
  test.submit('A new ordinary conversation');
  assert.deepEqual(frames[4],{type:'cancel-reply',request:'0'.repeat(24)});
  assert.equal(retirements.game,3,'each ordinary submission retires temporary game');
  const exact='Copper lens ✨';
  test.speak(exact,{}, {},'2'.repeat(24),false,true,null,false,true);
  assert.equal(lines.at(-1),'VANCE · repeated text: '+exact);
  assert.equal(statuses.at(-1),'Repeated reply shown as text.');
  assert.deepEqual(frames.at(-2),{type:'reply-presentation',generation:5,request:'2'.repeat(24),mode:'text'});
  assert.deepEqual(frames.at(-1),{type:'reply-displayed',generation:5,request:'2'.repeat(24),characters:Array.from(exact).length});
  test.speak(exact,{}, {},'3'.repeat(24),false,true,null,false,false);
  assert.equal(lines.at(-1),'VANCE · text only: '+exact);
  assert.equal(retirements.wait,2,'reply presentation retires old waiting audio');
  assert(!frames.some(value=>value.type==='played'));
  return {repeat_teardown:'passed',repeat_text_mode:'passed',normal_text_mode:'passed',evidence:'production JS blocks with deterministic stubs'};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])
  console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8'))));
