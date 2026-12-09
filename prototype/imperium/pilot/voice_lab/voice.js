'use strict';
let studioListenPanel=null,humanRecoveryPanel=null;
let humanRecoveryMode=null,humanRecoveryScope=null,humanRecoveryEnded=false,humanRecoveryContactLost=false;
const el=id=>document.getElementById(id), status=text=>{el('status').textContent=text;studioListenPanel?.sync();humanRecoveryPanel?.sync();};
let token=location.hash.slice(1); history.replaceState(null,'',location.pathname);
let googleCard=null,googleConnecting=false,googleRestart=null;
const ws=new WebSocket(`ws://${location.host}/session`);
let generation=0, heard=0, reply='', playEpoch=0, pending=false, connected=false;
let pendingReplyPresentation=null,pendingReplyRetiredRequest=null;
let presentedReply=null,currentDialogueOwnerLine=null;
let replyCopyProtocol=false,replyCopyCandidate=null,replyCopyPending=null;
const replyWaitProtocol='vance-reply-wait-audio-v1';
let replyWaitSupported=false,waitClip=null,waitPrepare=null,waitPlayback=null,waitSpeed=1;
let stream=null, audio=null, node=null, transcribing=false, voicedMs=0, silenceMs=0, hadSpeech=false;
let preroll=[], turnStart=0, endSpeech=0, lastVoice=0, samples=[], sample=null, voices=[];
let preferredVoice=null,confirmedVoice=null;
let localeSaved=null,localeFingerprint=null;
let stockVoiceState=null,stockPreview=null,stockSelectionPending=false;
let setupAudition=null;
let stockComparison=null,studioOwnerWorkspace=false,studioOwnerZone=null;
let channelWordingPanel=null,quietHoursPanel=null;
let mariusBalanced=false,smoothPlayback=false;
let neuralKey=null,neuralPending=null,neuralPlayback=null,neuralStream=null,neuralStreaming=false;
let studioLocalReview=false,studioReminderAvailable=false,studioReminderSeriesAvailable=false,studioReminderSeriesZone=null,studioMemoryAvailable=false,studioMemoryEditAvailable=false,studioReadConnectionControls=false,studioOwnerOffline=false,studioLocalEssentials=false,studioCompanyActive=null,studioActionId=null;
let studioLeadQueueAvailable=false;
let studioConversationActivityAvailable=false;
let studioRecentDialogueAvailable=false,studioDialogueErasureAvailable=false,studioConversationFocusAvailable=false,studioConversationLanesAvailable=false,studioReferenceShelfAvailable=false,studioReferenceExtractAvailable=false,studioLocalChecklistAvailable=false;
let studioNwsPublicForecastAvailable=false,studioCrossrefPublicDoiAvailable=false,studioOpenLibraryPublicIsbnAvailable=false,studioLearnPublicDocsAvailable=false,studioWikipediaPublicArticleAvailable=false,studioPublicResearchIntentAvailable=false;
let studioTasksCreateAvailable=false,studioTodoCreateAvailable=false;
let studioCalendarEntryAvailable=false,studioCalendarZone=null;
let tasksCreateDraftRetiredRequest=null;
let tasksDraftFollowupHiddenRequest=null;
let studioActionReview=null;
let studioWordGameAvailable=false,companyGamePanel=null,wordGameStopPending=null;
let companyLetterPanel=null,companyQuietPanel=null,offlineHandoffPanel=null,privateExportPanel=null,checkinPlanPanel=null,companyRoutinePanel=null,companyReflectionPanel=null,sessionTimerPanel=null,literalReaderPanel=null,offlineLibraryPanel=null,privateFactForgetPanel=null;
let studioBriefingAvailable=false;
let captureId=null, extraSilence=0, explicitPatience=false, savedPatience=null;
let wireCapture=null,finishing=false,micEpoch=0,micStarting=false,awaitingTranscript=null,submittedRequest=null;
let transcriptReview=null,transcriptShadowEnabled=false,transcriptShadowBinding=null,transcriptShadowAlternate=null;
let recognitionInterruptions=false;
let recognitionAvailable=false;
let closed=false,companyMuted=false,speechRequested=true,voiceReviewRequired=false;
let priorityPending=null,browserMute=false,browserMuteRequest=null,crewPriorityControl=false;
let activitySamples=[];
let endpointEnabled=false,endpointSamples=[];
let replyPresentation=false;
let replyDisplay=false;
let pronunciationProtocol=false;
let workProgressTarget=null,workUtterance=null,workMedia=null,workSpeechSupported=false,workResultsSupported=false,workMediaSupported=false,watchTalkAt=-Infinity;
let homeScope=null,homeRequest=null,homeDraft=null,homeOffset=0,homeDiscardPanel=null,homeReconnectPanel=null;
let companyScope=0,availability=null,companyContext=null,companyLink=null;
let crewContact=null;
const crewHeartbeatProtocol='vance-crew-heartbeat-v1',crewContactTimeoutMs=4000;
const sampleClocks=new WeakMap();
const lateActivityAfterMs=250, minimumSpeechResumeMs=24;
function elapsed(end,start){const value=end-start;return Number.isFinite(end)&&Number.isFinite(start)&&end!==null&&start!==null&&value>=0&&value<=3600000?value:null;}
function stageTimes(target,timing,keys){for(const key of keys){const value=timing?.[key];if(typeof value==='number'&&Number.isFinite(value)&&value>=0&&value<=3600000)target[key]=value;}}
function newSample(currentGeneration){
  const timing=submittedRequest?.timing,now=performance.now();
  const origin=timing?.lastActivityAt??timing?.finishRequestedAt??timing?.sentAt??now;
  const value={generation:currentGeneration,timing_evidence:'browser-events-only',input_kind:timing?.kind||'unknown',
    origin:timing?.lastActivityAt!==undefined?'last-rms-activity':timing?.finishRequestedAt!==undefined?'finish-request':timing?.sentAt!==undefined?'text-send':'turn-received',
    input_ms:timing?.kind==='audio'?elapsed(timing.lastActivityAt,timing.startedAt):null,
    activity_to_finish_request_ms:elapsed(timing?.finishRequestedAt,timing?.lastActivityAt),
    finish_request_to_send_ms:elapsed(timing?.sentAt,timing?.finishRequestedAt),
    finish_send_to_transcript_ms:elapsed(timing?.transcriptAt,timing?.sentAt),
    submit_to_turn_ms:elapsed(now,timing?.sentAt),received_reply_ms:null,turn_to_reply_ms:null,playback_request_to_reply_ms:null,
    reply_to_synthesis_request_ms:null,synthesis_start_ms:null,synthesis_request_to_start_event_ms:null,
    synthesis_start_to_first_word_event_ms:null,synthesis_request_to_end_event_ms:null,
    stream_first_rendered_signal_ms:null,stream_underrun_ms:null,
    first_intelligible_audio_ms:null,acoustic_stop_ms:null};
  stageTimes(value,timing?.asr,['asr_feed_ms','asr_feed_calls','asr_flush_ms']);
  sampleClocks.set(value,{origin,turnAt:now,playbackAt:null,replyAt:null,requestedAt:null,startedAt:null,cancelledAt:null,cancelEvent:false});return value;
}
function clearActivity(){activitySamples=[];endpointSamples=[];el('activity-state').textContent='Local speech timing cleared. Microphone is off.';}
function basePatience(){return Math.max(500,Math.min(2500,Math.round(Number(el('patience').value)||1100)));}
function patienceAllowance(){return explicitPatience||savedPatience!==null?0:extraSilence;}
function endThreshold(){return basePatience()+patienceAllowance();}
function invalidateEnd(){if(wireCapture){wireCapture.endPending=null;wireCapture.speechRevision++;}}
function updateSavedPatience(voice){
  if(explicitPatience||!voice||!Object.hasOwn(voice,'patience_ms'))return;
  const next=voice.patience_ms;
  if(next!==null&&(!Number.isSafeInteger(next)||next<500||next>2500))return;
  if(next!==savedPatience){savedPatience=next;el('patience').value=String(next??1100);invalidateEnd();}
}
function endpointActivity(speech,ms){
  const capture=wireCapture;
  if(!capture?.auto||!endpointEnabled||!transcribing||!hadSpeech||silenceMs<lateActivityAfterMs)return speech;
  if(!speech){capture.resumeActivityMs=0;return false;}
  // Hold the end check at once. Only sustained activity restarts the silence window.
  if(capture.resumeActivityMs===0)invalidateEnd();
  capture.resumeActivityMs+=ms;
  if(capture.resumeActivityMs<minimumSpeechResumeMs)return null;
  capture.resumeActivityMs=0;
  return true;
}
function requestEndpoint(){
  if(!endpointEnabled){releaseCapture();return;}
  const capture=wireCapture,now=performance.now();if(!capture||capture.watch||capture.endManual||now<capture.nextCheckAt)return;
  if(capture.endPending&&now-capture.endPending.sentAt<1000)return;
  const id=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
  capture.endPending={id,revision:capture.speechRevision,sentAt:now};capture.nextCheckAt=now+200;
  send({type:'mic-end-check',capture:capture.id,check:id,cursor:Math.max(0,capture.next-capture.origin),silence_ms:Math.floor(silenceMs),
    patience_ms:basePatience(),explicit:explicitPatience,extra_ms:patienceAllowance()});
}
// Presentation only: never changes endpoint decisions or sends/finishes a capture.
function showFinishWait(visible){const hint=el('studio-finish-wait');if(!hint)return;const show=visible===true&&!!window.VanceStudioFinishWait;if(hint.hidden===!show)return;hint.hidden=!show;hint.textContent=show?window.VanceStudioFinishWait.status:'';}
function retireFinishWait(){wireCapture?.finishWait?.reset();showFinishWait(false);}
function waitHintEligible(capture){return !!capture&&!capture.watch&&capture.auto===true&&transcribing&&!finishing&&!document.hidden&&el('auto').checked&&!companyMuted&&!browserMute&&priorityPending===null&&studioCompanyActive===false&&!crewContact&&!voiceReviewRequired;}
function cancelCapture(nextTurn=false,preserveTaskDateQuestion=false){
  retireFinishWait();
  clearPendingReply();
  if(submittedRequest&&!preserveTaskDateQuestion)send({type:'cancel-reply',request:submittedRequest.id,...(nextTurn===true?{next_turn:true}:{})});
  if(wireCapture&&wireCapture.taskDateQuestionGeneration===generation)retireTaskDateQuestionGeneration();
  if(presentedReply)delete presentedReply.taskDateQuestion;
  if(wireCapture){try{node?.port.postMessage({type:'cancel',capture:wireCapture.id});}catch{}send({type:'mic-cancel',capture:wireCapture.id});}
  wireCapture=null;submittedRequest=null;awaitingTranscript=null;finishing=false;transcribing=false;captureId=null;extraSilence=0;preroll=[];voicedMs=0;silenceMs=0;hadSpeech=false;el('finish').disabled=true;
}
function audioPacket(data){
  const current=wireCapture;if(!current)return;
  if(data.capture!==current.id&&!(data.capture===null&&!current.started))return;
  const size=data.pcm.byteLength/2;
  if(current.origin===null){current.origin=data.start;current.next=data.start;}
  if(data.start<current.next)return;
  if(data.start!==current.next){cancelCapture();shutdownMic();status('Audio had a gap. Please start again or use text.');return;}
  const packet=new ArrayBuffer(25+data.pcm.byteLength),view=new DataView(packet),bytes=new Uint8Array(packet);
  bytes.set([86,78,67,50]);for(let i=0;i<12;i++)bytes[4+i]=parseInt(current.id.slice(i*2,i*2+2),16);
  view.setUint32(16,current.sequence++,false);view.setUint32(20,data.start-current.origin,false);view.setUint8(24,data.final?1:0);
  bytes.set(new Uint8Array(data.pcm),25);ws.send(packet);current.next+=size;if(data.capture===current.id)current.started=true;
}
function send(value){if(ws.readyState===WebSocket.OPEN)ws.send(JSON.stringify(value));}
// Presentation only, outside the conversation log. A host reply or explicit
// retirement clears this exact current request; no timer simulates progress.
function clearPendingReply(retire=true){
  const request=pendingReplyPresentation?.request??submittedRequest?.id;
  if(closed)pendingReplyRetiredRequest=null;
  else if(retire&&typeof request==='string'&&request.length===24&&/^[a-f0-9]{24}$/.test(request))pendingReplyRetiredRequest=request;
  pendingReplyPresentation=null;
  el('studio-pending-reply').hidden=true;el('studio-pending-phase').textContent='';
  el('studio-pending-stop').disabled=true;el('studio-pending-correct').disabled=true;
}
function pendingReplyCurrent(value){
  return !!value&&value===pendingReplyPresentation&&connected&&!closed&&pending&&!companyMuted&&!browserMute&&priorityPending===null&&!document.hidden&&!el('studio-room').hidden&&ws.readyState===WebSocket.OPEN&&value.scope===companyScope&&value.request===submittedRequest?.id&&(value.generation===null||value.generation===generation);
}
function renderPendingReply(){
  const value=pendingReplyPresentation;
  if(!pendingReplyCurrent(value)){clearPendingReply();return;}
  const copy={waiting:'Waiting for the session…',preparing:'Preparing a reply…',long:'Still waiting for a reply…',checking:'Checking saved status…'};
  el('studio-pending-phase').textContent=copy[value.phase]||copy.waiting;
  el('studio-pending-reply').hidden=false;el('studio-pending-stop').disabled=false;el('studio-pending-correct').disabled=false;
}
function beginPendingReply(typedText=null,acceptedGeneration=null){
  const request=submittedRequest?.id;clearPendingReply(false);
  if(typeof request!=='string'||request.length!==24||!/^[a-f0-9]{24}$/.test(request)||!Number.isSafeInteger(companyScope)||companyScope<0||acceptedGeneration!==null&&(!Number.isSafeInteger(acceptedGeneration)||acceptedGeneration!==generation))return;
  if(acceptedGeneration!==null&&request===pendingReplyRetiredRequest)return;
  if(acceptedGeneration===null)pendingReplyRetiredRequest=null;
  pendingReplyPresentation={request,scope:companyScope,generation:acceptedGeneration,phase:acceptedGeneration===null?'waiting':'preparing',typedText:typeof typedText==='string'&&typedText.length<=2000?typedText:null};
  renderPendingReply();
}
function pendingReplyFrame(value,phase){
  // The same exact request/generation as the existing foreground response.
  // Stale frames cannot resurrect a stopped, superseded, hidden or private turn.
  if(!pending||!value||typeof value.request!=='string'||value.request!==submittedRequest?.id||value.request===pendingReplyRetiredRequest)return;
  if(phase==='waiting'){
    if(pendingReplyCurrent(pendingReplyPresentation)&&pendingReplyPresentation.generation===null)renderPendingReply();return;
  }
  if(!Number.isSafeInteger(value.generation)||value.generation!==generation)return;
  if(phase==='preparing'){
    const existing=pendingReplyPresentation;
    if(existing&&existing.request===value.request&&existing.scope===companyScope&&existing.generation===null){existing.generation=value.generation;existing.phase=phase;renderPendingReply();}
    else if(!existing)beginPendingReply(null,value.generation);
    return;
  }
  const existing=pendingReplyPresentation;
  if(pendingReplyCurrent(existing)&&existing.generation===value.generation&&['long','checking'].includes(phase)){existing.phase=phase;renderPendingReply();}
}
function stopPendingReply(correct=false){
  const value=pendingReplyPresentation;
  if(!pendingReplyCurrent(value)||!crewContactCurrent())return false;
  const previous=value.typedText;stopSpeaking();
  if(correct){
    const composer=el('text');if(composer.value===''&&typeof previous==='string'){composer.value=previous;composer.dispatchEvent(new Event('input',{bubbles:true}));}
    composer.focus();if(typeof composer.setSelectionRange==='function')composer.setSelectionRange(composer.value.length,composer.value.length);
  }
  return true;
}
function pendingReplyKey(event){
  if(event.key!=='Escape'||event.isComposing||event.keyCode===229||event.repeat)return;
  if(stopPendingReply())event.preventDefault();
}
function inboxSelectionLabel(text){
  const prefix='Review selected Gmail message ';
  if(typeof text!=='string'||!text.startsWith(prefix)||text.length>250)return null;
  try{
    const form=JSON.parse(text.slice(prefix.length));
    if(!form||Object.keys(form).sort().join(',')!=='digest,message_id,source_id'||typeof form.source_id!=='string'||typeof form.digest!=='string'||typeof form.message_id!=='string'||!/^[a-f0-9]{32}$/.test(form.source_id)||!/^[a-f0-9]{64}$/.test(form.digest)||!/^[A-Za-z0-9_-]{1,64}$/.test(form.message_id))return null;
    return text===prefix+JSON.stringify({source_id:form.source_id,digest:form.digest,message_id:form.message_id})?'Read the selected Gmail message':null;
  }catch{return null;}
}
function entry(who,text){const p=document.createElement('div');p.className=`entry ${who==='You'?'owner':''}`;p.textContent=`${who}: ${text}`;el('thread').append(p);p.scrollIntoView({block:'nearest'});return p;}
const offlineReferencePublishers=Object.freeze({
  'un-2025':['UN Statistics Division','https://unstats.un.org/UNSDWebsite/publications/pocketbook/world-stats-pocketbook-2025.pdf'],
  'au-nca':['Australia National Capital Authority','https://www.nca.gov.au/education/canberras-history/walter-burley-griffin'],
  'ca-parks':['Parks Canada','https://parks.canada.ca/culture/designation/lieu-site/capitale-capital'],
  'fr-paris':['City of Paris','https://www.paris.fr/pages/sur-les-traces-des-expositions-universelles-de-paris-18705'],
  'ar-culture':['Government of Argentina','https://www.argentina.gob.ar/node/438078'],
  'jp-tmg':['Tokyo Metropolitan Government','https://www.english.metro.tokyo.lg.jp/w/000-101-007591'],
  'ke-wildlife':['Kenya Ministry of Tourism and Wildlife','https://www.tourism.go.ke/wp-content/uploads/2021/07/WILDLIFE-POLICY-2020.pdf']
});
const offlineSciencePublishers=Object.freeze({
  'nasa-sky':['NASA Space Place','https://spaceplace.nasa.gov/blue-sky/en/'],
  'nasa-seasons':['NASA Space Place','https://spaceplace.nasa.gov/seasons/en/'],
  'usgs-density':['U.S. Geological Survey','https://www.usgs.gov/water-science-school/science/water-density'],
  'nasa-moon':['NASA Science','https://science.nasa.gov/moon/top-moon-questions/'],
  'nasa-gravity':['NASA Space Place','https://spaceplace.nasa.gov/what-is-gravity/en/'],
  'nasa-stars':['NASA Science','https://science.nasa.gov/exoplanets/stars/']
});
function offlineReferenceKeys(value,keys){return !!value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).length===keys.length&&keys.every(key=>Object.hasOwn(value,key));}
function offlineReferenceText(value){return typeof value==='string'&&value.length>0&&value.length<=160&&!/[\u0000-\u001f\u007f]/.test(value);}
function validOfflineReference(value){
  const timing=value?.timing,sources=timing?.fact_sources;
  if(value?.action_id!=null||value?.work_action_id!=null||value?.replayed===true||timing?.reply_route!=='vance-quick-replies-v2:offline-public-reference'||timing?.planning_path!=='offline-public-reference'||timing?.tool_state!=='saved-local-reference'||!Array.isArray(sources)||sources.length!==1)return null;
  const receipt=sources[0];
  if(!offlineReferenceKeys(receipt,['kind','version','status','intent','reviewed_on','facts'])||receipt.kind!=='offline-public-reference'||receipt.reviewed_on!=='2026-11-28'||!['covered','not-covered','stale'].includes(receipt.status)||!Array.isArray(receipt.facts))return null;
  const science=receipt.version==='vance-offline-science-reference-v1';
  if(science?receipt.intent!=='science-topic':receipt.version!=='vance-offline-geography-reference-v1'||!['capital','capital-and-detail','city-detail'].includes(receipt.intent))return null;
  const publishers=science?offlineSciencePublishers:offlineReferencePublishers;
  const expected=receipt.status==='covered'?(science||receipt.intent==='capital-and-detail'?2:1):0;
  if(receipt.facts.length!==expected)return null;
  for(const fact of receipt.facts){
    if(!offlineReferenceKeys(fact,['subject','predicate','value','source_id','publisher','url','reviewed_on'])||![fact.subject,fact.predicate,fact.value].every(offlineReferenceText)||fact.reviewed_on!==receipt.reviewed_on||!Object.hasOwn(publishers,fact.source_id))return null;
    const known=publishers[fact.source_id];if(fact.publisher!==known[0]||fact.url!==known[1])return null;
  }
  return receipt;
}
function clearOfflineReference(){
  const panel=el('offline-reference-sources');if(!panel)return;
  panel.hidden=true;panel.open=false;el('offline-reference-summary').textContent='Saved reference';el('offline-reference-note').textContent='';el('offline-reference-list').replaceChildren();
}
function showOfflineReference(value){
  clearOfflineReference();const panel=el('offline-reference-sources');if(!panel)return;
  if(!connected||closed||!studioOwnerOffline||studioCompanyActive!==false||companyMuted||browserMute||priorityPending!==null||document.visibilityState!=='visible'||el('studio-room').hidden||value.generation!==generation||value.company?.scope!==companyScope||value.company?.active!==false)return;
  const receipt=validOfflineReference(value);if(!receipt)return;
  el('offline-reference-summary').textContent=receipt.status==='covered'?`Saved reference · reviewed ${receipt.reviewed_on}`:'Saved reference · unavailable';
  el('offline-reference-note').textContent=receipt.status==='covered'?'Local public facts. These sources are saved, not checked live.':receipt.status==='stale'?`Saved pack reviewed ${receipt.reviewed_on}; current validity unverified. No facts supplied.`:`Saved pack reviewed ${receipt.reviewed_on}; no matching record. No facts supplied.`;
  for(const fact of receipt.facts){
    const item=document.createElement('article'),factText=document.createElement('p'),link=document.createElement('a'),url=document.createElement('small');
    factText.textContent=`${fact.subject} · ${fact.predicate}: ${fact.value}`;
    link.textContent=fact.publisher;link.href=fact.url;link.target='_blank';link.rel='noopener noreferrer';url.textContent=fact.url;
    item.append(factText,link,url);el('offline-reference-list').append(item);
  }
  panel.hidden=false;
}
function retireReplyCopy(){
  if(presentedReply){delete presentedReply.copyText;delete presentedReply.copyLabel;delete presentedReply.copyEpoch;delete presentedReply.copyScope;}
  replyCopyCandidate=null;replyCopyPending=null;el('reply-copy-bar').hidden=true;el('reply-copy').disabled=true;el('reply-copy-status').textContent='';
  const repeatButton=el('reply-repeat');if(repeatButton)repeatButton.disabled=true;
}
function replyCopyCurrent(candidate){
  const binding=candidate?.binding,line=binding?.line;
  return !!(replyCopyProtocol&&candidate&&binding===presentedReply&&binding.copyText&&
    connected&&!closed&&ws.readyState===WebSocket.OPEN&&studioCompanyActive===false&&!companyMuted&&!browserMute&&priorityPending===null&&
    !crewContact&&!voiceReviewRequired&&!pending&&candidate.generation===generation&&candidate.scope===companyScope&&candidate.scope===binding.copyScope&&candidate.epoch===playEpoch&&
    document.visibilityState==='visible'&&line.isConnected&&el('thread').lastElementChild===line&&line.getClientRects().length&&
    !line.closest('[hidden],[aria-hidden="true"]')&&getComputedStyle(line).visibility==='visible'&&
    (!line.checkVisibility||line.checkVisibility({opacityProperty:true,visibilityProperty:true,contentVisibilityAuto:true}))&&
    line.textContent===`${binding.copyLabel}: ${binding.copyText}`);
}
function offerReplyCopy(value){
  if(!replyCopyProtocol||replyCopyCandidate||!presentedReply||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request)||
    value.request!==presentedReply.request||!Number.isSafeInteger(value.generation)||!Number.isSafeInteger(value.scope))return;
  const candidate={binding:presentedReply,generation:value.generation,scope:value.scope,epoch:presentedReply.copyEpoch};
  if(!replyCopyCurrent(candidate))return;
  replyCopyCandidate=candidate;replyCopyPending=null;el('reply-copy-bar').hidden=false;el('reply-copy').disabled=false;el('reply-copy-status').textContent='';
  const repeatButton=el('reply-repeat');if(repeatButton)repeatButton.disabled=false;
}
function requestRepeatReply(){
  // Only the host's existing positive complete-reply proof opens this
  // affordance. The repeat command independently rechecks that proof and
  // its current owner/source; never invoke the reasoner or replay media here.
  if(!replyCopyCurrent(replyCopyCandidate)){retireReplyCopy();return;}
  if(replyIsPlaying()||speechSynthesis.speaking||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null)return;
  submitText('say that again');
}
function requestReplyCopy(){
  const candidate=replyCopyCandidate;
  if(!replyCopyCurrent(candidate)){retireReplyCopy();return;}
  if(replyCopyPending)return;
  if(!navigator.clipboard?.writeText){el('reply-copy-status').textContent='Clipboard access is unavailable. Select the reply text to copy it manually.';return;}
  const nonce=Array.from(crypto.getRandomValues(new Uint8Array(12)),v=>v.toString(16).padStart(2,'0')).join('');
  const operation={candidate,nonce};replyCopyPending=operation;el('reply-copy').disabled=true;el('reply-copy-status').textContent='Checking reply…';
  send({type:'reply-copy-prepare',generation:candidate.generation,scope:candidate.scope,request:candidate.binding.request,nonce});
  setTimeout(()=>{
    if(replyCopyPending!==operation||operation.writing)return;
    if(!replyCopyCurrent(candidate)){retireReplyCopy();return;}
    replyCopyPending=null;el('reply-copy').disabled=false;el('reply-copy-status').textContent='Could not check the reply. Try again or select the text manually.';
  },2000);
}
async function receiveReplyCopy(value){
  const operation=replyCopyPending,candidate=operation?.candidate;
  if(!operation||operation.writing||value.nonce!==operation.nonce||value.generation!==candidate.generation||value.scope!==candidate.scope||value.request!==candidate.binding.request)return;
  if(candidate!==replyCopyCandidate||!replyCopyCurrent(candidate)){retireReplyCopy();return;}
  if(value.available!==true){retireReplyCopy();status('That reply is no longer current. Nothing was copied.');return;}
  operation.writing=true;
  try{
    // Only this explicit click's matched current host proof can write. The
    // literal text is the complete already-displayed reply, not its label.
    await navigator.clipboard.writeText(candidate.binding.copyText);
    if(replyCopyPending===operation&&replyCopyCurrent(candidate))el('reply-copy-status').textContent='Copied.';
  }catch{
    if(replyCopyPending===operation&&replyCopyCurrent(candidate))el('reply-copy-status').textContent='Clipboard access was blocked. Try again or select the reply text manually.';
  }finally{
    if(replyCopyPending===operation){replyCopyPending=null;if(replyCopyCurrent(candidate))el('reply-copy').disabled=false;else retireReplyCopy();}
  }
}
function metrics(){el('metrics').textContent=JSON.stringify(samples,null,2);}
function replyIsPlaying(){
  if(neuralPending||neuralPlayback||neuralStream)return true;
  const clock=sample&&sampleClocks.get(sample);
  return !!clock&&clock.requestedAt!==null&&clock.cancelledAt===null&&sample.synthesis_request_to_end_event_ms===null;
}
function workAudioActive(){return !!(workUtterance||workMedia);}
function stopWorkSpeech(){
  const media=workMedia,utterance=workUtterance;
  if(!media&&!utterance)return;
  workMedia=null;workUtterance=null;const began=performance.now();
  if(media){media.controller?.abort();media.stream?.stop();releaseNeural(media.audio);}
  if(utterance)speechSynthesis.cancel();
  if(sample){sample.work_stop_to_cancel_return_ms=elapsed(performance.now(),began);metrics();}
}
function clearWorkProgress(){
  workProgressTarget=null;stopWorkSpeech();const line=el('work-progress');line.textContent='';line.hidden=true;
}
function workAudioChoice(target){
  if(!workSpeechSupported||!connected||companyMuted||priorityPending!==null||pending||replyIsPlaying()||
     transcribing||finishing||micStarting||performance.now()-watchTalkAt<450||
     !el('speak').checked||!el('speak-work').checked)return null;
  const settings=target?.voice||{},plan=voiceLocalePlan(settings,voices,el('voice').value),voice=plan.voice;
  const pocket=workMediaSupported&&!!neuralKey&&el('neural').checked&&plan.pocket;
  return pocket||voice?{voice,pocket}:null;
}
function prepareWorkSpeech(){
  const target=workProgressTarget,now=performance.now();
  if(!target?.eligible||target.preparedAt!==null||now-target.offeredAt>8000||!workAudioChoice(target))return;
  target.preparedAt=now;
  sample.work_notice_to_check_ms=elapsed(now,target.offeredAt);metrics();
  send({type:target.result?'prepare-work-result':'prepare-work-playback',generation:target.generation,request:target.request,action_id:target.action});
}
function playWorkSpeech(target,message,grant){
  if(target.preparedAt===null||!target.eligible||target.played)return;
  target.played=true;
  const choice=workAudioChoice(target),now=performance.now();
  if(!choice||now-target.preparedAt>750)return;
  if(sample){sample.work_synthesis_request_to_start_event_ms=null;sample.work_speech_complete=false;}
  stopStockPreview();
  if(choice.pocket&&typeof grant==='string'&&/^[a-f0-9]{32}$/.test(grant)&&codepoints(message)<=180){
    playWorkPocket(target,message,grant,choice.voice,now);return;
  }
  if(choice.voice)playWorkInstalled(target,message,choice.voice,now);
}
function playWorkInstalled(target,message,voice,now){
  const utterance=new SpeechSynthesisUtterance(message),turnSample=sample;
  let started=false;
  utterance.voice=voice;utterance.lang=voice.lang;utterance.rate=target.speed;
  const settle=()=>{if(workUtterance===utterance)workUtterance=null;};
  utterance.onend=()=>{if(workUtterance===utterance&&started&&turnSample){turnSample.work_speech_complete=true;metrics();}settle();};
  utterance.onerror=settle;
  utterance.onstart=()=>{
    if(workUtterance!==utterance)return;
    started=true;
    turnSample.work_synthesis_request_to_start_event_ms=elapsed(performance.now(),now);metrics();
  };
  workUtterance=utterance;
  turnSample.work_check_to_synthesis_request_ms=elapsed(now,target.preparedAt);metrics();
  speechSynthesis.speak(utterance);
}
function playWorkPocket(target,message,grant,fallbackVoice,requestedAt){
  const owned={controller:null,stream:null,audio:null},turnSample=sample,end=codepoints(message);
  const balanced=mariusBalanceFor(target.voice?.stock_voice_id),smooth=smoothPlaybackFor(target.voice?.stock_voice_id);
  workMedia=owned;syncSmoothPlayback();
  let started=false,settled=false;
  const live=()=>workMedia===owned&&workProgressTarget===target&&target.generation===generation&&target.eligible&&
    connected&&!closed&&crewContactCurrent()&&!companyMuted&&!browserMute&&priorityPending===null&&!pending&&
    !transcribing&&!finishing&&!micStarting&&el('speak').checked&&el('speak-work').checked&&el('neural').checked&&!replyIsPlaying();
  function markStarted(){
    if(!live()||started)return;started=true;
    if(turnSample){turnSample.work_synthesis_request_to_start_event_ms=elapsed(performance.now(),requestedAt);metrics();}
  }
  function finish(mayFallback=false,failed=false){
    if(settled)return;settled=true;const current=live();
    if(workMedia===owned)workMedia=null;
    owned.controller?.abort();owned.stream?.stop();releaseNeural(owned.audio);
    if(current&&!started&&mayFallback&&fallbackVoice)playWorkInstalled(target,message,fallbackVoice,performance.now());
    else if(current&&failed)status('Work update is available as text.');
    syncSmoothPlayback();
  }
  function completed(){if(live()&&started&&turnSample){turnSample.work_speech_complete=true;metrics();}finish();}
  if(turnSample){turnSample.work_check_to_synthesis_request_ms=elapsed(requestedAt,target.preparedAt);metrics();}
  if(neuralStreaming&&!balanced&&!smooth&&target.speed===1&&window.VancePcmSpeech?.ready()){
    owned.stream=window.VancePcmSpeech.start({key:neuralKey,generation:target.generation,start:0,end,workGrant:grant,live,
      onStart:markStarted,onSignal:()=>{},onDone:completed,onFailure:mayFallback=>finish(mayFallback,true)});
    if(owned.stream)return;
  }
  // Non-default speed and a not-yet-ready PCM worklet use the same bound
  // message through the buffered local renderer, never a second model call.
  (async()=>{
    const controller=new AbortController();owned.controller=controller;
    let mayFallback=false;
    try{
      const response=await fetch(`/speech?generation=${target.generation}&start=0&end=${end}&work_grant=${grant}`,{
        headers:{'X-Vance-Speech-Key':neuralKey},signal:controller.signal,cache:'no-store'});
      if(!live()||controller.signal.aborted)return;
      if(!response.ok){mayFallback=response.status===503;throw new Error('work-speech-unavailable');}
      if(response.headers.get('Content-Type')!=='audio/wav')throw new Error('work-speech-format');
      mayFallback=true;let data=await response.blob();
      if(!live()||controller.signal.aborted)return;
      if(data.size<44||data.size>960044)throw new Error('work-speech-size');
      if(balanced){data=await window.VanceBufferedStockGain.adjustBlob(data,'pocket-marius');if(!live()||controller.signal.aborted||!mariusBalanceFor(target.voice?.stock_voice_id))return;}
      const url=URL.createObjectURL(data),player=new Audio(url);owned.audio={audio:player,url};
      player.playbackRate=target.speed;
      player.onplaying=markStarted;player.onended=completed;player.onerror=()=>finish(mayFallback,true);
      await player.play();
    }catch{if(!controller.signal.aborted)finish(mayFallback,true);}
    finally{if(owned.controller===controller)owned.controller=null;if(workMedia===owned&&!live())finish();}
  })();
}
function stopWaitAudio(){
  const owned=waitPlayback;waitPlayback=null;if(!owned)return;
  owned.player.onended=owned.player.onerror=null;
  try{owned.player.pause();owned.player.removeAttribute('src');owned.player.load();}catch{}
  URL.revokeObjectURL(owned.url);
}
function retireWaitClip(){
  const wasEnabled=!!waitClip;
  stopWaitAudio();waitPrepare?.controller.abort();waitPrepare=null;waitClip=null;
  if(wasEnabled&&connected&&!closed)send({type:'reply-wait-setting',enabled:false});
  if(el('speak-wait'))el('speak-wait').checked=false;
  if(el('wait-speech-status'))el('wait-speech-status').textContent='Off. Prepare a short local clip before your next voice turn.';
}
function mariusBalanceFor(voiceId){return mariusBalanced===true&&voiceId==='pocket-marius'&&stockVoiceState?.active===voiceId&&studioLocalReview&&studioCompanyActive===false&&!companyMuted&&!browserMute&&!!window.VanceBufferedStockGain?.adjustBlob;}
function waitVoiceSignature(){return JSON.stringify([stockVoiceState?.active,localeFingerprint,waitSpeed,companyScope,mariusBalanceFor(stockVoiceState?.active)]);}
function waitAudioAllowed(){
  return replyWaitSupported&&studioOwnerOffline&&studioCompanyActive===false&&connected&&!closed&&
    !companyMuted&&!browserMute&&browserMuteRequest===null&&priorityPending===null&&!document.hidden&&
    !stream&&!micStarting&&!transcribing&&!finishing&&!awaitingTranscript&&!wireCapture&&!transcriptReview&&
    !voiceReviewRequired&&!workAudioActive()&&!stockPreview&&!replyIsPlaying()&&
    !!el('speak-wait')?.checked&&el('speak').checked&&el('neural').checked&&!!neuralKey&&
    !!stockVoiceState?.voices.some(item=>item.id===stockVoiceState.active)&&voiceLocalePlan(localeSaved,voices,el('voice').value).pocket;
}
function updateWaitVoice(value){
  const previous=waitVoiceSignature();
  if(typeof value?.speed==='number'&&Number.isFinite(value.speed)&&value.speed>=0.5&&value.speed<=2)waitSpeed=value.speed;
  rememberLocale(value);
  if(previous!==waitVoiceSignature()&&(waitClip||waitPrepare))retireWaitClip();
}
async function prepareWaitClip(){
  if(!el('speak-wait')?.checked){retireWaitClip();return;}
  const line=el('wait-speech-status');
  if(pending||!waitAudioAllowed()){
    retireWaitClip();line.textContent='Unavailable now. Finish the turn and turn off the microphone, then try again.';return;
  }
  const controller=new AbortController(),owned={controller,generation,signature:waitVoiceSignature(),voice:stockVoiceState.active};
  waitPrepare=owned;line.textContent='Preparing one short local audio clip…';
  try{
    const response=await fetch('/reply-wait-clip?voice='+encodeURIComponent(owned.voice),{headers:{'X-Vance-Speech-Key':neuralKey},cache:'no-store',signal:controller.signal});
    if(!response.ok||response.headers.get('Content-Type')!=='audio/wav')throw Error('clip unavailable');
    let blob=await response.blob();
    if(blob.size<=44||blob.size>192044)throw Error('invalid clip');
    if(waitPrepare!==owned)return;
    if(mariusBalanceFor(owned.voice)){blob=await window.VanceBufferedStockGain.adjustBlob(blob,owned.voice);if(waitPrepare!==owned)return;}
    if(pending||generation!==owned.generation||owned.signature!==waitVoiceSignature()||!waitAudioAllowed())throw Error('session changed');
    waitPrepare=null;waitClip={blob,signature:owned.signature,voice:owned.voice,lastGeneration:null};
    send({type:'reply-wait-setting',enabled:true});
    line.textContent='Ready · one brief update during a longer eligible voice turn, with the microphone off.';
  }catch{
    if(waitPrepare!==owned)return;
    retireWaitClip();line.textContent='Local waiting audio unavailable. You can try preparing it again.';
  }
}
function showWaitAudio(value){
  const clip=waitClip;
  if(!clip||!pending||value.protocol!==replyWaitProtocol||value.generation!==generation||value.request!==submittedRequest?.id||
    value.scope!==companyScope||value.voice_id!==clip.voice||clip.signature!==waitVoiceSignature()||
    clip.lastGeneration===generation||!waitAudioAllowed()||waitPlayback)return;
  clip.lastGeneration=generation;
  const url=URL.createObjectURL(clip.blob),player=new Audio(url),owned={url,player};waitPlayback=owned;
  player.playbackRate=waitSpeed;
  player.onended=player.onerror=()=>{if(waitPlayback===owned)stopWaitAudio();};
  try{Promise.resolve(player.play()).then(()=>{if(waitPlayback!==owned)player.pause();}).catch(()=>{if(waitPlayback===owned)stopWaitAudio();});}
  catch{if(waitPlayback===owned)stopWaitAudio();}
}
function suspendSpeech(){speechRequested=false;el('speak').checked=false;stopStockPreview();stopWorkSpeech();retireWaitClip();syncChatReplyMode();}
// The chat control is only a view of the existing session checkbox and
// renderer support, never a second media preference or playback claim.
function syncChatReplyMode(){
  const button=el('studio-reply-mode-toggle'),label=el('studio-reply-mode-state'),speak=el('speak');if(!button||!label||!speak)return;
  const supported=voices.length>0||!!(neuralKey&&el('neural').checked),paused=companyMuted||browserMute||priorityPending!==null||browserMuteRequest!==null;
  const enabled=connected&&!closed&&!paused&&supported&&!speak.disabled&&!document.hidden;
  const voice=connected&&!closed&&!paused&&supported&&speak.checked===true;
  button.disabled=!enabled;button.setAttribute('aria-pressed',String(voice));
  const text=closed?'Session ended.':!connected?'Connecting…':paused?'Paused for human communication.':!supported?'Text only · local voice unavailable.':voice?'Voice replies selected.':'Text only.';
  if(label.textContent!==text)label.textContent=text;
}
function toggleChatReplyMode(){
  const button=el('studio-reply-mode-toggle'),speak=el('speak');syncChatReplyMode();
  if(!button||!speak||button.disabled||!crewContactCurrent())return false;
  speak.checked=!speak.checked;speak.dispatchEvent(new Event('change',{bubbles:true}));syncChatReplyMode();return true;
}
function applyStudioPresentation(frame){
  const mode=frame?.studio_presentation?.mode,control=frame?.studio_presentation;
  if(!window.VanceStudio||!control||Object.keys(control).sort().join(',')!=='mode,protocol,scope'||control.protocol!=='vance-studio-presentation-v1'||!['text','speech'].includes(mode)||control.scope!==companyScope||frame.generation!==generation||!studioReviewHex(frame.request,24)||frame.request!==submittedRequest?.id||frame.action_id!==null||frame.work_action_id!=null||frame.replayed===true||!connected||closed||studioCompanyActive!==false||companyMuted||browserMute||priorityPending!==null)return false;
  if(mode==='text'){
    // Muting local reply playback is safe even if the window has just hidden.
    // No interrupt or cancellation frame: pending external work is independent.
    suspendSpeech();if(workProgressTarget)workProgressTarget.eligible=false;
    return true;
  }
  // Do not unexpectedly enable audible output from a hidden/retired request.
  if(document.hidden||submittedRequest.presentationRetired===true||submittedRequest.draftAllowed!==true)return false;
  speechRequested=true;
  const supported=voices.length>0||!!(neuralKey&&el('neural').checked);
  el('speak').disabled=!supported;el('speak').checked=supported;
  if(supported)prepareNeuralStream();
  syncChatReplyMode();
  return true;
}
function clearHomeEditor(){
  homeDraft=null;homeDiscardPanel?.retire();homeReconnectPanel?.retire();
  for(const id of ['home-to','home-subject','home-body'])el(id).value='';
  el('home-save').textContent='Save draft';
}
function homeBusy(busy){
  for(const id of ['home-to','home-subject','home-body','home-save','home-new'])el(id).disabled=busy;homeDiscardPanel?.sync();homeReconnectPanel?.sync();
}
function clearHomePane(){
  homeRequest=null;homeOffset=0;clearHomeEditor();el('home-list').replaceChildren();
  homeBusy(false);
  for(const id of ['home-open','home-prev','home-next'])el(id).disabled=true;
  el('home-status').textContent='Drafts stay in this Company context.';
}
function homePreference(value,reset=false){
  const scope=connected&&!studioOwnerOffline&&value?.active&&!value.muted&&Number.isSafeInteger(value.scope)?value.scope:null;
  if(scope!==homeScope||reset){
    clearHomePane();el('home-drafts').open=false;homeScope=scope;
  }
  el('home-drafts').hidden=scope===null;
}
function sendHome(operation,fields={},showStatus=false){
  if(!crewContactCurrent()||homeScope===null||!el('home-drafts').open||homeRequest)return;
  const request=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
  homeRequest={request,operation,showStatus};
  homeBusy(true);
  if(showStatus)el('home-status').textContent='Loading drafts…';
  else if(operation!=='list')el('home-status').textContent=operation==='read'?'Opening draft…':'Saving draft…';
  send({type:'home-drafts',operation,scope:homeScope,request,...fields});
}
function receiveHome(value){
  if(!homeRequest||value.request!==homeRequest.request||!el('home-drafts').open)return;
  if(value.type==='home-drafts'&&value.scope!==homeScope)return;
  const {operation,showStatus}=homeRequest;homeRequest=null;
  homeBusy(false);
  if(value.type==='home-drafts-error'){
    el('home-status').textContent={
      'home-draft-changed':'This draft changed or entered review. Reopen it before editing.',
      'home-draft-unavailable':'That draft is unavailable in this context.',
      'home-drafts-busy':'Drafts are busy. Try again.'
    }[value.code]||'Enter one email address, a subject and a shorter message.';
    return;
  }
  if(operation==='list'){
    el('home-list').replaceChildren();
    for(const draft of value.drafts){
      const option=document.createElement('option');
      option.value=draft.id;option.textContent=draft.subject;el('home-list').append(option);
    }
    el('home-open').disabled=value.drafts.length===0;
    el('home-prev').disabled=homeOffset===0;el('home-next').disabled=!value.more;
    if(showStatus)el('home-status').textContent=value.drafts.length?'Select a draft or write a new one.':'No saved drafts in this context.';
    return;
  }
  const draft=value.draft;
  homeDraft={id:draft.id,version:draft.version,editable:draft.editable,discardable:draft.discardable===true,payload:{...draft.payload}};
  for(const field of ['to','subject','body'])el('home-'+field).value=draft.payload[field];
  el('home-save').textContent=draft.editable?'Save changes':'Save a new copy';
  el('home-status').textContent=operation==='read'
    ?(draft.editable?'Draft opened.':'This copy is frozen. Edits can be saved as a new draft.')
    :'Saved locally. Draft ID '+draft.id;
  homeDiscardPanel?.sync();homeReconnectPanel?.sync();
  if(operation!=='read'){homeOffset=0;sendHome('list',{offset:homeOffset});}
}
function homeReconnectBinding(){
  if(!connected||closed||studioOwnerOffline||studioCompanyActive!==true||!companyContext||companyMuted||browserMute||priorityPending!==null||browserMuteRequest!==null||homeScope!==companyScope||!el('home-drafts').open||el('home-drafts').hidden||homeRequest||!homeDraft||document.hidden||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||replyIsPlaying()||workAudioActive()||speechSynthesis.speaking||ws.readyState!==WebSocket.OPEN||(crewContact&&crewContactRemaining()<=0))return null;
  if(!['to','subject','body'].every(key=>el('home-'+key).value===homeDraft.payload[key]))return null;
  return {context:companyContext,scope:companyScope,generation,draft_id:homeDraft.id,draft_version:homeDraft.version};
}
function homeDiscardBinding(){
  const b=homeReconnectBinding();if(!b||!homeDraft.discardable)return null;
  return {context:b.context,scope:b.scope,generation:b.generation,draft:{id:homeDraft.id,version:homeDraft.version,payload:{...homeDraft.payload}}};
}
function renderAvailability(){
  const node=el('company-availability');
  const link=availability?.link;
  const messages={
    ready:'The local model is ready for conversation.',
    unverified:'Open conversation is configured. Model readiness is unverified.',
    unavailable:'Open conversation is unavailable. Try a short routine or a word game.',
  };
  const message=messages[availability?.conversation];
  const visible=connected&&!companyMuted&&availability?.scope>=companyScope
    &&['online','offline','unknown'].includes(link)&&typeof message==='string';
  node.hidden=!visible;
  node.textContent=visible?`The simulated link is ${link}. ${message}`:'';
}
function receiveAvailability(value){
  if(!value||!Number.isSafeInteger(value.scope)||value.scope<companyScope||value.scope<(availability?.scope??0))return;
  availability=value;renderAvailability();if(value.scope===companyScope&&['online','offline','unknown'].includes(value.link)){companyLink=value.link;offlineHandoffPanel?.sync();}
}
function companyPreference(value){
  studioCompanyActive=typeof value?.active==='boolean'?value.active:null;
  companyContext=value?.active===true&&typeof value.context==='string'?value.context:null;
  companyLink=['online','offline','unknown'].includes(value?.link)?value.link:null;
  companyMuted=browserMute||priorityPending!==null||value?.muted===true;
  if(value&&Number.isSafeInteger(value.scope)&&value.scope>=companyScope){
    const eligible=humanRecoveryMode==='crew'||(humanRecoveryMode==='owner'&&(!value.active||['personal','habitat'].includes(value.context)));
    humanRecoveryScope=eligible?{scope:value.scope,muted:value.muted===true}:null;
  }else if(!value)humanRecoveryScope=null;
  const oldScope=companyScope;
  if(Number.isSafeInteger(value?.scope))companyScope=Math.max(companyScope,value.scope);
  if(oldScope!==companyScope||companyMuted){retireFinishWait();clearPendingReply();studioListenPanel?.clear();}
  if(oldScope!==companyScope||studioCompanyActive!==false||companyMuted)retireReplyCopy();
  if(oldScope!==companyScope||studioCompanyActive!==false||companyMuted)retireWaitClip();
  if(oldScope!==companyScope||studioCompanyActive!==false||companyMuted)resetMariusBalance();
  if(oldScope!==companyScope||studioCompanyActive!==false||companyMuted)clearOfflineReference();
  if(oldScope!==companyScope||studioCompanyActive!==false||companyMuted){retireTasksCreateDraftRequest();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();window.VanceStudio?.clearRecentDialogue?.();window.VanceStudio?.clearLocalChecklist?.();window.VanceStudio?.clearCombinedDayPlan?.();}
  renderAvailability();
  homePreference(companyMuted?null:value);
  voiceReviewRequired=value?.active===true&&value.voice_review_required===true;
  if(oldScope!==companyScope||voiceReviewRequired)stopStockPreview();
  if((oldScope!==companyScope||companyMuted)&&el('studio-locale-sample'))el('studio-locale-sample').value='';
  if(voiceReviewRequired)el('auto').checked=false;
  el('auto').disabled=closed||voiceReviewRequired;
  if(companyMuted)suspendSpeech();
  el('speak').disabled=closed||companyMuted||(!voices.length&&!neuralKey);
  el('mic').disabled=closed||companyMuted||!recognitionAvailable;
  el('apply-recall').disabled=!connected||browserMute||!value?.active;
  if(value?.active){el('recall').value=value.recall;el('company-state').textContent=`Context: ${value.context} · Recall: ${value.recall} · Check-ins: ${value.checkins}${companyMuted?' · Paused for human communication':''}${voiceReviewRequired?' · Speech review required':''}`;}
  else el('company-state').textContent=companyMuted?'Media paused for human communication.':'Company is off. Start with Company on personal.';
  el('checkin-preview').disabled=!connected||browserMute||studioOwnerOffline;el('checkin-off').disabled=!connected||browserMute||studioOwnerOffline;
  stockControls();companyGamePanel?.sync();syncChatReplyMode();studioListenPanel?.sync();
}
function hideTranscriptShadow(){
  transcriptShadowAlternate=null;el('transcript-shadow').hidden=true;el('transcript-shadow-text').textContent='';el('transcript-shadow-use').disabled=true;
}
function dismissTranscriptShadow(notify=true){
  const binding=transcriptShadowBinding;
  if(binding&&!binding.dismissed){
    binding.dismissed=true;
    if(notify&&transcriptShadowEnabled&&connected&&!closed)send({type:'transcript-review-dismiss',capture:binding.capture,generation:binding.generation});
  }
  hideTranscriptShadow();
}
function clearTranscriptReview(){
  dismissTranscriptShadow();transcriptShadowBinding=null;
  if(transcriptReview===null)return;
  transcriptReview=null;el('text').value='';el('partial').textContent='';
}
function readTranscriptShadow(value){
  const binding=transcriptShadowBinding;
  if(!transcriptShadowEnabled||!connected||closed||companyMuted||browserMute||priorityPending!==null||!binding||binding.dismissed||binding.offered||
     binding.capture!==transcriptReview||value.capture!==binding.capture||value.generation!==binding.generation||generation!==binding.generation||
     value.primary!==binding.primary||el('text').value!==binding.primary||typeof value.alternate!=='string'||!value.alternate.trim()||value.alternate.length>2000||value.alternate===binding.primary)return;
  binding.offered=true;transcriptShadowAlternate=value.alternate;el('transcript-shadow-text').textContent=value.alternate;
  el('transcript-shadow-use').disabled=false;el('transcript-shadow').hidden=false;
}
function submitText(text,review=null,humanResume=null,leadReview=null){
  if(!crewContactCurrent())return;
  if(/^(priority mute|human channel)[.! ]*$/i.test(text)){requestPriorityMute(review);return;}
  if(!connected||!text||browserMute||priorityPending!==null||googleConnecting)return;
  if(googleCard){googleCard.querySelectorAll('button').forEach(b=>b.disabled=true);googleCard=null;}
  companyGamePanel?.retire();
  retireReplyCopy();
  window.VanceStudio?.retireStarters?.();
  window.VanceStudio?.clearReadTargets?.();window.VanceStudio?.clearLeadQueue?.();window.VanceStudio?.clearBriefingControls?.();window.VanceStudio?.clearTransientRead?.();window.VanceStudio?.clearReminderEntry?.();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();window.VanceStudio?.clearConversationActivity?.();window.VanceStudio?.clearRecentDialogue?.();window.VanceStudio?.clearLocalChecklist?.();window.VanceStudio?.clearCombinedDayPlan?.();window.VanceStudio?.clearNwsPublicForecast?.();window.VanceStudio?.clearCrossrefPublicDoi?.();window.VanceStudio?.clearOpenLibraryPublicIsbn?.();window.VanceStudio?.clearLearnPublicDocs?.();window.VanceStudio?.clearWikipediaPublicArticle?.();window.VanceStudio?.clearPublicResearchIntent?.();window.VanceStudio?.clearTasksCreateEntry?.();window.VanceStudio?.clearTasksCreateRecovery?.();window.VanceStudio?.clearTasksDateCorrection?.();window.VanceStudio?.clearTasksCompletion?.();window.VanceStudio?.clearCalendarOffer?.();window.VanceStudio?.clearGmailReply?.();
  stopStockPreview();
  studioMessage({type:'studio-memory-reset'});
  prepareNeuralStream();
  clearTranscriptReview();
  clearWorkProgress();
  // Retire unfinished microphone setup before admitting the typed turn.
  if(micStarting)shutdownMic();
  // Only this exact presentation request preserves a fully completed reply
  // during idle typed-input teardown. The host decides actual eligibility.
  const repeatControl=/^(?:please,? )?(?:(?:can|could) you )?(?:say that again|repeat that)(?:,? please)?$/.test(text.toLowerCase().trim().replace(/\s+/g,' ').replace(/[.!? ]+$/,''));
  if(leadReview){clearPendingReply();submittedRequest=null;}else if(pending||replyIsPlaying()||speechSynthesis.speaking)stopSpeaking(true,false,{nextTurn:true});else cancelCapture(repeatControl,!repeatControl&&taskDateQuestionHandoffCurrent(true));
  endSpeech=performance.now();turnStart=0;
  const id=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
  submittedRequest={id,text,auto:true,draftAllowed:!document.hidden,timing:{kind:'text',sentAt:endSpeech}};pending=true;
  beginPendingReply(review===null?text:null);studioListenPanel?.sync();
  if(humanResume)send({type:'studio-human-resume',request:id,scope:humanResume.scope,generation:humanResume.generation});
  else if(leadReview)send({type:"studio-lead-followup-propose",request:id,...leadReview});
  else send({type:'text',text,request:id,...(review===null?{}:{review})});
  humanRecoveryPanel?.sync();
}
// Only actual installed local voice descriptors can satisfy preferences.
// A regional preference is a locale match, never an inferred or simulated accent.
function voiceLocaleTag(value,region=false){
  if(typeof value!=='string'||value.length>24||!/^([A-Za-z]{2,3})(?:-[A-Za-z]{4})?(?:-(?:[A-Za-z]{2}|[0-9]{3}))?$/.test(value))return null;
  const tag=value.toLowerCase(),parts=tag.split('-'),hasRegion=parts.length>1&&/^(?:[a-z]{2}|[0-9]{3})$/.test(parts.at(-1));
  return region&&!hasRegion?null:{tag,language:parts[0],region:hasRegion};
}
function voiceLocalePlan(settings,installed,selected){
  const explicit=settings?.language_explicit===true||(!Object.hasOwn(settings||{},'language_explicit')&&!!settings?.language);
  const language=explicit?voiceLocaleTag(settings.language):null;
  const region=settings?.accent?voiceLocaleTag(settings.accent,true):null;
  if((explicit&&!language)||(settings?.accent&&!region)||(language&&region&&language.language!==region.language))return {voice:null,pocket:false,reason:'invalid-or-conflicting-locale'};
  const matches=(Array.isArray(installed)?installed:[]).filter(v=>v&&v.localService===true&&typeof v.voiceURI==='string'&&!!voiceLocaleTag(v.lang));
  const compatible=matches.filter(v=>{const tag=voiceLocaleTag(v.lang);return (!language||tag.language===language.language)&&(!region||tag.tag===region.tag);});
  const voice=compatible.find(v=>v.voiceURI===selected)||compatible.find(v=>v.default===true)||compatible[0]||null;
  return {voice,pocket:!region&&(!language||language.language==='en'),reason:voice?null:'no-compatible-installed-voice'};
}
function localeDraft(){
  const language=el('studio-locale-language').value,region=el('studio-locale-region').value;
  return {language:language==='default'?null:language,language_explicit:language!=='default',accent:region==='default'?null:region};
}
function localeAllowed(){return !!localeSaved&&connected&&!closed&&!companyMuted&&!browserMute&&browserMuteRequest===null&&!voiceReviewRequired&&priorityPending===null&&!pending&&!stream&&!micStarting&&!transcribing&&!finishing&&!awaitingTranscript&&transcriptReview===null&&!replyIsPlaying()&&!workAudioActive()&&crewContactCurrent()&&!el('send').disabled;}
function localeControls(updateStatus=false){
  const language=el('studio-locale-language'),region=el('studio-locale-region');
  if(!language||!region)return;
  const allowed=localeAllowed(),owned=stockPreview?.kind==='locale',plan=voiceLocalePlan(localeDraft(),voices,el('voice').value);
  language.disabled=!allowed;region.disabled=!allowed;el('studio-locale-sample').disabled=!allowed;
  el('studio-locale-apply').disabled=!allowed||plan.reason==='invalid-or-conflicting-locale';
  el('studio-locale-reset').disabled=!allowed;
  el('studio-locale-preview').disabled=!owned&&(!allowed||!plan.voice||speechSynthesis.speaking||!!stockPreview);
  if(updateStatus&&!owned){
    const line=el('studio-locale-status');
    const saved=localeSaved?`Saved: ${localeSaved.language_explicit?localeSaved.language:'automatic language'} / ${localeSaved.accent||'automatic region'}. `:'';
    if(plan.reason==='invalid-or-conflicting-locale')line.textContent=saved+'Language and regional voice must agree, or reset to automatic.';
    else if(plan.voice)line.textContent=saved+`Matching installed local voice: ${plan.voice.name} (${plan.voice.lang}). Preview does not save or check your calendar.`;
    else line.textContent=saved+(plan.pocket&&neuralKey?'Expressive English may be available, but there is no matching installed system preview.':'No matching installed local voice. Speech will be text-only if no compatible renderer is available.');
  }
  if(typeof syncMariusControls==='function')syncMariusControls();
}
function populateLocaleMenus(force=false){
  const language=el('studio-locale-language'),region=el('studio-locale-region');if(!language||!region)return;
  const currentLang=force?(localeSaved?.language_explicit?(voiceLocaleTag(localeSaved.language)?.language||'unavailable'):'default'):(language.value||'default');
  const currentRegion=force?(localeSaved?.accent?(voiceLocaleTag(localeSaved.accent,true)?.tag||'unavailable'):'default'):(region.value||'default');
  const local=voices.map(v=>({voice:v,tag:voiceLocaleTag(v.lang)})).filter(x=>x.tag);
  const languages=new Set(local.map(x=>x.tag.language));if(neuralKey)languages.add('en');
  const regions=new Map(local.filter(x=>x.tag.region).map(x=>[x.tag.tag,x.voice.lang]));
  function menu(target,entries,selected){
    target.replaceChildren(new Option('Automatic','default'));
    for(const [value,label] of entries)target.append(new Option(label,value));
    if(selected!=='default'&&!entries.some(([value])=>value===selected))target.append(new Option(selected==='unavailable'?'Saved preference unavailable — reset':`${selected} · not installed`,selected));
    target.value=selected;
  }
  menu(language,[...languages].sort().map(x=>[x,x==='en'?'English (en)':x]),currentLang);
  menu(region,[...regions].sort(([a],[b])=>a.localeCompare(b)).map(([key,label])=>[key,key==='en-gb'?'English · United Kingdom (en-GB)':key==='en-us'?'English · United States (en-US)':label]),currentRegion);
  localeControls(true);
}
function rememberLocale(value){
  if(!value||!Object.hasOwn(value,'language')||!Object.hasOwn(value,'accent'))return;
  const next={language:value.language,language_explicit:value.language_explicit===true||(!Object.hasOwn(value,'language_explicit')&&!!value.language),accent:value.accent};
  const fingerprint=JSON.stringify(next);if(fingerprint===localeFingerprint)return;
  localeSaved=next;localeFingerprint=fingerprint;populateLocaleMenus(true);
}
function applyLocale(reset=false){
  if(!localeAllowed())return;
  const value=reset?{language:null,language_explicit:false,accent:null}:localeDraft(),plan=voiceLocalePlan(value,voices,el('voice').value);
  if(plan.reason==='invalid-or-conflicting-locale'){localeControls(true);return;}
  stopStockPreview();
  submitText(`voice locale ${value.language||'default'} ${value.accent||'default'}`);
}
function previewLocale(){
  const line=el('studio-locale-status');
  if(stockPreview?.kind==='locale'){stopStockPreview();return;}
  if(!localeAllowed()||speechSynthesis.speaking||stockPreview){line.textContent='Finish current speech or microphone capture before previewing.';return;}
  const plan=voiceLocalePlan(localeDraft(),voices,el('voice').value);if(!plan.voice){localeControls(true);return;}
  let phrase=el('studio-locale-sample').value.trim();
  if(!phrase&&voiceLocaleTag(plan.voice.lang)?.language==='en')phrase="You're free on Thursday at 12 and 2:30. Would you like for me to offer Joe both?";
  if(!phrase||codepoints(phrase)>200){line.textContent='Enter a short preview phrase in the selected language.';return;}
  const utterance=new SpeechSynthesisUtterance(phrase);utterance.voice=plan.voice;utterance.lang=plan.voice.lang;
  const owned={kind:'locale',controller:new AbortController(),utterance,statusId:'studio-locale-status'};stockPreview=owned;
  el('studio-locale-preview').textContent='Stop preview';line.textContent=`Starting a local ${plan.voice.lang} example. No calendar was checked; saved preferences are unchanged.`;
  utterance.onstart=()=>{if(stockPreview===owned)line.textContent=`Playing local ${plan.voice.lang} preview. Saved preferences unchanged.`;};
  utterance.onend=()=>{if(stockPreview===owned){stopStockPreview();line.textContent='Local voice preview finished. Saved preferences unchanged.';}};
  utterance.onerror=()=>{if(stockPreview===owned){stopStockPreview();line.textContent='Local system preview unavailable. Saved preferences unchanged.';}};
  try{speechSynthesis.speak(utterance);localeControls();}catch{stopStockPreview();line.textContent='Local system preview unavailable. Saved preferences unchanged.';}
}
function loadVoices(){
  if(closed)return;
  const chosen=preferredVoice||el('voice').value;
  voices=speechSynthesis.getVoices().filter(v=>v.localService);
  el('voice').replaceChildren();
  for(const voice of voices){const option=document.createElement('option');option.value=voice.voiceURI;option.textContent=`${voice.name} · ${voice.lang}`;el('voice').append(option);}
  if(voices.some(v=>v.voiceURI===chosen))el('voice').value=chosen;
  if(!confirmedVoice&&voices.length)confirmedVoice=el('voice').value;
  if(voices.length&&el('speak').disabled){el('speak').disabled=companyMuted;el('speak').checked=speechRequested&&!companyMuted;}
  if(!voices.length){if(!neuralKey){el('speak').checked=false;el('speak').disabled=true;}el('voice').append(new Option('No installed local voices',''));}
  populateLocaleMenus();syncChatReplyMode();
}
function voicePreference(value){preferredVoice=value?.voice_id||null;if(preferredVoice&&voices.some(v=>v.voiceURI===preferredVoice))el('voice').value=preferredVoice;confirmedVoice=el('voice').value;updateSavedPatience(value);updateWaitVoice(value);}
function stockVoiceSnapshot(value){
  const previous=stockVoiceState?.active;
  const choices=Array.isArray(value?.voices)?value.voices.filter(item=>item&&typeof item.id==='string'&&/^pocket-[a-z]+$/.test(item.id)&&typeof item.label==='string'&&item.label.length<=32):[];
  stockVoiceState=choices.length?{voices:choices,active:value.active,saved:value.saved}:null;
  if(previous!==stockVoiceState?.active)setupAudition?.reset();
  if(previous!==stockVoiceState?.active)resetMariusBalance();
  if(previous!==stockVoiceState?.active&&(waitClip||waitPrepare))retireWaitClip();
  el('stock-voice-panel').hidden=!stockVoiceState;
  el('setup-stock-voice').hidden=!stockVoiceState;
  stockSelectionPending=false;
  const menu=el('stock-voice');menu.replaceChildren();
  for(const voice of choices)menu.append(new Option(voice.label,voice.id));
  if(!stockVoiceState){stockComparison?.sync();syncMariusControls();return;}
  if(choices.some(item=>item.id===value.active))menu.value=value.active;
  const active=choices.find(item=>item.id===value.active)?.label||'Default';
  el('stock-voice-status').textContent=value.saved===value.active?`${active} selected for expressive English speech. Wording is unchanged.`:`Saved voice unavailable here. Using ${active}; your saved preference is unchanged.`;
  el('setup-stock-voice-status').textContent=`Hear ${active}, your current expressive voice.`;
  stockControls();
}
function stockControls(){
  const allowed=!!stockVoiceState&&connected&&!closed&&!companyMuted&&!browserMute&&!voiceReviewRequired&&priorityPending===null&&!stockSelectionPending;
  el('stock-voice').disabled=!allowed;
  el('stock-voice-preview').disabled=!allowed;
  el('setup-stock-preview').disabled=!allowed;
  el('stock-voice-apply').disabled=!allowed;
  el('stock-voice-reset').disabled=!allowed||!stockVoiceState?.voices.some(item=>item.id==='pocket-george');
  setupAudition?.sync();
  stockComparison?.sync();
  channelWordingPanel?.sync();
  quietHoursPanel?.sync();
  literalReaderPanel?.sync();
  syncMariusControls();
  localeControls();
}
function resetMariusBalance(){
  const changed=mariusBalanced;mariusBalanced=false;
  if(el('marius-volume-balance'))el('marius-volume-balance').checked=false;
  if(changed&&(waitClip||waitPrepare))retireWaitClip();
}
function syncMariusControls(){
  if(typeof syncSmoothPlayback==='function')syncSmoothPlayback();
  const option=el('marius-volume-option'),control=el('marius-volume-balance');if(!option||!control)return;
  const allowed=!!stockVoiceState&&stockVoiceState.active==='pocket-marius'&&studioLocalReview&&studioCompanyActive===false&&!!window.VanceBufferedStockGain?.adjustBlob&&!closed;
  if(!allowed&&mariusBalanced)resetMariusBalance();
  option.hidden=!allowed;control.checked=mariusBalanced;control.disabled=!allowed||!stockCanUse()||!!stockPreview;
  el('marius-volume-status').textContent=mariusBalanced?'On for this session · full clips use bounded gain where safe. No system volume change; first audio may start later.':'Off. Full clips can be made louder without system volume changes, but audio may start later.';
}
function changeMariusBalance(){
  const control=el('marius-volume-balance');
  if(!control||control.disabled||stockVoiceState?.active!=='pocket-marius'||!stockCanUse()||stockPreview){syncMariusControls();return;}
  mariusBalanced=control.checked===true;
  if(waitClip||waitPrepare)retireWaitClip();
  syncMariusControls();
}
// The preference is local RAM only. Snapshot it at the start of an
// eligible reply/work narration; never change media route mid-range.
function smoothPlaybackAvailable(voiceId=stockVoiceState?.active){
  return !!(connected&&!closed&&studioLocalReview&&studioCompanyActive===false&&!companyMuted&&!browserMute&&priorityPending===null&&neuralKey&&neuralStreaming&&stockVoiceState?.active===voiceId&&stockVoiceState?.saved===voiceId&&stockVoiceState?.voices.some(item=>item.id===voiceId)&&voiceLocalePlan(localeSaved||{},voices,el('voice').value).pocket);
}
function smoothPlaybackFor(voiceId){return smoothPlayback===true&&smoothPlaybackAvailable(voiceId)&&el('neural').checked&&el('speak').checked;}
function syncSmoothPlayback(){
  const option=el('smooth-playback-option'),control=el('smooth-playback');if(!option||!control)return;
  const allowed=smoothPlaybackAvailable();option.hidden=!allowed;control.checked=smoothPlayback;control.disabled=!allowed||!el('neural').checked||!el('speak').checked||!stockCanUse()||!!stockPreview;
  el('smooth-playback-status').textContent=smoothPlayback?'On · compatible local replies and work updates wait for each complete phrase before playing. First audio and gaps between phrases may take longer.':'Off · stream compatible local audio when available. Enable to wait for each complete phrase instead; first audio may take longer.';
}
function changeSmoothPlayback(){
  const control=el('smooth-playback');if(!control||control.disabled||!smoothPlaybackAvailable()||!el('neural').checked||!el('speak').checked||!stockCanUse()||stockPreview){syncSmoothPlayback();return;}
  smoothPlayback=control.checked===true;syncSmoothPlayback();
}
function stockCanUse(){return !!stockVoiceState&&connected&&!closed&&!companyMuted&&!browserMute&&!voiceReviewRequired&&priorityPending===null&&!stockSelectionPending&&!pending&&!stream&&!micStarting&&!replyIsPlaying()&&!workAudioActive()&&!speechSynthesis.speaking&&crewContactCurrent();}
function channelWordingBinding(){
  if(!studioOwnerWorkspace||studioCompanyActive!==false||crewPriorityControl||!connected||closed||companyMuted||browserMute||voiceReviewRequired||priorityPending!==null||document.hidden||ws.readyState!==WebSocket.OPEN||
     !Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  const visible=document.body.dataset.stage==='room'&&!el('studio-room').hidden;
  const idle=!pending&&!stream&&!micStarting&&!transcribing&&!finishing&&!awaitingTranscript&&transcriptReview===null&&!replyIsPlaying()&&!workAudioActive()&&!stockPreview&&!speechSynthesis.speaking&&el('studio-listen-only-state').hidden&&(!studioActionId||studioReviewCurrent()&&studioActionReview.terminal!==null);
  return {scope:companyScope,generation,visible,idle};
}
function quietHoursBinding(){
  if(studioCompanyActive===false){const b=channelWordingBinding();return b?{...b,mode:'normal',context:null,offline:studioOwnerOffline}:null;}
  if(!studioOwnerWorkspace||studioOwnerOffline||studioCompanyActive!==true||typeof companyContext!=='string'||companyContext==='drycrew'||crewPriorityControl||!connected||closed||companyMuted||browserMute||voiceReviewRequired||priorityPending!==null||document.hidden||ws.readyState!==WebSocket.OPEN||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,mode:'company',context:companyContext,offline:false,visible:document.body.dataset.stage==='room'&&!el('studio-room').hidden,idle:!pending&&!stream&&!micStarting&&!transcribing&&!finishing&&!awaitingTranscript&&transcriptReview===null&&!replyIsPlaying()&&!workAudioActive()&&!stockPreview&&!speechSynthesis.speaking};
}
if(window.VanceQuietHoursPanel&&el('studio-quiet-hours-panel')){
  quietHoursPanel=window.VanceQuietHoursPanel.mount(el('studio-quiet-hours-panel'),{binding:quietHoursBinding,refresh:()=>studioRefresh(),
    request:value=>{const b=quietHoursBinding();if(!b||b.mode!=='normal'||!b.visible||!b.idle||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24)||value.type!=='studio-quiet-hours')return false;send(value);return true;},
  });
  const observer=new MutationObserver(()=>quietHoursPanel?.sync());observer.observe(el('studio-room'),{attributes:true,attributeFilter:['hidden']});observer.observe(el('send'),{attributes:true,attributeFilter:['disabled']});observer.observe(el('status'),{childList:true,characterData:true,subtree:true});observer.observe(el('studio-action-region'),{attributes:true,attributeFilter:['hidden'],childList:true,subtree:true});
}
if(window.VanceChannelWordingPanel&&el('studio-channel-wording')){
  channelWordingPanel=window.VanceChannelWordingPanel.create({document,root:el('studio-channel-wording'),binding:channelWordingBinding,refresh:()=>studioRefresh(),
    nonce:()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join(''),
    request:value=>{const b=channelWordingBinding();if(!b?.visible||!b.idle||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24)||Object.keys(value).sort().join(',')!=='channel,expected,generation,profile,request,scope,type'||value.type!=='studio-wording-channel-change'||!['sms','voice'].includes(value.channel)||value.profile!==null&&!['butler','robotic','friend'].includes(value.profile))return false;send(value);return true;},
  });
  const observer=new MutationObserver(()=>channelWordingPanel?.sync());
  observer.observe(el('studio-room'),{attributes:true,attributeFilter:['hidden']});observer.observe(el('send'),{attributes:true,attributeFilter:['disabled']});
  observer.observe(el('status'),{childList:true,characterData:true,subtree:true});observer.observe(el('studio-action-region'),{attributes:true,attributeFilter:['hidden'],childList:true,subtree:true});
}
function stockComparisonBinding(){
  const host=el('studio-stock-compare')?.parentElement?.closest('details');
  if(!studioOwnerWorkspace||studioCompanyActive!==false||crewPriorityControl||document.hidden||document.body.dataset.stage!=='room'||el('studio-room').hidden||!host?.open||
     !neuralKey||!stockCanUse()||transcribing||finishing||awaitingTranscript||transcriptReview!==null||stockPreview&&!stockPreview.comparison||
     studioActionId&&(!studioReviewCurrent()||studioActionReview.terminal===null))return null;
  return {scope:companyScope,generation,active:stockVoiceState.active,saved:stockVoiceState.saved,voices:stockVoiceState.voices};
}
if(window.VanceStockVoiceComparison&&el('studio-stock-compare')){
  stockComparison=window.VanceStockVoiceComparison.create({document,root:el('studio-stock-compare'),binding:stockComparisonBinding,
    play:ticket=>{if(stockPreview||!stockComparison?.valid(ticket))return false;void previewStockVoice(false,ticket);return true;},
    stop:ticket=>{if(stockPreview?.comparison===ticket)stopStockPreview();},
    selectInPicker:(voice,binding)=>{const now=stockComparisonBinding();if(!now||stockPreview||now.scope!==binding.scope||now.generation!==binding.generation||now.active!==binding.active||voice===now.active||!now.voices.some(v=>v.id===voice)||el('stock-voice').disabled)return false;el('stock-voice').value=voice;el('stock-voice-apply').focus();return true;},
  });
  const compareObserver=new MutationObserver(()=>stockComparison?.sync());
  compareObserver.observe(el('studio-room'),{attributes:true,attributeFilter:['hidden']});
  compareObserver.observe(el('send'),{attributes:true,attributeFilter:['disabled']});
  compareObserver.observe(el('status'),{childList:true,characterData:true,subtree:true});
  compareObserver.observe(el('studio-action-region'),{attributes:true,attributeFilter:['hidden'],childList:true,subtree:true});
}
if(window.VanceSetupVoiceAudition&&el('setup-voice-audition')){
  setupAudition=window.VanceSetupVoiceAudition.create({
    root:el('setup-voice-audition'),status:el('setup-voice-audition-status'),feedback:el('setup-voice-audition-feedback'),recovery:el('setup-voice-audition-recovery'),
    clearButton:el('setup-voice-clear'),quietButton:el('setup-voice-quiet'),silentButton:el('setup-voice-silent'),previewButton:el('setup-stock-preview'),
    binding:()=>document.body.dataset.stage==='audio'&&!document.hidden&&!el('setup-stock-voice').hidden&&neuralKey&&stockCanUse()?{scope:companyScope,generation,voice:stockVoiceState.active}:null,
  });
}
function stopStockPreview({preserveSetupAudition=false,preserveComparison=false}={}){
  const owned=stockPreview;stockPreview=null;
  if(owned?.kind==='literal-reader')literalReaderPanel?.hostStop(owned.literalReaderTicket);
  if(!preserveSetupAudition)setupAudition?.reset();
  if(!preserveComparison)stockComparison?.retire();
  if(owned){clearTimeout(owned.auditionTimer);owned.controller.abort();if(owned.utterance){owned.utterance.onend=null;owned.utterance.onerror=null;owned.utterance.onstart=null;speechSynthesis.cancel();}if(owned.player){owned.player.onended=null;owned.player.onerror=null;owned.player.pause();owned.player.removeAttribute('src');owned.player.load();}if(owned.url)URL.revokeObjectURL(owned.url);if(owned.statusId)el(owned.statusId).textContent='Preview stopped. Saved voice unchanged.';}
  if(el('studio-locale-preview'))el('studio-locale-preview').textContent='Preview system voice';
  el('stock-voice-preview').textContent='Preview';el('setup-stock-preview').textContent='Hear VANCE';stockControls();
}
window.vanceStopStockPreview=stopStockPreview;
async function previewStockVoice(setup=false,comparison=null){
  const statusId=comparison?null:setup?'setup-stock-voice-status':'stock-voice-status',buttonId=setup?'setup-stock-preview':'stock-voice-preview';
  if(stockPreview){if(comparison)return;stopStockPreview();el(statusId).textContent='Preview stopped. Saved voice unchanged.';return;}
  if(!stockCanUse()||comparison&&!stockComparison?.valid(comparison)){if(statusId)el(statusId).textContent='Finish the current conversation turn or microphone capture first.';return;}
  if(setup)window.vanceStopSetupChecks?.();
  const selected=comparison?comparison.voice:setup?stockVoiceState.active:el('stock-voice').value;
  const voice=stockVoiceState.voices.find(item=>item.id===selected);if(!voice||!neuralKey)return;
  const audition=setup?setupAudition?.start(voice.id):null;
  if(setup&&setupAudition&&!audition)return;
  const owned={controller:new AbortController(),player:null,url:null,statusId,audition,comparison,auditionTimer:null,started:false};stockPreview=owned;
  if(statusId){el(buttonId).textContent='Stop preview';el(statusId).textContent=`Preparing a private ${voice.label} sample…`;}
  stockComparison?.sync();
  const finish=(outcome,message)=>{
    if(stockPreview!==owned)return;
    stopStockPreview({preserveSetupAudition:!!audition,preserveComparison:!!comparison});if(statusId)el(statusId).textContent=message;
    if(audition)setupAudition.finish(audition,outcome);
    if(comparison)stockComparison?.finish(comparison,outcome==='awaiting'?'completed':outcome);
  };
  if(audition||comparison)owned.auditionTimer=setTimeout(()=>finish('timeout','Preview timed out. Saved voice unchanged.'),25000);
  try{
    const response=await fetch(`/stock-preview?voice=${encodeURIComponent(voice.id)}`,{headers:{'X-Vance-Speech-Key':neuralKey},cache:'no-store',signal:owned.controller.signal});
    if(!response.ok||response.headers.get('Content-Type')!=='audio/wav')throw new Error('preview');
    let content=await response.blob();
    if(stockPreview!==owned||!stockCanUse()||comparison&&!stockComparison?.valid(comparison))return;
    let levelMatched=false;
    if(comparison?.matchLevels&&window.VanceComparisonLevel){
      let adjusted=null;try{adjusted=await window.VanceComparisonLevel.matchBlob(content);}catch{}
      if(stockPreview!==owned||!stockCanUse()||!stockComparison?.valid(comparison))return;
      if(adjusted?.matched===true&&adjusted.content instanceof Blob&&adjusted.content.type==='audio/wav'){content=adjusted.content;levelMatched=true;}
    }
    if(!comparison&&mariusBalanceFor(voice.id)){content=await window.VanceBufferedStockGain.adjustBlob(content,voice.id);if(stockPreview!==owned||!stockCanUse()||!mariusBalanceFor(voice.id))return;}
    owned.url=URL.createObjectURL(content);owned.player=new Audio(owned.url);
    owned.player.onended=()=>finish((audition||comparison)&&!owned.started?'unavailable':'awaiting',(audition||comparison)&&!owned.started?'Preview unavailable. Saved voice unchanged.':`${voice.label} sample finished. Saved voice unchanged.`);
    owned.player.onerror=()=>finish('unavailable','Preview unavailable. Saved voice unchanged.');
    await owned.player.play();
    if(stockPreview===owned){owned.started=true;if(statusId)el(statusId).textContent=`Playing ${voice.label}. Saved voice unchanged.`;if(comparison&&!stockComparison?.progress(comparison,levelMatched))stopStockPreview();}
  }catch{finish('unavailable','Preview unavailable. Saved voice unchanged.');}
  finally{if(stockPreview===owned&&!owned.player)stopStockPreview();}
}
function applyStockVoice(voiceId){
  stopStockPreview();
  if(!stockCanUse()||!stockVoiceState.voices.some(item=>item.id===voiceId)){el('stock-voice-status').textContent='Finish the current turn or choose an available voice first.';return;}
  stockSelectionPending=true;stockControls();el('stock-voice-status').textContent='Saving expressive voice…';
  send({type:'stock-voice-select',voice_id:voiceId});
}
speechSynthesis.addEventListener('voiceschanged',loadVoices);loadVoices();
function codepoints(text){return Array.from(text).length;}
const pronunciationGuide=/^\p{L}[\p{L}\p{M} '’‐‑-]*(?![\s\S])/u;
function speechDottedTimes(text){
  return Array.from(text.matchAll(/(?<![\p{L}\p{M}\p{N}_.:/@+-])(?:0?[1-9]|1[0-2])(?::[0-5][0-9])?[ \t\u00a0]+[ap]\.m\.(?![\p{L}\p{M}\p{N}_.@/])/giu));
}
function speechSentenceParts(text){
  // Protect only literal numeric internal dots and explicit dotted AM/PM.
  // A terminal meridiem dot remains a boundary unless a same-line clause
  // clearly continues, e.g. punctuation, a lowercase word or a zone label.
  const protectedDots=new Set();
  for(let i=1;i+1<text.length;i++){
    if(text[i]==='.'&&/[0-9]/u.test(text[i-1])&&/[0-9]/u.test(text[i+1]))protectedDots.add(i);
  }
  for(const match of speechDottedTimes(text)){
    const terminal=match.index+match[0].length-1;
    protectedDots.add(terminal-2);
    const rest=text.slice(terminal+1);
    if(/^[,;:]/u.test(rest)||/^[ \t\u00a0]+(?:\p{Ll}|(?:Central|Eastern|Mountain|Pacific|UTC|GMT|CST|CDT|EST|EDT|MST|MDT|PST|PDT)(?![\p{L}\p{M}\p{N}_]))/u.test(rest))protectedDots.add(terminal);
  }
  VanceSpeechBoundaryRefinements.addProtectedDots(text,protectedDots);
  const matchedClosers=VanceSpeechBoundaryRefinements.matchedClosers(text);
  const parts=[];let start=0,i=0;
  const boundary=index=>/[.!?]/u.test(text[index]||'')&&!protectedDots.has(index);
  while(i<text.length){
    if(!boundary(i)){i++;continue;}
    i++;
    while(i<text.length&&boundary(i))i++;
    i=VanceSpeechBoundaryRefinements.afterBoundary(text,i,boundary,matchedClosers);
    while(i<text.length&&/\s/u.test(text[i]))i++;
    parts.push(text.slice(start,i));start=i;
  }
  if(start<text.length||parts.length===0)parts.push(text.slice(start));
  return parts;
}
function speechLiteralTokens(text){
  // Keep the short explicit hour + dotted marker together if a qualifying
  // time falls at the hard renderer boundary. Do not change alias spans,
  // whitespace, a pathological overlong token or any original codepoint.
  const pieces=[];let cursor=0;
  const words=value=>value.match(/\S+|\s+/gu)||[];
  for(const match of speechDottedTimes(text)){
    let start=match.index,end=start+match[0].length;
    if(start<cursor)continue;
    while(start>cursor&&!/\s/u.test(text[start-1]))start--;
    while(end<text.length&&!/\s/u.test(text[end]))end++;
    if(Array.from(text.slice(start,end)).length>180)continue;
    pieces.push(...words(text.slice(cursor,start)),text.slice(start,end));cursor=end;
  }
  pieces.push(...words(text.slice(cursor)));
  return pieces;
}
function literalAliasPlan(text, aliases){
  if(!Array.isArray(aliases)||aliases.length>24)return null;
  const length=codepoints(text);let previous=0,expansion=0;
  for(const alias of aliases){
    if(!alias||Object.keys(alias).sort().join(',')!=='end,guide,start'||
      !Number.isSafeInteger(alias.start)||!Number.isSafeInteger(alias.end)||
      alias.start<previous||alias.end<=alias.start||alias.end>length||alias.end-alias.start>180||
      typeof alias.guide!=='string'||!pronunciationGuide.test(alias.guide)||codepoints(alias.guide)>160)return null;
    expansion+=Math.max(0,codepoints(alias.guide)-(alias.end-alias.start));
    if(expansion>800)return null;
    previous=alias.end;
  }
  return aliases;
}
function speechChunks(text, pronunciations, serverAliases=null){
  // Only literal words or names and plain alphabetic guides reach synthesis.
  const rules=Object.entries(pronunciations||{}).filter(([name,guide])=>
    typeof guide==='string'&&pronunciationGuide.test(name)&&pronunciationGuide.test(guide)&&codepoints(name)<=80&&codepoints(guide)<=160
  ).sort(([a],[b])=>b.length-a.length);
  const adjacent="[\\p{L}\\p{M}\\p{N}\\p{Pc}@'’‐‑-]";
  const matchName=rules.length?new RegExp(
    `(?<!${adjacent})(?:${rules.map(([name])=>`(${name})`).join('|')})(?!${adjacent})`,'giu'
  ):null;
  const chunks=[];
  let originalOffset=0,remainingExpansion=800,spoken='',boundaries=[0],spokenPoints=0;
  function flush(){
    if(spoken)chunks.push({text:spoken,boundaries});
    spoken='';boundaries=[originalOffset];spokenPoints=0;
  }
  function append(piece,originalSize){
    const size=codepoints(piece);
    if(spokenPoints+size>180||originalOffset-boundaries[0]+originalSize>180)flush();
    spoken+=piece;spokenPoints+=size;
    // A boundary inside a substituted name cannot acknowledge that name.
    for(let i=1;i<piece.length;i++)boundaries.push(originalOffset);
    originalOffset+=originalSize;
    boundaries.push(originalOffset);
  }
  function literal(part){
    // Preserve ordinary word boundaries when the hard 180-point renderer
    // limit requires more than one chunk. The individual character mapping
    // still records exact original Unicode offsets, and aliases remain atomic.
    // Only an intrinsically overlong unbroken token needs the old point-wise
    // fallback; never increase the renderer or original-range limit.
    for(const token of speechLiteralTokens(part)){
      const points=codepoints(token);
      if(spoken&&/\S/u.test(token)&&(
        spokenPoints+points>180||originalOffset-boundaries[0]+points>180
      ))flush();
      for(const char of token)append(char,1);
    }
  }
  if(serverAliases!==null){
    // The host owns the name matches and original Unicode coordinates.
    // Never re-match or normalize a substring in the browser.
    const points=Array.from(text);let aliasIndex=0;
    for(const sentence of speechSentenceParts(text)){
      const end=originalOffset+codepoints(sentence);
      while(aliasIndex<serverAliases.length&&serverAliases[aliasIndex].start<end){
        const alias=serverAliases[aliasIndex++];
        if(alias.end>end)throw new Error('invalid-pronunciation-span');
        literal(points.slice(originalOffset,alias.start).join(''));
        append(alias.guide,alias.end-alias.start);
      }
      literal(points.slice(originalOffset,end).join(''));flush();
    }
    return chunks;
  }
  for(const sentence of speechSentenceParts(text)){
    let offset=0;
    if(matchName){
      for(const match of sentence.matchAll(matchName)){
        literal(sentence.slice(offset,match.index));
        const [name]=match,guide=rules[match.slice(1).findIndex(value=>value!==undefined)][1];
        const originalSize=codepoints(name),growth=Math.max(0,codepoints(guide)-originalSize);
        if(growth<=remainingExpansion){
          append(guide,originalSize);
          remainingExpansion-=growth;
        }else literal(name);
        offset=match.index+name.length;
      }
    }
    literal(sentence.slice(offset));
    flush();
  }
  return chunks;
}
function acknowledge(complete=false){send({type:'played',generation,heard,complete});}
function releaseNeural(object){
  if(!object)return;
  object.audio.onplaying=null;object.audio.onended=null;object.audio.onerror=null;
  object.audio.pause();object.audio.removeAttribute('src');object.audio.load();
  URL.revokeObjectURL(object.url);
}
function prepareNeuralStream(){
  if(neuralStreaming&&el('neural').checked&&el('speak').checked)window.VancePcmSpeech?.prepare();
}
function stopNeuralSpeech(){
  const streaming=neuralStream;neuralStream=null;streaming?.stop();
  const pendingRequest=neuralPending;neuralPending=null;
  pendingRequest?.abort();
  const playing=neuralPlayback;neuralPlayback=null;releaseNeural(playing);
}
function interruptedSpeechSnapshot(){
  const playback=presentedReply?.speechPlayback,line=presentedReply?.line;
  if(!playback||playback.complete||playback.marked||playback.epoch!==playEpoch||playback.generation!==generation||playback.scope!==companyScope||
    !line?.isConnected||line.textContent!==`${playback.label}: ${playback.text}`||!Number.isSafeInteger(heard)||heard<0||heard>=codepoints(playback.text))return null;
  return {playback,line,heard};
}
function markInterruptedSpeech(snapshot){
  // This is deliberately a local presentation of the conservative playback
  // boundary, not a new wire receipt, durable history, or a claim of hearing.
  if(!snapshot)return;
  const {playback,line,heard:prefix}=snapshot;
  if(playback.marked||!line.isConnected||line.textContent!==`${playback.label}: ${playback.text}`)return;
  const points=Array.from(playback.text),played=points.slice(0,prefix).join(''),tail=points.slice(prefix).join('');
  const prompt=document.createElement('span');prompt.textContent=`${playback.label}: `;
  const confirmed=document.createElement('span');confirmed.className='speech-reported-prefix';confirmed.textContent=played;
  const remaining=document.createElement('span');remaining.className='speech-unplayed-tail';remaining.textContent=tail;
  const note=document.createElement('small');note.className='speech-interrupted-note';note.id=`interrupted-speech-${playback.generation}-${playback.epoch}`;note.setAttribute('role','status');
  const coverage=prefix===0?'No part of this reply was confirmed played.':`Playback reported ${prefix} of ${points.length} characters; the marked remainder was not confirmed played.`;
  note.textContent=`Speech stopped. ${coverage} ${playback.replayed?'The original completed reply is unchanged.':'Only confirmed playback can enter the saved speech context; visible text is not proof of hearing.'}`;
  // Preserve the reply itself byte-for-byte as visible text. The explanation
  // has its own node instead of masquerading as generated assistant wording.
  line.replaceChildren(prompt,confirmed,remaining);line.classList.add('speech-interrupted');line.setAttribute('aria-describedby',note.id);line.after(note);note.scrollIntoView({block:'nearest'});playback.marked=true;
}
function retireInterruptedSpeechCard(binding){
  const playback=binding?.speechPlayback,line=binding?.line;
  if(!playback?.marked||!line)return;
  const noteId=`interrupted-speech-${playback.generation}-${playback.epoch}`;
  if(line.nextElementSibling?.id===noteId)line.nextElementSibling.remove();
  if(line.getAttribute('aria-describedby')===noteId)line.removeAttribute('aria-describedby');
  line.classList.remove('speech-interrupted');
}
function cancelSpeechOutput(includePending=true,discloseInterrupted=true){
  stopWaitAudio();
  retireReplyCopy();
  clearOfflineReference();
  retireTasksCreateDraftRequest();
  stopStockPreview();
  const began=performance.now(),clock=sample&&sampleClocks.get(sample),interrupted=discloseInterrupted?interruptedSpeechSnapshot():null;++playEpoch;
  const primaryActive=(includePending&&pending)||replyIsPlaying(),active=primaryActive||workAudioActive();
  const firstCancel=primaryActive&&clock&&clock.cancelledAt===null;
  if(firstCancel){clock.cancelledAt=began;sample.cancel_requested_at=began;}
  stopNeuralSpeech();
  if(workAudioActive())stopWorkSpeech();else speechSynthesis.cancel(); // Cancel locally before network I/O.
  clearWorkProgress();
  if(firstCancel)sample.stop_command_to_cancel_return_ms=performance.now()-began;
  // Stop local audio before changing the visual card or sending the interrupt.
  markInterruptedSpeech(interrupted);
  if(sample&&primaryActive){sample.interrupted=true;metrics();}
  return active;
}
function stopSpeaking(notify=true,keepCapture=false,{nextTurn=false,discloseInterrupted=true}={}){
  companyGamePanel?.retire();
  clearPendingReply();
  window.VanceStudio?.clearReadTargets?.();window.VanceStudio?.clearLeadQueue?.();window.VanceStudio?.clearBriefingControls?.();window.VanceStudio?.clearTransientRead?.();window.VanceStudio?.clearReminderEntry?.();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();window.VanceStudio?.clearConversationActivity?.();window.VanceStudio?.clearRecentDialogue?.();window.VanceStudio?.clearLocalChecklist?.();window.VanceStudio?.clearCombinedDayPlan?.();window.VanceStudio?.clearNwsPublicForecast?.();window.VanceStudio?.clearCrossrefPublicDoi?.();window.VanceStudio?.clearOpenLibraryPublicIsbn?.();window.VanceStudio?.clearLearnPublicDocs?.();window.VanceStudio?.clearWikipediaPublicArticle?.();window.VanceStudio?.clearPublicResearchIntent?.();window.VanceStudio?.clearTasksCreateEntry?.();window.VanceStudio?.clearTasksCreateRecovery?.();window.VanceStudio?.clearTasksDateCorrection?.();window.VanceStudio?.clearTasksCompletion?.();window.VanceStudio?.clearCalendarOffer?.();window.VanceStudio?.clearGmailReply?.();
  dismissTranscriptShadow(notify);
  const active=cancelSpeechOutput(true,discloseInterrupted);
  const request=submittedRequest?.id;
  submittedRequest=null;
  if(keepCapture)awaitingTranscript=null;else cancelCapture();
  // Let the host save the latest cumulative prefix before request teardown can retire it.
  const replacement=nextTurn?{next_turn:true}:{};
  if(notify&&connected)send({type:'interrupt',generation,heard,...(keepCapture?{capture:wireCapture.id}:replacement)});
  if(!keepCapture&&request)send({type:'cancel-reply',request,...replacement});
  pending=false;
  if(typeof syncMariusControls==='function')syncMariusControls();
  status('Paused. Pending work has not been cancelled.');
  return active;
}
function speak(text,voiceSettings,delivery={},request=null,applyPronunciations=false,allowDisplay=true,aliasSpans=null,pronunciationConflict=false,replayed=false,taskDateQuestion=null,sitePreview=null){
  stopWaitAudio();
  retireReplyCopy();
  stopStockPreview();
  updateWaitVoice(voiceSettings);
  const epoch=++playEpoch,turnSample=sample,clock=sample&&sampleClocks.get(sample);
  const locale=voiceLocalePlan(voiceSettings,voices,el('voice').value),voice=locale.voice;
  const balanced=mariusBalanceFor(voiceSettings.stock_voice_id),smooth=smoothPlaybackFor(voiceSettings.stock_voice_id);
  const wantsNeural=!!neuralKey&&el('neural').checked;
  const aliasPlan=pronunciationProtocol?literalAliasPlan(text,aliasSpans):null;
  let invalidAliases=pronunciationProtocol&&(aliasPlan===null||(!applyPronunciations&&aliasPlan.length!==0));
  let bounded=[];
  if(!invalidAliases){
    try{bounded=speechChunks(text,applyPronunciations&&aliasPlan===null?voiceSettings.pronunciations:null,aliasPlan);}
    catch{invalidAliases=true;}
    // A pathological whitespace-only remainder has no trustworthy speech
    // receipt. Do not play a partial aliased reply and claim its whole range.
    if(aliasPlan?.length&&bounded.some(chunk=>!chunk.text.trim()))invalidAliases=true;
  }
  // An English, pinned expressive voice is independent of wording profile.
  // Specific accents/languages still use the established installed renderer.
  const useNeural=wantsNeural&&locale.pocket&&(aliasPlan!==null||!applyPronunciations||!Object.keys(voiceSettings.pronunciations||{}).length);
  if(useNeural&&neuralStreaming&&!balanced&&!smooth&&(voiceSettings.speed||1)===1&&delivery.speed_factor!==.9&&window.VancePcmSpeech?.ready())bounded=VanceSpeechTailGrouping.group(bounded,text);
  const canSpeak=!invalidAliases&&!companyMuted&&el('speak').checked&&(useNeural||!!voice);
  if(pronunciationConflict)el('studio-pronunciation-status').textContent='Conflicting pronunciation guides matched. VANCE will use the original spelling. Edit or reset the conflicting guides.';
  if(replyPresentation)send({type:'reply-presentation',generation,request,mode:canSpeak?'speech':'text'});
  const replyLabel=replayed?(canSpeak?'VANCE · repeated reply':'VANCE · repeated text'):(canSpeak?'VANCE · generated reply':'VANCE · text only');
  const line=entry(replyLabel,text);
  if(studioLocalReview && !studioOwnerOffline && !companyMuted && !document.hidden &&
     typeof sitePreview==='string' && /^\/site-preview\/\d{1,12}\/[a-f0-9]{32}\/[a-f0-9]{64}(?:\/draft\/[a-f0-9]{32})?$/.test(sitePreview)){
    const link=document.createElement('a');
    link.href=sitePreview;link.target='_blank';link.rel='noopener noreferrer';
    link.className='site-preview-link';
    // The receipt and deletion controls compare the exact reply text on this line.
    link.setAttribute('aria-label',sitePreview.includes('/draft/')?'Preview proposed edit':'Open private site');
    line.append(link);
  }
  presentedReply={request,line,dialogueGeneration:generation,dialogueScope:companyScope,dialogueLabel:replyLabel,dialogueOrdinaryCandidate:allowDisplay&&!replayed,...(taskDateQuestion?{taskDateQuestion:{...taskDateQuestion,complete:false,expected:line.textContent,epoch}}:{}),...(allowDisplay&&!replayed&&replyCopyProtocol?{copyText:text,copyLabel:replyLabel,copyEpoch:epoch,copyScope:companyScope}:{})};
  if(canSpeak)presentedReply.speechPlayback={text,label:replyLabel,generation,scope:companyScope,epoch,replayed,complete:false,marked:false};
  if(!canSpeak){
    status(invalidAliases?'Speech unavailable. Reply shown as text; no speech playback recorded.':replayed?'Repeated reply shown as text.':el('speak').checked&&!voice&&!useNeural&&locale.reason?'No compatible local voice. Reply shown as text; no speech playback recorded.':'Reply shown as text; no speech playback recorded.');
    localeControls();
    if(replyPresentation&&replyDisplay&&allowDisplay){
      const turn=generation,binding=presentedReply,expected=`${replyLabel}: ${text}`;
      // A display receipt is only for the exact complete DOM text after a
      // rendering opportunity, not an inference that a person read it.
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        if(epoch!==playEpoch||turn!==generation||!connected||closed||!crewContactCurrent()||
          companyMuted||browserMute||priorityPending!==null||binding!==presentedReply||
          document.visibilityState!=='visible'||!line.isConnected||!line.getClientRects().length||
          line.closest('[hidden],[aria-hidden="true"]')||getComputedStyle(line).visibility!=='visible'||
          (line.checkVisibility&&!line.checkVisibility({opacityProperty:true,visibilityProperty:true,contentVisibilityAuto:true}))||
          line.textContent!==expected)return;
        send({type:'reply-displayed',generation:turn,request,characters:codepoints(text)});if(binding.taskDateQuestion)binding.taskDateQuestion.complete=true;
      }));
    }
    return;
  }
  function next(){
    if(epoch!==playEpoch||!connected||!crewContactCurrent())return;
    const chunk=bounded.shift();if(chunk===undefined){heard=codepoints(text);if(presentedReply?.speechPlayback?.epoch===epoch)presentedReply.speechPlayback.complete=true;acknowledge(true);if(presentedReply?.request===request&&presentedReply.taskDateQuestion?.epoch===epoch&&!document.hidden)presentedReply.taskDateQuestion.complete=true;status('Ready.');prepareWorkSpeech();localeControls();return;}
    if(useNeural){playNeural(chunk);return;}
    playInstalled(chunk);
  }
  function markRequested(){
    if(clock&&clock.requestedAt===null){clock.requestedAt=performance.now();turnSample.reply_to_synthesis_request_ms=elapsed(clock.requestedAt,clock.replyAt);metrics();}
  }
  function markStarted(){
    if(clock&&clock.startedAt===null){clock.startedAt=performance.now();turnSample.synthesis_start_ms=elapsed(clock.startedAt,clock.origin);turnSample.synthesis_request_to_start_event_ms=elapsed(clock.startedAt,clock.requestedAt);metrics();}
    status('Speaking…');
  }
  function playInstalled(chunk){
    if(!voice){stopSpeaking();status('Local speech unavailable. The reply is available as text.');return;}
    const utterance=new SpeechSynthesisUtterance(chunk.text);utterance.voice=voice;utterance.lang=voice.lang;
    utterance.rate=(voiceSettings.speed||1)*(delivery.speed_factor===.9?.9:1);
    utterance.onstart=()=>{if(epoch!==playEpoch)return;markStarted();};
    utterance.onboundary=e=>{
      if(epoch!==playEpoch||e.name!=='word'||!crewContactCurrent())return;
      if(clock&&turnSample.synthesis_start_to_first_word_event_ms===null){turnSample.synthesis_start_to_first_word_event_ms=elapsed(performance.now(),clock.startedAt);metrics();}
      // charIndex is UTF-16. A boundary marks the *start* of the next word;
      // conservatively commit only the prefix before it, never the unplayed tail.
      const prefix=Number.isInteger(e.charIndex)?chunk.boundaries[e.charIndex]:undefined;
      if(prefix!==undefined){heard=Math.max(heard,prefix);acknowledge();}
    };
    function cancelledEvent(){if(clock&&clock.cancelledAt!==null&&!clock.cancelEvent){clock.cancelEvent=true;turnSample.stop_to_synthesis_event_ms=elapsed(performance.now(),clock.cancelledAt);metrics();}}
    utterance.onend=()=>{if(epoch!==playEpoch){cancelledEvent();return;}if(!crewContactCurrent())return;if(clock&&bounded.length===0){turnSample.synthesis_request_to_end_event_ms=elapsed(performance.now(),clock.requestedAt);metrics();}heard=chunk.boundaries.at(-1);acknowledge();next();};
    utterance.onerror=()=>{if(epoch!==playEpoch){cancelledEvent();return;}stopSpeaking();status('Local speech stopped. The reply is available as text.');};
    markRequested();speechSynthesis.speak(utterance);
  }
  function playNeural(chunk){
    // Preserve the existing speed/accent/pronunciation delivery paths. The
    // incremental worklet has an exact 24 kHz clock and does not alter speed.
    const streaming=neuralStreaming&&!balanced&&!smooth&&(voiceSettings.speed||1)===1&&delivery.speed_factor!==.9&&window.VancePcmSpeech?.ready();
    if(!streaming){playBufferedNeural(chunk);return;}
    const begin=chunk.boundaries[0],end=chunk.boundaries.at(-1),turn=generation;
    const live=()=>epoch===playEpoch&&turn===generation&&connected&&crewContactCurrent();
    let started=false,object;
    markRequested();
    object=window.VancePcmSpeech.start({key:neuralKey,generation:turn,start:begin,end,live,
      onStart:()=>{if(live()){started=true;markStarted();}},
      onSignal:()=>{if(live()&&clock&&turnSample.stream_first_rendered_signal_ms===null){turnSample.stream_first_rendered_signal_ms=elapsed(performance.now(),clock.origin);metrics();}},
      onDone:underrun=>{
        if(neuralStream!==object||!live())return;
        neuralStream=null;
        if(!started){stopSpeaking();return;}
        if(clock){turnSample.stream_underrun_ms=(turnSample.stream_underrun_ms??0)+underrun;
          if(bounded.length===0)turnSample.synthesis_request_to_end_event_ms=elapsed(performance.now(),clock.requestedAt);metrics();}
        // The exact whole range was drained; partial audio never implies
        // a specific character or word boundary in the saved conversation.
        heard=end;acknowledge();next();
      },
      onFailure:mayFallback=>{
        if(neuralStream!==object||!live())return;
        neuralStream=null;
        if(!started&&mayFallback&&voice){playInstalled(chunk);return;}
        stopSpeaking();status('Expressive speech stopped. The reply is available as text.');
      },
    });
    if(object){neuralStream=object;syncSmoothPlayback();}else if(live())playBufferedNeural(chunk);
  }
  async function playBufferedNeural(chunk){
    const begin=chunk.boundaries[0],end=chunk.boundaries.at(-1),turn=generation;
    const controller=new AbortController();
    neuralPending=controller;syncSmoothPlayback();
    markRequested();
    const live=()=>epoch===playEpoch&&turn===generation&&connected&&crewContactCurrent();
    let object=null,started=false,settled=false,mayFallback=false;
    const failed=()=>{
      if(settled)return;settled=true;
      if(neuralPlayback===object)neuralPlayback=null;
      releaseNeural(object);object=null;
      if(!live())return;
      if(!started&&mayFallback&&voice){playInstalled(chunk);return;}
      stopSpeaking();status('Expressive speech stopped. The reply is available as text.');
    };
    try{
      const response=await fetch(`/speech?generation=${turn}&start=${begin}&end=${end}`,{
        headers:{'X-Vance-Speech-Key':neuralKey},signal:controller.signal,cache:'no-store'
      });
      if(!live()||controller.signal.aborted)return;
      if(!response.ok){mayFallback=response.status===503;throw new Error('speech-unavailable');}
      if(response.headers.get('Content-Type')!=='audio/wav')throw new Error('speech-format');
      mayFallback=true;
      let data=await response.blob();
      if(!live()||controller.signal.aborted)return;
      if(data.size<44||data.size>960044)throw new Error('speech-size');
      if(balanced){data=await window.VanceBufferedStockGain.adjustBlob(data,'pocket-marius');if(!live()||controller.signal.aborted||!mariusBalanceFor(voiceSettings.stock_voice_id))return;}
      const url=URL.createObjectURL(data),player=new Audio(url);
      object={audio:player,url};
      neuralPlayback=object;
      player.playbackRate=(voiceSettings.speed||1)*(delivery.speed_factor===.9?.9:1);
      player.onplaying=()=>{if(live()){started=true;markStarted();}};
      player.onended=()=>{
        if(settled||neuralPlayback!==object||!live())return;
        settled=true;neuralPlayback=null;releaseNeural(object);object=null;
        // No inferred word timestamps: only a fully completed chunk is heard.
        if(!started){stopSpeaking();return;}
        if(clock&&bounded.length===0){turnSample.synthesis_request_to_end_event_ms=elapsed(performance.now(),clock.requestedAt);metrics();}
        heard=end;acknowledge();next();
      };
      player.onerror=failed;
      await player.play();
    }catch{
      if(!controller.signal.aborted)failed();
    }finally{
      if(neuralPending===controller)neuralPending=null;
    }
  }
  next();
}
function startCapture(watch=false){
  retireFinishWait();
  if(!watch)retireReplyCopy();
  if(!watch){clearWorkProgress();clearTranscriptReview();}
  const preserveQuestion=!watch&&taskDateQuestionHandoffCurrent();
  if(!watch&&submittedRequest){if(!preserveQuestion)send({type:'cancel-reply',request:submittedRequest.id,next_turn:true});if(presentedReply)delete presentedReply.taskDateQuestion;submittedRequest=null;awaitingTranscript=null;}
  captureId=null;extraSilence=0;
  transcribing=!watch;voicedMs=0;silenceMs=0;hadSpeech=false;turnStart=performance.now();
  const id=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
  wireCapture={id,origin:null,next:0,sequence:0,started:false,auto:el('auto').checked&&!voiceReviewRequired,watch,recognized:false,finishWait:window.VanceStudioFinishWait?.create(),speechRevision:0,endPending:null,nextCheckAt:0,endManual:false,resumeActivityMs:0,timing:{kind:'audio',startedAt:turnStart},...(preserveQuestion?{taskDateQuestionGeneration:generation}:{})};finishing=false;
  if(watch)preroll=[];
  send({type:'mic-start',auto:wireCapture.auto,capture:id,format:'pcm16',...(watch?{watch:true,generation}:{})});node?.port.postMessage({type:'start',capture:id,fresh:watch});
  for(const data of preroll)audioPacket(data);preroll=[];
  el('finish').disabled=watch;if(!watch)status('Listening locally…');
}
function beginWatch(){if(recognitionInterruptions&&connected&&stream&&el('barge').checked&&!wireCapture&&!transcribing&&!finishing&&!awaitingTranscript&&!transcriptReview&&generation>0)startCapture(true);}
function releaseCapture(stopAfter=false){
  if(!transcribing||!wireCapture)return;retireFinishWait();transcribing=false;finishing=true;captureId=null;extraSilence=0;endSpeech=lastVoice||performance.now();el('finish').disabled=true;
  wireCapture.timing.finishRequestedAt=performance.now();
  wireCapture.stopAfter=stopAfter===true;const id=wireCapture.id;node?.port.postMessage({type:'finish',capture:id});status('Finishing local capture…');
  setTimeout(()=>{if(finishing&&wireCapture?.id===id){cancelCapture();shutdownMic();status('Audio capture did not finish. Please use text.');}},300);
}
async function shutdownMic(){
  const epoch=++micEpoch;micStarting=false;
  // A completed capture can still be awaiting transcription/model acknowledgement.
  // Closing hardware after its flush must preserve that explicitly submitted turn.
  const saved=submittedRequest,waiting=awaitingTranscript;submittedRequest=null;cancelCapture();submittedRequest=saved;awaitingTranscript=waiting;
  transcribing=false;const oldNode=node;node=null;try{oldNode?.disconnect();}catch{}
  const oldStream=stream;stream=null;oldStream?.getTracks().forEach(t=>{try{t.stop();}catch{}});
  const old=audio;audio=null;
  // Owned resources are detached now. Do not hold the retry control hostage
  // to a browser/driver close promise that might settle after a new start.
  if(epoch===micEpoch){preroll=[];el('mic').textContent='Start microphone';el('finish').disabled=true;window.VanceStudio?.syncStarterAvailability?.();}
  if(old){try{await old.close();}catch{}}
}
function microphoneAllowed(){return !closed&&crewContactCurrent()&&connected&&recognitionAvailable&&!companyMuted&&!browserMute&&priorityPending===null;}
function micStartCurrent(epoch){return epoch===micEpoch&&microphoneAllowed();}
function microphoneFailure(error){
  if(error?.message==='mic-api-unavailable')return 'This browser cannot access a microphone here. Use text or open Studio in a local browser with microphone access.';
  if(error?.message==='mic-audio-not-running')return 'The browser could not start microphone audio. Click Start microphone to try again, or use text.';
  if(error?.message==='mic-track-unavailable'||['NotFoundError','DevicesNotFoundError'].includes(error?.name))return 'No microphone was found. Connect or select a microphone, then try again or use text.';
  if(['NotAllowedError','PermissionDeniedError','SecurityError'].includes(error?.name))return 'Microphone access was denied or blocked. Allow it in your browser settings, then try again or use text.';
  if(['NotReadableError','TrackStartError','AbortError'].includes(error?.name))return 'The microphone could not start. Check the device and whether another app is using it, then try again or use text.';
  return 'Microphone unavailable. Check the device or browser permissions, then try again or use text.';
}
async function activateMicContext(context){
  if(context.state==='running')return true;
  if(context.state==='closed')return false;
  let timer;
  try{
    const resumed=await Promise.race([
      Promise.resolve(context.resume()).then(()=>true,()=>false),
      new Promise(resolve=>{timer=setTimeout(()=>resolve(false),2500);})
    ]);
    return resumed&&context.state==='running';
  }catch{return false;}
  finally{if(timer!==undefined)clearTimeout(timer);}
}
function ownedMicLost(epoch,ownedStream,message){
  if(epoch!==micEpoch||stream!==ownedStream)return;
  // Only retire this capture/device. Never call stopSpeaking or cancel
  // an already submitted turn/authorized external work.
  const closing=shutdownMic();status(message);return closing;
}
async function microphone(){
  companyGamePanel?.retire();
  stopWaitAudio();
  if(!microphoneAllowed())return;
  retireReplyCopy();
  stopStockPreview();
  prepareNeuralStream();
  if(micStarting){const closing=shutdownMic();status('Microphone start cancelled. You can try again or use text.');await closing;return;}
  if(stream){if(transcribing)releaseCapture(true);else if(!finishing){const closing=shutdownMic();status('Microphone is off. You can start it again or use text.');await closing;}return;}
  if(pending||replyIsPlaying()||speechSynthesis.speaking)stopSpeaking(true,false,{nextTurn:true});
  const epoch=++micEpoch;micStarting=true;window.VanceStudio?.clearReadTargets?.();window.VanceStudio?.clearLeadQueue?.();window.VanceStudio?.clearBriefingControls?.();window.VanceStudio?.clearTransientRead?.();window.VanceStudio?.clearReminderEntry?.();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();window.VanceStudio?.clearConversationActivity?.();window.VanceStudio?.clearRecentDialogue?.();window.VanceStudio?.clearLocalChecklist?.();window.VanceStudio?.clearCombinedDayPlan?.();window.VanceStudio?.clearNwsPublicForecast?.();window.VanceStudio?.clearCrossrefPublicDoi?.();window.VanceStudio?.clearOpenLibraryPublicIsbn?.();window.VanceStudio?.clearLearnPublicDocs?.();window.VanceStudio?.clearWikipediaPublicArticle?.();window.VanceStudio?.clearPublicResearchIntent?.();window.VanceStudio?.clearTasksCreateEntry?.();window.VanceStudio?.clearTasksCreateRecovery?.();window.VanceStudio?.clearTasksDateCorrection?.();window.VanceStudio?.clearTasksCompletion?.();window.VanceStudio?.clearCalendarOffer?.();window.VanceStudio?.clearGmailReply?.();window.VanceStudio?.syncStarterAvailability?.();
  el('mic').textContent='Cancel microphone start';status('Waiting for microphone access…');
  try{
    if(!navigator.mediaDevices?.getUserMedia)throw new Error('mic-api-unavailable');
    const ownedStream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:false},video:false});
    if(!micStartCurrent(epoch)){ownedStream.getTracks().forEach(track=>track.stop());if(epoch===micEpoch)await shutdownMic();return;}
    stream=ownedStream;
    const tracks=ownedStream.getAudioTracks?.()??ownedStream.getTracks();
    if(!tracks.length||tracks.some(track=>track.readyState==='ended'))throw new Error('mic-track-unavailable');
    for(const track of tracks)track.addEventListener('ended',()=>ownedMicLost(epoch,ownedStream,
      'Microphone disconnected or access was revoked. Start it again or use text.'),{once:true});
    // Once attached, shutdownMic owns both the stream and the context.
    const ownedAudio=new AudioContext();audio=ownedAudio;
    status('Starting local microphone audio…');
    const activated=await activateMicContext(ownedAudio);
    if(!micStartCurrent(epoch)){if(epoch===micEpoch)await shutdownMic();return;}
    if(!activated)throw new Error('mic-audio-not-running');
    await ownedAudio.audioWorklet.addModule('/capture.js');
    if(!micStartCurrent(epoch)){if(epoch===micEpoch)await shutdownMic();return;}
    if(ownedAudio.state!=='running')throw new Error('mic-audio-not-running');
    node=new AudioWorkletNode(ownedAudio,'vance-capture');const source=ownedAudio.createMediaStreamSource(ownedStream);source.connect(node);
    const mute=ownedAudio.createGain();mute.gain.value=0;node.connect(mute).connect(ownedAudio.destination);
    node.port.onmessage=({data})=>{
      if(!connected||stream!==ownedStream||epoch!==micEpoch||!crewContactCurrent())return;
      if(data.type==='finished'){
        if(finishing&&wireCapture?.id===data.capture){const stopAfter=wireCapture.stopAfter;wireCapture.timing.sentAt=performance.now();submittedRequest={id:data.capture,auto:wireCapture.auto,draftAllowed:!document.hidden,timing:wireCapture.timing};awaitingTranscript=data.capture;send({type:'mic-finish',capture:data.capture});wireCapture=null;finishing=false;if(stopAfter||!el('barge').checked)shutdownMic();status('Transcribing locally…');}
        return;
      }
      if(data.rms!==undefined){
        if(finishing||(data.capture&&data.capture!==wireCapture?.id))return;
        if(waitHintEligible(wireCapture)&&data.capture===wireCapture.id)showFinishWait(wireCapture.finishWait?.observe(data.rms,data.ms,wireCapture.recognized===true)===true);else retireFinishWait();
        if(wireCapture?.watch){if(data.rms>0.025)watchTalkAt=performance.now();return;} // Recognition confirms before playback stops.
        const active=data.rms>((wireCapture?.confirmed||wireCapture?.recognized) ? 0.003 : 0.025);
        const speech=endpointActivity(active,data.ms);
        if(speech===null)return;
        if(speech){voicedMs+=data.ms;silenceMs=0;lastVoice=performance.now();if(wireCapture)wireCapture.timing.lastActivityAt=lastVoice;invalidateEnd();}else{silenceMs+=data.ms;if(silenceMs>80)voicedMs=0;}
        if(voicedMs>=Math.max(150,Math.min(600,Number(el('sustain').value)||240))){
          hadSpeech=true;
          if(!recognitionInterruptions){
            if(replyIsPlaying()||speechSynthesis.speaking||pending){const recent=preroll;stopSpeaking(true,false,{nextTurn:true});preroll=recent;}
            if(!transcribing&&!finishing&&el('barge').checked)startCapture();
          }
        }
        if(transcribing&&hadSpeech&&el('auto').checked&&silenceMs>endThreshold())requestEndpoint();
        return;
      }
      if(data.pcm){
        if(ws.bufferedAmount>64000){shutdownMic();stopSpeaking();status('Audio transport fell behind. Microphone stopped; please use text.');return;}
        if(wireCapture||finishing)audioPacket(data);else if(data.capture===null){preroll.push(data);if(preroll.length>3)preroll.shift();}
      }
    };
    ownedAudio.addEventListener('statechange',()=>{
      if(ownedAudio.state!=='running')ownedMicLost(epoch,ownedStream,
        'Microphone audio stopped. Start it again or use text.');
    });
    el('mic').textContent='Stop microphone';startCapture();
  }catch(error){
    if(epoch===micEpoch){
      const closing=shutdownMic();
      status(microphoneFailure(error));
      await closing;
    }
  }
  finally{if(epoch===micEpoch)micStarting=false;}
}
ws.onopen=()=>{if(!closed)send({token,...(window.VanceStudio?{studio_protocol:'vance-studio-v1',copy_protocol:'vance-reply-copy-v1',reply_wait_audio_protocol:replyWaitProtocol}:{}),playback_protocol:'vance-status-playback-v1',work_progress_protocol:'vance-foreground-work-v1',work_result_protocol:'vance-foreground-result-v1',work_speech_media_protocol:'vance-work-speech-media-v1',company_status_protocol:'vance-company-status-v1',crew_heartbeat_protocol:crewHeartbeatProtocol,transcript_shadow_protocol:'vance-transcript-shadow-v1',pronunciation_protocol:'vance-local-pronunciations-v1'});token='';};
function studioMessage(value){
  if(window.VanceStudio&&typeof window.VanceStudio.onMessage==='function'){
    if(value.studio&&Number.isSafeInteger(value.studio.context_generation)&&value.studio.context_generation<companyScope)return;
    window.VanceStudio.onMessage(value);
  }
}
function studioRefresh(){
  if(connected&&!closed&&window.VanceStudio)send({type:'studio-state'});
}
window.VanceStudio?.setRefresh?.(studioRefresh);
window.VanceStudio?.setSend?.(text=>{if(typeof text==='string'&&text.length<=2000&&text.trim())submitText(text.trim());});
window.VanceStudio?.setReview?.(value=>{
  if(!studioLocalReview||!connected||closed||!value||!['approve','cancel','status'].includes(value.operation)||
     typeof value.action_id!=='string'||!/^[a-f0-9]{32}$/.test(value.action_id)||
     typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest))return false;
  send({type:'local-review-'+value.operation,action_id:value.action_id,digest:value.digest});
  return true;
});
window.VanceStudio?.setTransientRetire?.(()=>{if(connected&&!closed&&ws.readyState===WebSocket.OPEN)send({type:'studio-transient-retire'});});
window.VanceStudio?.setDetail?.(value=>{
  if(!studioLocalReview||!connected||closed||!value||!['action_id,scope','action_id,request,scope'].includes(Object.keys(value).sort().join(','))||!studioReviewHex(value.action_id,32)||!Number.isSafeInteger(value.scope)||value.scope<0)return false;
  if(Object.hasOwn(value,'request')&&(!studioReviewHex(value.request,24)||value.scope!==companyScope))return false;
  send({type:'studio-action-detail',action_id:value.action_id,scope:value.scope,...(Object.hasOwn(value,'request')?{request:value.request}:{})});return true;
});
window.VanceStudio?.setReminders?.(value=>{
  if(!studioReminderAvailable||!connected||closed||companyMuted||browserMute||priorityPending!==null||!value||!Number.isSafeInteger(value.scope)||value.scope<companyScope)return false;
  if(value.operation==='list'){
    if(!Number.isSafeInteger(value.offset)||value.offset<0||value.offset>10000)return false;
    send({type:'studio-reminder-list',scope:value.scope,offset:value.offset});return true;
  }
  if(!['ack','cancel','snooze'].includes(value.operation)||typeof value.action_id!=='string'||!/^[a-f0-9]{32}$/.test(value.action_id)||typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest))return false;
  if(value.operation==='snooze'){
    if(!Number.isSafeInteger(value.revision)||value.revision<0||value.revision>=2147483647||![10,60].includes(value.minutes))return false;
    send({type:'studio-reminder-snooze',scope:value.scope,action_id:value.action_id,digest:value.digest,revision:value.revision,minutes:value.minutes});return true;
  }
  send({type:'studio-reminder-'+value.operation,scope:value.scope,action_id:value.action_id,digest:value.digest});return true;
});
function mailDraftBinding(){
  if(!studioLocalReview||studioOwnerOffline||document.hidden||!connected||closed||ws.readyState!==WebSocket.OPEN||studioCompanyActive!==false||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation};
}
window.VanceStudio?.setMailDrafts?.(value=>{
  const b=mailDraftBinding();if(!b||!value||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24)||!crewContactCurrent())return false;
  const shape=Object.keys(value).sort().join(',');let accepted=false;
  if(value.type==='studio-mail-drafts-browse')accepted=shape==='generation,request,scope,type';
  else if(value.type==='studio-mail-drafts-save')accepted=shape==='action_id,digest,generation,request,scope,type'&&studioReviewCurrent()&&studioActionReview.operation==='gmail.send'&&studioActionReview.terminal===null&&value.action_id===studioActionId&&value.digest===studioActionReview.digest;
  else if(value.type==='studio-mail-drafts-edit')accepted=shape==='digest,generation,id,payload,request,scope,type'&&studioReviewHex(value.id,32)&&studioReviewHex(value.digest,64)&&value.payload&&typeof value.payload==='object'&&!Array.isArray(value.payload);
  else if(value.type==='studio-mail-drafts-delete')accepted=shape==='digest,generation,id,request,scope,type'&&studioReviewHex(value.id,32)&&studioReviewHex(value.digest,64);
  if(!accepted||new TextEncoder().encode(JSON.stringify(value)).byteLength>6000)return false;send(value);return true;
},mailDraftBinding,command=>{
  const b=mailDraftBinding(),prefix='Review saved local email draft from exact form ';if(!b||!crewContactCurrent()||typeof command!=='string'||!command.startsWith(prefix)||command.length>200||el('text').value!==''||el('send').disabled||studioActionId!==null&&(!studioReviewCurrent()||!studioActionReview.terminal))return false;
  let f;try{f=JSON.parse(command.slice(prefix.length));}catch{return false;}if(!f||Object.keys(f).sort().join(',')!=='draft_digest,draft_id'||!studioReviewHex(f.draft_id,32)||!studioReviewHex(f.draft_digest,64))return false;submitText(command);return true;
});
function reminderEntryBinding(){
  if(!studioReminderAvailable||!studioLocalReview||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||replyIsPlaying()||document.hidden||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation};
}
function reminderSeriesNoticeBinding(){
  if(!studioReminderSeriesAvailable||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation};
}
function reminderSeriesBinding(){
  const b=reminderEntryBinding();return studioReminderSeriesAvailable&&b&&studioActionId===null&&typeof studioReminderSeriesZone==='string'?{...b,zone:studioReminderSeriesZone}:null;
}
window.VanceStudio?.setReminderSeries?.(value=>{
  if(!value||!studioReviewHex(value.request,24)||!Number.isSafeInteger(value.scope)||value.scope<0||!Number.isSafeInteger(value.generation)||value.generation<0)return false;
  const shape=Object.keys(value).sort().join(',');
  if(value.type==='studio-reminder-series-cancel'){
    if(shape!=='generation,request,scope,type'||!connected||closed||ws.readyState!==WebSocket.OPEN||!studioReminderSeriesAvailable)return false;
    send(value);return true;
  }
  const b=reminderSeriesBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  const accepted=(value.type==='studio-reminder-series-browse'&&shape==='generation,request,scope,type')||
    (value.type==='studio-reminder-series-preview'&&shape==='fields,generation,operation,request,scope,type'&&['create','stop','delete'].includes(value.operation)&&value.fields&&typeof value.fields==='object'&&!Array.isArray(value.fields))||
    (value.type==='studio-reminder-series-confirm'&&shape==='confirmed,generation,request,scope,token,type'&&value.confirmed===true&&studioReviewHex(value.token,32))||
    (value.type==='studio-reminder-series-ack'&&shape==='digest,generation,occurrence_id,request,scope,series_id,type'&&studioReviewHex(value.digest,64)&&studioReviewHex(value.occurrence_id,32)&&studioReviewHex(value.series_id,32));
  if(!accepted||new TextEncoder().encode(JSON.stringify(value)).byteLength>16000)return false;
  send(value);return true;
},reminderSeriesBinding,reminderSeriesNoticeBinding);
window.VanceStudio?.setReminderEntry?.(value=>{
  const b=reminderEntryBinding();if(!b||!value||value.scope!==b.scope||value.generation!==b.generation||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request)||value.request.length!==24||typeof value.date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value.date)||value.date.length!==10||typeof value.clock!=='string'||!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value.clock)||value.clock.length!==5||!(value.choice===null||['first','second'].includes(value.choice)))return false;
  send({type:'studio-reminder-time-check',request:value.request,scope:value.scope,generation:value.generation,date:value.date,clock:value.clock,choice:value.choice});return true;
},reminderEntryBinding,command=>{
  if(!reminderEntryBinding()||!crewContactCurrent()||typeof command!=='string'||command.length>2000||el('text').value.trim()||el('send').disabled)return false;
  const prefix='Create local reminder for selected Calendar event from exact form ',taskPrefix='Create local reminder for selected Google task from exact form ',replacePrefix='Replace scheduled local reminder from exact form ';
  if(command.startsWith(replacePrefix)){let f;try{f=JSON.parse(command.slice(replacePrefix.length));}catch{return false;}if(command.length>1800||!f||Object.keys(f).sort().join(',')!=='at,source_action_id,source_digest,text,timezone'||!studioReviewHex(f.source_action_id,32)||!studioReviewHex(f.source_digest,64)||typeof f.at!=='string'||typeof f.timezone!=='string'||typeof f.text!=='string')return false;}
  else if(command.startsWith(taskPrefix)){let f;try{f=JSON.parse(command.slice(taskPrefix.length));}catch{return false;}if(command.length>1800||!f||Object.keys(f).sort().join(',')!=='at,source_action_id,source_digest,task_digest,task_id,text,timezone'||!studioReviewHex(f.source_action_id,32)||!studioReviewHex(f.source_digest,64)||!studioReviewHex(f.task_digest,64)||typeof f.task_id!=='string'||!/^[A-Za-z0-9_-]{1,254}={0,2}$/.test(f.task_id)||typeof f.at!=='string'||typeof f.timezone!=='string'||typeof f.text!=='string')return false;}
  else if(command.startsWith(prefix)){let f;try{f=JSON.parse(command.slice(prefix.length));}catch{return false;}if(command.length>1800||!f||Object.keys(f).sort().join(',')!=='at,event_digest,event_id,offset_minutes,source_action_id,source_digest,text,timezone'||!studioReviewHex(f.source_action_id,32)||!studioReviewHex(f.source_digest,64)||!studioReviewHex(f.event_digest,64)||typeof f.event_id!=='string'||!f.event_id||typeof f.at!=='string'||typeof f.text!=='string'||typeof f.timezone!=='string'||!(f.offset_minutes===null||[5,10,15,30,60,120,1440].includes(f.offset_minutes)))return false;}
  else if(!command.startsWith('Create local reminder at ')||!command.includes(' with exact text '))return false;
  submitText(command);return true;
});
function calendarEntryBinding(){
  if(!studioCalendarEntryAvailable||typeof studioCalendarZone!=='string'||!studioLocalReview||studioOwnerOffline||studioCompanyActive!==false||document.hidden||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||(studioActionId!==null&&(!studioReviewCurrent()||!studioActionReview.terminal))||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,zone:studioCalendarZone};
}
window.VanceStudio?.setCalendarEntry?.(value=>{
  const b=calendarEntryBinding();
  if(!b||!value||Object.keys(value).sort().join(',')!=='end_choice,end_clock,end_date,generation,request,scope,start_choice,start_clock,start_date'||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24))return false;
  for(const edge of ['start','end'])if(typeof value[edge+'_date']!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value[edge+'_date'])||value[edge+'_date'].length!==10||typeof value[edge+'_clock']!=='string'||!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value[edge+'_clock'])||value[edge+'_clock'].length!==5||!(value[edge+'_choice']===null||['only','first','second'].includes(value[edge+'_choice'])))return false;
  send({type:'studio-calendar-entry-check',...value});return true;
},calendarEntryBinding,command=>{
  const b=calendarEntryBinding(),createPrefix='Create Google calendar event from exact form ',updatePrefix='Reschedule selected Calendar event from exact form ',taskPrefix='Create Calendar event for selected Google task from exact form ';
  if(!b||!crewContactCurrent()||typeof command!=='string'||command.length>1800||el('text').value!==''||el('send').disabled)return false;
  const prefix=command.startsWith(createPrefix)?createPrefix:command.startsWith(updatePrefix)?updatePrefix:command.startsWith(taskPrefix)?taskPrefix:null;if(!prefix)return false;
  let form;try{form=JSON.parse(command.slice(prefix.length));}catch{return false;}
  if(prefix===taskPrefix){if(!form||Object.keys(form).sort().join(',')!=='event,source_action_id,source_digest,task_digest,task_id'||!studioReviewHex(form.source_action_id,32)||!studioReviewHex(form.source_digest,64)||!studioReviewHex(form.task_digest,64)||typeof form.task_id!=='string'||!/^[A-Za-z0-9_-]{1,254}={0,2}$/.test(form.task_id))return false;form=form.event;}
  if(!form||form.timezone!==b.zone||typeof form.start!=='string'||typeof form.end!=='string')return false;
  if(prefix===createPrefix||prefix===taskPrefix){if(Object.keys(form).sort().join(',')!=='end,start,summary,timezone'||typeof form.summary!=='string'||!form.summary.trim()||Array.from(form.summary).length>200)return false;}
  else if(Object.keys(form).sort().join(',')!=='end,event_digest,event_id,source_action_id,source_digest,start,timezone'||!studioReviewHex(form.source_action_id,32)||!studioReviewHex(form.source_digest,64)||!studioReviewHex(form.event_digest,64)||typeof form.event_id!=='string'||!/^[A-Za-z0-9_-]{1,1024}$/.test(form.event_id))return false;
  submitText(command);return true;
});
window.VanceStudio?.setCalendarCancellation?.((command,selection)=>{
  const b=calendarEntryBinding(),prefix='Cancel selected Calendar event from exact form ',check='Check Calendar cancellation outcome ';
  if(!b||!selection||b.scope!==selection.scope||b.generation!==selection.generation||!crewContactCurrent()||typeof command!=='string'||command.length>1800||el('text').value!==''||el('send').disabled)return false;
  if(command.startsWith(check)){if(command.slice(check.length)!==selection.action_id||!studioReviewHex(selection.action_id,32)||!studioReviewHex(selection.digest,64))return false;}
  else{if(!command.startsWith(prefix))return false;let f;try{f=JSON.parse(command.slice(prefix.length));}catch{return false;}
    if(!f||Object.keys(f).sort().join(',')!=='confirmed_removal,event_digest,event_id,source_action_id,source_digest'||f.confirmed_removal!==true||f.source_action_id!==selection.view?.source_action_id||f.source_digest!==selection.view?.source_digest||f.event_id!==selection.event?.event_id||f.event_digest!==selection.event?.event_digest)return false;}
  submitText(command);return true;
});
function calendarOutcomeBinding(){const b=calendarEntryBinding();return b?{scope:b.scope,generation:b.generation}:null;}
window.VanceStudio?.setCalendarOutcomeCheck?.(value=>{
  const b=calendarOutcomeBinding();
  if(!b||!value||Object.keys(value).sort().join(',')!=='action_id,digest,generation,scope'||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.action_id,32)||!studioReviewHex(value.digest,64)||!crewContactCurrent()||el('text').value!==''||el('send').disabled)return false;
  submitText('RECHECK '+value.action_id);return true;
},calendarOutcomeBinding);
window.VanceStudio?.setMemory?.(value=>{
  if(!studioMemoryAvailable||!connected||closed||companyMuted||browserMute||priorityPending!==null||pending||!value||!Number.isSafeInteger(value.scope)||value.scope<companyScope||!Number.isSafeInteger(value.offset)||value.offset<0||value.offset>10000||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request))return false;
  send({type:'studio-memory-list',scope:value.scope,offset:value.offset,request:value.request});return true;
});
window.VanceStudio?.setMemoryMutation?.(value=>{
  if(!studioMemoryEditAvailable||!connected||closed||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||replyIsPlaying()||!value||!Number.isSafeInteger(value.scope)||value.scope<companyScope||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request)||!['save','forget'].includes(value.operation)||typeof value.name!=='string'||!value.name.trim()||value.name.length>80||typeof value.confirm_clear!=='boolean'||(value.digest!==null&&(typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest))))return false;
  if(value.operation==='save'&&(typeof value.content!=='string'||!value.content.trim()||value.content.length>2000||value.confirm_clear))return false;
  if(value.operation==='forget'&&(value.content!==null||value.digest===null||!value.confirm_clear))return false;
  send({type:'studio-memory-mutate',scope:value.scope,operation:value.operation,name:value.name,content:value.content,digest:value.digest,request:value.request,confirm_clear:value.confirm_clear});return true;
});
window.VanceStudio?.setConnectionRequest?.(value=>{
  if(!studioReadConnectionControls||!connected||closed||companyMuted||browserMute||priorityPending!==null||!value)return false;
  if(value.operation==='cancel'){send({type:'studio-read-connection-cancel'});return true;}
  if(pending||stream||micStarting||transcribing||finishing||awaitingTranscript||replyIsPlaying()||!['preview','confirm'].includes(value.operation)||typeof value.namespace!=='string'||!/^[a-z-]{1,64}$/.test(value.namespace)||!Number.isSafeInteger(value.scope)||value.scope<companyScope||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request))return false;
  if(value.operation==='confirm'&&(typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest)))return false;
  if(value.operation==='confirm')window.VanceStudio?.clearTransientRead?.();
  send({type:'studio-read-connection-'+value.operation,namespace:value.namespace,scope:value.scope,request:value.request,...(value.operation==='confirm'?{digest:value.digest}:{})});return true;
});
const readTargetNamespaces=new Set(['google-tasks-read','google-contacts-read','google-sheets-read','outlook-mail-read','discord-read','dropbox-read','google-slides-read','outlook-calendar-read','linear-read','asana-read','onedrive-read','google-classroom-read','microsoft-onenote-read','trello-read','gitlab-read','google-forms-read','outlook-contacts-read','microsoft-teams-read','google-chat-read','airtable-read','todoist-read','figma-read','zoom-read','hubspot-read','jira-read','calendly-read','miro-read','monday-read','box-read','confluence-read','google-analytics-read','google-search-console-read','youtube-read','microsoft-planner-read','sentry-read','microsoft-lists-read','wrike-read','zotero-read','smartsheet-read','vimeo-read','mastodon-read','microsoft-shifts-read']);
function readTargetBinding(){
  if(!studioReadConnectionControls||studioOwnerOffline||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation};
}
window.VanceStudio?.setReadTargets?.(value=>{
  const binding=readTargetBinding();
  if(!binding||!value||!readTargetNamespaces.has(value.namespace)||value.scope!==binding.scope||value.generation!==binding.generation||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request))return false;
  send({type:'studio-read-targets',namespace:value.namespace,request:value.request,scope:value.scope,generation:value.generation});return true;
},readTargetBinding);
function leadQueueBinding(){
  if(!studioLeadQueueAvailable||studioOwnerOffline||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation};
}
function conversationActivityBinding(){
  if(!studioConversationActivityAvailable||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||studioActionId!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,offline:studioOwnerOffline};
}
function recentDialogueBinding(){
  if(!studioRecentDialogueAvailable||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||browserMuteRequest!==null||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||studioActionId!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,offline:studioOwnerOffline};
}
function dialogueErasureBinding(){
  if(!studioDialogueErasureAvailable)return null;
  return recentDialogueBinding();
}
function conversationFocusBinding(){
  if(!studioConversationFocusAvailable)return null;
  return recentDialogueBinding();
}
function conversationLaneBadgeBinding(){
  if(!studioConversationLanesAvailable||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||!Number.isSafeInteger(companyScope)||companyScope<0)return null;
  return {scope:companyScope,offline:studioOwnerOffline};
}
function conversationLanesBinding(){
  if(!studioConversationLanesAvailable||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||browserMuteRequest!==null||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||(studioActionId!==null&&(!studioReviewCurrent()||!studioActionReview.terminal))||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,offline:studioOwnerOffline};
}
function referenceShelfBinding(){
  if(!studioReferenceShelfAvailable)return null;
  const b=recentDialogueBinding();return b?{...b,canAsk:studioReferenceExtractAvailable}:null;
}
function localChecklistBinding(){
  if(!studioLocalChecklistAvailable)return null;
  return recentDialogueBinding();
}
function startVisibleFreshConversation(review){
  const b=review.view?conversationLanesBinding():conversationFocusBinding();if(!b||review.scope!==b.scope||review.generation!==b.generation)return false;
  retireReplyCopy();retireWaitClip();clearOfflineReference();retireTasksCreateDraftRequest();
  currentDialogueOwnerLine=null;presentedReply=null;reply='';heard=0;el('thread').replaceChildren();el('partial').textContent='';
  // The composer, Activity audit, saved facts, reviewed drafts/work and
  // scope are independent of this visible ordinary conversation.
  return true;
}
function exactDialogueErasurePair(review){
  const b=dialogueErasureBinding(),u=currentDialogueOwnerLine,a=presentedReply,thread=el('thread');
  return !!(b&&review&&u&&a&&a.dialogueOrdinaryCandidate===true&&review.scope===b.scope&&review.generation===b.generation&&u.generation===b.generation&&u.scope===b.scope&&a.dialogueGeneration===b.generation&&a.dialogueScope===b.scope&&typeof u.request==='string'&&/^[a-f0-9]{24}$/.test(u.request)&&u.request===a.request&&u.line?.parentNode===thread&&a.line?.parentNode===thread&&u.line.nextElementSibling===a.line&&a.line===thread.lastElementChild&&u.line.textContent===`You: ${review.owner_text}`&&a.line.textContent===`${a.dialogueLabel}: ${review.reply_text}`&&reply===review.reply_text);
}
function removeErasedDialogue(review){
  if(!exactDialogueErasurePair(review))return false;
  retireReplyCopy();currentDialogueOwnerLine.line.remove();presentedReply.line.remove();currentDialogueOwnerLine=null;presentedReply=null;reply='';heard=0;clearOfflineReference();return true;
}
function nwsPublicForecastBinding(){
  if(!studioNwsPublicForecastAvailable||!studioLocalReview||studioOwnerOffline||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||studioActionId!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,offline:false};
}
function crossrefPublicDoiBinding(){
  if(!studioCrossrefPublicDoiAvailable||!studioLocalReview||studioOwnerOffline||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||studioActionId!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,offline:false};
}
function openLibraryPublicIsbnBinding(){
  if(!studioOpenLibraryPublicIsbnAvailable||!studioLocalReview||studioOwnerOffline||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||studioActionId!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,offline:false};
}
function learnPublicDocsBinding(){
  if(!studioLearnPublicDocsAvailable||!studioLocalReview||studioOwnerOffline||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||studioActionId!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,offline:false};
}
function wikipediaPublicArticleVisibility(){return studioLocalReview&&!studioOwnerOffline&&studioCompanyActive===false&&connected&&!closed&&ws.readyState===WebSocket.OPEN&&!companyMuted&&!browserMute&&priorityPending===null&&!document.hidden;}
function wikipediaPublicArticleBinding(){
  if(!studioWikipediaPublicArticleAvailable||!wikipediaPublicArticleVisibility()||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||(studioActionId!==null&&(!studioReviewCurrent()||!studioActionReview.terminal))||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,offline:false};
}
function publicResearchIntentBinding(){
  if(!studioPublicResearchIntentAvailable||!wikipediaPublicArticleVisibility()||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||(studioActionId!==null&&(!studioReviewCurrent()||!studioActionReview.terminal))||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,offline:false};
}
function studioReviewCurrent(){return !!studioActionReview&&studioActionReview.id===studioActionId&&studioActionReview.scope===companyScope&&studioActionReview.generation===generation;}
function studioReviewHex(value,length){return typeof value==='string'&&value.length===length&&!/[^a-f0-9]/.test(value);}
function tasksReviewArgs(args){
  return !!args&&typeof args==='object'&&!Array.isArray(args)&&['tasklist_id,title','due_date,tasklist_id,title'].includes(Object.keys(args).sort().join(','))&&typeof args.tasklist_id==='string'&&args.tasklist_id.length<=256&&!/[\r\n]/.test(args.tasklist_id)&&/^[A-Za-z0-9_-]{1,254}={0,2}$/.test(args.tasklist_id)&&typeof args.title==='string'&&!!args.title.trim()&&Array.from(args.title).length<=200&&Array.from(args.title).every(c=>c==='\u200c'||c==='\u200d'||!/\p{C}/u.test(c))&&(!Object.hasOwn(args,'due_date')||typeof args.due_date==='string'&&args.due_date.length===10&&/^\d{4}-\d{2}-\d{2}$/.test(args.due_date)&&args.due_date.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(args.due_date))&&new Date(args.due_date).toISOString().slice(0,10)===args.due_date);
}
function todoReviewArgs(args){
  return !!args&&typeof args==='object'&&!Array.isArray(args)&&['list_id,title','due_utc,list_id,title'].includes(Object.keys(args).sort().join(','))&&typeof args.list_id==='string'&&args.list_id.length<=512&&/^[A-Za-z0-9_+/-]{1,510}={0,2}$/.test(args.list_id)&&!/[\r\n]/.test(args.list_id)&&/[A-Za-z0-9]/.test(args.list_id)&&typeof args.title==='string'&&!!args.title.trim()&&Array.from(args.title).length<=200&&Array.from(args.title).every(c=>c==='\u200c'||c==='\u200d'||!/\p{C}/u.test(c))&&(!Object.hasOwn(args,'due_utc')||typeof args.due_utc==='string'&&args.due_utc.length===20&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\dZ$/.test(args.due_utc)&&args.due_utc.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(args.due_utc))&&new Date(args.due_utc).toISOString().replace('.000Z','Z')===args.due_utc);
}
function sameTodoReviewArgs(a,b){return todoReviewArgs(a)&&todoReviewArgs(b)&&a.list_id===b.list_id&&a.title===b.title&&a.due_utc===b.due_utc;}
function todoReviewReceipt(result){return !!result&&typeof result==='object'&&!Array.isArray(result)&&Object.keys(result).sort().join(',')==='externally_verified,operation,provider,provider_accepted,retrieved_at,verified'&&result.provider==='microsoft-todo-create'&&result.operation==='microsoft.todo.task.create'&&result.verified===true&&result.provider_accepted===true&&result.externally_verified===true&&typeof result.retrieved_at==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(result.retrieved_at)&&Number.isFinite(Date.parse(result.retrieved_at))&&new Date(result.retrieved_at).toISOString().slice(0,19)===result.retrieved_at.slice(0,19);}
function bindStudioActionReview(value){
  const review=value.review;
  if(value.generation!==generation||value.action_id!==studioActionId||!studioReviewHex(studioActionId,32)||!review||typeof review!=='object'||Array.isArray(review)||review.action_id!==studioActionId||!studioReviewHex(review.digest,64)||review.state!=='proposed'||typeof review.operation!=='string'||!review.operation||!review.arguments||typeof review.arguments!=='object'||Array.isArray(review.arguments)||!Number.isFinite(review.expires_at)||review.expires_at<=0||(review.operation==='tasks.task.create'&&!tasksReviewArgs(review.arguments))||(review.operation==='microsoft.todo.task.create'&&!todoReviewArgs(review.arguments)))return false;
  if(studioReviewCurrent())return studioActionReview.digest===review.digest&&studioActionReview.operation===review.operation&&(review.operation!=='microsoft.todo.task.create'||sameTodoReviewArgs(review.arguments,studioActionReview.args));
  studioActionReview={id:studioActionId,digest:review.digest,operation:review.operation,scope:companyScope,generation,terminal:null,args:['tasks.task.create','microsoft.todo.task.create'].includes(review.operation)?{...review.arguments}:null};return true;
}
function recordStudioActionTerminal(value){
  const review=studioActionReview,activity=value.activity;
  if(!studioReviewCurrent()||!activity||typeof activity!=='object'||Array.isArray(activity)||value.action_id!==review.id||activity.action_id!==review.id||activity.digest!==review.digest||activity.operation!==review.operation||!activity.arguments||typeof activity.arguments!=='object'||Array.isArray(activity.arguments)||!Number.isFinite(activity.expires_at)||activity.expires_at<=0||!['verified','failed','uncertain','cancelled'].includes(activity.state)||value.status!==activity.state||(review.operation==='tasks.task.create'&&(!tasksReviewArgs(activity.arguments)||activity.arguments.tasklist_id!==review.args.tasklist_id||activity.arguments.title!==review.args.title||activity.arguments.due_date!==review.args.due_date))||(review.operation==='microsoft.todo.task.create'&&!sameTodoReviewArgs(activity.arguments,review.args)))return false;
  if(activity.state==='verified'){
    if(activity.verified!==true||!activity.result||typeof activity.result!=='object'||Array.isArray(activity.result)||activity.result.verified!==true)return false;
    if(review.operation==='microsoft.todo.task.create'&&!todoReviewReceipt(activity.result))return false;
    if(review.operation==='tasks.task.create'){
      const result=activity.result;if(Object.keys(result).sort().join(',')!=='externally_verified,operation,provider,provider_accepted,retrieved_at,verified'||result.provider!=='google-tasks-create'||result.operation!=='tasks.task.create'||result.provider_accepted!==true||result.externally_verified!==true||typeof result.retrieved_at!=='string'||!Number.isFinite(Date.parse(result.retrieved_at)))return false;
    }
  }else if(activity.verified!==false||activity.result?.verified===true)return false;
  if(review.terminal&&review.terminal!=='uncertain'&&review.terminal!==activity.state)return false;
  review.terminal=activity.state;return true;
}
function acknowledgeGmailReadDisplay(value,terminal){
  const a=value.activity,p=a?.gmail_reply_followup,binding=studioActionReview;
  if(!terminal||a?.operation!=='gmail.read'||a.state!=='verified'||!p||p.version!=='studio-gmail-reply-display-v1'||!studioReviewHex(p.source_digest,64)||!studioReviewHex(p.receipt_digest,64)||typeof a.receipt!=='string'||!a.receipt||p.source_action_id!==a.action_id||p.generation!==generation||p.scope!==companyScope||!Number.isFinite(p.expires_at)||p.expires_at*1000<=Date.now())return;
  const card=document.getElementById('studio-gmail-read-source');
  if(!card)return;
  const expected=card.textContent,fields=card.querySelectorAll('dd'),preview=card.querySelector('#studio-gmail-read-receipt');
  if(!preview||preview.textContent!==a.receipt||fields.length!==2||fields[0].textContent!==p.recipient||fields[1].textContent!==p.subject)return;
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
    if(binding!==studioActionReview||!studioReviewCurrent()||!connected||closed||ws.readyState!==WebSocket.OPEN||!crewContactCurrent()||companyMuted||browserMute||priorityPending!==null||studioCompanyActive!==false||p.generation!==generation||p.scope!==companyScope||document.visibilityState!=='visible'||!card.isConnected||!card.getClientRects().length||card.closest('[hidden],[aria-hidden="true"]')||getComputedStyle(card).visibility!=='visible'||(card.checkVisibility&&!card.checkVisibility({opacityProperty:true,visibilityProperty:true,contentVisibilityAuto:true}))||card.dataset.actionId!==p.source_action_id||card.dataset.sourceDigest!==p.source_digest||card.dataset.receiptDigest!==p.receipt_digest||!preview.isConnected||preview.textContent!==a.receipt||card.textContent!==expected)return;
    send({type:'gmail-read-displayed',action_id:a.action_id,digest:a.digest,source_digest:p.source_digest,receipt_digest:p.receipt_digest,generation:p.generation,scope:p.scope});
  }));
}
function tasksCreateEntryBinding(){
  if(!studioTasksCreateAvailable||!studioLocalReview||studioOwnerOffline||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||(studioActionId!==null&&(!studioReviewCurrent()||!studioActionReview.terminal))||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,previousUncertain:studioReviewCurrent()&&studioActionReview.operation==='tasks.task.create'&&studioActionReview.terminal==='uncertain'};
}
function todoCreateEntryBinding(){
  if(!studioTodoCreateAvailable||!studioLocalReview||studioOwnerOffline||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||browserMuteRequest!==null||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||(studioActionId!==null&&(!studioReviewCurrent()||!studioActionReview.terminal))||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,previousUncertain:studioReviewCurrent()&&studioActionReview.operation==='microsoft.todo.task.create'&&studioActionReview.terminal==='uncertain'};
}
function tasksCreateDraftBinding(){
  if(!studioTasksCreateAvailable||!studioLocalReview||studioOwnerOffline||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||studioActionId!==null||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation};
}
function retireTasksCreateDraftRequest(){
  if(submittedRequest?.id)tasksCreateDraftRetiredRequest=submittedRequest.id;
  if(presentedReply)delete presentedReply.taskDateQuestion;
  window.VanceStudio?.clearTasksCreateDraft?.();
}
function taskDateQuestionMarker(frame){
  const marker=frame?.tasks_create_date_question,b=tasksCreateDraftBinding(),request=frame?.request;
  if(!b||!marker||typeof marker!=='object'||Object.keys(marker).sort().join(',')!=='generation,scope'||marker.scope!==b.scope||marker.generation!==b.generation||frame.type!=='reply'||frame.generation!==b.generation||frame.action_id!==null||frame.work_action_id!=null||frame.replayed===true||typeof request!=='string'||request.length!==24||/[^a-f0-9]/.test(request)||request!==submittedRequest?.id||submittedRequest.draftAllowed!==true||request===tasksCreateDraftRetiredRequest)return null;
  return {scope:b.scope,generation:b.generation,request};
}
function taskDateQuestionHandoffCurrent(allowWatch=false){
  const q=presentedReply?.taskDateQuestion,b=tasksCreateDraftBinding(),line=presentedReply?.line;
  return !!(q&&b&&q.complete===true&&q.scope===b.scope&&q.generation===b.generation&&q.request===presentedReply.request&&q.request===submittedRequest?.id&&submittedRequest.draftAllowed===true&&q.request!==tasksCreateDraftRetiredRequest&&q.epoch===playEpoch&&line?.isConnected&&line.textContent===q.expected&&!line.closest('[hidden],[aria-hidden="true"]')&&document.visibilityState==='visible'&&!transcribing&&!finishing&&!awaitingTranscript&&transcriptReview===null&&(!wireCapture||(allowWatch&&wireCapture.watch===true))&&!replyIsPlaying()&&!speechSynthesis.speaking&&!workAudioActive()&&crewContactCurrent());
}
function retireTaskDateQuestionGeneration(){
  if(!studioTasksCreateAvailable||!studioLocalReview||studioOwnerOffline||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||!Number.isSafeInteger(generation)||generation<1)return false;
  try{send({type:'studio-tasks-draft-followup-retire',generation});return true;}catch{return false;}
}
// A hidden question cannot authorize even a local date clarification. A turn
// ACK can arrive after visibility changes; retain only its exact request ID
// to retire the newly acknowledged generation, never an ordinary successor.
function retireHiddenTasksDraftFollowup(frame=null){
  const request=submittedRequest?.id;
  const exact=typeof request==='string'&&request.length===24&&!/[^a-f0-9]/.test(request);
  if(frame===null){
    if(!document.hidden)return false;
    if(exact)tasksDraftFollowupHiddenRequest=request;
  }else{
    if(!exact||!['turn','reply'].includes(frame.type)||frame.request!==request||frame.generation!==generation||(!document.hidden&&tasksDraftFollowupHiddenRequest!==request&&submittedRequest.draftAllowed!==false))return false;
    tasksDraftFollowupHiddenRequest=request;
  }
  return retireTaskDateQuestionGeneration();
}
function showTasksCreateDraft(value){
  const b=tasksCreateDraftBinding(),request=value?.request,draft=value?.tasks_create_draft;
  if(!b||!draft||value.type!=='reply'||value.generation!==b.generation||value.action_id!==null||value.work_action_id!=null||value.replayed===true||typeof request!=='string'||request.length!==24||/[^a-f0-9]/.test(request)||request!==submittedRequest?.id||submittedRequest.draftAllowed!==true||request===tasksCreateDraftRetiredRequest||!crewContactCurrent())return;
  const validated=window.VanceTasksCreateEntryPanel?.suggestion(draft,b);if(validated){tasksCreateDraftRetiredRequest=request;window.VanceStudio?.offerTasksCreateDraft?.(validated);}
}
window.VanceStudio?.setTasksCreateDraftBinding?.(tasksCreateDraftBinding);
window.VanceStudio?.setTasksCreateEntry?.(value=>{
  const b=tasksCreateEntryBinding();if(!b||!value||Object.keys(value).sort().join(',')!=='generation,request,scope'||value.scope!==b.scope||value.generation!==b.generation||typeof value.request!=='string'||value.request.length!==24||/[^a-f0-9]/.test(value.request))return false;
  send({type:'studio-tasks-create-lists',request:value.request,scope:value.scope,generation:value.generation});return true;
},tasksCreateEntryBinding,command=>{
  const prefix='Create Google task from exact form ',calendarPrefix='Create Google task for selected Calendar event from exact form ';
  if(!tasksCreateEntryBinding()||!crewContactCurrent()||typeof command!=='string'||!(command.startsWith(prefix)||command.startsWith(calendarPrefix))||command.length>2000||el('text').value!==''||el('send').disabled)return false;
  // Only the exact literal form command is submitted, through the existing
  // owner text-turn route; the host validates arguments and requires review.
  let args;try{if(command.startsWith(calendarPrefix)){const f=JSON.parse(command.slice(calendarPrefix.length));if(!f||Object.keys(f).sort().join(',')!=='event_digest,event_id,source_action_id,source_digest,task'||!studioReviewHex(f.source_action_id,32)||!studioReviewHex(f.source_digest,64)||!studioReviewHex(f.event_digest,64)||typeof f.event_id!=='string'||!f.event_id)return false;args=f.task;}else args=JSON.parse(command.slice(prefix.length));}catch{return false;}
  if(!tasksReviewArgs(args))return false;
  if(studioReviewCurrent()&&studioActionReview.operation==='tasks.task.create'&&studioActionReview.terminal==='uncertain'&&studioActionReview.args&&args.tasklist_id===studioActionReview.args.tasklist_id&&args.title===studioActionReview.args.title&&args.due_date===studioActionReview.args.due_date){window.VanceStudio?.tasksCreateNotice?.('The identical previous task has an uncertain outcome. Check its status instead of submitting it again.');return false;}
  submitText(command);return true;
});
window.VanceStudio?.setTodoCreateEntry?.(value=>{
  const b=todoCreateEntryBinding();if(!b||!value||Object.keys(value).sort().join(',')!=='generation,request,scope'||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24))return false;
  send({type:'studio-todo-create-lists',request:value.request,scope:value.scope,generation:value.generation});return true;
},todoCreateEntryBinding,command=>{
  const prefix='Create Microsoft To Do task ';if(!todoCreateEntryBinding()||!crewContactCurrent()||typeof command!=='string'||!command.startsWith(prefix)||command.length>2000||el('text').value!==''||el('send').disabled||el('text').disabled)return false;
  let args;try{args=JSON.parse(command.slice(prefix.length));}catch{return false;}
  if(!todoReviewArgs(args)||command!==prefix+JSON.stringify({list_id:args.list_id,title:args.title,...(Object.hasOwn(args,'due_utc')?{due_utc:args.due_utc}:{})}))return false;
  if(studioReviewCurrent()&&studioActionReview.operation==='microsoft.todo.task.create'&&studioActionReview.terminal==='uncertain'&&sameTodoReviewArgs(args,studioActionReview.args))return false;
  el('text').value=command;el('text').dispatchEvent(new Event('input',{bubbles:true}));el('text').focus({preventScroll:false});return true;
});
function tasksCreateRecoveryBinding(operation=null){const b=operation==='tasks.task.create'?tasksCreateEntryBinding():operation==='microsoft.todo.task.create'?todoCreateEntryBinding():operation===null?(tasksCreateEntryBinding()||todoCreateEntryBinding()):null;return b?{scope:b.scope,generation:b.generation}:null;}
function tasksDateCorrectionBinding(){
  if(!studioLocalReview||studioOwnerOffline||document.hidden||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation};
}
function calendarOfferBinding(){
  const b=tasksDateCorrectionBinding();
  if(!b||(studioActionId!==null&&(!studioReviewCurrent()||!studioActionReview.terminal)))return null;
  return b;
}
window.VanceStudio?.setCalendarOffer?.((command,selection)=>{
  const b=calendarOfferBinding(),prefix='Offer saved Calendar times by email from exact form ';
  if(!b||!selection||b.scope!==selection.scope||b.generation!==selection.generation||!crewContactCurrent()||typeof command!=='string'||!command.startsWith(prefix)||command.length>1800||el('text').value!==''||el('send').disabled)return false;
  let form;try{form=JSON.parse(command.slice(prefix.length));}catch{return false;}
  if(!form||Object.keys(form).sort().join(',')!=='source_action_id,source_digest,timezone,to,windows'||form.source_action_id!==selection.source_action_id||form.source_digest!==selection.source_digest||form.timezone!==selection.view.timezone||typeof form.to!=='string'||!Array.isArray(form.windows)||form.windows.length<1||form.windows.length>3)return false;
  submitText(command);return true;
},calendarOfferBinding);
window.VanceStudio?.setGmailReply?.((command,selection)=>{
  const b=calendarOfferBinding(),prefix='Reply to saved Gmail message from exact form ';
  if(!b||!selection||b.scope!==selection.scope||b.generation!==selection.generation||!crewContactCurrent()||typeof command!=='string'||!command.startsWith(prefix)||command.length>1800||el('text').value!==''||el('send').disabled)return false;
  let form;try{form=JSON.parse(command.slice(prefix.length));}catch{return false;}
  if(!form||Object.keys(form).sort().join(',')!=='body,source_action_id,source_digest'||form.source_action_id!==selection.source_action_id||form.source_digest!==selection.source_digest||typeof form.body!=='string'||!form.body.trim())return false;
  submitText(command);return true;
},calendarOfferBinding);

