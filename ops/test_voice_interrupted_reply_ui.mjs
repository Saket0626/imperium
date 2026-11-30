// Execute the exact production interruption-card and repeat entrypoint blocks.
// A bounded DOM fixture measures codepoint conservation, not human hearing.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(ok,message)=>{if(!ok)throw new Error(message);};
const label='VANCE · generated reply',literal='Zoë ✨ has a lens. 日本語 remains here.';
function slice(source,first,last){const a=source.indexOf(first),b=source.indexOf(last,a);check(a>=0&&b>a,first);return source.slice(a,b);}

function interruptedFixture(source){
  return new Function('label','literal',`
    let generation=5,companyScope=2,playEpoch=7,heard=0;
    function element(){return {textContent:'',children:[],className:'',isConnected:true,attributes:{},classList:{values:[],add(value){this.values.push(value);},remove(value){this.values=this.values.filter(item=>item!==value);}},setAttribute(k,v){this.attributes[k]=v;},getAttribute(k){return this.attributes[k]??null;},removeAttribute(k){delete this.attributes[k];},scrollIntoView(){},replaceChildren(...children){this.children=children;this.textContent=children.map(child=>child.textContent).join('');},after(note){this.note=note;this.nextElementSibling=note;note.remove=()=>{this.nextElementSibling=null;};}};}
    const line=element();line.textContent=label+': '+literal;
    const playback={text:literal,label,generation,scope:companyScope,epoch:playEpoch,complete:false,marked:false,replayed:false};
    let presentedReply={line,speechPlayback:playback};
    const document={createElement:element};const codepoints=text=>Array.from(text).length;
    ${slice(source,'function interruptedSpeechSnapshot(','function cancelSpeechOutput(')}
    return {line,playback,snapshot:interruptedSpeechSnapshot,mark:markInterruptedSpeech,retire:()=>retireInterruptedSpeechCard(presentedReply),heard:n=>{heard=n;},next:()=>{generation++;},scope:()=>{companyScope++;},epoch:()=>{playEpoch++;},complete:()=>{playback.complete=true;},detach:()=>{line.isConnected=false;},alter:()=>{line.textContent='changed';},replay:()=>{playback.replayed=true;}};
  `)(label,literal);
}

function repeatFixture(source){
  return new Function('literal',`
    let generation=5,companyScope=2,playEpoch=7,pending=false,connected=true,closed=false,studioCompanyActive=false,companyMuted=false,browserMute=false,priorityPending=null,crewContact=null,voiceReviewRequired=false;
    let replyCopyProtocol=true,replyCopyCandidate=null,replyCopyPending=null,micStarting=false,transcribing=false,finishing=false,awaitingTranscript=null,transcriptReview=null,playing=false;
    const speechSynthesis={speaking:false};const replyIsPlaying=()=>playing;
    const request='a'.repeat(24),label='VANCE · text only',line={textContent:label+': '+literal,isConnected:true,getClientRects:()=>[1],closest:()=>null,checkVisibility:()=>true};
    let presentedReply={request,line,copyText:literal,copyLabel:label,copyEpoch:7,copyScope:2};
    const els={'thread':{lastElementChild:line},'reply-copy-bar':{hidden:true},'reply-copy':{disabled:true},'reply-repeat':{disabled:true},'reply-copy-status':{textContent:''}};
    const el=id=>els[id],document={visibilityState:'visible'},getComputedStyle=()=>({visibility:'visible'}),ws={readyState:1},WebSocket={OPEN:1};
    const requests=[],submitText=text=>{requests.push(text);retireReplyCopy();},send=()=>{throw Error('unexpected direct wire');};
    ${slice(source,'function retireReplyCopy(','function metrics(')}
    return {requests,els,click:requestRepeatReply,offer:()=>offerReplyCopy({request,generation:5,scope:2}),wrong:()=>offerReplyCopy({request,generation:6,scope:2}),newer:()=>{generation++;},hide:()=>{document.visibilityState='hidden';},private:()=>{studioCompanyActive=true;},mute:()=>{companyMuted=true;},playing:()=>{playing=true;},capture:()=>{transcribing=true;},review:()=>{transcriptReview={};},alter:()=>{line.textContent='altered';},retire:retireReplyCopy};
  `)(literal);
}

