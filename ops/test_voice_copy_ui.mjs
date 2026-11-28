// Execute production Copy reply blocks using deterministic exact DOM/wire/clipboard seams.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(condition,message)=>{if(!condition)throw new Error(message);};
const request='a'.repeat(24),literal='Hello Sam,\nI hope your day is good. — Zoë ✨';

function fixture(source){
  const a=source.indexOf('function retireReplyCopy('),b=source.indexOf('function metrics(',a);
  check(a>=0&&b>a,'copy source missing');
  return new Function('request','literal',`
    let generation=4,companyScope=0,playEpoch=2,connected=true,closed=false,pending=false,studioCompanyActive=false,
      companyMuted=false,browserMute=false,priorityPending=null,crewContact=null,voiceReviewRequired=false;
    let replyCopyProtocol=true,replyCopyCandidate=null,replyCopyPending=null;
    const line={textContent:'VANCE · text only: '+literal,isConnected:true,getClientRects:()=>[1],closest:()=>null,checkVisibility:()=>true};
    let presentedReply={request,line,copyText:literal,copyLabel:'VANCE · text only',copyEpoch:2,copyScope:0};
    const els={'thread':{lastElementChild:line},'reply-copy-bar':{hidden:true},'reply-copy':{disabled:true},'reply-copy-status':{textContent:''}};
    const el=id=>els[id],document={visibilityState:'visible'},getComputedStyle=()=>({visibility:'visible'}),ws={readyState:1},WebSocket={OPEN:1};
    const sends=[],writes=[],timers=[],statuses=[];let write=async text=>{writes.push(text);};
    const status=text=>statuses.push(text);
    const send=value=>sends.push(value),navigator={clipboard:{writeText:text=>write(text)}},crypto={getRandomValues:bytes=>bytes.fill(3)};
    const setTimeout=fn=>timers.push(fn);
    ${source.slice(a,b)}
    return {els,line,sends,writes,timers,statuses,offer:offerReplyCopy,click:requestReplyCopy,ready:receiveReplyCopy,retire:retireReplyCopy,
      setWrite:fn=>{write=fn;},removeApi(){navigator.clipboard=null;},private(){studioCompanyActive=true;},mute(){companyMuted=true;},
      crew(){crewContact={};},hidden(){document.visibilityState='hidden';},newer(){generation++;},closed(){closed=true;},
      staleEpoch(){playEpoch++;},noProtocol(){replyCopyProtocol=false;},scope(){companyScope++;},partial(){line.textContent='VANCE: Hello';},
      hiddenLine(){line.checkVisibility=()=>false;},repeated(){delete presentedReply.copyText;},notLatest(){els.thread.lastElementChild={};}};
  `)(request,literal);
}
const offer={request,generation:4,scope:0};
function button(h){return !h.els['reply-copy-bar'].hidden&&!h.els['reply-copy'].disabled;}
function feedback(h){return h.els['reply-copy-status'].textContent;}
function ready(h,changes={}){return h.ready({...h.sends.at(-1),type:'reply-copy-ready',available:true,...changes});}

export async function run(source){
  const cases=[];
  const h=fixture(source);check(!button(h),'hidden before host completion');h.click();check(!h.sends.length&&!h.writes.length,'no auto action');
  const current=fixture(source);current.offer(offer);check(button(current),'host complete offer');check(!current.writes.length,'offer is not copy');
  current.click();check(current.sends.length===1&&!current.writes.length&&!button(current),'explicit metadata-only click');
  check(Object.keys(current.sends[0]).sort().join(',')==='generation,nonce,request,scope,type','no text on wire');
  await ready(current,{nonce:'x'});check(!current.writes.length,'wrong nonce');
  current.offer(offer);check(!button(current),'duplicate offer cannot reset pending');
  await ready(current);check(current.writes.length===1&&current.writes[0]===literal&&feedback(current)==='Copied.','exact literal only after proof');
  await ready(current);check(current.writes.length===1,'duplicate ready not a write');cases.push('exact-explicit-copy');

  for(const change of ['private','mute','crew','hidden','newer','closed','staleEpoch','noProtocol','scope','partial','hiddenLine','repeated','notLatest']){
    const f=fixture(source);f[change]();f.offer(offer);check(!button(f)&&!f.writes.length,'rejected '+change);cases.push('reject-'+change);
  }
  for(const change of ['private','mute','hidden','newer','closed','scope','partial','retire']){
    const f=fixture(source);f.offer(offer);f.click();f[change]();await ready(f);check(!f.writes.length&&!button(f),'late proof after '+change);cases.push('late-'+change);
  }
  const stale=fixture(source);stale.retire();stale.offer(offer);check(!button(stale),'old offer cannot rearm retired binding');cases.push('retire-no-rearm');
  const fail=fixture(source);fail.offer(offer);fail.click();fail.setWrite(async()=>{throw Error('fixture denied');});await ready(fail);
  check(button(fail)&&feedback(fail).includes('blocked')&&!fail.writes.length,'blocked clipboard honest retry');cases.push('clipboard-denied');
  const unsupported=fixture(source);unsupported.offer(offer);unsupported.removeApi();unsupported.click();
  check(!unsupported.sends.length&&feedback(unsupported).includes('unavailable'),'unsupported clipboard honest manual fallback');cases.push('clipboard-unavailable');
  const denied=fixture(source);denied.offer(offer);denied.click();await ready(denied,{available:false});check(!button(denied)&&!denied.writes.length&&denied.statuses.at(-1).includes('Nothing was copied'),'host rejects stale source');cases.push('host-revocation');
  const timeout=fixture(source);timeout.offer(offer);timeout.click();timeout.timers[0]();await ready(timeout);check(button(timeout)&&!timeout.writes.length&&feedback(timeout).includes('Could not check'),'timeout no copy');cases.push('host-timeout');
  let settle;const late=fixture(source);late.offer(offer);late.click();late.setWrite(()=>new Promise(r=>settle=r));const writing=ready(late);late.retire();settle();await writing;
  check(!button(late)&&feedback(late)==='','late clipboard completion cannot resurrect UI');cases.push('late-write-feedback-fenced');
  for(const name of ['function submitText(','function cancelSpeechOutput(','function startCapture(','async function microphone(']){
    const index=source.indexOf(name);check(index>=0&&source.slice(index,index+550).includes('retireReplyCopy()'),'lifecycle fence '+name);
  }
  const visibilityStart=source.indexOf("document.addEventListener('visibilitychange',()=>{if(document.hidden)"),visibilityEnd=source.indexOf('});',visibilityStart);
  check(visibilityStart>=0&&visibilityEnd>visibilityStart,'visibility handler missing');
  const visibility=source.slice(visibilityStart,visibilityEnd);
  const interruptStart=source.indexOf("if(value.type==='interrupted'){"),interruptEnd=source.indexOf("if(value.type==='status-withdrawn')",interruptStart);
  check(interruptStart>=0&&interruptEnd>interruptStart&&source.slice(interruptStart,interruptEnd).includes('retireReplyCopy()')&&visibility.includes('stopStockPreview()')&&visibility.includes('retireReplyCopy()'),'wire/visibility copy retirement fence');
  if(source.includes('clearTransientRead?.()'))check(visibility.includes('clearTransientRead?.()'),'visibility transient retirement fence');
  if(source.includes('function clearPendingReply()'))check(visibility.includes('clearPendingReply()'),'visibility pending reply retirement fence');
  return {cases,exact_source:true,actual_clipboard:false};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])
  console.log(JSON.stringify(await run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8')),null,2));