window.VanceStudio?.setTasksDateCorrection?.(value=>{
  if(!value||typeof value!=='object'||!['studio-tasks-date-correction-preview','studio-tasks-date-correction-confirm','studio-tasks-date-correction-cancel','studio-tasks-date-correction-reconcile'].includes(value.type)||!connected||closed||ws.readyState!==WebSocket.OPEN)return false;
  if(value.type==='studio-tasks-date-correction-cancel'){send(value);return true;}
  const binding=tasksDateCorrectionBinding();if(!binding||value.scope!==binding.scope||value.generation!==binding.generation)return false;
  send(value);return true;
},tasksDateCorrectionBinding);
window.VanceStudio?.setTasksCompletion?.(value=>{
  if(!value||typeof value!=='object'||!['studio-tasks-completion-preview','studio-tasks-completion-confirm','studio-tasks-completion-cancel','studio-tasks-completion-reconcile'].includes(value.type)||!connected||closed||ws.readyState!==WebSocket.OPEN)return false;
  if(value.type==='studio-tasks-completion-cancel'){send(value);return true;}
  const binding=tasksDateCorrectionBinding();if(!binding||value.scope!==binding.scope||value.generation!==binding.generation)return false;
  send(value);return true;
},tasksDateCorrectionBinding);
window.VanceStudio?.setTasksCreateRecovery?.((value,operation='tasks.task.create')=>{
  if(!value||Object.keys(value).sort().join(',')!=='action_id,digest,generation,scope,token,type'||!['studio-tasks-create-reconcile','studio-tasks-create-reconcile-retire'].includes(value.type)||!connected||closed||ws.readyState!==WebSocket.OPEN||!studioReviewHex(value.action_id,32)||!studioReviewHex(value.digest,64)||!studioReviewHex(value.token,32)||!Number.isSafeInteger(value.scope)||value.scope<0||!Number.isSafeInteger(value.generation)||value.generation<0)return false;
  if(!['tasks.task.create','microsoft.todo.task.create'].includes(operation))return false;
  if(value.type==='studio-tasks-create-reconcile-retire'){send({type:value.type,action_id:value.action_id,digest:value.digest,scope:value.scope,generation:value.generation,token:value.token});return true;}
  const b=tasksCreateRecoveryBinding(operation);if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  send({type:value.type,action_id:value.action_id,digest:value.digest,scope:value.scope,generation:value.generation,token:value.token});return true;
},tasksCreateRecoveryBinding);
window.VanceStudio?.setNwsPublicForecast?.(value=>{
  if(!value||typeof value!=='object'||!['nws-public-forecast-preview','nws-public-forecast-confirm','nws-public-forecast-retire'].includes(value.type)||!connected||closed||ws.readyState!==WebSocket.OPEN)return false;
  if(value.type==='nws-public-forecast-retire'){send(value);return true;}
  const b=nwsPublicForecastBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  send(value);return true;
},nwsPublicForecastBinding);
window.VanceStudio?.setCrossrefPublicDoi?.(value=>{
  if(!value||typeof value!=='object'||!['crossref-public-doi-preview','crossref-public-doi-confirm','crossref-public-doi-retire'].includes(value.type)||!connected||closed||ws.readyState!==WebSocket.OPEN)return false;
  if(value.type==='crossref-public-doi-retire'){send(value);return true;}
  const b=crossrefPublicDoiBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  send(value);return true;
},crossrefPublicDoiBinding);
window.VanceStudio?.setOpenLibraryPublicIsbn?.(value=>{
  if(!value||typeof value!=='object'||!['openlibrary-public-isbn-preview','openlibrary-public-isbn-confirm','openlibrary-public-isbn-retire'].includes(value.type)||!connected||closed||ws.readyState!==WebSocket.OPEN)return false;
  if(value.type==='openlibrary-public-isbn-retire'){send(value);return true;}
  const b=openLibraryPublicIsbnBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  send(value);return true;
},openLibraryPublicIsbnBinding);
window.VanceStudio?.setLearnPublicDocs?.(value=>{
  if(!value||typeof value!=='object'||!['learn-public-docs-preview','learn-public-docs-confirm','learn-public-docs-retire'].includes(value.type)||!connected||closed||ws.readyState!==WebSocket.OPEN)return false;
  if(value.type==='learn-public-docs-retire'){send(value);return true;}
  const b=learnPublicDocsBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  send(value);return true;
},learnPublicDocsBinding);
window.VanceStudio?.setWikipediaPublicArticle?.(value=>{
  if(!value||typeof value!=='object'||!['wikipedia-public-article-preview','wikipedia-public-article-confirm','wikipedia-public-article-retire'].includes(value.type)||!connected||closed||ws.readyState!==WebSocket.OPEN)return false;
  if(value.type==='wikipedia-public-article-retire'){send(value);return true;}
  const b=wikipediaPublicArticleBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  send(value);return true;
},wikipediaPublicArticleBinding,wikipediaPublicArticleVisibility,()=>studioWikipediaPublicArticleAvailable);
window.VanceStudio?.setPublicResearchIntent?.(value=>{
  const b=publicResearchIntentBinding();
  if(!b||!value||Object.keys(value).sort().join(',')!=='generation,request,scope,text,type'||value.type!=='studio-public-research-prepare'||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24)||typeof value.text!=='string'||new TextEncoder().encode(value.text).byteLength>1024)return false;
  send(value);return true;
},publicResearchIntentBinding);
window.VanceStudio?.setConversationActivity?.(value=>{
  const binding=conversationActivityBinding();
  if(!binding||!value||value.scope!==binding.scope||value.generation!==binding.generation||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request)||value.request.length!==24)return false;
  send({type:'studio-conversation-activity',request:value.request,scope:value.scope,generation:value.generation});return true;
},conversationActivityBinding);
window.VanceStudio?.setRecentDialogue?.(value=>{
  const binding=recentDialogueBinding();
  if(!binding||!value||Object.keys(value).sort().join(',')!=='generation,request,scope'||value.scope!==binding.scope||value.generation!==binding.generation||typeof value.request!=='string'||value.request.length!==24||/[^a-f0-9]/.test(value.request))return false;
  send({type:'studio-recent-dialogue',request:value.request,scope:value.scope,generation:value.generation});return true;
},recentDialogueBinding);
window.VanceStudio?.setConversationFocus?.(value=>{
  if(!value||!studioReviewHex(value.request,24)||!Number.isSafeInteger(value.scope)||value.scope<0||!Number.isSafeInteger(value.generation)||value.generation<0)return false;
  const shape=Object.keys(value).sort().join(',');
  if(value.type==='studio-conversation-focus-cancel'){
    if(shape!=='generation,request,scope,type'||!connected||closed||ws.readyState!==WebSocket.OPEN||!studioConversationFocusAvailable)return false;
    send(value);return true;
  }
  const b=conversationFocusBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  if(value.type==='studio-conversation-focus-preview'&&shape==='generation,request,scope,type'){send(value);return true;}
  if(value.type==='studio-conversation-focus-confirm'&&shape==='confirmed,generation,request,scope,token,type'&&value.confirmed===true&&studioReviewHex(value.token,32)){send(value);return true;}
  return false;
},conversationFocusBinding,startVisibleFreshConversation);
window.VanceStudio?.setConversationLanes?.(value=>{
  if(!value||!studioReviewHex(value.request,24)||!Number.isSafeInteger(value.scope)||value.scope<0||!Number.isSafeInteger(value.generation)||value.generation<0)return false;
  const shape=Object.keys(value).sort().join(',');
  if(value.type==='studio-conversation-lanes-cancel'){
    if(shape!=='generation,request,scope,type'||!connected||closed||ws.readyState!==WebSocket.OPEN||!studioConversationLanesAvailable)return false;
    send(value);return true;
  }
  const b=conversationLanesBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  if(value.type==='studio-conversation-lanes-read'&&shape==='generation,request,scope,type'){send(value);return true;}
  if(value.type==='studio-conversation-lanes-preview'&&shape==='generation,lane,request,scope,type'&&['general','work','personal'].includes(value.lane)){send(value);return true;}
  if(value.type==='studio-conversation-lanes-confirm'&&shape==='confirmed,generation,request,scope,token,type'&&value.confirmed===true&&studioReviewHex(value.token,32)){send(value);return true;}
  return false;
},conversationLanesBinding,startVisibleFreshConversation);
window.VanceStudio?.setConversationLaneBadge?.(conversationLaneBadgeBinding,()=>!!conversationLanesBinding());
window.VanceStudio?.setReferenceShelf?.(value=>{
  if(!value||!studioReviewHex(value.request,24)||!Number.isSafeInteger(value.scope)||value.scope<0||!Number.isSafeInteger(value.generation)||value.generation<0)return false;
  const shape=Object.keys(value).sort().join(',');
  if(value.type==='studio-reference-shelf-cancel'){
    if(shape!=='generation,request,scope,type'||!connected||closed||ws.readyState!==WebSocket.OPEN||!studioReferenceShelfAvailable)return false;
    send(value);return true;
  }
  const b=referenceShelfBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  const accepted=(value.type==='studio-reference-shelf-browse'&&shape==='generation,query,request,scope,type'&&typeof value.query==='string')||
    (value.type==='studio-reference-shelf-get'&&shape==='digest,generation,id,request,scope,type'&&studioReviewHex(value.id,32)&&studioReviewHex(value.digest,64))||
    (value.type==='studio-reference-shelf-ask'&&b.canAsk===true&&shape==='digest,generation,id,question,request,scope,type'&&studioReviewHex(value.id,32)&&studioReviewHex(value.digest,64)&&typeof value.question==='string'&&new TextEncoder().encode(value.question).byteLength<=500)||
    (value.type==='studio-reference-shelf-preview'&&shape==='fields,generation,operation,request,scope,type'&&['create','replace','delete'].includes(value.operation)&&value.fields&&typeof value.fields==='object'&&!Array.isArray(value.fields))||
    (value.type==='studio-reference-shelf-confirm'&&shape==='confirmed,generation,request,scope,token,type'&&value.confirmed===true&&studioReviewHex(value.token,32));
  if(!accepted||new TextEncoder().encode(JSON.stringify(value)).byteLength>16000)return false;
  send(value);return true;
},referenceShelfBinding);
window.VanceStudio?.setLocalChecklist?.(value=>{
  if(!value||!studioReviewHex(value.request,24)||!Number.isSafeInteger(value.scope)||value.scope<0||!Number.isSafeInteger(value.generation)||value.generation<0)return false;
  const shape=Object.keys(value).sort().join(',');
  if(value.type==='studio-local-checklist-cancel'){
    if(shape!=='generation,request,scope,type'||!connected||closed||ws.readyState!==WebSocket.OPEN||!studioLocalChecklistAvailable)return false;
    send(value);return true;
  }
  const b=localChecklistBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  const cb=calendarEntryBinding();
  const accepted=(value.type==='studio-local-checklist-browse'&&shape==='generation,request,scope,type')||
    (value.type==='studio-local-checklist-calendar-draft'&&shape==='digest,generation,id,request,scope,type'&&!!cb&&cb.scope===b.scope&&cb.generation===b.generation&&studioReviewHex(value.id,32)&&studioReviewHex(value.digest,64))||
    (value.type==='studio-local-checklist-preview'&&shape==='fields,generation,operation,request,scope,type'&&['create','replace','complete','reopen','delete'].includes(value.operation)&&value.fields&&typeof value.fields==='object'&&!Array.isArray(value.fields))||
    (value.type==='studio-local-checklist-confirm'&&shape==='confirmed,generation,request,scope,token,type'&&value.confirmed===true&&studioReviewHex(value.token,32));
  if(!accepted||new TextEncoder().encode(JSON.stringify(value)).byteLength>16000)return false;
  send(value);return true;
},localChecklistBinding);
window.VanceStudio?.setDialogueErasure?.(value=>{
  if(!value||typeof value.request!=='string'||value.request.length!==24||/[^a-f0-9]/.test(value.request)||!Number.isSafeInteger(value.scope)||value.scope<0||!Number.isSafeInteger(value.generation)||value.generation<0)return false;
  const shape=Object.keys(value).sort().join(',');
  if(value.type==='studio-dialogue-erase-cancel'){
    if(shape!=='generation,request,scope,type'||!connected||closed||ws.readyState!==WebSocket.OPEN||!studioDialogueErasureAvailable)return false;
    send(value);return true;
  }
  const b=dialogueErasureBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation)return false;
  if(value.type==='studio-dialogue-erase-preview'&&shape==='generation,request,scope,type'){send(value);return true;}
  if(value.type==='studio-dialogue-erase-confirm'&&shape==='confirmed,digest,generation,request,scope,token,type'&&value.confirmed===true&&typeof value.token==='string'&&value.token.length===32&&!/[^a-f0-9]/.test(value.token)&&typeof value.digest==='string'&&value.digest.length===64&&!/[^a-f0-9]/.test(value.digest)){send(value);return true;}
  return false;
},dialogueErasureBinding,exactDialogueErasurePair,removeErasedDialogue);