export function run(source){
  const groups=[];
  const points=Array.from(literal);
  for(const count of [0,1,4,5,6,points.length-1]){
    const f=interruptedFixture(source);f.heard(count);const snapshot=f.snapshot();check(snapshot!==null,'current snapshot');f.mark(snapshot);
    check(f.line.textContent===label+': '+literal,'exact visible response');
    check(f.line.children[1].textContent===points.slice(0,count).join('')&&f.line.children[2].textContent===points.slice(count).join(''),'exact Unicode boundary');
    check(f.line.children[2].className==='speech-unplayed-tail'&&f.line.note.textContent.includes('not confirmed played')===Boolean(count),'marked remainder');
    check(f.line.note.attributes.role==='status'&&f.line.attributes['aria-describedby']===f.line.note.id,'accessible explanation');
    check(f.line.note.textContent.includes('not proof of hearing'),'no hearing claim');
    const note=f.line.note;f.mark(snapshot);check(f.line.note===note&&f.snapshot()===null,'no duplicate note');
  }groups.push('zero-and-partial-exact-unicode-coverage');
  for(const name of ['next','scope','epoch','complete','detach','alter']){const f=interruptedFixture(source);f.heard(4);f[name]();check(f.snapshot()===null,'fenced '+name);}
  for(const count of [-1,points.length,points.length+1,1.5]){const f=interruptedFixture(source);f.heard(count);check(f.snapshot()===null,'invalid or full boundary');}
  groups.push('invalid-complete-and-stale-not-marked');
  const late=interruptedFixture(source);const stale=late.snapshot();late.detach();late.mark(stale);check(!late.line.note,'detached snapshot');
  const changed=interruptedFixture(source);const old=changed.snapshot();changed.alter();changed.mark(old);check(!changed.line.note,'changed text not marked');
  const replay=interruptedFixture(source);replay.replay();replay.heard(5);replay.mark(replay.snapshot());check(replay.line.note.textContent.includes('original completed reply is unchanged'),'repeat explicitly transient');groups.push('late-and-repeat-boundary');
  const withdrawn=interruptedFixture(source);withdrawn.heard(4);withdrawn.mark(withdrawn.snapshot());withdrawn.retire();check(withdrawn.line.nextElementSibling===null&&!withdrawn.line.attributes['aria-describedby']&&!withdrawn.line.classList.values.includes('speech-interrupted'),'withdrawn status cannot retain misleading old note');groups.push('withdrawn-status-cleanup');
  const unavailable=repeatFixture(source);unavailable.click();check(!unavailable.requests.length&&unavailable.els['reply-repeat'].disabled,'no source');unavailable.wrong();check(unavailable.els['reply-repeat'].disabled,'wrong offer');
  const current=repeatFixture(source);current.offer();check(!current.els['reply-repeat'].disabled&&!current.els['reply-copy-bar'].hidden,'same exact complete host proof');current.click();check(current.requests.join()==='say that again'&&current.els['reply-repeat'].disabled,'explicit existing local repeat command');current.click();check(current.requests.length===1,'no second submission');groups.push('repeat-exact-complete-host-proof');
  for(const name of ['newer','hide','private','mute','playing','capture','review','alter','retire']){const f=repeatFixture(source);f.offer();f[name]();f.click();check(!f.requests.length,'stale or busy repeat '+name);}groups.push('stale-private-busy-repeat-guards');
  const cancellation=slice(source,'function cancelSpeechOutput(','function stopSpeaking(');
  check(cancellation.indexOf('interruptedSpeechSnapshot()')<cancellation.indexOf('++playEpoch')&&cancellation.indexOf('stopNeuralSpeech()')<cancellation.indexOf('markInterruptedSpeech(interrupted)'),'snapshot before cancellation, DOM after audio stop');
  const withdrawal=slice(source,"if(value.type==='status-withdrawn')","if(value.type==='history-unavailable')");check(withdrawal.includes('discloseInterrupted:false')&&withdrawal.includes('cancelSpeechOutput(false,false)')&&withdrawal.includes('retireInterruptedSpeechCard(presentedReply)'),'actual withdrawn status fence');
  check(source.includes('presentedReply.speechPlayback.complete=true;acknowledge(true)'),'completion fence precedes ACK');
  groups.push('actual-local-cancel-and-ack-order');return {groups,passed:groups.length,evidence:'production browser blocks; deterministic controlled DOM'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8'))));