window.VanceStudio?.setLeadQueue?.(value=>{
  const binding=leadQueueBinding();
  if(!binding||!value||value.scope!==binding.scope||value.generation!==binding.generation||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request))return false;
  send({type:'studio-lead-queue',request:value.request,scope:value.scope,generation:value.generation});return true;
},leadQueueBinding);
function leadIntakeBinding(){return studioLocalReview&&!document.hidden?leadQueueBinding():null;}
window.VanceStudio?.setLeadIntake?.(value=>{
  if(value?.operation==='retire'){if(!connected||closed||ws.readyState!==WebSocket.OPEN)return false;send({type:'studio-lead-intake-retire'});return true;}
  const binding=leadIntakeBinding();if(!binding||!value||!['preview','confirm'].includes(value.operation)||value.scope!==binding.scope||value.generation!==binding.generation||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request)||value.request.length!==24)return false;
  const frame={type:'studio-lead-intake-'+value.operation,request:value.request,scope:value.scope,generation:value.generation};
  if(value.operation==='preview'){
    if(typeof value.workflow_id!=='string'||!/^[A-Za-z0-9_-]{1,128}$/.test(value.workflow_id)||/[\r\n]/.test(value.workflow_id)||!Number.isSafeInteger(value.revision)||value.revision<1||!value.fields||Array.isArray(value.fields)||typeof value.fields!=='object'||!Object.keys(value.fields).length||Object.entries(value.fields).some(([key,text])=>!['name','email','need'].includes(key)||typeof text!=='string'||!text.length||Array.from(text).length>(key==='need'?2000:254)))return false;
    frame.workflow_id=value.workflow_id;frame.revision=value.revision;frame.fields=value.fields;
  }else{
    if(typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest)||value.digest.length!==64||typeof value.preview_request!=='string'||!/^[a-f0-9]{24}$/.test(value.preview_request)||value.preview_request.length!==24||value.preview_request===value.request)return false;
    frame.digest=value.digest;frame.preview_request=value.preview_request;
  }
  send(frame);return true;
},leadIntakeBinding);
window.VanceStudio?.setLeadLifecycle?.(value=>{
  if(value?.operation==='retire'){if(!connected||closed||ws.readyState!==WebSocket.OPEN)return false;send({type:'studio-lead-lifecycle-retire'});return true;}
  const binding=leadIntakeBinding();if(!binding||!value||!['inspect','review','confirm'].includes(value.operation)||value.scope!==binding.scope||value.generation!==binding.generation||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request)||value.request.length!==24)return false;
  const frame={type:'studio-lead-lifecycle-'+value.operation,request:value.request,scope:value.scope,generation:value.generation};
  if(value.operation==='inspect'){
    if(typeof value.workflow_id!=='string'||!/^[A-Za-z0-9_-]{1,128}$/.test(value.workflow_id)||/[\r\n]/.test(value.workflow_id)||typeof value.lead_label!=='string'||!/^…[a-f0-9]{6}$/.test(value.lead_label)||value.lead_label.length!==7||typeof value.updated_at!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(value.updated_at)||!Number.isFinite(Date.parse(value.updated_at)))return false;
    frame.workflow_id=value.workflow_id;frame.lead_label=value.lead_label;frame.updated_at=value.updated_at;
  }else{
    const prior=value.operation==='review'?'inspect_request':'review_request';
    if(typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest)||value.digest.length!==64||typeof value[prior]!=='string'||!/^[a-f0-9]{24}$/.test(value[prior])||value[prior].length!==24||value[prior]===value.request)return false;
    frame.digest=value.digest;frame[prior]=value[prior];
    if(value.operation==='review'){
      if(!['correct','remove'].includes(value.change)||value.change==='remove'&&value.fields!==null||value.change==='correct'&&(!value.fields||Array.isArray(value.fields)||typeof value.fields!=='object'||!Object.keys(value.fields).length||Object.entries(value.fields).some(([key,text])=>!['name','email','need'].includes(key)||typeof text!=='string'||!text.length||Array.from(text).length>(key==='need'?2000:254)||/[\u0000-\u001f]/.test(text))))return false;
      frame.operation=value.change;frame.fields=value.fields;
    }
  }
  send(frame);return true;
},leadIntakeBinding);
window.VanceStudio?.setLeadOutcome?.(value=>{
  if(value?.operation==='retire'){if(!connected||closed||ws.readyState!==WebSocket.OPEN)return false;send({type:'studio-lead-outcome-retire'});return true;}
  const b=leadIntakeBinding();if(!b||!value||!['preview','confirm'].includes(value.operation)||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24))return false;
  const frame={type:'studio-lead-outcome-'+value.operation,scope:b.scope,generation:b.generation,request:value.request};
  if(value.operation==='preview'){
    if(typeof value.workflow_id!=='string'||!/^[A-Za-z0-9_-]{1,128}$/.test(value.workflow_id)||!/^…[a-f0-9]{6}$/.test(value.lead_label)||!/^…[a-f0-9]{6}$/.test(value.task_label)||typeof value.updated_at!=='string'||!Number.isFinite(Date.parse(value.updated_at)))return false;
    Object.assign(frame,{workflow_id:value.workflow_id,lead_label:value.lead_label,task_label:value.task_label,updated_at:value.updated_at});
  }else{
    if(!studioReviewHex(value.digest,64)||!studioReviewHex(value.preview_request,24)||value.preview_request===value.request)return false;
    Object.assign(frame,{digest:value.digest,preview_request:value.preview_request});
  }
  send(frame);return true;
},leadIntakeBinding);
window.VanceStudio?.setLeadFollowup?.(value=>{
  if(value?.operation==='retire'){if(!connected||closed||ws.readyState!==WebSocket.OPEN)return false;send({type:'studio-lead-followup-retire'});return true;}
  const binding=leadIntakeBinding();if(!binding||!value||!['inspect','review','release'].includes(value.operation)||value.scope!==binding.scope||value.generation!==binding.generation||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request)||value.request.length!==24)return false;
  const frame={type:'studio-lead-followup-'+value.operation,request:value.request,scope:value.scope,generation:value.generation};
  if(value.operation==='inspect'){
    if(typeof value.workflow_id!=='string'||!/^[A-Za-z0-9_-]{1,128}$/.test(value.workflow_id)||/[\r\n]/.test(value.workflow_id)||typeof value.lead_label!=='string'||!/^…[a-f0-9]{6}$/.test(value.lead_label)||value.lead_label.length!==7||typeof value.updated_at!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(value.updated_at)||!Number.isFinite(Date.parse(value.updated_at)))return false;
    frame.workflow_id=value.workflow_id;frame.lead_label=value.lead_label;frame.updated_at=value.updated_at;
  }else{
    const prior=value.operation==='review'?'inspect_request':'review_request';
    if(typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest)||value.digest.length!==64||typeof value[prior]!=='string'||!/^[a-f0-9]{24}$/.test(value[prior])||value[prior].length!==24||value[prior]===value.request)return false;
    frame.digest=value.digest;frame[prior]=value[prior];
    if(value.operation==='review'){
      if(typeof value.subject!=='string'||!value.subject.trim()||Array.from(value.subject).length>200||/[\u0000-\u001f]/.test(value.subject)||typeof value.body!=='string'||!value.body.trim()||Array.from(value.body).length>16000||/[\u0000-\u0008\u000b-\u001f]/.test(value.body))return false;
      frame.subject=value.subject;frame.body=value.body;
    }
  }
  send(frame);return true;
},leadIntakeBinding,()=>typeof navigator.clipboard?.writeText==='function'?navigator.clipboard.writeText.bind(navigator.clipboard):null,(value,retire)=>{
  const b=leadIntakeBinding();
  if(!b||!studioLocalReview||!crewContactCurrent()||document.hidden||!value||Object.keys(value).sort().join(',')!=='digest,generation,review_request,scope'||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.digest,64)||!studioReviewHex(value.review_request,24)||el('text').value!==''||el('send').disabled||studioActionId!==null&&(!studioReviewCurrent()||!studioActionReview.terminal)||typeof retire!=='function')return false;
  retire();submitText('Prepare exact lead follow-up review',null,null,value);return true;
});
function briefingBinding(){
  if(!studioBriefingAvailable||studioOwnerOffline||studioCompanyActive!==false||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||replyIsPlaying()||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation};
}
window.VanceStudio?.setBriefingControls?.(value=>{
  if(value?.operation==='cancel'){if(!connected||closed||ws.readyState!==WebSocket.OPEN)return false;send({type:'studio-briefing-cancel'});return true;}
  const binding=briefingBinding();
  if(!binding||!value||!['list','preview','confirm','time-preview','time-confirm'].includes(value.operation)||value.scope!==binding.scope||value.generation!==binding.generation||typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request)||value.request.length!==24)return false;
  const frame={type:'studio-briefing-'+value.operation,request:value.request,scope:value.scope,generation:value.generation};
  if(value.operation!=='list'){
    if(typeof value.schedule_id!=='string'||!/^[a-f0-9]{32}$/.test(value.schedule_id)||value.schedule_id.length!==32)return false;
    frame.schedule_id=value.schedule_id;
  }
  if(value.operation==='time-preview'){if(typeof value.new_time!=='string'||! /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value.new_time)||value.new_time.length!==5)return false;frame.new_time=value.new_time;}
  if(['confirm','time-confirm'].includes(value.operation)){
    if(typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest)||value.digest.length!==64||typeof value.preview_request!=='string'||!/^[a-f0-9]{24}$/.test(value.preview_request)||value.preview_request.length!==24||value.preview_request===value.request)return false;
    frame.digest=value.digest;frame.preview_request=value.preview_request;
  }
  send(frame);return true;
},briefingBinding);
window.VanceStudio?.setSavedBriefing?.(value=>{
  const b=briefingBinding();if(!b||document.hidden||!value||Object.keys(value).sort().join(',')!=='generation,request,scope,type'||value.type!=='studio-saved-briefing'||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24))return false;
  send(value);return true;
},briefingBinding);
// The optional temporary game uses the existing authenticated socket, not
// the normal conversation path. The host independently validates every frame.
function wordGameBinding(){
  if(!studioWordGameAvailable||!studioOwnerOffline||studioCompanyActive!==true||crewPriorityControl||
     voiceReviewRequired||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||
     wordGameStopPending!==null||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||
     transcriptReview!==null||replyIsPlaying()||workAudioActive()||speechSynthesis.speaking||stockPreview||document.hidden||el('studio-room').hidden||
     !Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation};
}
function offlineHandoffBinding(){
  if(!studioOwnerWorkspace||studioCompanyActive!==true||!['personal','habitat'].includes(companyContext)||crewPriorityControl||voiceReviewRequired||
     !connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||wordGameStopPending!==null||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||
     transcriptReview!==null||replyIsPlaying()||workAudioActive()||speechSynthesis.speaking||stockPreview||document.hidden||el('studio-room').hidden||
     !Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
  return {scope:companyScope,generation,context:companyContext,offline:studioOwnerOffline,online:!studioOwnerOffline&&companyLink==='online'};
}
function confirmWordGameStop(value){
  if(wordGameStopPending!==null&&Number.isSafeInteger(value)&&value>wordGameStopPending){
    wordGameStopPending=null;companyGamePanel?.sync();
  }
}
function wordGameRequest(value){
  if(!studioWordGameAvailable||!connected||closed||ws.readyState!==WebSocket.OPEN||!value||
     typeof value.panel!=='string'||!/^[a-f0-9]{24}$/.test(value.panel)||
     !Number.isSafeInteger(value.scope)||value.scope<0||!Number.isSafeInteger(value.generation)||value.generation<0)return false;
  const keys=Object.keys(value).sort().join(',');
  if(value.type==='studio-word-game-retire'&&keys==='generation,panel,scope,type'){
    send(value);return true;
  }
  const current=wordGameBinding();
  if(!current||value.scope!==current.scope||value.generation!==current.generation||
     typeof value.request!=='string'||!/^[a-f0-9]{24}$/.test(value.request)||value.request===value.panel)return false;
  if(value.type==='studio-word-game-turn'&&keys==='command,generation,panel,request,scope,type'&&
     typeof value.command==='string'&&/^(?:Short game|Game stop|Game word [A-Za-z]{2,24})$/.test(value.command)){
    companyLetterPanel?.retire();
    send(value);return true;
  }
  if(value.type==='studio-word-game-displayed'&&keys==='characters,game_generation,generation,panel,request,scope,type'&&
     Number.isSafeInteger(value.characters)&&value.characters>=1&&value.characters<=420&&
     Number.isSafeInteger(value.game_generation)&&value.game_generation>0){
    send(value);return true;
  }
  return false;
}
if(window.VanceCompanyWordGamePanel&&el('studio-word-game-panel')){
  const game=window.VanceCompanyWordGamePanel.mount(el('studio-word-game-panel'),{
    request:wordGameRequest,binding:wordGameBinding,
  });
  companyLetterPanel=window.VanceCompanyLetterPanel&&el('studio-company-letter-panel')?
    window.VanceCompanyLetterPanel.mount(el('studio-company-letter-panel'),{binding:wordGameBinding}):null;
  companyQuietPanel=window.VanceCompanyQuietPanel&&el('studio-company-quiet-panel')?
    window.VanceCompanyQuietPanel.mount(el('studio-company-quiet-panel'),{
      binding:()=>studioOwnerWorkspace?wordGameBinding():null,
      otherActivity:()=>el('studio-company-letter-editor')?.hidden===false||el('studio-word-game-close')?.disabled===false||el('studio-company-routine-walk')?.hidden===false,
    }):null;
  homeDiscardPanel=window.VanceHomeDiscard&&el('home-discard-panel')?
    window.VanceHomeDiscard.mount(el('home-discard-panel'),{binding:homeDiscardBinding,
      request:value=>{if(!connected||closed||ws.readyState!==WebSocket.OPEN||!crewContactCurrent()||!value||value.type!=='studio-home-discard'||!studioReviewHex(value.request,24))return false;const b=homeDiscardBinding();if(value.operation!=='cancel'&&(!b||value.scope!==b.scope||value.generation!==b.generation))return false;if(value.operation==='preview')homeReconnectPanel?.retire();send(value);return true;},
      onDiscarded:receipt=>{if(homeDraft?.id!==receipt.id||homeDraft.version!==receipt.draft_version)return;clearHomeEditor();homeOffset=0;el('home-status').textContent='Exact local draft discarded. No message was sent or work cancelled.';sendHome('list',{offset:homeOffset});},
    }):null;
  homeReconnectPanel=window.VanceHomeReconnect&&el('home-reconnect-panel')?
    window.VanceHomeReconnect.mount(el('home-reconnect-panel'),{binding:homeReconnectBinding,
      request:value=>{const b=homeReconnectBinding();if(!b||!crewContactCurrent()||value.type!=='studio-home-reconnect'||!studioReviewHex(value.request,24)||value.scope!==b.scope||value.generation!==b.generation||value.id!==b.draft_id||value.version!==b.draft_version)return false;homeDiscardPanel?.retire();send(value);return true;},
    }):null;
  for(const key of ['to','subject','body'])el('home-'+key).addEventListener('input',()=>{homeDiscardPanel?.sync();homeReconnectPanel?.sync();});
  const reflectionBinding=()=>{
    if(crewPriorityControl){
      if(studioCompanyActive!==true||!['habitat','drycrew'].includes(companyContext)||!crewContact||crewContactRemaining()<=0||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||browserMuteRequest!==null||priorityPending!==null||pending||stream||micStarting||transcribing||finishing||awaitingTranscript||transcriptReview!==null||replyIsPlaying()||workAudioActive()||speechSynthesis.speaking||stockPreview||document.hidden||el('studio-room').hidden||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
      return {scope:companyScope,generation,context:companyContext};
    }
    const b=offlineHandoffBinding();return b?.offline?{scope:b.scope,generation:b.generation,context:b.context}:null;
  };
  companyReflectionPanel=window.VanceCompanyReflection&&el('studio-company-reflection-panel')?
    window.VanceCompanyReflection.mount(el('studio-company-reflection-panel'),{binding:reflectionBinding,
      request:value=>{const b=reflectionBinding();if(!b||!crewContactCurrent()||value.type!=='studio-company-reflection'||!studioReviewHex(value.request,24)||value.scope!==b.scope||value.generation!==b.generation)return false;send(value);return true;},
    }):null;
  const routineBinding=()=>{const b=offlineHandoffBinding();return b?.offline?{scope:b.scope,generation:b.generation,context:b.context}:null;};
  companyRoutinePanel=window.VanceCompanyRoutine&&el('studio-company-routine-panel')?
    window.VanceCompanyRoutine.mount(el('studio-company-routine-panel'),{binding:routineBinding,
      otherActivity:()=>el('studio-company-letter-editor')?.hidden===false||el('studio-word-game-close')?.disabled===false||el('studio-company-quiet-card')?.hidden===false,
      request:value=>{const b=routineBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24)||value.type!=='studio-company-routine')return false;send(value);return true;},
    }):null;
  const libraryBinding=()=>{const b=recentDialogueBinding();return studioOwnerWorkspace&&studioOwnerOffline&&b&&b.offline&&!workAudioActive()&&!speechSynthesis.speaking&&!stockPreview?{scope:b.scope,generation:b.generation}:null;};
  offlineLibraryPanel=window.VanceOfflineLibrary&&el('studio-offline-library-panel')?
    window.VanceOfflineLibrary.mount(el('studio-offline-library-panel'),{binding:libraryBinding,
      request:value=>{const b=libraryBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24)||value.type!=='studio-offline-library')return false;send(value);return true;},
    }):null;
  const privateForgetBinding=()=>{const b=offlineHandoffBinding();return b?.offline&&!el('studio-memory-content').hidden?{scope:b.scope,generation:b.generation,context:b.context}:null;};
  privateFactForgetPanel=window.VanceCompanyForget&&el('studio-private-forget-panel')?
    window.VanceCompanyForget.mount(el('studio-private-forget-panel'),{binding:privateForgetBinding,
      request:value=>{if(!connected||closed||ws.readyState!==WebSocket.OPEN||!value||value.type!=='studio-company-fact-forget'||!studioReviewHex(value.request,24))return false;const b=privateForgetBinding();if(value.operation!=='cancel'&&(!b||value.scope!==b.scope||value.generation!==b.generation))return false;send(value);return true;},
      onForgotten:receipt=>window.VanceStudio?.privateFactForgetReceipt?.(receipt),
    }):null;
  window.VanceStudio?.setPrivateFactForget?.(privateFactForgetPanel);
  offlineHandoffPanel=window.VanceOfflineHandoffPanel&&el('studio-offline-handoff-panel')?
    window.VanceOfflineHandoffPanel.mount(el('studio-offline-handoff-panel'),{
      binding:offlineHandoffBinding,
      request:value=>{const b=offlineHandoffBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24)||value.type!=='studio-offline-handoff')return false;send(value);return true;},
      copyToEditor:(note,b)=>{const now=offlineHandoffBinding();if(!now||JSON.stringify(now)!==JSON.stringify(b)||!now.online||homeScope!==now.scope||el('home-drafts').hidden||homeRequest||homeDraft||['home-to','home-subject','home-body'].some(id=>el(id).value!==''))return false;
        el('home-drafts').open=true;el('home-subject').value=note.subject;el('home-body').value=note.body;el('home-status').textContent='Unsaved local text · Add one recipient; review before any save or send.';el('home-to').focus();return el('home-subject').value===note.subject&&el('home-body').value===note.body&&el('home-to').value==='';},
    }):null;
  const privateExportBinding=()=>{const b=wordGameBinding();return studioOwnerWorkspace&&b&&['personal','habitat'].includes(companyContext)?{...b,context:companyContext}:null;};
  privateExportPanel=window.VancePrivateContextExport&&el('studio-private-export-panel')?
    window.VancePrivateContextExport.mount(el('studio-private-export-panel'),{binding:privateExportBinding,
      request:value=>{const b=privateExportBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24)||value.type!=='studio-private-context-export')return false;send(value);return true;},
    }):null;
  const checkinPlanBinding=()=>{const b=offlineHandoffBinding();return b&&!b.offline&&typeof studioOwnerZone==='string'?{scope:b.scope,generation:b.generation,context:b.context,zone:studioOwnerZone}:null;};
  checkinPlanPanel=window.VanceCheckinSchedule&&el('studio-checkin-plan-panel')?
    window.VanceCheckinSchedule.mount(el('studio-checkin-plan-panel'),{binding:checkinPlanBinding,
      request:value=>{const b=checkinPlanBinding();if(!b||value.scope!==b.scope||value.generation!==b.generation||!studioReviewHex(value.request,24)||value.type!=='studio-checkin-schedule')return false;send(value);return true;},
    }):null;
  // The visual timer belongs to the ordinary Offline *session*, not a voice
  // turn. It has no socket or model authority; ordinary chat and Stop speaking
  // do not cancel it. Company, priority mute, hidden page or End do.
  const sessionTimerBinding=()=>{
    if(!studioOwnerWorkspace||!studioOwnerOffline||studioCompanyActive!==false||crewPriorityControl||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||browserMuteRequest!==null||priorityPending!==null||document.hidden||el('studio-room').hidden||!Number.isSafeInteger(companyScope)||companyScope<0)return null;
    return {scope:companyScope};
  };
  sessionTimerPanel=window.VanceSessionTimer&&el('studio-session-timer')?
    window.VanceSessionTimer.mount(el('studio-session-timer'),{binding:sessionTimerBinding}):null;
  // Read a literal user-entered passage in the exclusive existing preview
  // lane. The ready marker is host supplied; the lane never receives text.
  const literalReaderBinding=()=>{
    const context=studioCompanyActive===false?'normal':studioCompanyActive===true&&['personal','habitat'].includes(companyContext)?companyContext:null;
    if(!studioLocalEssentials||!studioOwnerOffline||!studioOwnerWorkspace||!context||crewPriorityControl||neuralKey||!connected||closed||ws.readyState!==WebSocket.OPEN||companyMuted||browserMute||browserMuteRequest!==null||priorityPending!==null||voiceReviewRequired||document.hidden||el('studio-room').hidden||!Number.isSafeInteger(companyScope)||companyScope<0||!Number.isSafeInteger(generation)||generation<0)return null;
    return {scope:companyScope,generation,context};
  };
  const literalReaderIdle=()=>!!literalReaderBinding()&&!stockPreview&&!pending&&!stream&&!wireCapture&&!micStarting&&!transcribing&&!finishing&&!awaitingTranscript&&transcriptReview===null&&!replyIsPlaying()&&!workAudioActive()&&!speechSynthesis.speaking&&!speechSynthesis.pending;
  literalReaderPanel=window.VanceLiteralReader&&el('studio-literal-reader')?
    window.VanceLiteralReader.mount(el('studio-literal-reader'),{
      binding:literalReaderBinding,installed:()=>speechSynthesis.getVoices(),preferred:()=>el('voice').value,idle:literalReaderIdle,
      claim:ticket=>{
        const b=literalReaderBinding();
        if(!b||!literalReaderIdle()||b.scope!==ticket.binding.scope||b.generation!==ticket.binding.generation||b.context!==ticket.binding.context||!speechSynthesis.getVoices().some(v=>v.localService===true&&v.voiceURI===ticket.voiceURI&&v.name===ticket.name&&v.lang===ticket.lang))return false;
        stockPreview={kind:'literal-reader',controller:new AbortController(),literalReaderTicket:ticket};return true;
      },
      owns:ticket=>stockPreview?.kind==='literal-reader'&&stockPreview.literalReaderTicket===ticket,
      release:ticket=>{if(stockPreview?.kind==='literal-reader'&&stockPreview.literalReaderTicket===ticket){const owned=stockPreview;stockPreview=null;owned.controller.abort();stockControls();syncChatReplyMode();}},
      speech:speechSynthesis,utterance:text=>new SpeechSynthesisUtterance(text),chunk:text=>speechChunks(text,null).map(c=>c.text),
    }):null;
  companyGamePanel=Object.freeze({
    sync(){game.sync();companyLetterPanel?.sync();companyQuietPanel?.sync();offlineHandoffPanel?.sync();privateExportPanel?.sync();checkinPlanPanel?.sync();companyRoutinePanel?.sync();companyReflectionPanel?.sync();offlineLibraryPanel?.sync();privateFactForgetPanel?.sync();homeDiscardPanel?.sync();homeReconnectPanel?.sync();sessionTimerPanel?.sync();literalReaderPanel?.sync();},
    retire(){game.retire();companyLetterPanel?.retire();companyQuietPanel?.retire();offlineHandoffPanel?.retire();privateExportPanel?.retire();checkinPlanPanel?.retire();companyRoutinePanel?.retire();companyReflectionPanel?.retire();offlineLibraryPanel?.retire();privateFactForgetPanel?.retire();homeDiscardPanel?.retire();homeReconnectPanel?.retire();literalReaderPanel?.retire();},
    end(){game.end();companyLetterPanel?.end();companyQuietPanel?.end();offlineHandoffPanel?.end();privateExportPanel?.end();checkinPlanPanel?.end();companyRoutinePanel?.end();companyReflectionPanel?.end();offlineLibraryPanel?.end();privateFactForgetPanel?.end();homeDiscardPanel?.end();homeReconnectPanel?.end();sessionTimerPanel?.end();literalReaderPanel?.end();},
    receive(value){game.receive(value);},
  });
  const gameObserver=new MutationObserver(()=>companyGamePanel?.sync());
  gameObserver.observe(el('studio-room'),{attributes:true,attributeFilter:['hidden']});
  gameObserver.observe(el('send'),{attributes:true,attributeFilter:['disabled']});
  gameObserver.observe(el('status'),{childList:true,characterData:true,subtree:true});
  const routineObserver=new MutationObserver(records=>{if(records.some(record=>record.target.id==='studio-company-routine-walk'))companyQuietPanel?.sync();if(records.some(record=>record.target.id!=='studio-company-routine-walk'))companyRoutinePanel?.sync();});
  for(const [id,attr] of [['studio-company-letter-editor','hidden'],['studio-word-game-close','disabled'],['studio-company-quiet-card','hidden'],['studio-company-routine-walk','hidden']]){const e=el(id);if(e)routineObserver.observe(e,{attributes:true,attributeFilter:[attr]});}
  const quietObserver=new MutationObserver(()=>companyQuietPanel?.sync());
  if(el('studio-company-letter-editor'))quietObserver.observe(el('studio-company-letter-editor'),{attributes:true,attributeFilter:['hidden']});
  if(el('studio-word-game-close'))quietObserver.observe(el('studio-word-game-close'),{attributes:true,attributeFilter:['disabled']});
}
window.VanceStudio?.setMediaIdle?.(()=>!pending&&!stream&&!micStarting&&!transcribing&&!finishing&&!awaitingTranscript&&!replyIsPlaying());
window.VanceStudio?.setStarterIdle?.(()=>connected&&!closed&&ws.readyState===WebSocket.OPEN&&!browserMute&&!companyMuted&&priorityPending===null&&!pending&&!stream&&!micStarting&&!transcribing&&!finishing&&!awaitingTranscript&&transcriptReview===null&&!replyIsPlaying());
function clearPrivateMedia(notify=false){
  studioListenPanel?.clear();
  companyGamePanel?.retire();
  window.VanceStudio?.retireStarters?.();
  window.VanceStudio?.clearReadTargets?.();window.VanceStudio?.clearLeadQueue?.();window.VanceStudio?.clearBriefingControls?.();window.VanceStudio?.clearTransientRead?.();window.VanceStudio?.clearReminderEntry?.();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();window.VanceStudio?.clearConversationActivity?.();window.VanceStudio?.clearRecentDialogue?.();window.VanceStudio?.clearLocalChecklist?.();window.VanceStudio?.clearCombinedDayPlan?.();window.VanceStudio?.clearNwsPublicForecast?.();window.VanceStudio?.clearCrossrefPublicDoi?.();window.VanceStudio?.clearOpenLibraryPublicIsbn?.();window.VanceStudio?.clearLearnPublicDocs?.();window.VanceStudio?.clearWikipediaPublicArticle?.();window.VanceStudio?.clearPublicResearchIntent?.();window.VanceStudio?.clearTasksCreateEntry?.();window.VanceStudio?.clearTasksCreateRecovery?.();window.VanceStudio?.clearTasksDateCorrection?.();window.VanceStudio?.clearTasksCompletion?.();window.VanceStudio?.clearCalendarOffer?.();window.VanceStudio?.clearGmailReply?.();
  stopSpeaking(notify);shutdownMic();clearActivity();suspendSpeech();clearTranscriptReview();
  heard=0;reply='';presentedReply=null;currentDialogueOwnerLine=null;el('thread').replaceChildren();el('text').value='';el('partial').textContent='';
  if(el('studio-locale-sample'))el('studio-locale-sample').value='';
}
function requestPriorityMute(review=null){
  if(!crewContactCurrent()||!connected||browserMuteRequest!==null||priorityPending!==null)return;
  browserMute=true;
  browserMuteRequest=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
  clearPrivateMedia(true);companyPreference(null);
  el('send').disabled=true;el('priority').disabled=true;
  status('Muted for human communication. Saving the mute.');
  if(crewPriorityControl&&review===null){send({type:'priority-mute',request:browserMuteRequest});return;}
  send({type:'text',text:'Priority mute',request:browserMuteRequest,...(review===null?{}:{review})});
}
function recognitionState(value){
  if(!connected||ws.readyState!==WebSocket.OPEN)return;
  recognitionAvailable=value.state==='ready'&&value.capture_protocol==='vance-capture-v2';
  el('mic').disabled=!recognitionAvailable||companyMuted;
  if(!recognitionAvailable&&(stream||micStarting))shutdownMic();
  if(!pending&&!stream&&!micStarting&&!transcribing&&!finishing)status(priorityPending!==null?'Muted for human communication. Saving the mute.':companyMuted?'Paused for human communication. Type Resume company to continue.':recognitionAvailable?'Ready. Microphone is off.':value.state==='preparing'?'Getting the microphone ready. You can type now.':'Microphone unavailable. You can type below.');
}
function refreshCrewContact(){crewContact={monotonic:performance.now(),wall:Date.now()};}
function crewContactRemaining(){
  return crewContactTimeoutMs-Math.max(performance.now()-crewContact.monotonic,Date.now()-crewContact.wall);
}
function crewContactCurrent(){
  if(closed)return false;
  if(!crewContact||crewContactRemaining()>0)return true;
  humanRecoveryContactLost=true;
  endPrivateSession('Private session ended because it lost contact with the local lab. Open a new private session to continue.');
  return false;
}
function checkCrewContact(){
  if(crewContactCurrent())setTimeout(checkCrewContact,Math.max(1,crewContactRemaining()));
}
function listeningPanelState(){
  const live=connected&&!closed&&!crewContact&&!companyMuted&&!browserMute&&priorityPending===null&&ws.readyState===WebSocket.OPEN;
  const visible=!document.hidden&&!el('studio-room').hidden;
  const canResume=live&&visible&&!pending&&!micStarting&&!transcribing&&!finishing&&!awaitingTranscript&&!transcriptReview&&(!wireCapture||wireCapture.watch)&&!replyIsPlaying()&&!workAudioActive()&&!speechSynthesis.speaking;
  return {live:!!live,visible:!!visible,canResume:!!canResume,scope:companyScope,generation};
}
function acceptStudioListening(frame){
  if(!studioListenPanel?.accept(frame?.studio_listening))studioListenPanel?.clear();
}
if(el('studio-listen-only-state')&&el('studio-listen-resume')&&window.VanceStudioListenPanel){studioListenPanel=window.VanceStudioListenPanel.create({panel:el('studio-listen-only-state'),button:el('studio-listen-resume'),state:listeningPanelState,resume:text=>{if(listeningPanelState().canResume)submitText(text);}});}
function humanRecoveryState(){
  const visible=!document.hidden&&!el('studio-room').hidden;
  let mode='hidden',canResume=false;
  if(humanRecoveryMode){
    if(closed||humanRecoveryEnded)mode=humanRecoveryContactLost?'contact-lost':'ended';
    else if(connected){
      const exact=humanRecoveryScope?.scope===companyScope&&humanRecoveryScope.muted===true;
      if(browserMute||priorityPending!==null||browserMuteRequest!==null)mode=browserMute&&browserMuteRequest===null&&priorityPending===null?'retry':'saving';
      else if(exact&&companyMuted){
        mode=pending?'resuming':'paused';
        canResume=mode==='paused'&&visible&&(humanRecoveryMode==='crew'?!!crewContact&&crewContactRemaining()>0:studioOwnerWorkspace&&studioOwnerOffline)&&ws.readyState===WebSocket.OPEN&&!el('send').disabled&&!stream&&!micStarting&&!transcribing&&!finishing&&!awaitingTranscript&&!transcriptReview&&!wireCapture&&!replyIsPlaying()&&!workAudioActive()&&!speechSynthesis.speaking&&!el('text').value;
      }
    }
  }
  return {mode,visible,canResume:!!canResume,scope:companyScope,generation};
}
if(el('human-recovery')&&window.VanceHumanRecovery){humanRecoveryPanel=window.VanceHumanRecovery.create({panel:el('human-recovery'),title:el('human-recovery-title'),description:el('human-recovery-description'),button:el('human-recovery-resume'),state:humanRecoveryState,resume:(text,binding)=>{
  const now=humanRecoveryState();if(!now.canResume||now.mode!=='paused'||now.scope!==binding.scope||now.generation!==binding.generation||!crewContactCurrent())return;
  // Even after explicit resume, keep the microphone and spoken replies off.
  shutdownMic();suspendSpeech();submitText(text,null,binding);
}});el('text').addEventListener('input',()=>humanRecoveryPanel?.sync());
  const observer=new MutationObserver(()=>humanRecoveryPanel?.sync());
  observer.observe(el('studio-room'),{attributes:true,attributeFilter:['hidden']});
  observer.observe(el('send'),{attributes:true,attributeFilter:['disabled']});
}
function googleConnectMessage(value){
  if(value.type==='google-connect-offer'){
    if(!connected||!pending||value.request!==submittedRequest?.id)return;
    const text=submittedRequest.text||'Connect my Google account';
    clearPendingReply();pending=false;submittedRequest=null;entry('You',text);
    const card=entry('VANCE',value.offer?(value.purpose==='gmail-unread'?'Connect Gmail to check your unread mail':'Connect Google to VANCE'):'Google sign-in is not configured for this workspace.');
    if(value.offer){
      card.classList.add('google-connect-card');
      const copy=document.createElement('p');copy.textContent='Use your Google account to connect Gmail and Calendar. You’ll sign in securely with Google, then come straight back here.';card.append(copy);
      const button=document.createElement('button');button.type='button';button.className='google-connect-button';button.textContent='Continue with Google';
      const g=document.createElement('span');g.textContent='G';g.setAttribute('aria-hidden','true');button.prepend(g);
      button.onclick=()=>{if(!connected||googleConnecting||googleCard!==card)return;googleConnecting=true;button.disabled=true;send({type:'google-connect-confirm',offer:value.offer});};
      card.append(button);
      const note=document.createElement('small');note.textContent='You choose what to allow. Never enter your password in this chat.';card.append(note);
      googleCard=card;
    }
    status('Ready');scrollGoogleCard(card);return;
  }
  if(value.type==='google-connect-started'&&googleConnecting&&googleCard){
    googleCard.querySelectorAll('button').forEach(b=>b.remove());
    const p=document.createElement('p');p.textContent='Waiting for Google sign-in…';p.setAttribute('role','status');googleCard.append(p);
    const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancel';cancel.onclick=()=>{cancel.disabled=true;send({type:'google-connect-cancel'});};googleCard.append(cancel);
    status('Waiting for Google…');return;
  }
  if(value.type==='google-connect-result'){
    googleConnecting=false;
    if(googleCard){googleCard.querySelectorAll('button,[role=status]').forEach(b=>b.remove());googleCard=null;}
    if(value.ok===true&&typeof value.restart==='string'&&/^[A-Za-z0-9_-]{43}$/.test(value.restart)){
      googleRestart=value.restart;status('Google connected. Refreshing your private session…');return;
    }
    entry('VANCE',typeof value.message==='string'?value.message:'Google wasn’t connected. Try again.');if(!browserMute&&!companyMuted)status('Ready');
  }
}
function scrollGoogleCard(card){if(card)card.scrollIntoView({block:'nearest'});}
ws.onmessage=({data})=>{
  if(!crewContactCurrent())return;
  const value=JSON.parse(data);
  if(['studio-word-game-reply','studio-word-game-result','studio-word-game-retired'].includes(value.type)){companyGamePanel?.receive(value);return;}
  if(value.type==='studio-state'&&connected){
    const scope=value.studio?.scope;
    if(!Number.isSafeInteger(scope)||scope>=companyScope){studioOwnerWorkspace=scope===companyScope&&value.studio?.account_kind==='owner'&&value.studio.enabled===true;studioOwnerZone=studioOwnerWorkspace&&typeof value.studio?.time_zone==='string'?value.studio.time_zone:null;stockComparison?.sync();sessionTimerPanel?.sync();literalReaderPanel?.sync();companyQuietPanel?.sync();offlineHandoffPanel?.sync();privateExportPanel?.sync();checkinPlanPanel?.sync();companyRoutinePanel?.sync();companyReflectionPanel?.sync();offlineLibraryPanel?.sync();privateFactForgetPanel?.sync();if(studioOwnerWorkspace){channelWordingPanel?.accept(value.studio.wording_channels);quietHoursPanel?.accept(value.studio.quiet_hours,value.studio.checkin_schedule);}else{channelWordingPanel?.clear();quietHoursPanel?.clear();}}
  }
  if(value.type==='studio-state'){humanRecoveryPanel?.sync();if(connected){if(Number.isSafeInteger(value.studio?.scope)&&value.studio.scope>companyScope){studioListenPanel?.clear();clearPendingReply();retireTasksCreateDraftRequest();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();studioCalendarEntryAvailable=false;studioCalendarZone=null;}if(value.studio?.scope===companyScope){if(studioReminderSeriesAvailable&&typeof value.studio.time_zone==='string'){if(studioReminderSeriesZone!==value.studio.time_zone)window.VanceStudio?.clearReminderSeries?.();studioReminderSeriesZone=value.studio.time_zone;}if(typeof value.studio.todo_create_available==='boolean'){studioTodoCreateAvailable=value.studio.todo_create_available;if(!studioTodoCreateAvailable)window.VanceStudio?.clearTodoCreateEntry?.();}studioLeadQueueAvailable=value.studio.lead_queue_available===true;studioBriefingAvailable=value.studio.briefing_controls_available===true;if(typeof value.studio.tasks_create_available==='boolean'){studioTasksCreateAvailable=value.studio.tasks_create_available;if(!studioTasksCreateAvailable)retireTasksCreateDraftRequest();}const zone=value.studio.calendar_entry_available===true&&typeof value.studio.time_zone==='string'?value.studio.time_zone:null;if(studioCalendarZone!==zone||zone===null){window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();}studioCalendarZone=zone;studioCalendarEntryAvailable=zone!==null;}studioMessage(value);}return;}
  if(value.type==='transcript-shadow'){readTranscriptShadow(value);return;}
  if(value.type==='studio-reminder-series-notices'){
    const b=reminderSeriesNoticeBinding();if(b&&value.scope===b.scope&&value.generation===b.generation)studioMessage(value);return;
  }
  if(['studio-reminder-series-browse','studio-reminder-series-preview','studio-reminder-series-result','studio-reminder-series-ack-result'].includes(value.type)){
    const b=value.type==='studio-reminder-series-ack-result'?reminderSeriesNoticeBinding():reminderSeriesBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(['studio-reminders','studio-reminder-list','studio-reminder-result'].includes(value.type)){
    if(connected&&studioReminderAvailable&&!companyMuted&&!browserMute&&priorityPending===null&&(value.scope===null||Number.isSafeInteger(value.scope)&&value.scope>=companyScope))studioMessage(value);
    return;
  }
  if(value.type==='studio-reminder-time-check'){
    const b=reminderEntryBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&typeof value.request==='string'&&/^[a-f0-9]{24}$/.test(value.request)&&value.request.length===24)studioMessage(value);return;
  }
  if(value.type==='studio-calendar-entry-check'){
    const b=calendarEntryBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24)&&(value.view===null||value.view?.timezone===b.zone))studioMessage(value);return;
  }
  if(value.type==='studio-todo-create-lists'){const b=todoCreateEntryBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;}
  if(value.type==='studio-tasks-create-lists'){
    const b=tasksCreateEntryBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&typeof value.request==='string'&&value.request.length===24&&!/[^a-f0-9]/.test(value.request))studioMessage(value);return;
  }
  if(value.type==='studio-action-detail'){if(connected&&studioLocalReview&&Number.isSafeInteger(value.scope)&&value.scope>=companyScope&&(!Object.hasOwn(value,'request')||studioReviewHex(value.request,24)&&value.scope===companyScope))studioMessage(value);return;}
  if(['studio-tasks-date-correction-preview-result','studio-tasks-date-correction-result'].includes(value.type)){const b=tasksDateCorrectionBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24)&&studioReviewHex(value.action_id,32)&&studioReviewHex(value.digest,64))studioMessage(value);return;}
  if(['studio-tasks-completion-preview-result','studio-tasks-completion-result'].includes(value.type)){const b=tasksDateCorrectionBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24)&&studioReviewHex(value.action_id,32)&&studioReviewHex(value.digest,64))studioMessage(value);return;}
  if(value.type==='studio-tasks-create-reconcile-result'){
    const b=tasksCreateRecoveryBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.action_id,32)&&studioReviewHex(value.digest,64)&&studioReviewHex(value.token,32))studioMessage(value);return;
  }
  if(value.type==='studio-memory-reset'){if(connected)studioMessage(value);return;}
  if(value.type==='studio-memory-list'){
    if(connected&&studioMemoryAvailable&&!companyMuted&&!browserMute&&priorityPending===null&&Number.isSafeInteger(value.scope)&&value.scope>=companyScope)studioMessage(value);
    return;
  }
  if(value.type==='studio-memory-result'){
    if(connected&&studioMemoryEditAvailable&&!companyMuted&&!browserMute&&priorityPending===null&&Number.isSafeInteger(value.scope)&&value.scope>=companyScope)studioMessage(value);
    return;
  }
  if(['studio-read-connection-review','studio-read-connection-result'].includes(value.type)){
    if(connected&&studioReadConnectionControls&&!companyMuted&&!browserMute&&priorityPending===null&&Number.isSafeInteger(value.scope)&&value.scope>=companyScope)studioMessage(value);
    return;
  }
  if(['studio-briefing-list','studio-briefing-preview','studio-briefing-result','studio-briefing-time-preview','studio-briefing-time-result','studio-saved-briefing'].includes(value.type)){
    const binding=briefingBinding();
    if(binding&&value.scope===binding.scope&&value.generation===binding.generation&&typeof value.request==='string'&&/^[a-f0-9]{24}$/.test(value.request)&&value.request.length===24)studioMessage(value);return;
  }
  if(value.type==='studio-lead-queue'){
    const binding=leadQueueBinding();
    if(binding&&value.scope===binding.scope&&value.generation===binding.generation&&typeof value.request==='string'&&/^[a-f0-9]{24}$/.test(value.request))studioMessage(value);
    return;
  }
  if(value.type==='studio-conversation-activity'){
    const binding=conversationActivityBinding();
    if(binding&&value.scope===binding.scope&&value.generation===binding.generation&&typeof value.request==='string'&&/^[a-f0-9]{24}$/.test(value.request)&&value.request.length===24)studioMessage(value);
    return;
  }
  if(value.type==='studio-recent-dialogue'){
    const binding=recentDialogueBinding();
    if(binding&&value.scope===binding.scope&&value.generation===binding.generation&&typeof value.request==='string'&&value.request.length===24&&!/[^a-f0-9]/.test(value.request))studioMessage(value);
    return;
  }
  if(['studio-reference-shelf-browse','studio-reference-shelf-get','studio-reference-shelf-preview','studio-reference-shelf-result','studio-reference-shelf-extract'].includes(value.type)){
    const b=referenceShelfBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(['studio-conversation-lanes-read','studio-conversation-lanes-preview','studio-conversation-lanes-result'].includes(value.type)){
    const b=conversationLanesBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(value.type==='studio-conversation-focus-preview'||value.type==='studio-conversation-focus-result'){
    const b=conversationFocusBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(value.type==='studio-dialogue-erase-preview'||value.type==='studio-dialogue-erase-result'){
    const b=dialogueErasureBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&typeof value.request==='string'&&value.request.length===24&&!/[^a-f0-9]/.test(value.request))studioMessage(value);return;
  }
  if(['studio-mail-drafts-browse','studio-mail-drafts-save','studio-mail-drafts-edit','studio-mail-drafts-delete'].includes(value.type)){const b=mailDraftBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;}
  if(['studio-local-checklist-browse','studio-local-checklist-calendar-draft','studio-local-checklist-preview','studio-local-checklist-result'].includes(value.type)){
    const b=localChecklistBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(value.type==='nws-public-forecast-preview'||value.type==='nws-public-forecast-result'){
    const binding=nwsPublicForecastBinding();
    if(binding&&value.scope===binding.scope&&value.generation===binding.generation&&typeof value.request==='string'&&/^[a-f0-9]{24}$/.test(value.request)&&value.request.length===24)studioMessage(value);
    return;
  }
  if(value.type==='studio-public-research-prepared'){
    const b=publicResearchIntentBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(value.type==='wikipedia-public-article-preview'||value.type==='wikipedia-public-article-result'){
    const binding=wikipediaPublicArticleBinding();if(binding&&value.scope===binding.scope&&value.generation===binding.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(value.type==='crossref-public-doi-preview'||value.type==='crossref-public-doi-result'){
    const b=crossrefPublicDoiBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(value.type==='openlibrary-public-isbn-preview'||value.type==='openlibrary-public-isbn-result'){
    const b=openLibraryPublicIsbnBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(value.type==='learn-public-docs-preview'||value.type==='learn-public-docs-result'){
    const b=learnPublicDocsBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;
  }
  if(['studio-lead-intake-preview','studio-lead-intake-result','studio-lead-intake-retired'].includes(value.type)){
    const binding=leadIntakeBinding();if(binding&&value.scope===binding.scope&&value.generation===binding.generation&&typeof value.request==='string'&&/^[a-f0-9]{24}$/.test(value.request)&&value.request.length===24)studioMessage(value);return;
  }
  if(['studio-lead-lifecycle-inspect','studio-lead-lifecycle-review','studio-lead-lifecycle-result','studio-lead-lifecycle-retired'].includes(value.type)){
    const binding=leadIntakeBinding();if(binding&&value.scope===binding.scope&&value.generation===binding.generation&&typeof value.request==='string'&&/^[a-f0-9]{24}$/.test(value.request)&&value.request.length===24)studioMessage(value);return;
  }
  if(['studio-lead-outcome-preview','studio-lead-outcome-result','studio-lead-outcome-retired'].includes(value.type)){const b=leadIntakeBinding();if(b&&value.scope===b.scope&&value.generation===b.generation&&studioReviewHex(value.request,24))studioMessage(value);return;}
  if(['studio-lead-followup-inspect','studio-lead-followup-review','studio-lead-followup-result','studio-lead-followup-retired'].includes(value.type)){
    const binding=leadIntakeBinding();if(binding&&value.scope===binding.scope&&value.generation===binding.generation&&typeof value.request==='string'&&/^[a-f0-9]{24}$/.test(value.request)&&value.request.length===24)studioMessage(value);return;
  }
  if(value.type==='studio-read-targets'){
    const binding=readTargetBinding();
    if(binding&&readTargetNamespaces.has(value.namespace)&&value.scope===binding.scope&&value.generation===binding.generation&&typeof value.request==='string'&&/^[a-f0-9]{24}$/.test(value.request))studioMessage(value);
    return;
  }
  if(value.type==='local-review'){
    if(connected&&studioLocalReview&&value.generation===generation&&value.action_id===studioActionId){const bound=bindStudioActionReview(value);if(value.review?.operation!=='microsoft.todo.task.create'||bound)studioMessage(value);}
    return;
  }
  if(value.type==='local-review-result'){if(connected&&studioLocalReview){const terminal=recordStudioActionTerminal(value),a=value.activity;if(a?.combined_day_plan_view&&(!studioReviewCurrent()||a.combined_day_plan_view.generation!==generation||a.combined_day_plan_view.scope!==companyScope||a.combined_day_plan_view.action_id!==studioActionId))return;if(studioActionReview?.operation==='microsoft.todo.task.create'&&a&&(!studioReviewCurrent()||value.action_id!==studioActionReview.id||a.action_id!==studioActionReview.id||a.digest!==studioActionReview.digest||a.operation!==studioActionReview.operation||!sameTodoReviewArgs(a.arguments,studioActionReview.args)||['verified','failed','uncertain','cancelled'].includes(a.state)&&!terminal||!['proposed','waiting','running','verified','failed','uncertain','cancelled'].includes(a.state)))return;studioMessage(value);acknowledgeGmailReadDisplay(value,terminal);studioRefresh();}return;}
  if(value.type==='studio-transient-read'||value.type==='studio-transient-retired'){
    if(connected&&!closed&&studioLocalReview&&!studioOwnerOffline&&studioCompanyActive===false&&!companyMuted&&!browserMute&&priorityPending===null&&!document.hidden&&value.scope===companyScope&&value.generation===generation&&value.action_id===studioActionId&&typeof value.digest==='string'&&/^[a-f0-9]{64}$/.test(value.digest)&&value.digest.length===64)studioMessage(value);
    return;
  }
  if(value.type==='crew-keepalive'){if(crewContact)refreshCrewContact();return;}
  if(value.type==='priority-stop'){
    studioActionId=null;studioActionReview=null;studioMessage({type:'priority-stop'});
    priorityPending=value.control;
    clearPrivateMedia();companyPreference(null);
    el('send').disabled=true;status('Muted for human communication. Saving the mute.');
    return;
  }
  if(value.type==='context-changed'){
    if(value.control!==undefined&&value.control!==priorityPending)return;
    if(browserMute&&!value.company?.muted)return;
    if(priorityPending!==null){
      if(value.control!==priorityPending)return;
      send({type:'priority-received',control:priorityPending});
      priorityPending=null;el('send').disabled=false;
    }
    if(browserMute){browserMute=false;browserMuteRequest=null;el('send').disabled=false;el('priority').disabled=false;}
    clearPrivateMedia();companyPreference(value.company);generation=value.generation;confirmWordGameStop(generation);companyGamePanel?.sync();
    studioActionId=null;studioActionReview=null;studioMessage({type:'context-changed',company:value.company});studioRefresh();
    status(value.company?.muted?'Muted for human communication. Playback and microphone stopped.':'Conversation context changed. Playback and microphone stopped.');
    return;
  }
  if(browserMute){
    if(browserMuteRequest!==null&&value.request===browserMuteRequest){
      if(value.type==='reply'&&value.company?.muted){
        browserMute=false;browserMuteRequest=null;generation=value.generation;
        companyPreference(value.company);el('send').disabled=false;el('priority').disabled=false;
        status('Muted for human communication. Type Resume company to continue.');
      }else if(value.type==='error'||value.type==='reply'){
        browserMuteRequest=null;el('priority').disabled=false;
        status('Media stays muted here. To save the mute, try Human channel again.');
      }
    }
    return;
  }
  if(priorityPending!==null&&value.type!=='recognition-state')return;
  if(value.type==='reply-copy-available'){offerReplyCopy(value);return;}
  if(value.type==='reply-copy-ready'){receiveReplyCopy(value);return;}
  if(value.type==='company-availability'){receiveAvailability(value);return;}
  if(value.type==='home-drafts-reset'){homePreference(value.company,true);return;}
  if(value.type==='home-drafts'||value.type==='home-drafts-error'){receiveHome(value);return;}
  if(['google-connect-offer','google-connect-started','google-connect-result'].includes(value.type)){googleConnectMessage(value);return;}
  if(value.type==='ready'){
    try{if(sessionStorage.getItem('vance-google-connected')==='1'){sessionStorage.removeItem('vance-google-connected');setTimeout(()=>{
      if(!connected||closed||companyMuted||browserMute||studioCompanyActive!==false||companyScope!==value.company?.scope)return;
      const saved=value.studio?.google?.state==='connected';
      const card=entry('VANCE',saved?'Your Google account is connected. Ask about Gmail or your calendar, and I’ll check what Google allows.':'Google sign-in finished, but I couldn’t verify the saved connection.');
      if(saved&&value.studio?.google?.unread_review_available===true){
        const button=document.createElement('button');button.type='button';button.className='google-connect-button';button.textContent='Check unread mail';
        const note=document.createElement('small');note.textContent='Up to five messages, headers only. You review before anything is read.';
        button.onclick=()=>{if(!connected||closed||companyMuted||browserMute||studioCompanyActive!==false||companyScope!==value.company?.scope||pending||googleConnecting||el('text').value.trim())return;button.disabled=true;submitText('Review up to five unread Gmail messages');};
        card.classList.add('google-connect-card');card.append(button,note);
      }
    },200);}}catch{}
    connected=true;studioListenPanel?.reset();
    studioOwnerWorkspace=value.studio?.account_kind==='owner'&&value.studio?.enabled===true;
    studioOwnerZone=studioOwnerWorkspace&&typeof value.studio?.time_zone==='string'?value.studio.time_zone:null;
    studioLocalReview=value.local_review===true;
    studioReminderAvailable=value.local_reminders===true;studioReminderSeriesAvailable=value.studio_reminder_series===true&&studioReminderAvailable;studioReminderSeriesZone=studioReminderSeriesAvailable&&typeof value.studio?.time_zone==='string'?value.studio.time_zone:null;
    studioMemoryAvailable=value.studio_memory===true;
    studioConversationActivityAvailable=value.studio_conversation_activity===true;
    studioRecentDialogueAvailable=value.studio_recent_dialogue===true;
    studioDialogueErasureAvailable=value.studio_dialogue_erasure===true;
    studioConversationFocusAvailable=value.studio_conversation_focus===true;
    studioConversationLanesAvailable=value.studio_conversation_lanes===true;
    studioReferenceShelfAvailable=value.studio_reference_shelf===true;studioLocalChecklistAvailable=value.studio_local_checklist===true;
    studioReferenceExtractAvailable=value.studio_reference_extract===true;
    studioNwsPublicForecastAvailable=value.studio_nws_public_forecast===true;studioCrossrefPublicDoiAvailable=value.studio_crossref_public_doi===true;studioOpenLibraryPublicIsbnAvailable=value.studio_openlibrary_public_isbn===true;studioLearnPublicDocsAvailable=value.studio_learn_public_docs===true;studioWikipediaPublicArticleAvailable=value.studio_wikipedia_public_article===true;studioPublicResearchIntentAvailable=value.studio_public_research_intent===true;
    studioTasksCreateAvailable=value.studio_tasks_create===true;
    studioTodoCreateAvailable=value.studio_todo_create===true;
    studioCalendarEntryAvailable=value.studio?.calendar_entry_available===true;
    studioCalendarZone=studioCalendarEntryAvailable&&typeof value.studio?.time_zone==='string'?value.studio.time_zone:null;
    studioMemoryEditAvailable=value.studio_memory_edit===true;
    studioReadConnectionControls=value.studio_read_connection_controls===true;
    studioLeadQueueAvailable=value.studio?.lead_queue_available===true;
    studioBriefingAvailable=value.studio?.briefing_controls_available===true;
    studioOwnerOffline=value.studio?.offline===true;
    studioLocalEssentials=studioOwnerOffline&&value.local_essentials===true;
    studioWordGameAvailable=value.studio_word_game===true&&studioOwnerOffline;
    replyWaitSupported=value.reply_wait_audio_protocol===replyWaitProtocol&&studioOwnerOffline;
    if(el('wait-speech-option'))el('wait-speech-option').hidden=!replyWaitSupported;
    transcriptShadowEnabled=value.transcript_shadow_protocol==='vance-transcript-shadow-v1';
    neuralKey=typeof value.local_speech_key==='string'?value.local_speech_key:null;
    neuralStreaming=!!neuralKey&&value.local_speech_stream==='vance-local-pcm-v1'&&value.local_speech_stream===window.VancePcmSpeech?.protocol;
    el('neural-option').hidden=!neuralKey;
    el('neural').checked=!!neuralKey;
    if(neuralKey){el('speak').disabled=false;el('speak').checked=speechRequested;}
    endpointEnabled=value.endpoint_protocol==='vance-asr-endpoint-v1';
    crewPriorityControl=value.priority_control===true;
    humanRecoveryMode=crewPriorityControl?'crew':studioOwnerWorkspace&&studioOwnerOffline?'owner':null;
    replyPresentation=value.presentation_protocol==='vance-reply-presentation-v1';
    replyDisplay=value.display_protocol==='vance-reply-display-v1';
    replyCopyProtocol=value.copy_protocol==='vance-reply-copy-v1';
    pronunciationProtocol=value.pronunciation_protocol==='vance-local-pronunciations-v1';
    workSpeechSupported=value.work_speech===true;
    workResultsSupported=value.work_results===true;
    workMediaSupported=value.work_speech_media_protocol==='vance-work-speech-media-v1';
    priorityPending=value.priority_pending??null;
    recognitionInterruptions=value.interruption_protocol==='vance-recognition-interruption-v1';
    voicePreference(value.voice);
    companyPreference(value.company);
    stockVoiceSnapshot(value.stock_voice);
    channelWordingPanel?.accept(value.studio?.wording_channels);
    quietHoursPanel?.accept(value.studio?.quiet_hours,value.studio?.checkin_schedule);
    studioMessage(value);
    receiveAvailability(value.company_availability);
    el('speak-work').disabled=!workSpeechSupported;
    el('activity-state').textContent=value.activity?.mode==='shadow'
      ?'Local speech timing is ready. It observes audio only while your microphone is on.'
      :'Local speech timing is off.';
    el('analysis-state').textContent=value.analysis?.mode?.startsWith('fixture:')
      ?`Synthetic local analysis: ${value.analysis.mode.slice(8)}. Type voice analysis on to opt in; voice analysis off stops it. These cues are scripted, not measurements of you.`
      :'Vocal analysis is off. No audio is uploaded.';
    el('send').disabled=priorityPending!==null;
    el('stop').disabled=false;
    localeControls(true);
    recognitionState({state:value.recognition?.state||(value.asr?'ready':'unavailable'),capture_protocol:value.capture_protocol});
    setTimeout(endPrivateSession,value.expires_in*1000);
    if(!crewContact&&value.crew_heartbeat_protocol===crewHeartbeatProtocol){
      refreshCrewContact();
      checkCrewContact();
    }
    humanRecoveryPanel?.sync();
    return;
  }
  if(value.type==='recognition-state'){recognitionState(value);return;}
  if(value.type==='speech-confirmed'){
    if(!wireCapture?.watch||value.capture!==wireCapture.id||value.generation!==generation)return;
    const pausedWork=workAudioActive();
    const preserveQuestion=taskDateQuestionHandoffCurrent(true);
    let interrupted=false;if(preserveQuestion){retireReplyCopy();clearPendingReply();if(presentedReply)delete presentedReply.taskDateQuestion;submittedRequest=null;awaitingTranscript=null;wireCapture.taskDateQuestionGeneration=generation;}else interrupted=stopSpeaking(true,true);
    wireCapture.watch=false;wireCapture.confirmed=true;if(value.review_required)wireCapture.auto=false;
    transcribing=true;hadSpeech=true;voicedMs=0;silenceMs=0;lastVoice=performance.now();el('finish').disabled=false;
    if(sample&&interrupted){if(pausedWork)sample.work_interruption_basis='local-recognition';else{sample.interruption_basis='local-recognition';sample.detection_source_samples=value.source_samples;}metrics();}
    status(value.review_required?'Listening. Review the transcript before sending; it may include playback.':'Listening locally…');return;
  }
  if(value.type==='watch-ended'){
    if(wireCapture?.watch&&value.capture===wireCapture.id){node?.port.postMessage({type:'cancel',capture:wireCapture.id});wireCapture=null;preroll=[];beginWatch();}return;
  }
  if(value.type==='speech-activity'){
    if(value.mode!=='shadow'||value.capture!==wireCapture?.id||!['speech','silence'].includes(value.phase))return;
    if(!Number.isSafeInteger(value.source_start_sample)||!Number.isSafeInteger(value.source_end_sample)||value.source_start_sample<0||value.source_end_sample<=value.source_start_sample)return;
    activitySamples.push({phase:value.phase,source_start_sample:value.source_start_sample,source_end_sample:value.source_end_sample,received_at_ms:performance.now()});
    if(activitySamples.length>100)activitySamples.shift();
    el('activity-state').textContent='Local speech timing is observing this capture. Playback still waits for recognized words.';return;
  }
  if(value.type==='speech-activity-unavailable'){if(value.capture===wireCapture?.id)el('activity-state').textContent='Local speech timing is unavailable. Recognition and manual controls remain available.';return;}
  if(value.type==='end-decision'){
    const capture=wireCapture,check=capture?.endPending,now=performance.now();
    if(!capture||!check||capture.watch||!transcribing||value.capture!==capture.id||value.check!==check.id||check.revision!==capture.speechRevision||now-check.sentAt>1000)return;
    capture.endPending=null;
    endpointSamples.push({finish:value.finish===true,reason:value.reason,received_at_ms:now,source_cursor:capture.next-capture.origin});if(endpointSamples.length>100)endpointSamples.shift();
    if(value.reason==='manual-finish-required'){capture.endManual=true;status('Please use Finish my turn or type your message.');return;}
    if(value.finish===true&&Number.isSafeInteger(value.required_silence_ms)&&value.required_silence_ms>=500&&value.required_silence_ms<=3000&&silenceMs>=Math.max(endThreshold(),value.required_silence_ms))releaseCapture();
    else capture.nextCheckAt=now+Math.max(80,Math.min(250,Number(value.retry_ms)||200));
    return;
  }
  if(value.type==='capture-error'){if(!value.capture||wireCapture?.id===value.capture||awaitingTranscript===value.capture){cancelCapture();shutdownMic();status(value.message);}return;}
  if(value.type==='capture'){captureId=value.capture;extraSilence=0;return;}
  if(value.type==='cadence'){if(transcribing&&captureId===value.capture)extraSilence=value.extra_silence_ms===200?200:0;return;}
  if(value.type==='voice-selected'){voicePreference(value.voice);studioRefresh();status('Local voice preference saved.');return;}
  if(value.type==='stock-voice-selected'){voicePreference(value.voice);stockVoiceSnapshot(value.stock_voice);studioRefresh();return;}
  if(value.type==='stock-voice-error'){stockSelectionPending=false;stockControls();el('stock-voice-status').textContent=typeof value.message==='string'?value.message:'Voice unavailable.';return;}
  if(value.type==='studio-wording-channel-result'){channelWordingPanel?.receive(value);return;}
  if(value.type==='studio-quiet-hours-result'){quietHoursPanel?.receive(value);return;}
  if(value.type==='studio-home-reconnect-result'){homeReconnectPanel?.receive(value);return;}
  if(value.type==='studio-home-discard-result'){homeDiscardPanel?.receive(value);return;}
  if(value.type==='studio-company-fact-forget-result'){privateFactForgetPanel?.receive(value);return;}
  if(value.type==='studio-offline-library-result'){offlineLibraryPanel?.receive(value);return;}
  if(value.type==='studio-company-reflection-result'){companyReflectionPanel?.receive(value);return;}
  if(value.type==='studio-company-routine-result'){companyRoutinePanel?.receive(value);return;}
  if(value.type==='studio-offline-handoff-result'){offlineHandoffPanel?.receive(value);return;}
  if(value.type==='studio-private-context-export-result'){privateExportPanel?.receive(value);return;}
  if(value.type==='studio-checkin-schedule-result'){checkinPlanPanel?.receive(value);return;}
  if(value.type==='voice-selection-error'){if(confirmedVoice&&voices.some(v=>v.voiceURI===confirmedVoice))el('voice').value=confirmedVoice;status(value.message);return;}
  if(value.type==='interrupted'){if(!Number.isSafeInteger(value.generation)||value.generation<generation)return;companyGamePanel?.retire();retireReplyCopy();window.VanceStudio?.clearReadTargets?.();window.VanceStudio?.clearLeadQueue?.();window.VanceStudio?.clearBriefingControls?.();window.VanceStudio?.clearTransientRead?.();window.VanceStudio?.clearReminderEntry?.();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();window.VanceStudio?.clearConversationActivity?.();window.VanceStudio?.clearRecentDialogue?.();window.VanceStudio?.clearLocalChecklist?.();window.VanceStudio?.clearCombinedDayPlan?.();window.VanceStudio?.clearNwsPublicForecast?.();window.VanceStudio?.clearCrossrefPublicDoi?.();window.VanceStudio?.clearOpenLibraryPublicIsbn?.();window.VanceStudio?.clearLearnPublicDocs?.();window.VanceStudio?.clearWikipediaPublicArticle?.();window.VanceStudio?.clearPublicResearchIntent?.();window.VanceStudio?.clearTasksCreateEntry?.();window.VanceStudio?.clearTasksCreateRecovery?.();window.VanceStudio?.clearTasksDateCorrection?.();window.VanceStudio?.clearTasksCompletion?.();window.VanceStudio?.clearCalendarOffer?.();window.VanceStudio?.clearGmailReply?.();dismissTranscriptShadow(false);if(studioReviewCurrent()&&Number.isSafeInteger(value.generation)&&value.generation>=generation)studioActionReview.generation=value.generation;generation=value.generation;acceptStudioListening(value);confirmWordGameStop(generation);if(pendingReplyPresentation&&pendingReplyPresentation.generation!==null&&Number.isSafeInteger(generation)&&generation>pendingReplyPresentation.generation)clearPendingReply();heard=0;reply='';if(value.context_saved===false||value.journal_saved===false)status("Speech stopped. Part of this conversation couldn't be saved.");return;}
  if(value.type==='status-withdrawn'){
    const request=value.request??null;
    if(!presentedReply||value.generation!==generation||request!==presentedReply.request||!Number.isSafeInteger(value.next_generation)||value.next_generation<=generation)return;
    window.VanceStudio?.clearReadTargets?.();window.VanceStudio?.clearLeadQueue?.();window.VanceStudio?.clearBriefingControls?.();window.VanceStudio?.clearTransientRead?.();window.VanceStudio?.clearReminderEntry?.();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();window.VanceStudio?.clearConversationActivity?.();window.VanceStudio?.clearRecentDialogue?.();window.VanceStudio?.clearLocalChecklist?.();window.VanceStudio?.clearCombinedDayPlan?.();window.VanceStudio?.clearNwsPublicForecast?.();window.VanceStudio?.clearCrossrefPublicDoi?.();window.VanceStudio?.clearOpenLibraryPublicIsbn?.();window.VanceStudio?.clearLearnPublicDocs?.();window.VanceStudio?.clearWikipediaPublicArticle?.();window.VanceStudio?.clearPublicResearchIntent?.();window.VanceStudio?.clearTasksCreateEntry?.();window.VanceStudio?.clearTasksCreateRecovery?.();window.VanceStudio?.clearTasksDateCorrection?.();window.VanceStudio?.clearTasksCompletion?.();window.VanceStudio?.clearCalendarOffer?.();window.VanceStudio?.clearGmailReply?.();
    if(request===(submittedRequest?.id??null))stopSpeaking(false,false,{discloseInterrupted:false});else cancelSpeechOutput(false,false);
    generation=value.next_generation;heard=0;reply='';
    retireInterruptedSpeechCard(presentedReply);
    presentedReply.line.textContent='VANCE: That saved status has changed.';
    presentedReply=null;status('Saved work changed. Ask for its current status.');return;
  }
  if(value.type==='history-unavailable'){if(value.generation===generation)status(value.message);return;}
  if(value.type==='listening-only'){
    if(value.request&&value.request!==submittedRequest?.id)return;
    if(!Number.isInteger(value.generation)||value.generation<generation)return;
    window.VanceStudio?.clearReadTargets?.();window.VanceStudio?.clearLeadQueue?.();window.VanceStudio?.clearBriefingControls?.();window.VanceStudio?.clearTransientRead?.();window.VanceStudio?.clearReminderEntry?.();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();window.VanceStudio?.clearConversationActivity?.();window.VanceStudio?.clearRecentDialogue?.();window.VanceStudio?.clearLocalChecklist?.();window.VanceStudio?.clearCombinedDayPlan?.();window.VanceStudio?.clearNwsPublicForecast?.();window.VanceStudio?.clearCrossrefPublicDoi?.();window.VanceStudio?.clearOpenLibraryPublicIsbn?.();window.VanceStudio?.clearLearnPublicDocs?.();window.VanceStudio?.clearWikipediaPublicArticle?.();window.VanceStudio?.clearPublicResearchIntent?.();window.VanceStudio?.clearTasksCreateEntry?.();window.VanceStudio?.clearTasksCreateRecovery?.();window.VanceStudio?.clearTasksDateCorrection?.();window.VanceStudio?.clearTasksCompletion?.();window.VanceStudio?.clearCalendarOffer?.();window.VanceStudio?.clearGmailReply?.();
    clearPendingReply();cancelSpeechOutput();generation=value.generation;pending=false;submittedRequest=null;awaitingTranscript=null;heard=0;reply='';presentedReply=null;
    acceptStudioListening(value);el('partial').textContent='';status('Listening. Say “you can answer now” when you want a reply.');beginWatch();return;
  }
  if(value.type==='mic-stop'){retireFinishWait();transcribing=false;captureId=null;extraSilence=0;endSpeech=lastVoice||performance.now();el('finish').disabled=true;if(!el('barge').checked)shutdownMic();return;}
  if(value.type==='transcript'){
    if(value.capture!==(wireCapture?.id||awaitingTranscript))return;
    if(wireCapture&&value.text!==el('partial').textContent){wireCapture.finishWait?.revision();showFinishWait(false);}
    if(wireCapture&&!wireCapture.watch&&!value.final&&value.text&&value.text!==el('partial').textContent){
      if(!hadSpeech){silenceMs=0;lastVoice=performance.now();}
      wireCapture.recognized=true;hadSpeech=true;invalidateEnd();
    }
    el('partial').textContent=value.text;
    if(value.final){
      if(submittedRequest?.id===value.capture&&submittedRequest.timing){
        submittedRequest.timing.transcriptAt=performance.now();submittedRequest.timing.asr=value.timing;
      }
      awaitingTranscript=null;
      if(value.review_required===true||!submittedRequest?.auto){
        dismissTranscriptShadow(false);transcriptShadowBinding=null;
        submittedRequest=null;transcriptReview=value.text?value.capture:null;
        if(transcriptReview&&transcriptShadowEnabled)transcriptShadowBinding={capture:value.capture,generation,primary:value.text,dismissed:false};
        el('text').value=value.text;status(value.text?'Review the transcript, then send it.':'No speech recognized. Try again or type your message.');
      }
    }
    return;
  }
  if(value.type==='turn'){
    if(value.request&&value.request!==submittedRequest?.id)return;
    if(Number.isSafeInteger(value.generation)&&value.generation>=generation)companyGamePanel?.retire();
    stopWaitAudio();
    if(waitPrepare)retireWaitClip();
    retireReplyCopy();
    clearOfflineReference();
    clearWorkProgress();
    if(/^company erase[.! ]*$/i.test(value.text.trim())){stopSpeaking(false);shutdownMic();clearActivity();suspendSpeech();}
    if(/^company (on(?: [a-z0-9_-]{1,32})?|off|clear|erase)[.! ]*$/i.test(value.text.trim()))el('thread').replaceChildren();
    if(/^(priority mute|human channel)[.! ]*$/i.test(value.text.trim())){stopSpeaking(false);shutdownMic();suspendSpeech();}
    generation=value.generation;retireHiddenTasksDraftFollowup(value);confirmWordGameStop(generation);studioActionId=null;studioActionReview=null;studioMessage({type:'turn',generation});heard=0;reply='';presentedReply=null;pending=true;pendingReplyFrame(value,'preparing');currentDialogueOwnerLine={line:entry('You',(/^Prepare exact lead follow-up review [a-f0-9]{32}$/.test(value.text)?'Prepare exact lead follow-up review':null)||window.VanceMailDrafts?.ownerLabel(value.text)||window.VanceTasksCreateEntryPanel?.ownerLabel(value.text)||window.VanceCalendarCancel?.ownerLabel(value.text)||window.VanceReminderEntryPanel?.ownerLabel(value.text)||window.VanceCalendarEntryPanel?.ownerLabel(value.text)||window.VanceGmailReply?.ownerLabel(value.text)||window.VanceCalendarOffer?.ownerLabel(value.text)||inboxSelectionLabel(value.text)||value.text),generation,scope:companyScope,request:value.request??null};el('partial').textContent='';
    endSpeech=endSpeech||performance.now();sample=newSample(generation);samples.push(sample);if(samples.length>100)samples.shift();status(value.replayed===true?'Repeating your last reply…':'Thinking locally…');beginWatch();return;
  }
  if(value.type==='playback-pending'){
    if(!pending||sample?.generation!==generation||value.generation!==generation||(value.request??null)!==(submittedRequest?.id??null))return;
    const clock=sampleClocks.get(sample);if(clock.playbackAt!==null)return;clock.playbackAt=performance.now();
    pendingReplyFrame(value,'checking');status('Checking the latest saved status…');send({type:'prepare-playback',generation,request:value.request??null});return;
  }
  if(value.type==='reply'){
    if(value.request&&value.request!==submittedRequest?.id)return;
    if(value.generation!==generation||!pending)return;
    retireHiddenTasksDraftFollowup(value);
    stopWaitAudio();
    updateSavedPatience(value.voice);
    const workAction=value.work_action_id??(value.action_state==='proposed'?value.action_id:null);
    if(typeof workAction==='string'&&/^[a-f0-9]{32}$/.test(workAction))
      workProgressTarget={generation,action:workAction,request:value.request??null,speed:value.voice?.speed||1,voice:value.voice||{},
        offeredAt:null,preparedAt:null,eligible:false,played:false};
    clearPendingReply();pending=false;reply=value.text;companyPreference(value.company);acceptStudioListening(value);applyStudioPresentation(value);studioMessage(value);studioRefresh();
    if(studioLocalReview&&typeof value.action_id==='string'&&/^[a-f0-9]{32}$/.test(value.action_id)){
      studioActionId=value.action_id;studioActionReview=null;send({type:'local-review-prepare',action_id:studioActionId});
    }
    const clock=sampleClocks.get(sample);clock.replyAt=performance.now();sample.received_reply_ms=elapsed(clock.replyAt,clock.origin);sample.turn_to_reply_ms=elapsed(clock.replyAt,clock.turnAt);sample.playback_request_to_reply_ms=elapsed(clock.replyAt,clock.playbackAt);stageTimes(sample,value.timing,['reasoning_and_proposal_ms','model_ms','proposal_ms','tool_ms','playback_refresh_ms']);metrics();speak(reply,value.voice,value.delivery,value.request??null,value.apply_pronunciations===true,value.action_id==null&&value.work_action_id==null,value.pronunciation_aliases??null,value.pronunciation_conflict===true,value.replayed===true,taskDateQuestionMarker(value),value.site_preview);showOfflineReference(value);showTasksCreateDraft(value);studioListenPanel?.sync();return;
  }
  if(value.type==='error'){if(value.request&&value.request!==submittedRequest?.id)return;if(value.generation!==undefined&&value.generation!==generation)return;stopWaitAudio();if(value.context_changed===true){clearPrivateMedia();companyPreference(value.company);generation=value.live_generation;}clearPendingReply();pending=false;syncMariusControls();status(value.message);}
  if(value.type==='waiting'){if(value.request&&value.request!==submittedRequest?.id)return;pendingReplyFrame(value,'waiting');status(value.message);}
  if(value.type==='progress'){if(value.stage!=='reply'||!pending||value.generation!==generation||(value.request&&value.request!==submittedRequest?.id))return;pendingReplyFrame(value,'long');status(value.message);}
  if(value.type==='reply-wait-audio'){showWaitAudio(value);return;}
  if(['work-progress','work-playback','work-result','work-result-playback'].includes(value.type)){
    const target=workProgressTarget;
    if(!target||target.generation!==value.generation||target.action!==value.action_id||(value.request??null)!==target.request)return;
    const result=value.type==='work-result'||value.type==='work-result-playback';
    if(result&&!workResultsSupported)return;
    if(value.message!==null&&(typeof value.message!=='string'||!value.message||value.message.length>(result?500:200)))return;
    if(value.type.endsWith('-playback')){
      if(result===!!target.result&&value.message!==null)playWorkSpeech(target,value.message,value.work_speech_grant);
      return;
    }
    if(!result&&target.result)return;
    if(value.message===null){clearWorkProgress();return;}
    if(result){
      if(target.result)return;
      stopWorkSpeech();Object.assign(target,{result:true,offeredAt:null,preparedAt:null,played:false});
    }else if(target.offeredAt!==null)return;
    target.offeredAt=performance.now();target.eligible=el('speak').checked&&el('speak-work').checked;
    const line=el('work-progress');line.textContent=value.message;line.hidden=false;prepareWorkSpeech();
  }
};
function retireSession(notify=false,message='Private session ended. Open a new private session to continue.'){
  if(closed)return;
  companyGamePanel?.end();quietHoursPanel?.end();studioWordGameAvailable=false;wordGameStopPending=null;
  humanRecoveryEnded=true;humanRecoveryScope=null;
  closed=true;smoothPlayback=false;stopSpeaking(notify);connected=false;recognitionAvailable=false;shutdownMic();suspendSpeech();
  stockVoiceSnapshot(null);
  studioMessage({type:'connection-ended'});studioLocalReview=false;studioReminderAvailable=false;studioReminderSeriesAvailable=false;studioReminderSeriesZone=null;studioMemoryAvailable=false;studioMemoryEditAvailable=false;studioConversationActivityAvailable=false;studioRecentDialogueAvailable=false;studioDialogueErasureAvailable=false;studioConversationFocusAvailable=false;studioConversationLanesAvailable=false;studioReferenceShelfAvailable=false;studioReferenceExtractAvailable=false;studioLocalChecklistAvailable=false;studioNwsPublicForecastAvailable=false;studioCrossrefPublicDoiAvailable=false;studioOpenLibraryPublicIsbnAvailable=false;studioWikipediaPublicArticleAvailable=false;studioPublicResearchIntentAvailable=false;studioTasksCreateAvailable=false;studioTodoCreateAvailable=false;studioCalendarEntryAvailable=false;studioCalendarZone=null;studioReadConnectionControls=false;studioLeadQueueAvailable=false;studioBriefingAvailable=false;studioOwnerOffline=false;studioLocalEssentials=false;transcriptShadowEnabled=false;studioActionId=null;studioActionReview=null;token='';neuralKey=null;neuralStreaming=false;stopNeuralSpeech();window.VancePcmSpeech?.shutdown();reply='';presentedReply=null;currentDialogueOwnerLine=null;heard=0;sample=null;samples=[];availability=null;clearActivity();clearTranscriptReview();metrics();companyPreference(null);
  el('thread').replaceChildren();el('text').value='';el('partial').textContent='';
  if(el('studio-locale-sample'))el('studio-locale-sample').value='';localeSaved=null;localeFingerprint=null;populateLocaleMenus(true);
  for(const id of ['send','mic','stop','text','voice','speak-work','export','priority','leave'])el(id).disabled=true;
  status(message);
}
function endPrivateSession(message){if(!closed){retireSession(false,message);ws.close();}}
ws.onclose=event=>{if(googleRestart){const fresh=googleRestart;googleRestart=null;try{sessionStorage.setItem('vance-google-connected','1');}catch{}location.hash=fresh;location.reload();return;}retireSession(false,event.code===1013&&event.reason==='Owner Studio occupied'?'Another owner Studio session is open. Close it before opening a new one. No work was changed.':undefined);studioListenPanel?.clear();};
// Preserve internal line breaks and an unsent draft when the authenticated
// transport cannot accept it. Enter is explicit keyboard submission on
// desktop; touch Return, Shift+Enter and IME composition remain text input.
function submitComposer(){
  const composer=el('text'),text=composer.value.trim();
  if(!text||el('send').disabled||composer.disabled||!connected||closed||ws.readyState!==WebSocket.OPEN||browserMute||browserMuteRequest!==null||priorityPending!==null||!crewContactCurrent())return false;
  const connectionNavigation=transcriptReview===null&&!googleConnecting&&window.VanceStudio?.prepareConnectionComposer?.(composer.value);
  if(connectionNavigation?.message){
    window.VanceStudio?.retireStarters?.();entry('You',text);
    const card=entry('Setup',connectionNavigation.message);card.setAttribute('role','status');
    // This is ephemeral UI navigation, not a model reply or provider receipt.
    const panel=el('studio-read-connections');if(panel&&!panel.hidden)panel.scrollIntoView({block:'start'});
    return true;
  }
  if(window.VanceStudio?.preparePublicResearch?.(composer.value)===true)return true;
  if(window.VanceStudio?.prepareLocalChecklistComposer?.(composer.value)===true)return true;
  submitText(text,transcriptReview);composer.value='';composer.dispatchEvent(new Event('input',{bubbles:true}));return true;
}
function composerKey(event){
  if(event.key!=='Enter'||event.isComposing||event.keyCode===229||event.shiftKey||event.altKey)return;
  const explicit=event.ctrlKey||event.metaKey;
  if(!explicit&&window.matchMedia?.('(pointer: coarse)').matches)return;
  if(el('send').disabled||el('text').disabled)return;
  event.preventDefault();
  if(!event.repeat)el('form').requestSubmit(el('send'));
}
el('form').onsubmit=e=>{e.preventDefault();submitComposer();};
el('text').addEventListener('input',()=>{window.VanceStudio?.syncPublicResearchIntent?.();window.VanceStudio?.syncLocalChecklistComposer?.();});
el('text').addEventListener('keydown',composerKey);
el('text').addEventListener('keydown',pendingReplyKey);el('studio-pending-reply').addEventListener('keydown',pendingReplyKey);
el('studio-pending-stop').onclick=()=>stopPendingReply();el('studio-pending-correct').onclick=()=>stopPendingReply(true);
el('text').oninput=()=>dismissTranscriptShadow();
el('transcript-shadow-use').onclick=()=>{
  const binding=transcriptShadowBinding,alternate=transcriptShadowAlternate;
  if(!binding||binding.dismissed||binding.capture!==transcriptReview||binding.generation!==generation||el('text').value!==binding.primary||!alternate||companyMuted||browserMute||priorityPending!==null||closed||!connected)return;
  el('text').value=alternate;dismissTranscriptShadow();status('Alternate transcript copied. Review it, then send it.');
};
el('home-drafts').ontoggle=()=>{
  if(el('home-drafts').open)sendHome('list',{offset:homeOffset},true);
  else clearHomePane();
};
el('home-open').onclick=()=>{const id=el('home-list').value;if(id)sendHome('read',{id});};
el('home-prev').onclick=()=>{if(homeRequest||homeOffset===0)return;homeOffset-=20;sendHome('list',{offset:homeOffset});};
el('home-next').onclick=()=>{if(homeRequest||el('home-next').disabled)return;homeOffset+=20;sendHome('list',{offset:homeOffset});};
el('home-new').onclick=()=>{clearHomeEditor();el('home-status').textContent='New draft.';};
el('home-form').onsubmit=e=>{
  e.preventDefault();
  const payload={to:el('home-to').value,subject:el('home-subject').value,body:el('home-body').value};
  if(homeDraft)sendHome(homeDraft.editable?'update':'copy',{id:homeDraft.id,version:homeDraft.version,payload});
  else sendHome('save',{payload});
};
el('apply-recall').onclick=()=>submitText(`Company recall ${el('recall').value}`);
el('checkin-preview').onclick=()=>submitText('Company check-ins preview');
el('checkin-off').onclick=()=>submitText('Company check-ins off');
el('stop').onclick=()=>{if(studioWordGameAvailable&&connected){wordGameStopPending=generation;companyGamePanel?.sync();}stopSpeaking();};el('mic').onclick=microphone;el('finish').onclick=()=>releaseCapture();
el('reply-copy').onclick=requestReplyCopy;
if(el('reply-repeat'))el('reply-repeat').onclick=requestRepeatReply;
el('patience').oninput=()=>{explicitPatience=true;extraSilence=0;invalidateEnd();};
el('barge').onchange=()=>{if(!el('barge').checked&&wireCapture?.watch)shutdownMic();else beginWatch();};
el('priority').onclick=()=>requestPriorityMute();
function disableWorkSpeech(){if(workProgressTarget)workProgressTarget.eligible=false;stopWorkSpeech();}
el('speak').onchange=()=>{speechRequested=el('speak').checked;if(!speechRequested){retireWaitClip();if(replyIsPlaying())stopSpeaking();disableWorkSpeech();}else prepareNeuralStream();syncSmoothPlayback();syncChatReplyMode();};
if(el('studio-reply-mode-toggle'))el('studio-reply-mode-toggle').onclick=toggleChatReplyMode;
el('speak-work').onchange=()=>{if(!el('speak-work').checked)disableWorkSpeech();};
el('neural').onchange=()=>{retireWaitClip();if(replyIsPlaying())stopSpeaking();if(workMedia)disableWorkSpeech();el('speak').disabled=closed||companyMuted||(!voices.length&&!(neuralKey&&el('neural').checked));prepareNeuralStream();syncSmoothPlayback();syncChatReplyMode();};
if(el('speak-wait'))el('speak-wait').onchange=prepareWaitClip;
el('voice').onchange=()=>{const voice=voices.find(v=>v.voiceURI===el('voice').value);if(voice&&connected)send({type:'voice-select',voice_id:voice.voiceURI,language:voice.lang});};
el('studio-locale-language').onchange=()=>localeControls(true);
el('studio-locale-region').onchange=()=>localeControls(true);
el('studio-locale-preview').onclick=previewLocale;
el('studio-locale-apply').onclick=()=>applyLocale(false);
el('studio-locale-reset').onclick=()=>applyLocale(true);
el('stock-voice-preview').onclick=()=>previewStockVoice();
if(el('marius-volume-balance'))el('marius-volume-balance').onchange=changeMariusBalance;
if(el('smooth-playback'))el('smooth-playback').onchange=changeSmoothPlayback;
el('setup-stock-preview').onclick=()=>previewStockVoice(true);
el('stock-voice-apply').onclick=()=>applyStockVoice(el('stock-voice').value);
el('stock-voice-reset').onclick=()=>applyStockVoice('pocket-george');
el('leave').onclick=()=>{retireSession(true);ws.close();};
window.addEventListener('pagehide',()=>{retireSession();ws.close();});
el('auto').addEventListener('change',()=>{if(!el('auto').checked)retireFinishWait();});
document.addEventListener('visibilitychange',()=>{studioListenPanel?.sync();humanRecoveryPanel?.sync();if(document.hidden){retireFinishWait();if(submittedRequest)submittedRequest.presentationRetired=true;retireHiddenTasksDraftFollowup();retireWaitClip();stopStockPreview();retireReplyCopy();clearPendingReply();clearOfflineReference();retireTasksCreateDraftRequest();window.VanceStudio?.clearTransientRead?.();window.VanceStudio?.clearConversationActivity?.();window.VanceStudio?.clearRecentDialogue?.();window.VanceStudio?.clearLocalChecklist?.();window.VanceStudio?.clearCombinedDayPlan?.();window.VanceStudio?.clearNwsPublicForecast?.();window.VanceStudio?.clearCrossrefPublicDoi?.();window.VanceStudio?.clearOpenLibraryPublicIsbn?.();window.VanceStudio?.clearLearnPublicDocs?.();window.VanceStudio?.clearWikipediaPublicArticle?.();window.VanceStudio?.clearPublicResearchIntent?.();window.VanceStudio?.clearTasksCreateEntry?.();window.VanceStudio?.clearTasksCreateRecovery?.();window.VanceStudio?.clearTasksDateCorrection?.();window.VanceStudio?.clearTasksCompletion?.();window.VanceStudio?.clearCalendarOffer?.();window.VanceStudio?.clearGmailReply?.();window.VanceStudio?.clearCalendarEntry?.();window.VanceStudio?.clearCalendarOutcomeCheck?.();window.VanceStudio?.clearReminderSeries?.();}else if(studioReminderSeriesAvailable){studioRefresh();}syncChatReplyMode();});
el('export').onclick=()=>{const blob=new Blob([JSON.stringify({version:2,evidence:'browser-events-only; acoustic output and hearing unverified',samples,local_speech_timing:activitySamples,end_checks:endpointSamples},null,2)],{type:'application/json'});const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download='vance-local-voice-timings.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);};
