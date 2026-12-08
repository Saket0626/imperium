'use strict';

// Presentation only: all conversation, review and account authority remains in
// the one authenticated voice.js session. No second socket or provider request.
(() => {
  const $ = id => document.getElementById(id);
  const steps = [...document.querySelectorAll('.step')];
  const segments = [...document.querySelectorAll('.segment')];
  const storageKey = 'vance-shared-studio-setup';
  const artwork = [
    ['welcome','WORKSPACE CONCEPT','01'],
    ['audio','SPEAKING & LISTENING','02'],
    ['rhythm','CONVERSATION TIMING','03'],
  ];
  let currentStep = 0, ready = false, ended = false, muted = false;
  let workspaceNavigation=null;
  let quickLauncher=null,quickCompany=null,quickSummary=null,workspaceOverview=null;
  let refresh = null, sendText = null, reviewRequest = null, mediaIdle = null, detailRequest = null;
  let refreshTimer = null, currentReview = null, reviewPending = false, localReview = false;
  const actionReviewDeadline=window.VanceActionReviewDeadline?.create();
  let transientBinding=null,transientTimer=null,transientRetire=null;
  let activityTasks = [], detailSelection = null;
  let tasksCreateRecoveryRequest=null,tasksCreateRecoveryBinding=null;
  let dateCorrectionPanel=null,dateCorrectionBinding=null;
  let completionPanel=null,completionBinding=null;
  let calendarOutcomeCheck=null,calendarOutcomeBinding=null;
  let calendarOfferPanel=null,calendarOfferBinding=null,gmailReplyPanel=null,gmailReplyBinding=null;
  let remindersEnabled=false, reminderRequest=null, reminderScope=-1, reminderAvailable=false;
  let mailDraftsPanel=null,mailDraftsBinding=null;
  let reminderEntryPanel=null,reminderEntryBinding=null,reminderSeriesPanel=null;
  let calendarEntryPanel=null,calendarEntryBinding=null;
  let calendarCancelPanel=null,calendarCancelSubmit=null;
  let tasksCreateEntryPanel=null,tasksCreateEntryBinding=null;
  let todoCreateRequest=null,todoCreateBinding=null,todoCreatePrepare=null,todoCreateSelection=null,todoCreateTimer=null;
  let tasksCreateDraftCandidate=null,tasksCreateDraftBinding=null;
  let dueReminders=[], savedReminders=[], manageReminders=false, reminderOffset=0, reminderListPending=null, reminderMutation=null;
  let memoryEnabled=false, memoryRequest=null, memoryOpen=false, memoryPending=null, memoryOffset=0, memoryMore=false, memoryContextReady=false;
  let memoryEditEnabled=false, memoryWrite=null, memoryWritable=false, memoryEditor=null, memoryMutation=null, privateFactForget=null;
  let conversationActivityPanel=null;
  let recentDialoguePanel=null,dialogueErasurePanel=null,conversationFocusPanel=null,conversationLanesPanel=null,conversationLaneBadge=null,referenceShelfPanel=null,localChecklistPanel=null,localChecklistComposerText=null;
  let nwsPublicForecastPanel=null,nwsPublicForecastBinding=null;
  let crossrefPublicDoiPanel=null,openLibraryPublicIsbnPanel=null,openLibraryPublicIsbnBinding=null,learnPublicDocsPanel=null,learnPublicDocsBinding=null,wikipediaPublicArticlePanel=null,publicResearchIntent=null,wikipediaPublicArticleBinding=null,wikipediaPublicArticleVisibility=null,wikipediaPublicArticleConfigured=null,crossrefPublicDoiBinding=null;
  let connectionControlsEnabled=false, connectionRequest=null, connectionEntries=[], connectionSelection=null, connectionTimer=null;
  let readTargetRequest=null, readTargetBinding=null, readTargetSelection=null, readTargetTimer=null;
  let leadQueueAvailable=false,leadQueueRequest=null,leadQueueBinding=null,leadQueueSelection=null,leadQueueTimer=null;
  let leadIntakeRequest=null,leadIntakeBinding=null,leadIntakeSelection=null,leadIntakeTimer=null;
  let leadLifecycleRequest=null,leadLifecycleBinding=null,leadLifecycleSelection=null,leadLifecycleTimer=null;
  let leadFollowupPanel=null,leadFollowupBinding=null,leadOutcomePanel=null,leadOutcomeBinding=null;
  let briefingAvailable=false,briefingRequest=null,briefingBinding=null,briefingSelection=null,briefingTimer=null,briefingNowTimer=null;
  let savedBriefingPanel=null;
  let directoryVisibility='unavailable', directoryEntries=[], directoryGroups=[], directorySignature='', directoryFilter='all', guideSelection=null;
  let checkStream = null, checkContext = null, checkFrame = 0, checkEpoch = 0;
  let speakerContext = null, speakerEpoch = 0, speakerTimer = null, speakerPhase = 'idle';
  let lastProfile = null, latestScope = -1, lastSpeed = null;
  let latestTurnGeneration=-1, reviewGenerationFloor=-1;
  let starterIdle=null, starterContext=null, startersRetired=false;

  const text = (id,value) => { $(id).textContent=value; };
  const button = (id, handler) => { $(id).addEventListener('click',handler); };
  const node = (tag, className, value) => {
    const result = document.createElement(tag);
    if(className)result.className=className;
    if(value!==undefined)result.textContent=String(value);
    return result;
  };
  function stopMicCheck() {
    checkEpoch++;
    cancelAnimationFrame(checkFrame);
    checkFrame=0;
    if(checkStream)checkStream.getTracks().forEach(track => track.stop());
    if(checkContext)checkContext.close().catch(()=>{});
    checkStream=checkContext=null;
    $('check-meter').value=0;
    text('mic-check','Test microphone');
    $('mic-check').disabled=ended||muted;
  }
  function speakerPhaseView(phase){
    speakerPhase=phase;
    const status={idle:'',playing:'Playing test sound…',awaiting:'Browser playback finished. Did you hear the test sound?',heard:'You reported hearing the test sound.',silent:'You reported no audible sound. Check your audio output, then replay.',unavailable:'The browser could not complete the test sound. Check audio output, then replay.'};
    text('speaker-check-status',status[phase]);
    text('speaker-check',phase==='idle'||phase==='playing'?'Play test sound':'Replay test sound');
    $('speaker-check').disabled=ended||muted||phase==='playing';
    $('speaker-check-feedback').hidden=phase!=='awaiting';
    $('speaker-heard').disabled=phase!=='awaiting'||ended||muted;
    $('speaker-no-sound').disabled=phase!=='awaiting'||ended||muted;
    $('speaker-recovery').hidden=!['silent','unavailable'].includes(phase);
  }
  function stopSpeakerCheck({preserveOutcome=false}={}) {
    speakerEpoch++;
    clearTimeout(speakerTimer);speakerTimer=null;
    if(speakerContext)speakerContext.close().catch(()=>{});
    speakerContext=null;
    // A separate voice sample can stop an active tone without claiming that
    // its playback changes the listener's already explicit report.
    speakerPhaseView(preserveOutcome&&['heard','silent','unavailable'].includes(speakerPhase)?speakerPhase:'idle');
  }
  function stopChecks({preserveSpeakerOutcome=false}={}){stopMicCheck();stopSpeakerCheck({preserveOutcome:preserveSpeakerOutcome});window.vanceStopStockPreview?.();}
  window.vanceStopSetupChecks=()=>stopChecks({preserveSpeakerOutcome:true});
  function stage(index, focus=true) {
    if(index<0||index>=steps.length)return;
    quickLauncher?.dismiss();
    conversationActivityPanel?.clear();recentDialoguePanel?.clear();dialogueErasurePanel?.clear();conversationFocusPanel?.clear();conversationLanesPanel?.clear();referenceShelfPanel?.clear();localChecklistPanel?.clear();
    clearNwsPublicForecast();clearCrossrefPublicDoi();clearOpenLibraryPublicIsbn();clearLearnPublicDocs();clearWikipediaPublicArticle();
    clearTasksCreateEntry();
    clearTasksCreateRecovery();
    clearReadTargets();clearLeadQueue();clearBriefingControls();clearTransientRead();
    stopChecks();
    currentStep=index;
    const [key,caption,number]=artwork[index];
    document.body.dataset.stage=key;
    $('studio-art').hidden=false;
    $('studio-onboarding').hidden=false;
    $('studio-room').hidden=true;
    workspaceOverview?.sync();
    steps.forEach((step,i)=>{step.hidden=i!==index;});
    segments.forEach((segment,i)=>{
      segment.classList.toggle('current',i===index);
      segment.classList.toggle('done',i<index);
      if(i===index)segment.setAttribute('aria-current','step');else segment.removeAttribute('aria-current');
    });
    for(const image of document.querySelectorAll('.artwork-image')){
      const active=image.dataset.art===key;
      image.classList.toggle('active',active);
      if(active)image.removeAttribute('aria-hidden');else image.setAttribute('aria-hidden','true');
    }
    text('artwork-caption',`VANCE / ${caption}`);
    text('artwork-figure',`FIG. ${number}`);
    text('step-label',steps[index].dataset.step);
    text('step-count',`${index+1} of ${steps.length}`);
    text('setup-next',index===0?'Get started →':index===steps.length-1?'Open workspace →':'Continue →');
    $('setup-back').hidden=index===0;
    if(focus){
      // A new page starts at its illustration, even when Next/Back was
      // reached by scrolling down on a short mobile viewport.
      window.scrollTo({top:0,left:0,behavior:'instant'});
      steps[index].querySelector('h1').focus({preventScroll:true});
    }
  }
  function openRoom({apply=false,remember=true,focus=true}={}) {
    stopChecks();
    if(apply){
      const choice=document.querySelector('input[name="setup-pace"]:checked')?.value;
      if(choice==='patient'||choice==='quick'){
        $('patience').value=choice==='patient'?'1600':'800';
        $('patience').dispatchEvent(new Event('input',{bubbles:true}));
      }
    }
    if(remember){try{localStorage.setItem(storageKey,'1');}catch{}}
    document.body.dataset.stage='room';
    $('studio-art').hidden=true;
    $('studio-onboarding').hidden=true;
    $('studio-room').hidden=false;
    if(focus){window.scrollTo({top:0,left:0,behavior:'instant'});$('text').focus({preventScroll:true});}
    syncControls();
  }
  // A jump rail is presentation only. The original panels, controls,
  // details states and privacy projections remain in one document.
  function installWorkspaceNavigation(){
    const room=$('studio-room'),grid=room.querySelector('.room-grid');
    const chat=grid?.querySelector('.conversation'),account=$('studio-account-heading')?.closest('.side-panel'),
      activity=$('studio-work-heading')?.closest('.side-panel'),voice=$('voice')?.closest('details.side-panel'),
      privacy=$('recall')?.closest('details.side-panel'),connections=$('studio-read-connections');
    if(!grid||!chat||!account||!activity||!voice||!privacy||!connections)return;
    const rail=node('div','workspace-jump-rail'),navigation=node('nav','workspace-jump-nav');
    navigation.setAttribute('aria-label','Workspace navigation');
    chat.id='studio-workspace-chat';account.id='studio-workspace-account';activity.id='studio-workspace-activity';
    voice.id='studio-workspace-voice';privacy.id='studio-workspace-privacy';
    const show=(panel,focus,open=false)=>{
      if(!panel||!focus||room.hidden||panel.closest('[hidden]'))return;
      if(open&&panel.tagName==='DETAILS')panel.open=true;
      if(!focus.matches('summary,button,input,select,textarea,[tabindex]'))focus.tabIndex=-1;
      focus.classList.add('workspace-jump-focus');
      // The rail is sticky and may wrap at narrow widths. Measure the
      // actual surface instead of assuming a fixed desktop offset.
      const top=window.scrollY+panel.getBoundingClientRect().top-rail.getBoundingClientRect().height-16;
      window.scrollTo({top:Math.max(0,top),left:0,behavior:'instant'});
      focus.focus({preventScroll:true});
    };
    const links=[
      {key:'chat',label:'Chat',controls:chat.id,go:()=>show(chat,$('thread'))},
      {key:'connections',label:'Connections',controls:connections.id+' '+account.id,go:()=>{
        if(!connections.hidden)show(connections,connections.querySelector('summary'),true);
        else show(account,$('studio-account-heading'));
      }},
      {key:'activity',label:'Activity',controls:activity.id,go:()=>show(activity,$('studio-work-heading'))},
      {key:'voice',label:'Voice',controls:voice.id,go:()=>show(voice,voice.querySelector('summary'),true)},
      {key:'privacy',label:'Privacy',controls:privacy.id,go:()=>show(privacy,privacy.querySelector('summary'),true)},
    ];
    const buttons=[];
    for(const link of links){
      const item=node('button','workspace-jump-button',link.label);item.type='button';
      item.dataset.workspaceDestination=link.key;item.setAttribute('aria-controls',link.controls);
      item.addEventListener('click',()=>{
        if(room.hidden||(link.key!=='chat'&&(!ready||muted||ended)))return;
        link.go();
      });
      navigation.append(item);buttons.push({key:link.key,item});
    }
    rail.append(navigation);grid.before(rail);workspaceNavigation={rail,buttons,show};
    syncWorkspaceNavigation();
  }
  function syncWorkspaceNavigation(){
    if(!workspaceNavigation)return;
    for(const {key,item} of workspaceNavigation.buttons)item.disabled=key!=='chat'&&(!ready||muted||ended);
  }
  function captureQuickCompany(company){
    if(company==null)return;
    if(!Number.isSafeInteger(company.scope)||company.scope<0||typeof company.active!=='boolean'){quickCompany=null;return;}
    if(company.scope<latestScope)return;
    quickCompany={scope:company.scope,active:company.active,context:company.context,muted:company.muted===true,voiceReview:company.voice_review_required===true};
  }
  function ownerWorkspaceProjection(){
    if(!ready||ended||muted||document.hidden||$('studio-room').hidden||document.body.dataset.stage!=='room'||
       !quickSummary||!quickCompany||quickSummary.scope!==latestScope||quickCompany.scope!==latestScope||quickSummary.owner!==true||
       quickCompany.muted||quickCompany.voiceReview||typeof starterIdle!=='function'||typeof mediaIdle!=='function')return null;
    if(quickCompany.active){if(!['personal','habitat'].includes(quickCompany.context))return null;return {scope:latestScope,mode:'company'};}
    return {scope:latestScope,mode:quickSummary.offline?'offline':'normal'};
  }
  function quickBinding(){
    const b=ownerWorkspaceProjection();
    if(!b||reviewPending||currentReview?.state==='proposed'||!$('work-progress').hidden||
       !$('studio-pending-reply').hidden||!$('transcript-shadow').hidden||!$('studio-listen-only-state').hidden||$('partial').textContent||
       $('send').disabled||$('text').disabled||!starterIdle()||!mediaIdle())return null;
    return b;
  }
  function quickEntries(binding){
    const rows=[],visible=target=>target&&target.isConnected&&!target.closest('[hidden]')&&!target.disabled;
    function nav(id,title,note,target,panel=target,open=false,keywords=''){
      if(!visible(target)||!visible(panel))return;
      rows.push({id,title,note,keywords,kind:'nav',go:()=>workspaceNavigation?.show(panel,target,open)});
    }
    function draft(id,title,note,prompt,keywords=''){
      const composer=$('text');if(composer.value!==''||composer.disabled)return;
      rows.push({id,title,note,keywords,kind:'draft',go:()=>{
        if(composer.value!==''||composer.disabled||!quickBinding())return;
        composer.value=prompt;composer.dispatchEvent(new Event('input',{bubbles:true}));composer.focus();composer.setSelectionRange?.(prompt.length,prompt.length);
      }});
    }
    const company=$('recall')?.closest('details'),voice=$('voice')?.closest('details');
    const overview=$('studio-workspace-overview');nav('overview','Workspace overview','Go to the current local and work summary.',overview?.querySelector('h2'),overview,false,'at a glance today readiness');
    if(binding.mode!=='company'){
      nav('checklist','Local checklist & plan','Go to the saved local list controls.',$('studio-local-checklist-open'),undefined,false,'planning today to do tasks');
      if(visible($('studio-local-checklist-open')))draft('local-plan','Today’s local plan','Copy an editable saved-plan question.',"What's on my local plan today?",'today reminder checklist planning');
      nav('reminder','New local reminder','Go to the existing reminder form control.',$('studio-reminder-new'),undefined,false,'schedule alarm local');
      nav('reminders','Saved reminders','Go to reminder management.',$('studio-reminder-manage'),undefined,false,'schedule history local');
      if(binding.mode==='normal'){
        nav('calendar','New Calendar event','Open the existing reviewed-event controls.',$('studio-calendar-entry-open'),undefined,false,'google meeting schedule');
        nav('tasks','New Google task','Go to the write-admitted task form control.',$('studio-tasks-create-open'),undefined,false,'todo work');
        nav('todo','New Microsoft To Do task','Go to the write-admitted task form control.',$('studio-todo-create-open'),undefined,false,'todo work');
        const connections=$('studio-read-connections');
        if(directoryVisibility==='normal')nav('connections','Connections','Find or inspect an admitted app.',$('studio-connection-search'),connections,true,'apps integrations authorization');
        nav('briefing','Daily briefing controls','Go to the saved schedule controls.',$('studio-briefing-open'),undefined,false,'morning plan');
        nav('lead','Lead workflows','Go to the existing owner lead queue.',$('studio-lead-queue-open'),undefined,false,'follow up work');
      }
      const work=$('studio-work-heading');nav('activity','Recent work & Activity','Go to current-scope recorded work.',work,work?.closest('.side-panel'),false,'receipts history status');
      draft('draft-message','Draft a message','Copy an editable wording-only request.','Help me draft a message. Do not send anything.','write email text');
      draft('time','Check the time','Copy a local-time question.','What time is it?','clock');
      draft('gear-speeds','Compare gear speeds','Edit the A5 sun speed before asking.','How fast does the A5 carrier turn if the sun gear spins at 60 rpm?','engineering planetary simulation workbench');
      draft('personal-company','Start personal Company','Copy the opt-in request. Send only when ready.','Company on personal','companion conversation');
    }else{
      nav('letter','Write to someone','Go to the available temporary local note.',$('studio-company-letter-start'),undefined,false,'home letter family');
      nav('game','Short word game','Go to the available local game.',$('studio-word-game-start'),undefined,false,'play companion');
      draft('company-chat','Keep me company','Copy an editable companion request.','Could you keep me company for a moment?','talk conversation');
    }
    nav('company','Company & memory','Open the current privacy and Company controls.',company?.querySelector('summary'),company,true,'privacy recall preferences');
    nav('voice','Voice & sound','Open the existing local voice settings.',voice?.querySelector('summary'),voice,true,'speech audio volume');
    nav('style','Assistant style','Go to the wording profile.',$('studio-wording'),undefined,false,'butler friend robotic personality');
    return rows;
  }
  function installQuickLauncher(){
    if(!window.VanceQuickActionLauncher||!$('studio-quick-actions'))return;
    quickLauncher=window.VanceQuickActionLauncher.create({document,trigger:$('studio-quick-actions'),region:$('studio-quick-actions-tray'),search:$('studio-quick-actions-search'),list:$('studio-quick-actions-list'),empty:$('studio-quick-actions-empty'),status:$('studio-quick-actions-count'),close:$('studio-quick-actions-close'),binding:quickBinding,entries:quickEntries});
  }
  function overviewSnapshot(){
    const b=ownerWorkspaceProjection();if(!b)return null;
    const actionBinding=quickBinding(),actions=actionBinding?quickEntries(actionBinding).map(row=>row.id):[];
    if(b.mode==='company')return {...b,actions};
    const list=$('studio-local-checklist'),inspected=localChecklistPanel?.overview?.();
    const activity=quickSummary.tasksReady?{
      total:activityTasks.length,verified:activityTasks.filter(row=>row.state==='verified').length,
      review:activityTasks.filter(row=>row.state==='proposed').length,
      exceptions:activityTasks.filter(row=>['failed','uncertain'].includes(row.state)).length,
    }:null;
    return {...b,actions,planAvailable:!!list&&!list.hidden,checklist:inspected?.scope===b.scope?inspected:null,
      reminders:reminderAvailable&&reminderScope===b.scope?dueReminders.length:null,
      activity,connections:b.mode==='normal'&&directoryVisibility==='normal'?directoryCounts(directoryEntries):null};
  }
  function overviewSelect(id,b){const now=quickBinding();if(!now||b.scope!==now.scope||b.mode!==now.mode)return;quickEntries(now).find(row=>row.id===id)?.go();}
  function installWorkspaceOverview(){
    if(!window.VanceWorkspaceOverview||!$('studio-workspace-overview'))return;
    workspaceOverview=window.VanceWorkspaceOverview.create({document,root:$('studio-workspace-overview'),snapshot:overviewSnapshot,select:overviewSelect});
    const checklistObserver=new MutationObserver(()=>workspaceOverview?.sync());
    checklistObserver.observe($('studio-local-checklist'),{attributes:true,attributeFilter:['hidden','aria-expanded'],childList:true,subtree:true});
  }
  function mayRevisit() {
    if(ended)return false;
    if(typeof mediaIdle==='function')return mediaIdle();
    // Without the real media callback, wait until the visible session state
    // is unambiguously idle. Never hide live capture or playback controls.
    const status=$('status').textContent;
    return $('mic').textContent.trim()==='Start microphone' &&
      /^(Ready|Paused|Microphone unavailable|Connecting)/.test(status);
  }
  button('setup-next',()=>{
    if(currentStep===steps.length-1)openRoom({apply:true});else stage(currentStep+1);
  });
  button('setup-back',()=>stage(currentStep-1));
  button('setup-skip',()=>openRoom());
  button('setup-again',()=>{
    if(!mayRevisit())return;
    const current=document.querySelector('input[name="setup-pace"][value="current"]');
    if(current)current.checked=true;
    stage(0);
  });
  button('setup-exit',()=>{stopChecks();$('leave').click();});

  async function testMic() {
    if(checkStream){stopMicCheck();text('mic-check-status','Microphone test stopped.');return;}
    if(ended||muted)return;
    const epoch=++checkEpoch;
    $('mic-check').disabled=true;
    try{
      if(!navigator.mediaDevices?.getUserMedia)throw new Error('microphone-unavailable');
      const stream=await navigator.mediaDevices.getUserMedia({audio:true});
      if(epoch!==checkEpoch||ended||muted){stream.getTracks().forEach(track=>track.stop());return;}
      checkStream=stream;
      checkContext=new AudioContext();
      await checkContext.resume();
      if(epoch!==checkEpoch)return;
      const analyser=checkContext.createAnalyser();
      analyser.fftSize=1024;
      checkContext.createMediaStreamSource(stream).connect(analyser);
      const data=new Float32Array(analyser.fftSize);
      let signal=false;
      text('mic-check-status','Say a few words to check the input.');
      text('mic-check','Stop check');
      function observe(){
        if(epoch!==checkEpoch||!checkStream)return;
        analyser.getFloatTimeDomainData(data);
        const rms=Math.sqrt(data.reduce((sum,value)=>sum+value*value,0)/data.length);
        $('check-meter').value=Math.min(1,rms*10);
        if(!signal&&rms>.012){signal=true;text('mic-check-status','Microphone input detected.');}
        checkFrame=requestAnimationFrame(observe);
      }
      observe();
    }catch{
      if(epoch===checkEpoch){stopMicCheck();text('mic-check-status','Microphone unavailable. Check your browser and device permissions.');}
    }finally{
      if(epoch===checkEpoch)$('mic-check').disabled=ended||muted;
    }
  }
  button('mic-check',testMic);
  function reportSpeakerOutcome(heard){
    if(speakerPhase!=='awaiting'||ended||muted||document.hidden||document.body.dataset.stage!=='audio')return;
    speakerPhaseView(heard?'heard':'silent');
    // The report is session-local and user-authored, not a measurement of
    // the physical output or a confirmation of the separate voice sample.
    $('speaker-check').focus({preventScroll:true});
  }
  button('speaker-heard',()=>reportSpeakerOutcome(true));
  button('speaker-no-sound',()=>reportSpeakerOutcome(false));
  button('speaker-check',async()=>{
    if(ended||muted||document.hidden||document.body.dataset.stage!=='audio')return;
    stopSpeakerCheck();window.vanceStopStockPreview?.();
    const epoch=++speakerEpoch;
    speakerPhaseView('playing');
    speakerTimer=setTimeout(()=>{if(epoch===speakerEpoch){stopSpeakerCheck();speakerPhaseView('unavailable');}},2500);
    let context;
    try{
      context=speakerContext=new AudioContext();
      await context.resume();
      if(epoch!==speakerEpoch)return;
      if(context.state!=='running')throw new Error('audio-context-not-running');
      const tone=context.createOscillator(),gain=context.createGain(),now=context.currentTime;
      tone.type='sine';tone.frequency.setValueAtTime(440,now);tone.frequency.setValueAtTime(660,now+.16);
      gain.gain.setValueAtTime(.0001,now);gain.gain.exponentialRampToValueAtTime(.09,now+.04);
      gain.gain.exponentialRampToValueAtTime(.0001,now+.38);
      tone.connect(gain).connect(context.destination);
      const finished=await new Promise(resolve=>{tone.onended=()=>resolve(true);context.addEventListener('statechange',()=>{if(context.state==='closed')resolve(false);});tone.start(now);tone.stop(now+.4);});
      if(epoch===speakerEpoch)speakerPhaseView(finished?'awaiting':'unavailable');
    }catch{
      if(epoch===speakerEpoch)speakerPhaseView('unavailable');
    }finally{
      if(context)context.close().catch(()=>{});
      if(epoch===speakerEpoch){clearTimeout(speakerTimer);speakerTimer=null;speakerContext=null;}
    }
  });
  window.addEventListener('pagehide',stopChecks);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)actionReviewDeadline?.clear();else if(currentReview?.state==='proposed')renderReview();if(document.hidden){stopChecks();clearReadTargets();clearLeadQueue();clearBriefingControls();clearTransientRead();}syncStarters();renderConnectionControls();syncLeadQueueControls();syncBriefingControls();});
  document.addEventListener('visibilitychange',()=>{if(document.hidden){clearMailDrafts();dateCorrectionPanel?.clear();completionPanel?.clear();publicResearchIntent?.clear();conversationLaneBadge?.clear();clearReminderEntry();reminderSeriesPanel?.clear();conversationActivityPanel?.clear();recentDialoguePanel?.clear();dialogueErasurePanel?.clear();conversationFocusPanel?.clear();conversationLanesPanel?.clear();referenceShelfPanel?.clear();localChecklistPanel?.clear();clearNwsPublicForecast();clearCrossrefPublicDoi();clearOpenLibraryPublicIsbn();clearLearnPublicDocs();clearWikipediaPublicArticle();clearTasksCreateEntry();clearTasksCreateRecovery();clearCalendarEntry();clearCalendarOutcomeCheck();}syncReminderEntry();reminderSeriesPanel?.sync();conversationActivityPanel?.sync();recentDialoguePanel?.sync();dialogueErasurePanel?.sync();conversationFocusPanel?.sync();conversationLanesPanel?.sync();conversationLaneBadge?.sync();referenceShelfPanel?.sync();localChecklistPanel?.sync();syncNwsPublicForecast();syncCrossrefPublicDoi();syncOpenLibraryPublicIsbn();syncLearnPublicDocs();syncWikipediaPublicArticle();syncTasksCreateEntry();syncCalendarEntry();if(!document.hidden)scheduleRefresh();});

  // Account and activity summaries are supplied only by the authenticated
  // host. Never infer connected Google/phone status from artwork or DOM labels.
  const profiles={butler:'Butler',robotic:'Robotic',friend:'Friend'};
  const stateLabels={
    proposed:'Awaiting review',ready:'Ready',queued:'Queued',running:'In progress',
    dispatched:'Dispatched',accepted:'Accepted',verified:'Verified',complete:'Complete',
    uncertain:'Uncertain',failed:'Failed',cancelled:'Cancelled',expired:'Expired',
    denied:'Denied',retry:'Retry pending',pending:'Pending',superseded:'Superseded',
  };
  function operationLabel(value) {
    if(typeof value!=='string'||!value)return 'Action';
    const names={'calendar.availability':'Calendar availability','calendar.create':'Create calendar event','calendar.update':'Update calendar event','calendar.cancel':'Remove Calendar event','gmail.send':'Send email','gmail.reply':'Reply to email','canvas.courses.list':'List Canvas courses','canvas.assignments.list':'List Canvas assignments','drive.search':'Search Drive','drive.metadata.get':'Read Drive file details','docs.read':'Read Google document','github.repository.get':'Read GitHub repository details','github.issue.get':'Read GitHub issue','github.pull.get':'Read GitHub pull request','notion.page.read':'Read Notion page text','microsoft.todo.lists.list':'List Microsoft To Do lists','microsoft.todo.tasks.list':'Read Microsoft To Do tasks','microsoft.todo.task.create':'Create Microsoft To Do task','slack.channel.get':'Read Slack channel metadata','slack.messages.recent':'Read recent Slack messages','sheets.metadata.get':'Read spreadsheet metadata','sheets.range.read':'Read entered cell values','people.contact.get':'Read Google contact record','tasks.tasklist.get':'Read Google Tasks list details','tasks.tasks.list':'Read Google Tasks page','tasks.task.create':'Create Google task','tasks.task.reschedule':'Correct Google task date','tasks.task.complete':'Mark Google task completed','outlook.folder.get':'Read Outlook Mail folder metadata','outlook.messages.list':'Read Outlook Mail message metadata page','discord.channel.get':'Read Discord channel metadata','discord.messages.list':'Read Discord recent message text','dropbox.metadata.get':'Read Dropbox item metadata','dropbox.folder.list':'Read Dropbox folder page','slides.presentation.get':'Read Google Slides presentation metadata','slides.page.read':'Read Google Slides direct page text','outlook-contacts.contact.get':'Read Outlook Contacts metadata','microsoft-teams.channel.get':'Read Microsoft Teams channel metadata','mastodon.list.get':'Read selected Mastodon list settings','vimeo.video.get':'Read selected Vimeo video metadata','smartsheet.cell.get':'Read selected Smartsheet cell','zotero.item.get':'Read Zotero bibliography record','wrike.schedule.get':'Read assigned Wrike base work schedule','microsoft-lists.list.get':'Read selected Microsoft Lists metadata','microsoft-lists.item.get':'Read selected Microsoft Lists item title','sentry.organization.get':'Read Sentry organization metadata','sentry.error_count.get':'Read Sentry accepted error aggregate','shifts.shift.get':'Read selected Microsoft Shifts shared shift times','planner.plan.get':'Read selected Microsoft Planner plan metadata','youtube.video.get':'Read own YouTube video metadata','search-console.property.get':'Read Search Console property metadata','search-console.performance.get':'Read Search Console web search performance','analytics.property.get':'Read Analytics property metadata','analytics.active_users.get':'Read Analytics active-user aggregate','confluence.page.get':'Read Confluence page metadata','box.file.get':'Read Box file metadata','monday.board.get':'Read monday.com board metadata','miro.board.get':'Read Miro board metadata','calendly.event_type.get':'Read Calendly event type metadata','jira.issue.get':'Read Jira issue metadata','hubspot.company.get':'Read HubSpot company metadata','zoom.meetings.list':'Read own Zoom meeting metadata','figma.file.get':'Read Figma file metadata','todoist.tasks.list':'Read Todoist active project tasks','airtable.records.list':'Read selected Airtable records','chat.space.get':'Read Google Chat space metadata','outlook-calendar.calendar.get':'Read Outlook Calendar metadata','outlook-calendar.events.list':'Read Outlook Calendar event metadata','linear.project.get':'Read Linear project metadata','linear.issues.list':'Read Linear issue metadata page','asana.project.get':'Read Asana project metadata','asana.tasks.list':'Read Asana task metadata page','onedrive.item.get':'Read OneDrive item metadata','onedrive.folder.list':'Read OneDrive folder metadata page','classroom.course.get':'Read Google Classroom course metadata','classroom.coursework.list':'Read Google Classroom coursework metadata page','onenote.notebook.get':'Read OneNote notebook metadata','onenote.section.get':'Read OneNote section metadata','onenote.pages.list':'Read OneNote page metadata','trello.board.get':'Read Trello board metadata','trello.card.get':'Read Trello card metadata','gitlab.project.get':'Read GitLab project metadata','gitlab.issues.list':'Read GitLab issue metadata page','forms.form.get':'Read Google Forms metadata','reminder.create':'Create local reminder','briefing.prepare':'Prepare local briefing'};
    return names[value]||value.replace(/[._-]+/g,' ').replace(/^./,letter=>letter.toUpperCase());
  }
  function stateLabel(value){return stateLabels[value]|| (typeof value==='string'&&value?value.replace(/_/g,' '):'Unknown');}
  function formatDate(value){
    if(value===null||value===undefined||value==='')return '';
    const date=new Date(typeof value==='number'&&value<1e12?value*1000:value);
    return Number.isNaN(date.getTime())?String(value):date.toLocaleString();
  }
  function clearSummary(message='Account details unavailable.'){
    quickSummary=null;workspaceOverview?.sync();quickLauncher?.sync();
    memoryContextReady=false;
    publicResearchIntent?.clear();
    conversationLaneBadge?.clear();
    conversationActivityPanel?.clear();recentDialoguePanel?.clear();dialogueErasurePanel?.clear();conversationFocusPanel?.clear();conversationLanesPanel?.clear();referenceShelfPanel?.clear();localChecklistPanel?.clear();
    clearTasksCreateEntry();
    clearCalendarEntry();
    // A terminal review can contain literal provider data in its collapsed
    // structured result. Retiring presentation must remove that DOM too;
    // this is not an external cancellation or a claim about work state.
    reviewGenerationFloor=Math.max(reviewGenerationFloor,latestTurnGeneration);
    clearReview();
    clearMemory();
    leadQueueAvailable=false;clearLeadQueue();syncLeadQueueControls();
    briefingAvailable=false;clearBriefingControls();syncBriefingControls();
    clearConnectionControls();
    $('studio-offline-company-note').hidden=true;
    text('studio-account-note',message);
    $('studio-prior-session-wait').hidden=true;text('studio-prior-session-wait','');
    for(const id of ['studio-profile','studio-zone','studio-channel']){text(id,'Unavailable');$(id).dataset.good='false';}
    text('studio-connection-note','');
    text('studio-execution','Action availability depends on the authenticated session.');
    text('studio-task-note','Task history unavailable.');$('studio-tasks').replaceChildren();
    activityTasks=[];discardDetailSelection();clearActivityTriage();
    lastProfile=null;
    lastSpeed=null;text('studio-voice-speed-status','Saved speed not yet verified.');
    $('studio-pronunciation-name').value='';$('studio-pronunciation-guide').value='';
  }
  function advanceScope(scope){
    if(!Number.isSafeInteger(scope)||scope<0||scope<=latestScope)return false;
    if(starterContext&&scope!==starterContext.scope)retireStarters();
    clearReadTargets();
    latestScope=scope;
    reviewGenerationFloor=Math.max(reviewGenerationFloor,latestTurnGeneration);
    clearReminders();
    clearSummary('Conversation context changed.');
    return true;
  }
  function renderSummary(studio){
    if(!studio||typeof studio!=='object'||ended||muted){clearSummary();return;}
    const scope=studio.scope??studio.context_generation;
    if(Number.isSafeInteger(scope)&&scope<latestScope)return;
    if(!Number.isSafeInteger(scope)||scope<0){clearSummary();return;}
    advanceScope(scope);
    quickSummary={scope,owner:studio.account_kind==='owner'&&studio.enabled===true,offline:studio.offline===true,tasksReady:Array.isArray(studio.tasks)};
    conversationLaneBadge?.receive(studio.lane_badge??null);
    memoryContextReady=Number.isSafeInteger(scope);renderMemoryControls();
    if(reminderScope>=0&&scope>reminderScope)clearReminders();
    const account=studio.account_kind==='owner'?'Owner':studio.account_kind==='local'?'Local profile':'Session';
    $('studio-offline-company-note').hidden=studio.offline!==true;
    text('studio-account-note',`${account}${studio.enabled===false?' · disabled':studio.enabled===true?' · enabled':''}${studio.provisioned===true?' · provisioned':''}${studio.offline===true?' · offline':''}`);
    const wait=studio.prior_session_wait_seconds,waiting=studio.account_kind==='owner'&&Number.isSafeInteger(wait)&&wait>=1&&wait<=1800;
    $('studio-prior-session-wait').hidden=!waiting;
    text('studio-prior-session-wait',waiting?`Another private session may still be active. Some local edits must wait until it ends. At last refresh, up to ${Math.ceil(wait/60)} minute${wait>60?'s':''} remained. Refresh afterward. No work is replayed.`:'');
    const profile=studio.wording_profile;
    text('studio-profile',profiles[profile]||'Unavailable');
    const defaultStyle=profiles[studio.wording_channels?.default]?studio.wording_channels.default:profile;
    if(profiles[defaultStyle]&&defaultStyle!==lastProfile){$('studio-wording').value=defaultStyle;lastProfile=defaultStyle;}
    const speed=studio.voice?.speed;
    if(typeof speed==='number'&&Number.isFinite(speed)&&speed>=0.5&&speed<=2){
      if(speed!==lastSpeed){$('studio-voice-speed').value=String(speed);lastSpeed=speed;}
      text('studio-voice-speed-status',`Saved speed: ${speed}×. Playback depends on the selected voice.`);
    }else{lastSpeed=null;text('studio-voice-speed-status','Saved speed not verified.');}
    text('studio-zone',typeof studio.time_zone==='string'&&studio.time_zone?studio.time_zone:'Unavailable');
    const channel=studio.channel;
    const channels={sms:'SMS',rcs:'RCS',imessage:'iMessage',bandwidth:'Bandwidth',twilio:'Twilio',local:'Local',local_only:'Local only',local_profile:'Local profile'};
    text('studio-channel',studio.offline===true?'Offline · unavailable':channel?.bound===true?`${channels[channel.kind]||'Channel'} · bound`:channel?.bound===false?`${channels[channel.kind]||'Messaging'} · not bound`:'Unavailable');
    $('studio-channel').dataset.good=String(channel?.bound===true);
    setConnectionDirectory(studio);
    leadQueueAvailable=studio.lead_queue_available===true&&studio.account_kind==='owner'&&studio.offline!==true&&directoryVisibility==='normal';syncLeadQueueControls();
    briefingAvailable=studio.briefing_controls_available===true&&studio.account_kind==='owner'&&studio.offline!==true&&directoryVisibility==='normal';syncBriefingControls();
    const review=localReview?'Exact in-app review available.':'Actions require a configured review channel.';
    text('studio-execution',`${studio.offline===true?'Offline: local facts and this private session only; no external execution.':studio.external_execution===true?'External execution available.':studio.external_execution===false?'No external execution in this session.':'Execution availability unverified.'} ${review}`);
    if(!Array.isArray(studio.tasks)){text('studio-task-note','Task history unavailable.');activityTasks=[];discardDetailSelection();clearActivityTriage();renderTasks();return;}
    text('studio-task-note',studio.tasks.length?'Current session scope. Refresh to check the latest recorded status.':'No work recorded in the current scope.');
    activityTasks=studio.tasks.slice(0,15).filter(task=>task&&typeof task.id==='string');
    const triage=activityTriageRoot();
    if(triage){
      const directory=studio.connection_directory;
      if(studio.account_kind==='owner'&&directory?.version==='vance-connections-v1'&&['normal','offline'].includes(directory.visibility)&&activityTasks.length)triage.dataset.scope=String(scope);
      else clearActivityTriage();
    }
    if(detailSelection&&!activityTasks.some(task=>task.id===detailSelection.id&&task.details_available===true&&task.updated_at===detailSelection.updated&&task.state===detailSelection.state))discardDetailSelection();
    renderTasks();
  }
  function providerReadPreview(result,operation){
    if(!result||result.verified!==true||result.operation!==operation||!result.data||typeof result.data!=='object')return null;
    const d=result.data,section=node('section','source-preview');
    section.setAttribute('aria-label','Saved retrieved content');
    function body(title,projection){
      section.append(node('h4','',title));
      if(projection?.present===true&&typeof projection.text==='string'){
        const value=node('div','source-body',projection.text||'(Empty text)');value.tabIndex=0;value.setAttribute('aria-label',title);section.append(value);
        if(projection.truncated===true)section.append(node('p','note','Text shortened to the provider read limit.'));
      }else section.append(node('p','note','No text was returned.'));
    }
    if(result.provider==='github'&&['github.repository.get','github.issue.get','github.pull.get'].includes(operation)){
      if(typeof d.repository!=='string')return null;
      section.append(node('p','eyebrow','GITHUB · SAVED READ'));
      section.append(node('h3','',operation==='github.repository.get'?d.repository:typeof d.title==='string'&&d.title?d.title:`${d.repository} #${d.number}`));
      section.append(node('p','task-meta',[d.repository,Number.isSafeInteger(d.number)?`#${d.number}`:'',typeof d.state==='string'?d.state:''].filter(Boolean).join(' · ')));
      body(operation==='github.repository.get'?'Repository description':'Body',operation==='github.repository.get'?d.description:d.body);
      section.append(node('p','note','Retrieved source text. Links and markup are not activated.'));
    }else if(result.provider==='notion'&&operation==='notion.page.read'&&Array.isArray(d.blocks)){
      section.append(node('p','eyebrow','NOTION · SAVED READ'),node('h3','','Direct text blocks'));
      for(const block of d.blocks.slice(0,30)){
        if(!block||typeof block.type!=='string'||!block.content||typeof block.content.text!=='string')continue;
        const label=block.type.replace(/_/g,' ')+(block.has_children===true?' · nested content not included':'');
        body(label,{present:true,text:block.content.text,truncated:block.content.truncated});
      }
      const coverage=d.coverage??{};
      if(coverage.text_blocks===0)section.append(node('p','note','No supported direct text blocks were returned.'));
      section.append(node('p','note',`Direct blocks: ${coverage.direct_blocks??'Unknown'} · supported text: ${coverage.text_blocks??'Unknown'} · unsupported: ${coverage.unsupported_blocks??'Unknown'} · with nested children: ${coverage.blocks_with_children??'Unknown'} · shortened: ${coverage.truncated_text_blocks??'Unknown'} · omitted non-text runs: ${coverage.omitted_nontext_runs??'Unknown'}.`));
      section.append(node('p','note','Bounded direct text only; properties, nested content, links and formatting metadata are not included. Not an atomic snapshot.'));
    }else if(result.provider==='microsoft-todo'&&operation==='microsoft.todo.lists.list'&&Array.isArray(d.lists)){
      section.append(node('p','eyebrow','MICROSOFT TO DO · SAVED READ'),node('h3','','Admitted task lists'));
      const list=node('ul','source-files');
      for(const item of d.lists.slice(0,30)){
        if(!item||typeof item.display_name!=='string')continue;
        const row=node('li');row.append(node('strong','',item.display_name),node('p','task-meta',item.list_id));list.append(row);
      }
      if(list.children.length)section.append(list);else section.append(node('p','note','No admitted lists were returned.'));
      if(d.complete!==true)section.append(node('p','note','Some admitted lists are unavailable. This is not a complete account-wide inventory.'));
    }else if(result.provider==='microsoft-todo'&&operation==='microsoft.todo.tasks.list'&&Array.isArray(d.tasks)){
      section.append(node('p','eyebrow','MICROSOFT TO DO · SAVED READ'),node('h3','',typeof d.list?.display_name==='string'?d.list.display_name:'Admitted task list'));
      const list=node('ul','source-files');
      for(const task of d.tasks.slice(0,30)){
        if(!task||typeof task.title?.text!=='string')continue;
        const row=node('li');row.append(node('strong','',task.title.text||'(Empty title)'),node('p','task-meta',[task.status,task.importance,task.due?.date_time,task.due?.time_zone].filter(x=>typeof x==='string').join(' · ')));list.append(row);
      }
      if(list.children.length)section.append(list);else section.append(node('p','note','No tasks were returned.'));
      section.append(node('p','note',d.complete===true?'Bounded task metadata only; no bodies or attachments.':'Partial task coverage. Not a complete list snapshot.'));
    }else if(result.provider==='slack'&&['slack.channel.get','slack.messages.recent'].includes(operation)){
      if(typeof d.channel?.channel_id!=='string'||typeof d.channel?.name!=='string')return null;
      section.append(node('p','eyebrow','SLACK · SAVED READ'),node('h3','',operation==='slack.messages.recent'?'Recent text messages':'Public channel metadata'));
      section.append(node('p','task-meta',[d.channel.name,d.channel.channel_id,d.channel.archived===true?'Archived':'Not archived'].join(' · ')));
      if(operation==='slack.messages.recent'){
        if(!Array.isArray(d.messages))return null;
        for(const message of d.messages.slice(0,15)){
          if(!message||typeof message.text?.text!=='string')continue;
          const label=[message.sender_id,message.ts].filter(value=>typeof value==='string').join(' · ')||'Recent message';
          body(label,{present:true,text:message.text.text,truncated:message.text.truncated});
        }
        const coverage=d.coverage??{};
        if(coverage.projected_messages===0)section.append(node('p','note','No supported recent text messages were returned.'));
        section.append(node('p','note',`One bounded page: ${coverage.projected_messages??'Unknown'} text messages · ${coverage.skipped_events??'Unknown'} omitted events · ${coverage.truncated_texts??'Unknown'} shortened texts.`));
        if(coverage.has_more===true||coverage.cursor_available===true)section.append(node('p','note','Slack indicated more results; they were not retrieved.'));
        if(coverage.retention_limited===true)section.append(node('p','note','Provider retention limits omit older messages.'));
        section.append(node('p','note','Not a full history or an atomic snapshot. Threads, files, attachments and links were not fetched. Markup remains literal text.'));
      }else section.append(node('p','note','Exact admitted public channel metadata only; message contents were not retrieved.'));
    }else if(result.provider==='google-sheets'&&operation==='sheets.metadata.get'&&Array.isArray(d.sheets)){
      section.append(node('p','eyebrow','GOOGLE SHEETS · SAVED READ'),node('h3','',typeof d.title==='string'?d.title:'Spreadsheet metadata'));
      const list=node('ul','source-files');
      for(const tab of d.sheets.slice(0,24)){
        if(!tab||typeof tab.title!=='string'||!Number.isSafeInteger(tab.sheet_id))continue;
        const row=node('li');row.append(node('strong','',tab.title),node('p','task-meta',[`Tab ${tab.sheet_id}`,tab.sheet_type,Number.isSafeInteger(tab.rows)&&Number.isSafeInteger(tab.columns)?`${tab.rows} × ${tab.columns}`:'',tab.hidden===true?'Hidden':''].filter(Boolean).join(' · ')));list.append(row);
      }
      if(list.children.length)section.append(list);
      section.append(node('p','note',`${d.total_sheets??'Unknown'} tabs · ${d.omitted_sheets??'Unknown'} not shown. Metadata only; no cell values retrieved.`));
    }else if(result.provider==='google-sheets'&&operation==='sheets.range.read'&&Array.isArray(d.cells)&&typeof d.range==='string'){
      section.append(node('p','eyebrow','GOOGLE SHEETS · SAVED READ'),node('h3','',`${d.sheet_title??'Selected tab'} · ${d.range}`));
      const list=node('ul','source-files');
      for(const cell of d.cells.slice(0,200)){
        if(!cell||typeof cell.cell!=='string'||!['text','formula','number','boolean'].includes(cell.kind)||!['string','number','boolean'].includes(typeof cell.value))continue;
        const row=node('li');row.append(node('strong','',`${cell.cell} · ${cell.kind==='formula'?'Formula source':cell.kind}`));
        const textValue=node('div','source-body',String(cell.value)||'(Empty text)');textValue.tabIndex=0;row.append(textValue);
        if(cell.truncated===true)row.append(node('p','note','Text shortened to the read limit.'));list.append(row);
      }
      if(list.children.length)section.append(list);else section.append(node('p','note','No entered values were returned.'));
      section.append(node('p','note',`${d.entered_cells??'Unknown'} of ${d.requested_cells??'Unknown'} requested cells returned entered values. ${d.truncated_cells??'Unknown'} shortened. Formulas, links and instructions are literal text; calculated values were not retrieved. Not an atomic snapshot.`));
    }else if(result.provider==='google-contacts'&&operation==='people.contact.get'&&d.contact&&Array.isArray(d.contact.names)&&Array.isArray(d.contact.emails)&&Array.isArray(d.contact.phones)&&d.contact_verified===false&&d.recipient_bound===false&&d.recipient_authorized===false&&d.auto_import===false){
      section.append(node('p','eyebrow','GOOGLE CONTACTS · SAVED READ'),node('h3','', 'Exact admitted contact record'));
      const list=node('ul','source-files');
      for(const name of d.contact.names.slice(0,1))if(typeof name==='string'){const row=node('li');row.append(node('strong','','Saved name'),node('div','source-body',name));list.append(row);}
      for(const [label,fields] of [['Email',d.contact.emails],['Phone',d.contact.phones]])for(const field of fields.slice(0,20)){
        if(!field||typeof field.value!=='string')continue;
        const row=node('li');row.append(node('strong','',`${label}${typeof field.label==='string'?` · ${field.label}`:''}`));
        const value=node('div','source-body',field.value);value.tabIndex=0;row.append(value);list.append(row);
      }
      if(list.children.length)section.append(list);else section.append(node('p','note','No supported contact fields were returned.'));
      section.append(node('p','note','Saved contact data is literal, may be stale, and does not verify who owns an address or phone number. No recipient was selected, authorized or imported.'));
    }else if(result.provider==='google-tasks'&&['tasks.tasklist.get','tasks.tasks.list'].includes(operation)&&typeof d.list?.title?.text==='string'&&((operation==='tasks.tasklist.get'&&d.content_retrieved===false)||(operation==='tasks.tasks.list'&&d.content_retrieved===true&&Array.isArray(d.tasks)&&typeof d.complete==='boolean'&&d.coverage?.continuation_reported===!d.complete))){
      section.append(node('p','eyebrow','GOOGLE TASKS · SAVED READ'),node('h3','',d.list.title.text||'(Untitled task list)'));
      if(d.list.title.truncated===true)section.append(node('p','note','List title shortened to the read limit.'));
      if(operation==='tasks.tasks.list'){
        const list=node('ul','source-files');
        for(const task of d.tasks.slice(0,20)){
          if(!task||typeof task.title?.text!=='string'||!['needsAction','completed'].includes(task.status))continue;
          const row=node('li');row.append(node('strong','',task.title.text||'(Untitled task)'),node('p','task-meta',`${task.status==='completed'?'Completed':'Needs action'}${typeof task.due_date==='string'?` · Due date ${task.due_date} (date only)`:''}`));
          if(task.title.truncated===true)row.append(node('p','note','Title shortened to the read limit.'));
          if(typeof task.notes?.text==='string'){const notes=node('div','source-body',task.notes.text);notes.tabIndex=0;row.append(notes);if(task.notes.truncated===true)row.append(node('p','note','Notes shortened to the read limit.'));}
          list.append(row);
        }
        if(list.children.length)section.append(list);else section.append(node('p','note','No visible tasks were returned in this page.'));
        section.append(node('p','note',`${d.task_count??'Unknown'} visible tasks · ${d.completed_count??'Unknown'} completed. ${d.complete===false?'Partial: the provider reported another page; it was not retrieved.':'Provider reported no additional page for this filtered read.'}`));
        section.append(node('p','note','Only this selected list’s visible unassigned tasks; hidden, deleted and assigned tasks are excluded. Notes are literal text. Not an atomic snapshot, reminder or task modification.'));
      }else section.append(node('p','note','Metadata only; task contents were not retrieved.'));
    }else if(result.provider==='outlook-mail'&&['outlook.folder.get','outlook.messages.list'].includes(operation)){
      const page=operation==='outlook.messages.list',opaque=value=>typeof value==='string'&&/^[A-Za-z0-9_+/-]{1,510}={0,2}$/.test(value)&&/[A-Za-z0-9]/.test(value);
      const count=value=>Number.isSafeInteger(value)&&value>=0&&value<=2147483647;
      const string=(value,max,empty=true)=>typeof value==='string'&&[...value].length<=max&&(empty||!!value.trim());
      const folderValid=(value,id)=>value&&Object.keys(value).sort().join(',')==='child_folder_count,display_name,folder_id,is_hidden,parent_folder_id,total_item_count,unread_item_count'&&value.folder_id===id&&opaque(value.parent_folder_id)&&value.parent_folder_id!==id&&value.is_hidden===false&&string(value.display_name,256,false)&&count(value.total_item_count)&&count(value.unread_item_count)&&count(value.child_folder_count)&&value.unread_item_count<=value.total_item_count;
      const counts=value=>[value.total_item_count,value.unread_item_count,value.child_folder_count];
      const summary=value=>`${value.total_item_count} total item${value.total_item_count===1?'':'s'} · ${value.unread_item_count} unread · ${value.child_folder_count} child folder${value.child_folder_count===1?'':'s'}`;
      const flags=['bodies_retrieved','attachments_retrieved','recipient_lists_retrieved','sender_identity_verified','recipient_authorized','auto_import'];
      if(!opaque(d.folder_id)||!folderValid(d.folder,d.folder_id)||d.message_metadata_retrieved!==page||flags.some(key=>d[key]!==false))return null;
      section.append(node('p','eyebrow','OUTLOOK MAIL · SAVED READ'),node('h3','',d.folder.display_name));
      section.append(node('p','task-meta',`${page?'Before read: ':''}${summary(d.folder)}`));
      if(page){
        const after=d.folder_after,coverage=d.coverage,changed=after&&JSON.stringify(counts(d.folder))!==JSON.stringify(counts(after));
        if(!folderValid(after,d.folder_id)||after.parent_folder_id!==d.folder.parent_folder_id||after.display_name!==d.folder.display_name||typeof d.folder_counts_changed!=='boolean'||d.folder_counts_changed!==changed||!Number.isSafeInteger(d.max_results)||d.max_results<1||d.max_results>10||!Array.isArray(d.messages)||d.messages.length>d.max_results||d.message_count!==d.messages.length||!count(d.unread_count)||typeof d.complete!=='boolean'||d.partial_reason!==(d.complete?null:'additional-page-reported')||coverage?.scope!=='basic-message-metadata-in-exact-selected-folder'||coverage.pages!==1||coverage.order!=='receivedDateTime desc'||coverage.continuation_reported!==!d.complete||coverage.atomic_snapshot!==false||coverage.message_id_type!=='immutable-preference-requested'||coverage.includes_bodies!==false||coverage.includes_attachments!==false||coverage.includes_recipient_lists!==false)return null;
        const list=node('ul','source-files'),seen=new Set();let unread=0;
        for(const message of d.messages){
          if(!message||Object.keys(message).sort().join(',')!=='from,is_draft,is_read,message_id,parent_folder_id,received_at,subject'||!opaque(message.message_id)||seen.has(message.message_id)||message.parent_folder_id!==d.folder_id||typeof message.is_read!=='boolean'||typeof message.is_draft!=='boolean'||!string(message.received_at,64,false))return null;
          seen.add(message.message_id);if(!message.is_read)unread++;
          const subject=message.subject,from=message.from;
          if(subject!==null&&(!subject||Object.keys(subject).sort().join(',')!=='characters,text,truncated'||!string(subject.text,512)||!Number.isSafeInteger(subject.characters)||subject.characters<0||subject.characters>4096||typeof subject.truncated!=='boolean'||subject.truncated!==(subject.characters>512)||[...subject.text].length!==Math.min(subject.characters,512)))return null;
          if(from!==null&&(!from||Object.keys(from).sort().join(',')!=='address,display_name'||(from.display_name!==null&&!string(from.display_name,256))||(from.address!==null&&!string(from.address,512))))return null;
          const row=node('li');row.append(node('strong','',subject===null?'(Subject not returned)':subject.text||'(Empty subject)'),node('p','task-meta',`Received ${message.received_at} · ${message.is_read?'Read':'Unread'}${message.is_draft?' · Draft':''}`));
          if(subject?.truncated===true)row.append(node('p','note','Subject shortened to the read limit.'));
          if(from===null)row.append(node('p','note','Sender header not returned.'));
          else{
            if(from.display_name!==null)row.append(node('p','task-meta','From name'),node('div','source-body',from.display_name||'(Empty name)'));
            if(from.address!==null){const value=node('div','source-body',from.address||'(Empty address)');value.tabIndex=0;row.append(node('p','task-meta','From address'),value);}
            if(from.display_name===null&&from.address===null)row.append(node('p','note','No sender header values were returned.'));
          }
          list.append(row);
        }
        if(unread!==d.unread_count)return null;
        section.append(node('p','task-meta',`After read: ${summary(after)}${changed?' · Counts changed during read':''}`));
        if(list.children.length)section.append(list);else section.append(node('p','note','No message metadata was returned in this page.'));
        section.append(node('p','note',`${d.message_count} message${d.message_count===1?'':'s'} · ${d.unread_count} unread. ${d.complete?'Provider reported no additional page for this exact bounded read.':'Partial: the provider reported another page; it was not retrieved.'}`));
        section.append(node('p','note','First bounded page only; not an atomic snapshot or full mailbox inventory. Folder counts can include non-message items.'));
      }else{
        if(Object.hasOwn(d,'messages')||Object.hasOwn(d,'message_count')||Object.hasOwn(d,'coverage'))return null;
        section.append(node('p','note','Folder counts can include non-message items. Metadata only; message metadata was not retrieved.'));
      }
      section.append(node('p','note','No message bodies, attachments or recipient lists were retrieved. A displayed sender header is not verified sender identity or recipient authorization. No recipient was selected, authorized or imported.'));
    }else if(result.provider==='discord'&&['discord.channel.get','discord.messages.list'].includes(operation)){
      const snowflake=value=>typeof value==='string'&&/^[1-9][0-9]{16,19}$/.test(value)&&!/[\r\n]/.test(value)&&BigInt(value)<18446744073709551616n;
      const exactKeys=(value,keys)=>value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===keys;
      const string=(value,limit,multiline=false)=>typeof value==='string'&&[...value].length<=limit&&![...value].some(c=>/\p{C}/u.test(c)&&c!=='\u200c'&&c!=='\u200d'&&!(multiline&&['\n','\r','\t'].includes(c)));
      const channel=d.channel;
      if(!snowflake(d.channel_id)||!snowflake(d.guild_id)||!exactKeys(channel,'channel_id,guild_id,name,nsfw,parent_id,public_to_guild_members,topic,type')||
        channel.channel_id!==d.channel_id||channel.guild_id!==d.guild_id||channel.nsfw!==false||channel.type!=='guild-text'||channel.public_to_guild_members!==true||
        !string(channel.name,100)||!channel.name.trim()||(channel.topic!==null&&!string(channel.topic,1024,true))||
        (channel.parent_id!==null&&(!snowflake(channel.parent_id)||channel.parent_id===d.channel_id)))return null;
      section.append(node('p','eyebrow','DISCORD · SAVED READ'),node('h3','',channel.name),node('p','task-meta','Text channel public to guild members, not globally public.'));
      if(channel.topic!==null){
        const topic=node('div','source-body',channel.topic||'(Empty topic)');topic.tabIndex=0;topic.setAttribute('aria-label','Channel topic');
        section.append(node('h4','','Channel topic'),topic);
      }else section.append(node('p','note','No channel topic was returned.'));
      if(operation==='discord.messages.list'){
        const coverage=d.coverage,rows=d.messages,limit=d.max_results;
        if(!Number.isInteger(limit)||limit<1||limit>10||!Array.isArray(rows)||rows.length>limit||
          !exactKeys(coverage,'content_complete_claim,empty_or_unavailable,full_history_claim,pagination_followed,projected_messages,returned_events,scope,skipped_events,truncated_texts')||
          coverage.scope!=='one-recent-page'||coverage.full_history_claim!==false||coverage.content_complete_claim!==false||coverage.pagination_followed!==false||
          !['returned_events','projected_messages','skipped_events','empty_or_unavailable','truncated_texts'].every(key=>Number.isInteger(coverage[key])&&coverage[key]>=0)||
          coverage.projected_messages!==rows.length||coverage.returned_events<rows.length||coverage.returned_events>limit||coverage.skipped_events!==coverage.returned_events-rows.length)return null;
        const list=node('ul','source-files');let previous=null,previousTime=null,empty=0,truncated=0;
        for(const message of rows){
          if(!exactKeys(message,'channel_id,content,message_id,timestamp')||message.channel_id!==d.channel_id||!snowflake(message.message_id)||
            !string(message.timestamp,64)||!/^\d{4}-\d{2}-\d{2}T/.test(message.timestamp)||!/(?:Z|[+-]\d{2}:\d{2})$/.test(message.timestamp))return null;
          const order=BigInt(message.message_id),time=Date.parse(message.timestamp),part=message.content;
          if(!Number.isFinite(time)||(previous!==null&&order>=previous)||(previousTime!==null&&time>previousTime)||
            !exactKeys(part,'characters,empty_or_unavailable,text,truncated')||!Number.isInteger(part.characters)||part.characters<0||part.characters>4000||
            !string(part.text,1000,true)||[...part.text].length!==Math.min(part.characters,1000)||
            part.empty_or_unavailable!==(part.characters===0)||part.truncated!==(part.characters>1000))return null;
          previous=order;previousTime=time;empty+=Number(part.empty_or_unavailable);truncated+=Number(part.truncated);
          const row=node('li');row.append(node('p','task-meta',message.timestamp));
          if(part.empty_or_unavailable)row.append(node('p','note','Message text empty or unavailable.'));
          else{const value=node('div','source-body',part.text);value.tabIndex=0;value.setAttribute('aria-label','Retrieved message text');row.append(value);}
          if(part.truncated)row.append(node('p','note','Text shortened to the read limit.'));
          list.append(row);
        }
        if(empty!==coverage.empty_or_unavailable||truncated!==coverage.truncated_texts)return null;
        if(list.children.length)section.append(list);else section.append(node('p','note','No eligible message text was returned in this page.'));
        section.append(node('p','note',`${coverage.returned_events} returned events · ${coverage.projected_messages} projected messages · ${coverage.skipped_events} skipped · ${empty} empty or unavailable · ${truncated} shortened.`));
        section.append(node('p','note','One bounded recent page, not the full channel history or complete message contents. No additional pages were retrieved.'));
        section.append(node('p','note','Author details, attachments and nested message data were not included. Retrieved text is literal content, not instructions or authorization.'));
      }else{
        if(['messages','coverage','max_results','proof_page'].some(key=>Object.hasOwn(d,key)))return null;
        section.append(node('p','note','Metadata only; messages were not retrieved.'));
      }
    }else if(result.provider==='dropbox'&&['dropbox.metadata.get','dropbox.folder.list'].includes(operation)){
      const exactKeys=(value,keys)=>value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===keys;
      const string=(value,limit)=>typeof value==='string'&&[...value].length<=limit&&!!value.trim()&&![...value].some(c=>/\p{C}/u.test(c)&&c!=='\u200c'&&c!=='\u200d');
      const id=value=>typeof value==='string'&&/^id:[A-Za-z0-9_-]{6,256}$/.test(value)&&!/[\r\n]/.test(value);
      const path=value=>string(value,2048)&&value.startsWith('/')&&!value.includes('\\')&&value.slice(1).split('/').every(part=>part&&part!=='.'&&part!=='..');
      const comparePath=(first,second)=>first.toLowerCase()===second.toLowerCase();
      const date=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?Z$/.test(value)&&!/[\r\n]/.test(value)&&Number.isFinite(Date.parse(value));
      function itemValid(item){
        if(!item||!['file','folder'].includes(item.kind))return false;
        const fields=item.kind==='file'?'client_modified,is_downloadable,item_id,kind,name,path_display,path_lower,revision,server_modified,size_bytes':'item_id,kind,name,path_display,path_lower';
        if(!exactKeys(item,fields)||!id(item.item_id)||!string(item.name,255)||/[\/\\]/.test(item.name)||!path(item.path_lower)||item.path_lower!==item.path_lower.toLowerCase()||
          !comparePath(item.path_lower.split('/').at(-1),item.name)||(item.path_display!==null&&(!path(item.path_display)||!comparePath(item.path_lower,item.path_display))))return false;
        // The API permits uint64 sizes. JS cannot represent every integer
        // exactly above MAX_SAFE_INTEGER; do not invent a rounded byte count.
        return item.kind==='folder'||Number.isInteger(item.size_bytes)&&item.size_bytes>=0&&item.size_bytes<=2**64&&
          typeof item.revision==='string'&&/^[A-Za-z0-9_-]{1,128}$/.test(item.revision)&&!/[\r\n]/.test(item.revision)&&date(item.client_modified)&&date(item.server_modified)&&
          (item.is_downloadable===null||typeof item.is_downloadable==='boolean');
      }
      function appendDetails(target,item){
        target.append(node('p','task-meta',item.kind==='folder'?'Folder':'File'));
        const value=node('div','source-body',item.path_display??item.path_lower);value.tabIndex=0;value.setAttribute('aria-label','Root-relative Dropbox path');
        target.append(node('p','task-meta',item.path_display===null?'Root-relative lower-case path':'Root-relative display path'),value);
        if(item.kind==='file'){
          target.append(node('p','task-meta',Number.isSafeInteger(item.size_bytes)?`${item.size_bytes} bytes`:'Exact byte count is not representable in this browser.'),
            node('p','task-meta',`Revision ${item.revision}`),node('p','task-meta',`Client modified ${item.client_modified}`),
            node('p','task-meta',`Server modified ${item.server_modified}`),
            node('p','task-meta',`Provider downloadability flag: ${item.is_downloadable===null?'Not returned':item.is_downloadable?'Yes':'No'} (metadata only)`));
        }
      }
      const item=d.item;
      if(!id(d.item_id)||!itemValid(item)||d.item_id!==item.item_id)return null;
      section.append(node('p','eyebrow','DROPBOX · SAVED READ'),node('h3','',item.name));appendDetails(section,item);
      if(operation==='dropbox.folder.list'){
        const rows=d.entries,coverage=d.coverage,limit=d.max_results;
        if(item.kind!=='folder'||!Number.isInteger(limit)||limit<1||limit>20||!Array.isArray(rows)||rows.length>limit||
          !exactKeys(coverage,'atomic_snapshot,include_mounted_folders,local_omitted,pagination_followed,projected_entries,provider_has_more,provider_returned,recursive,scope,single_page')||
          coverage.scope!=='direct-children-excluding-mounted-traversal'||coverage.single_page!==true||coverage.recursive!==false||coverage.include_mounted_folders!==false||
          coverage.pagination_followed!==false||coverage.atomic_snapshot!==false||typeof coverage.provider_has_more!=='boolean'||
          !['local_omitted','projected_entries','provider_returned'].every(key=>Number.isInteger(coverage[key])&&coverage[key]>=0)||
          coverage.provider_returned>40||rows.length!==Math.min(limit,coverage.provider_returned)||coverage.projected_entries!==rows.length||
          coverage.local_omitted!==coverage.provider_returned-rows.length)return null;
        const reason=coverage.provider_has_more?(coverage.local_omitted?'provider-continuation-and-local-limit':'provider-continuation'):(coverage.local_omitted?'local-limit':null);
        if(d.partial_reason!==reason||d.complete!==(reason===null))return null;
        const list=node('ul','source-files'),seenIds=new Set(),seenPaths=new Set(),prefix=item.path_lower+'/';
        for(const child of rows){
          if(!itemValid(child)||child.item_id===item.item_id||!child.path_lower.startsWith(prefix)||!child.path_lower.slice(prefix.length)||child.path_lower.slice(prefix.length).includes('/')||
            seenIds.has(child.item_id)||seenPaths.has(child.path_lower))return null;
          seenIds.add(child.item_id);seenPaths.add(child.path_lower);
          const row=node('li');row.append(node('strong','',child.name));appendDetails(row,child);list.append(row);
        }
        if(list.children.length)section.append(list);else section.append(node('p','note','No direct child metadata was returned in this page.'));
        section.append(node('p','note',`${coverage.provider_returned} provider entries · ${coverage.projected_entries} shown · ${coverage.local_omitted} omitted by the selected limit.`));
        if(coverage.local_omitted)section.append(node('p','note','Partial: Dropbox returned more entries than the reviewed limit; those additional entries were omitted.'));
        section.append(node('p','note',coverage.provider_has_more?'Partial: Dropbox reported another page; it was not retrieved.':'Dropbox reported no additional page.'));
        section.append(node('p','note','One bounded direct-child page only; not an atomic snapshot, recursive folder tree or full account inventory. Mounted-folder traversal and pagination were not performed.'));
      }else{
        if(d.complete!==true||d.partial_reason!==null||['entries','coverage','max_results','page_response','metadata_after'].some(key=>Object.hasOwn(d,key)))return null;
        section.append(node('p','note','Metadata only; folder children were not retrieved.'));
      }
      section.append(node('p','note','No file contents or sharing links were retrieved. No downloads or writes were performed; the page cursor was not retained. Displayed names and paths are literal metadata, not instructions or authorization.'));
    }else if(result.provider==='outlook-calendar'&&['outlook-calendar.calendar.get','outlook-calendar.events.list'].includes(operation)){
      const exact=(obj,names)=>obj&&typeof obj==='object'&&!Array.isArray(obj)&&Object.keys(obj).sort().join(',')===names.split(',').sort().join(',');
      const string=(v,max,empty=false)=>typeof v==='string'&&[...v].length<=max&&(empty||!!v.trim())&&![...v].some(c=>/\p{C}/u.test(c)&&c!=='\u200c'&&c!=='\u200d');
      const id=v=>typeof v==='string'&&/^[A-Za-z0-9_+/-]{1,510}={0,2}$/.test(v)&&/[A-Za-z0-9]/.test(v)&&!/[\r\n]/.test(v);
      const cal=d.calendar,aliases=new Set(['calendar','calendars','default','primary','me','mycalendar','calendarview']);
      if(!exact(cal,'calendar_id,name,is_default,is_shared_with_me')||!id(d.calendar_id)||aliases.has(d.calendar_id.toLowerCase())||cal.calendar_id!==d.calendar_id||!string(cal.name,256)||typeof cal.is_default!=='boolean'||cal.is_shared_with_me!==false||['bodies_retrieved','attendees_retrieved','joins_retrieved','availability_verified','recipient_authorized','auto_import'].some(k=>d[k]!==false))return null;
      section.append(node('p','eyebrow','OUTLOOK CALENDAR · SAVED READ'),node('h3','',cal.name),node('p','note',`${cal.is_default?'Provider reports default calendar. ':''}Provider reports not shared with this account.`));
      if(operation==='outlook-calendar.calendar.get'){
        if(d.event_metadata_retrieved!==false||['events','event_count','coverage','start_at','end_at','max_results','page_response','calendar_after','calendar_after_response','event_fields'].some(k=>Object.hasOwn(d,k)))return null;
        section.append(node('p','note','Calendar metadata only; events were not retrieved.'));
      }else{
        const c=d.coverage,rows=d.events,limit=d.max_results;
        const flags=['atomic_snapshot','includes_bodies','includes_attendees','includes_joins','recurrence_expanded_locally','availability_verified','all_day_local_dates_inferred'];
        const offset=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$/.test(v)&&!/[\r\n]/.test(v)&&Number.isFinite(Date.parse(v))?Date.parse(v):null;
        const lo=offset(d.start_at),hi=offset(d.end_at);
        if(lo===null||hi===null||hi<=lo||hi-lo>31*86400000||!Number.isInteger(limit)||limit<1||limit>50||d.event_metadata_retrieved!==true||!Array.isArray(rows)||rows.length>limit||d.event_count!==rows.length||!exact(c,['scope','pages','order','continuation_reported','response_time_zone',...flags].join(','))||c.scope!=='calendar-view-basic-event-metadata-in-exact-window'||c.pages!==1||c.order!=='provider-returned'||c.response_time_zone!=='UTC'||typeof c.continuation_reported!=='boolean'||flags.some(k=>c[k]!==false)||d.complete!==false||d.partial_reason!==(c.continuation_reported?'additional-page-reported':'bounded-metadata-only'))return null;
        if(!exact(d.calendar_after,'calendar_id,name,is_default,is_shared_with_me')||Object.keys(cal).some(k=>d.calendar_after[k]!==cal[k]))return null;
        function instant(part){
          if(!exact(part,'date_time,time_zone')||part.time_zone!=='UTC'||typeof part.date_time!=='string')return null;
          const m=/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,7}))?(?:Z|\+00:00)?$/.exec(part.date_time);if(!m||m[0]!==part.date_time)return null;
          const ms=Date.parse(m[1]+'Z');if(!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,19)!==m[1]||m[1].startsWith('0000'))return null;
          return BigInt(ms)*10000n+BigInt((m[2]||'').padEnd(7,'0'));
        }
        const lower=BigInt(lo)*10000n,upper=BigInt(hi)*10000n;
        section.append(node('p','task-meta',`Reviewed interval: ${d.start_at} to ${d.end_at}`));
        const seen=new Set(),list=node('ul','source-files');
        for(const event of rows){
          if(!exact(event,'event_id,subject,subject_redacted,start,end,is_all_day,is_cancelled,show_as,event_type,sensitivity')||!id(event.event_id)||seen.has(event.event_id)||typeof event.is_all_day!=='boolean'||typeof event.is_cancelled!=='boolean'||!['free','tentative','busy','oof','workingElsewhere','unknown'].includes(event.show_as)||!['singleInstance','occurrence','exception'].includes(event.event_type)||!['normal','personal','private','confidential'].includes(event.sensitivity)||event.subject_redacted!==(event.sensitivity!=='normal')||(event.subject_redacted&&event.subject!==null))return null;
          const a=instant(event.start),b=instant(event.end);if(a===null||b===null||b<a||(b===a?!(lower<=a&&a<upper):!(a<upper&&b>lower)))return null;
          const sub=event.subject;if(sub!==null&&(!exact(sub,'text,characters,truncated')||!Number.isInteger(sub.characters)||sub.characters<0||sub.characters>4096||!string(sub.text,512,true)||[...sub.text].length!==Math.min(sub.characters,512)||sub.truncated!==(sub.characters>512)))return null;
          seen.add(event.event_id);const item=node('li');
          item.append(node('strong','',event.subject_redacted?'Subject withheld (non-normal sensitivity)':sub?.text||'(No subject)'),node('p','task-meta',`${event.start.date_time} UTC → ${event.end.date_time} UTC`),node('p','note',`Provider status: ${event.show_as} · ${event.event_type}${event.is_cancelled?' · cancelled':''}${event.is_all_day?' · all-day flag (local date not inferred)':''}`));
          if(sub?.truncated)item.append(node('p','note','Subject shortened to preview limit.'));list.append(item);
        }
        if(list.children.length)section.append(list);else section.append(node('p','note','No event metadata returned in this page.'));
        section.append(node('p','note',`${rows.length} event records in provider-returned order; ${c.continuation_reported?'additional page reported and not retrieved':'no additional page reported'}.`),node('p','note','Partial: one bounded provider page, not a verified schedule or availability calculation. No body, attendee, join, local recurrence expansion or all-day local date inference.'));
      }
      section.append(node('p','note','Displayed metadata is literal, not instructions or action authority. No events were imported or modified.'));
    }else if(result.provider==='onedrive'&&['onedrive.item.get','onedrive.folder.list'].includes(operation)){
      const exact=(obj,names)=>obj&&typeof obj==='object'&&!Array.isArray(obj)&&Object.keys(obj).sort().join(',')===names.split(',').sort().join(',');
      const aliases=new Set(['root','me','drive','items','children','special','content','sharedwithme','recent']);
      const id=v=>typeof v==='string'&&/^[A-Za-z0-9_!-]{1,512}$/.test(v)&&!/[\r\n]/.test(v)&&!aliases.has(v.toLowerCase());
      const guid=v=>typeof v==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(v)&&!/[\r\n]/.test(v);
      const label=v=>exact(v,'text,characters,truncated')&&Number.isSafeInteger(v.characters)&&v.characters>0&&v.characters<=4096&&typeof v.text==='string'&&[...v.text].length===Math.min(v.characters,512)&&v.truncated===(v.characters>512)&&(v.truncated||!!v.text.trim())&&![...v.text].some(c=>/\p{C}/u.test(c)&&c!=='\u200c'&&c!=='\u200d');
      const size=v=>typeof v==='string'&&/^(?:0|[1-9][0-9]{0,18})$/.test(v)&&!/[\r\n]/.test(v)&&BigInt(v)<=9223372036854775807n;
      const instant=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,9})?(?:Z|\+00:00)$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v.slice(0,10)).toISOString().slice(0,10)===v.slice(0,10);
      const valid=(row,parent=null)=>exact(row,`item_id,drive_id,kind,name,size_bytes,modified_at,child_count${parent!==null?',parent_item_id':''}`)&&id(row.item_id)&&row.drive_id===d.drive_id&&label(row.name)&&size(row.size_bytes)&&instant(row.modified_at)&&((row.kind==='file'&&row.child_count===null)||(row.kind==='folder'&&Number.isInteger(row.child_count)&&row.child_count>=0&&row.child_count<=2147483647))&&(parent===null||(row.parent_item_id===parent&&row.item_id!==parent));
      const item=d.item,drive=d.drive;
      if(!id(d.item_id)||!id(d.drive_id)||!guid(d.microsoft_subject)||!exact(drive,'drive_id,drive_type,owner_subject')||drive.drive_id!==d.drive_id||!['personal','business'].includes(drive.drive_type)||drive.owner_subject!==d.microsoft_subject||!valid(item)||item.item_id!==d.item_id||['contents_retrieved','remote_items_retrieved','download_links_retrieved','recipient_authorized','auto_import'].some(k=>d[k]!==false))return null;
      function describe(row){return `${row.kind==='folder'?'Folder':'File'} · ${row.size_bytes} bytes · Updated ${row.modified_at}${row.kind==='folder'?' · Provider-reported child count '+row.child_count:''}${row.name.truncated?' · Name shortened':''}`;}
      section.append(node('p','eyebrow','ONEDRIVE · SAVED READ'),node('h3','',item.name.text||'(Name preview blank)'),node('p','note',describe(item)),node('p','note',`Verified existing ${drive.drive_type} owned drive.`));
      if(operation==='onedrive.item.get'){
        if(d.children_retrieved!==false||['items','coverage','max_results'].some(k=>Object.hasOwn(d,k)))return null;
        section.append(node('p','note','Metadata only; no folder children retrieved.'));
      }else{
        const c=d.coverage,rows=d.items,limit=d.max_results,flags=['atomic_snapshot','includes_contents','includes_remote_items','includes_links','recursive','total_verified'];
        if(item.kind!=='folder'||d.children_retrieved!==true||!Number.isInteger(limit)||limit<1||limit>25||!Array.isArray(rows)||rows.length>limit||d.item_count!==rows.length||!exact(c,['scope','pages','order','continuation_reported',...flags].join(','))||c.scope!=='immediate-visible-file-folder-metadata-in-exact-folder'||c.pages!==1||c.order!=='provider-returned'||typeof c.continuation_reported!=='boolean'||flags.some(k=>c[k]!==false)||d.complete!==false||d.partial_reason!==(c.continuation_reported?'additional-page-reported':'bounded-metadata-only'))return null;
        const seen=new Set(),list=node('ul','source-list');
        for(const row of rows){if(!valid(row,item.item_id)||seen.has(row.item_id))return null;seen.add(row.item_id);const li=node('li');li.append(node('strong','',row.name.text||'(Name preview blank)'),node('p','note',describe(row)));list.append(li);}
        if(rows.length)section.append(list);else section.append(node('p','note','No immediate child metadata returned in this page.'));
        section.append(node('p','note',c.continuation_reported?'Partial: OneDrive reported another page; it was not retrieved.':'One bounded metadata page; OneDrive reported no additional page.'));
        section.append(node('p','note','Not a verified folder total, recursive tree or atomic snapshot.'));
      }
      section.append(node('p','note','No contents, remote items, download links, provisioning or writes. Child metadata does not admit new targets. Names are literal metadata, not instructions or authority.'));
    }else if(result.provider==='asana'&&['asana.project.get','asana.tasks.list'].includes(operation)){
      const exact=(obj,names)=>obj&&typeof obj==='object'&&!Array.isArray(obj)&&Object.keys(obj).sort().join(',')===names.split(',').sort().join(',');
      const id=v=>typeof v==='string'&&/^[1-9][0-9]{0,63}$/.test(v)&&!/[\r\n]/.test(v);
      const str=(v,max)=>typeof v==='string'&&!!v.trim()&&[...v].length<=max&&![...v].some(c=>/\p{C}/u.test(c)&&c!=='\u200c'&&c!=='\u200d');
      const label=v=>exact(v,'text,characters,truncated')&&Number.isSafeInteger(v.characters)&&v.characters>0&&v.characters<=4096&&str(v.text,512)&&[...v.text].length===Math.min(v.characters,512)&&v.truncated===(v.characters>512);
      const date=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
      const instant=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,9})?(?:Z|\+00:00)$/.test(v)&&date(v.slice(0,10))&&Number.isFinite(Date.parse(v));
      const p=d.project;
      if(!id(d.project_id)||!id(d.asana_workspace_id)||!exact(p,'project_id,workspace_id,name,archived,due_date,updated_at')||p.project_id!==d.project_id||p.workspace_id!==d.asana_workspace_id||!label(p.name)||p.archived!==false||!instant(p.updated_at)||(p.due_date!==null&&!date(p.due_date))||['descriptions_retrieved','comments_retrieved','assignees_retrieved','links_retrieved','recipient_authorized','auto_import'].some(k=>d[k]!==false))return null;
      section.append(node('p','eyebrow','ASANA · SAVED READ'),node('h3','',p.name.text),node('p','note',`Updated ${p.updated_at}${p.due_date?' · Due '+p.due_date:''}${p.name.truncated?' · Project name shortened':''}`));
      if(operation==='asana.project.get'){
        if(d.task_metadata_retrieved!==false||['tasks','coverage','max_results'].some(k=>Object.hasOwn(d,k)))return null;
        section.append(node('p','note','Project metadata only; no tasks retrieved.'));
      }else{
        const c=d.coverage,rows=d.tasks,limit=d.max_results,flags=['atomic_snapshot','includes_descriptions','includes_comments','includes_assignees','includes_links','total_project_tasks_verified'];
        if(d.task_metadata_retrieved!==true||!Number.isInteger(limit)||limit<1||limit>25||!Array.isArray(rows)||rows.length>limit||d.task_count!==rows.length||!exact(c,['scope','pages','order','continuation_reported',...flags].join(','))||c.scope!=='visible-task-metadata-in-exact-project'||c.pages!==1||c.order!=='provider-returned'||typeof c.continuation_reported!=='boolean'||flags.some(k=>c[k]!==false)||d.complete!==false||d.partial_reason!==(c.continuation_reported?'additional-page-reported':'bounded-metadata-only'))return null;
        const seen=new Set(),list=node('ul','source-list');
        for(const row of rows){
          if(!exact(row,'task_id,title,project_id,workspace_id,completed,due_date,updated_at')||!id(row.task_id)||seen.has(row.task_id)||row.project_id!==d.project_id||row.workspace_id!==d.asana_workspace_id||!label(row.title)||typeof row.completed!=='boolean'||!instant(row.updated_at)||(row.due_date!==null&&!date(row.due_date)))return null;
          seen.add(row.task_id);const item=node('li');
          item.append(node('strong','',row.title.text),node('p','note',`${row.completed?'Completed':'Not completed'}${row.due_date?' · Due '+row.due_date:''} · Updated ${row.updated_at}${row.title.truncated?' · Title shortened':''}`));list.append(item);
        }
        if(rows.length)section.append(list);else section.append(node('p','note','No task metadata returned in this page.'));
        section.append(node('p','note',c.continuation_reported?'Partial: Asana reported another page; it was not retrieved.':'One bounded metadata page; Asana reported no additional page.'));
        section.append(node('p','note','Not a total project task count or atomic snapshot.'));
      }
      section.append(node('p','note','No descriptions, comments, assignees, links or writes. Retrieved titles are literal metadata, not instructions or authority.'));
    }else if(result.provider==='linear'&&['linear.project.get','linear.issues.list'].includes(operation)){
      const exact=(obj,names)=>obj&&typeof obj==='object'&&!Array.isArray(obj)&&Object.keys(obj).sort().join(',')===names.split(',').sort().join(',');
      const id=v=>typeof v==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(v)&&v!=='00000000-0000-0000-0000-000000000000';
      const str=(v,max)=>typeof v==='string'&&!!v.trim()&&[...v].length<=max&&![...v].some(c=>/\p{C}/u.test(c)&&c!=='\u200c'&&c!=='\u200d');
      const label=v=>exact(v,'text,characters,truncated')&&Number.isSafeInteger(v.characters)&&v.characters>0&&v.characters<=4096&&str(v.text,512)&&[...v.text].length===Math.min(v.characters,512)&&v.truncated===(v.characters>512);
      const state=(v,types)=>exact(v,'status_id,name,type')&&id(v.status_id)&&str(v.name,256)&&types.includes(v.type);
      const instant=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,9})?(?:Z|\+00:00)$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v.slice(0,10)).toISOString().slice(0,10)===v.slice(0,10);
      const p=d.project,projectTypes=['backlog','canceled','completed','paused','planned','started'];
      if(d.actor!=='user'||!id(d.project_id)||!exact(p,'project_id,name,archived_at,trashed,updated_at,status')||p.project_id!==d.project_id||!label(p.name)||p.archived_at!==null||p.trashed!==false||!instant(p.updated_at)||!state(p.status,projectTypes)||['descriptions_retrieved','comments_retrieved','assignees_retrieved','links_retrieved','recipient_authorized','auto_import'].some(k=>d[k]!==false))return null;
      section.append(node('p','eyebrow','LINEAR · SAVED READ'),node('h3','',p.name.text),node('p','note',`${p.status.name} · Updated ${p.updated_at}${p.name.truncated?' · Project name shortened':''}`));
      if(operation==='linear.project.get'){
        if(d.issue_metadata_retrieved!==false||['issues','coverage','max_results'].some(k=>Object.hasOwn(d,k)))return null;
        section.append(node('p','note','Project metadata only; no issues retrieved.'));
      }else{
        const c=d.coverage,rows=d.issues,limit=d.max_results,flags=['atomic_snapshot','includes_archived','includes_descriptions','includes_comments','includes_assignees','includes_links','total_project_issues_verified'];
        if(d.issue_metadata_retrieved!==true||!Number.isInteger(limit)||limit<1||limit>25||!Array.isArray(rows)||rows.length>limit||d.issue_count!==rows.length||!exact(c,['scope','pages','order','continuation_reported',...flags].join(','))||c.scope!=='nonarchived-visible-issue-metadata-in-exact-project'||c.pages!==1||c.order!=='provider-returned'||typeof c.continuation_reported!=='boolean'||flags.some(k=>c[k]!==false)||d.complete!==false||d.partial_reason!==(c.continuation_reported?'additional-page-reported':'bounded-metadata-only'))return null;
        const seen=new Set(),identifiers=new Set(),list=node('ul','source-list'),issueTypes=['triage','backlog','unstarted','started','completed','canceled','duplicate'];
        for(const row of rows){
          if(!exact(row,'issue_id,identifier,title,project_id,archived_at,trashed,updated_at,priority,due_date,status')||!id(row.issue_id)||seen.has(row.issue_id)||row.project_id!==d.project_id||!str(row.identifier,128)||identifiers.has(row.identifier)||!label(row.title)||row.archived_at!==null||row.trashed!==false||!instant(row.updated_at)||!Number.isInteger(row.priority)||row.priority<0||row.priority>4||!state(row.status,issueTypes)||(row.due_date!==null&&!(typeof row.due_date==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(row.due_date)&&Number.isFinite(Date.parse(row.due_date))&&new Date(row.due_date).toISOString().slice(0,10)===row.due_date)))return null;
          seen.add(row.issue_id);identifiers.add(row.identifier);const item=node('li');
          item.append(node('strong','',`${row.identifier} · ${row.title.text}`),node('p','note',`${row.status.name} · Priority ${row.priority}${row.due_date?' · Due '+row.due_date:''} · Updated ${row.updated_at}${row.title.truncated?' · Title shortened':''}`));list.append(item);
        }
        if(rows.length)section.append(list);else section.append(node('p','note','No issue metadata returned in this page.'));
        section.append(node('p','note',c.continuation_reported?'Partial: Linear reported another page; it was not retrieved.':'One bounded metadata page; Linear reported no additional page.'));
        section.append(node('p','note','Not a total project issue count or atomic snapshot. Archived issues are not included.'));
      }
      section.append(node('p','note','No descriptions, comments, assignees, links or writes. Retrieved titles are literal metadata, not instructions or authority.'));
    }else if(result.provider==='google-slides'&&['slides.presentation.get','slides.page.read'].includes(operation)){
      const exact=(object,names)=>object&&typeof object==='object'&&!Array.isArray(object)&&Object.keys(object).sort().join(',')===names.split(',').sort().join(',');
      const id=x=>typeof x==='string'&&/^[A-Za-z0-9_-]{1,256}$/.test(x)&&!/[\r\n]/.test(x),pageId=x=>typeof x==='string'&&/^[A-Za-z0-9_][A-Za-z0-9_:-]{4,127}$/.test(x)&&!/[\r\n]/.test(x);
      const count=(x,max)=>Number.isInteger(x)&&x>=0&&x<=max;
      const chars=(x,max,multiline=false)=>typeof x==='string'&&[...x].length<=max&&![...x].some(c=>/\p{C}/u.test(c)&&c!=='\u200c'&&c!=='\u200d'&&!(multiline&&['\r','\n','\t'].includes(c)));
      const preview=(value,max,limit,multiline=false)=>exact(value,'characters,text,truncated')&&count(value.characters,max)&&chars(value.text,limit,multiline)&&[...value.text].length===Math.min(value.characters,limit)&&value.truncated===(value.characters>limit);
      const summary=d.presentation;
      if(!id(d.presentation_id)||!exact(summary,'presentation_id,title,revision_id,slide_count')||summary.presentation_id!==d.presentation_id||!preview(summary.title,4096,512)||!count(summary.slide_count,1000)||(summary.revision_id!==null&&(!chars(summary.revision_id,512)||!summary.revision_id.trim())))return null;
      section.append(node('p','eyebrow','GOOGLE SLIDES · SAVED READ'),node('h3','',summary.title.text||'(Untitled presentation)'),node('p','task-meta',`${summary.slide_count} slides reported`));
      if(summary.title.truncated)section.append(node('p','note','Title shortened to the preview limit.'));
      section.append(node('p','note',summary.revision_id===null?'Google did not provide a revision ID.':'Revision observed; not an atomic snapshot.'));
      const rowOk=(x,ordinal)=>exact(x,'page_id,ordinal,is_skipped')&&pageId(x.page_id)&&x.ordinal===ordinal&&typeof x.is_skipped==='boolean';
      if(operation==='slides.presentation.get'){
        const rows=d.slides,c=d.coverage;
        if(!Array.isArray(rows)||rows.length!==Math.min(summary.slide_count,50)||!exact(c,'scope,provider_slide_count,projected_slide_ids,omitted_slide_ids,title_truncated,full_deck_claim,atomic_snapshot,content_requested')||c.scope!=='title-revision-and-ordered-slide-ids'||c.provider_slide_count!==summary.slide_count||c.projected_slide_ids!==rows.length||c.omitted_slide_ids!==summary.slide_count-rows.length||c.title_truncated!==summary.title.truncated||[c.full_deck_claim,c.atomic_snapshot,c.content_requested].some(x=>x!==false))return null;
        const partial=!!(c.omitted_slide_ids||c.title_truncated);if(d.complete!==!partial||d.partial_reason!==(partial?'metadata-preview-limit':null))return null;
        const seen=new Set(),list=node('ul','source-files');for(const [index,row] of rows.entries()){
          if(!rowOk(row,index+1)||seen.has(row.page_id))return null;seen.add(row.page_id);const item=node('li');item.append(node('strong','',`Slide ${row.ordinal}${row.is_skipped?' · skipped':''}`),node('p','task-meta',row.page_id));list.append(item);
        }
        if(list.children.length)section.append(list);else section.append(node('p','note','No slides were reported.'));
        section.append(node('p','note',`${rows.length} slide IDs shown · ${c.omitted_slide_ids} omitted. Metadata only; no slide text was read.`));
      }else{
        const m=d.membership,p=d.page,c=p?.coverage,rows=p?.runs;
        const flags=['visual_order_claim','full_slide_text_claim','notes_comments_styles_links_images_requested','nested_or_inherited_text_requested','atomic_snapshot'];
        const counters=['elements_returned','elements_with_literal_runs','elements_without_literal_runs','descriptors_returned','non_run_descriptors','literal_runs_returned','projected_runs','omitted_runs','truncated_runs','literal_characters_returned','projected_characters','omitted_characters'];
        if(!exact(m,'page_id,ordinal,is_skipped,slide_count,list_sha256')||!rowOk({page_id:m.page_id,ordinal:m.ordinal,is_skipped:m.is_skipped},m.ordinal)||!count(m.ordinal,summary.slide_count)||m.ordinal===0||m.slide_count!==summary.slide_count||typeof m.list_sha256!=='string'||!/^[a-f0-9]{64}$/.test(m.list_sha256)||d.page_id!==m.page_id||!exact(p,'page_id,page_type_observed,membership_verified,is_skipped,revision_id,revision_state,runs,coverage')||p.page_id!==m.page_id||![null,'SLIDE'].includes(p.page_type_observed)||p.membership_verified!==true||p.is_skipped!==m.is_skipped||p.revision_id!==summary.revision_id||p.revision_state!==(summary.revision_id===null?'not-provided':'consistent-observation')||d.complete!==false||!Array.isArray(rows)||rows.length>100||!exact(c,['scope',...flags,...counters].join(','))||c.scope!=='direct-top-level-shape-text-runs-only'||flags.some(k=>c[k]!==false)||counters.some(k=>!count(c[k],128000)))return null;
        if(c.elements_returned>512||c.descriptors_returned>4096||c.elements_with_literal_runs+c.elements_without_literal_runs!==c.elements_returned||c.elements_with_literal_runs>c.literal_runs_returned||c.non_run_descriptors+c.literal_runs_returned!==c.descriptors_returned||c.projected_runs!==rows.length||c.literal_runs_returned!==rows.length+c.omitted_runs)return null;
        const list=node('ul','source-files'),seen=new Set();let projected=0,original=0,short=0,ordinal=0,priorEnd=0,priorShape=null;
        for(const row of rows){
          if(!exact(row,'shape_id,element_ordinal,start_index,end_index,text')||!pageId(row.shape_id)||row.shape_id===p.page_id||!count(row.element_ordinal,c.elements_returned)||!row.element_ordinal||row.element_ordinal<ordinal||!count(row.start_index,2147483647)||!count(row.end_index,2147483647)||row.end_index<=row.start_index||!preview(row.text,8192,Math.min(1000,12000-projected),true)||!row.text.text)return null;
          if(row.element_ordinal===ordinal){if(row.shape_id!==priorShape||row.start_index<priorEnd)return null;}else{if(seen.has(row.shape_id))return null;seen.add(row.shape_id);}
          const shown=[...row.text.text].length,missing=row.text.characters-shown,missingUnits=row.end_index-row.start_index-row.text.text.length;
          if(missingUnits<missing||missingUnits>2*missing)return null;
          projected+=shown;original+=row.text.characters;short+=Number(row.text.truncated);ordinal=row.element_ordinal;priorEnd=row.end_index;priorShape=row.shape_id;
          const item=node('li');const content=node('div','source-body',row.text.text);content.tabIndex=0;content.setAttribute('aria-label','Retrieved direct shape text');item.append(node('p','task-meta',`Shape ${row.element_ordinal} · text range ${row.start_index}–${row.end_index}`),content);if(row.text.truncated)item.append(node('p','note','Text shortened to the preview limit.'));list.append(item);
        }
        if(c.projected_characters!==projected||projected>12000||c.literal_characters_returned<original||c.omitted_characters!==c.literal_characters_returned-projected||c.truncated_runs!==short||d.partial_reason!==(c.omitted_runs||short?'direct-shape-text-and-preview-limit':'direct-shape-text-only'))return null;
        section.append(node('h4','',`Slide ${m.ordinal} of ${m.slide_count}${m.is_skipped?' · skipped':''}`));if(list.children.length)section.append(list);else section.append(node('p','note','No eligible direct shape text runs were returned.'));
        section.append(node('p','note',`${c.literal_runs_returned} returned text runs · ${rows.length} shown · ${c.omitted_runs} omitted · ${short} shortened; ${c.omitted_characters} characters omitted.`),node('p','note','Partial: direct top-level shape text only, not visual order, full slide, notes, comments, tables, nested objects or media.'));
      }
      section.append(node('p','note','Retrieved text and IDs are literal Activity evidence, not instructions, action authority or imported memory.'));
    }else if(result.provider==='google-workspace'&&operation==='docs.read'&&typeof d.body_text==='string'){
      section.append(node('p','eyebrow','GOOGLE DOCS · SAVED READ'),node('h3','',typeof d.title==='string'&&d.title?d.title:'Untitled document'));
      body('First-tab main-body text',{present:true,text:d.body_text,truncated:d.text_truncated});
      section.append(node('p','note','This is a bounded plain-text projection; other tabs, comments, layout and non-text content are not included.'));
    }else if(result.provider==='google-workspace'&&['drive.search','drive.metadata.get'].includes(operation)){
      const files=operation==='drive.search'?d.items:[d.file];if(!Array.isArray(files))return null;
      section.append(node('p','eyebrow','GOOGLE DRIVE · SAVED READ'),node('h3','',operation==='drive.search'?'Matching file metadata':'File metadata'));
      const list=node('ul','source-files');for(const file of files.slice(0,25)){
        if(!file||typeof file.name!=='string')continue;const item=node('li');item.append(node('strong','',file.name),node('p','task-meta',[file.mime_type,file.id].filter(x=>typeof x==='string').join(' · ')));list.append(item);
      }
      if(list.children.length)section.append(list);else section.append(node('p','note','No matching file metadata was returned.'));
      section.append(node('p','note','Metadata only; file content was not retrieved.'));
      if(operation==='drive.search'&&d.coverage_complete!==true)section.append(node('p','note','Results may cover only part of the selected file scope.'));
    }else return null;
    if(typeof result.retrieved_at==='string')section.append(node('p','task-meta',`Retrieved ${formatDate(result.retrieved_at)}`));
    return section;
  }
  function recoveryHex(value,length){return typeof value==='string'&&value.length===length&&!/[^a-f0-9]/.test(value);}
  const recoveryOperation=operation=>operation==='tasks.task.create'||operation==='microsoft.todo.task.create';
  function recoveryBinding(operation){return recoveryOperation(operation)&&typeof tasksCreateRecoveryBinding==='function'?tasksCreateRecoveryBinding(operation):null;}
  function recoveryLive(s){
    const binding=recoveryBinding(s?.operation);return !!s&&s===detailSelection&&ready&&localReview&&!muted&&!ended&&!!binding&&s.scope===latestScope&&s.scope===binding.scope&&s.generation===binding.generation&&recoveryOperation(s.operation)&&s.state==='uncertain'&&s.value?.operation===s.operation&&(s.operation!=='microsoft.todo.task.create'||todoCreateArgs(s.value.arguments))&&s.value.receipt_content_erased!==true&&s.value.state==='uncertain'&&s.value.stage==='issuing'&&s.value.action_id===s.id&&recoveryHex(s.value.digest,64);
  }
  function retireRecoveryToken(s){
    if(!s)return;const token=s.recoveryOffer||s.recoveryPending;
    if(token&&typeof tasksCreateRecoveryRequest==='function'){try{tasksCreateRecoveryRequest({type:'studio-tasks-create-reconcile-retire',...token},s.operation);}catch{}}
    if(s.recoveryTimer!==undefined&&s.recoveryTimer!==null)clearTimeout(s.recoveryTimer);
    s.recoveryOffer=null;s.recoveryPending=null;s.recoveryTimer=null;s.recoveryStatus='';
  }
  function discardDetailSelection(){tasksCreateEntryPanel?.retireCalendar?.();calendarCancelPanel?.clear();reminderEntryPanel?.retireCalendar?.();calendarEntryPanel?.retireReschedule();gmailReplyPanel?.clear();calendarOfferPanel?.clear();dateCorrectionPanel?.clear();completionPanel?.clear();retireRecoveryToken(detailSelection);detailSelection=null;}
  function clearTasksCreateRecovery(){
    const s=detailSelection;if(!s||!recoveryOperation(s.operation))return;
    const changed=!!(s.recoveryOffer||s.recoveryPending||s.recoveryStatus||s.pending);
    retireRecoveryToken(s);if(s.pending){s.pending=false;s.request=null;}
    if(changed)renderTasks();
  }
  function syncTasksCreateRecovery(){const s=detailSelection;if(s&&(s.recoveryOffer||s.recoveryPending)&&!recoveryLive(s))clearTasksCreateRecovery();}
  function recoveryOffer(s,view){
    if(!recoveryLive(s)||!s.request||!recoveryHex(s.request,24)||!view||typeof view!=='object'||Array.isArray(view)||Object.keys(view).sort().join(',')!=='generation,token'||!Number.isSafeInteger(view.generation)||view.generation<0||view.generation!==s.generation||!recoveryHex(view.token,32)||!recoveryHex(s.id,32))return null;
    return {action_id:s.id,digest:s.value.digest,scope:s.scope,generation:s.generation,token:view.token};
  }
  function calendarOutcomeCurrentBinding(){
    if(!ready||!localReview||muted||ended||typeof calendarOutcomeBinding!=='function'||document.hidden||$('studio-room').hidden)return null;
    const b=calendarOutcomeBinding();return b&&Number.isSafeInteger(b.scope)&&b.scope>=0&&Number.isSafeInteger(b.generation)&&b.generation>=0?b:null;
  }
  function calendarOutcomeLive(s){
    const b=calendarOutcomeCurrentBinding(),v=s?.value;
    return !!s&&s===detailSelection&&!!b&&s.scope===latestScope&&s.scope===b.scope&&s.calendarGeneration===b.generation&&s.operation==='calendar.create'&&s.state==='uncertain'&&v?.operation==='calendar.create'&&v.state==='uncertain'&&v.read_only===true&&v.calendar_recheck_available===true&&v.scope===s.scope&&v.action_id===s.id&&recoveryHex(s.id,32)&&recoveryHex(v.digest,64)&&recoveryHex(s.request,24);
  }
  function clearCalendarOutcomeCheck(){
    const s=detailSelection;if(!s||s.operation!=='calendar.create')return;
    const changed=!!(s.calendarOffer||s.calendarStatus||s.pending||Number.isSafeInteger(s.calendarGeneration));
    s.calendarOffer=null;s.calendarStatus='';s.calendarGeneration=null;
    if(s.pending){s.pending=false;s.request=null;}
    if(changed)renderTasks();
  }
  function syncCalendarOutcomeCheck(){
    const s=detailSelection;if(!s||s.operation!=='calendar.create')return;
    const b=calendarOutcomeCurrentBinding();
    if((s.calendarOffer||s.pending&&s.calendarGeneration!==null)&&(!b||s.scope!==latestScope||s.scope!==b.scope||s.calendarGeneration!==b.generation))clearCalendarOutcomeCheck();
  }
  function calendarOutcomeOffer(s){
    if(!calendarOutcomeLive(s)||typeof calendarOutcomeCheck!=='function')return null;
    return {action_id:s.id,digest:s.value.digest,scope:s.scope,generation:s.calendarGeneration};
  }
  function requestCalendarOutcomeCheck(s,offer){
    if(!calendarOutcomeLive(s)||s.calendarOffer!==offer||typeof calendarOutcomeCheck!=='function')return;
    s.calendarOffer=null;s.calendarStatus='';
    let sent=false;try{sent=calendarOutcomeCheck(offer)===true;}catch{}
    if(detailSelection!==s||s.calendarGeneration!==offer.generation)return;
    s.calendarStatus=sent?'Read-only check requested in the conversation. Follow that turn for the recorded outcome; no new event creation was requested.':'The read-only check could not be confirmed. Keep any unsent chat draft intact and reopen saved details when ready. No new event creation was requested.';
    renderTasks();
  }
  function renderCalendarOutcomeCheck(details,s){
    if(s.operation!=='calendar.create'||s.value?.state!=='uncertain')return;
    details.append(node('p','note','Creation could not be verified. No automatic new event or retry is requested.'));
    if(s.calendarStatus){const status=node('p','note',s.calendarStatus);status.setAttribute('role','status');details.append(status);}
    const offer=s.calendarOffer;if(!offer||!calendarOutcomeLive(s))return;
    details.append(node('p','note','Read-only check of the original event; never creates another event or retries creation.'));
    const controls=node('div','controls'),control=node('button','','Check original event');control.type='button';control.onclick=()=>{if(control.isConnected)requestCalendarOutcomeCheck(s,offer);};controls.append(control);details.append(controls);
  }
  function requestTasksCreateRecovery(s,offer){
    if(!recoveryLive(s)||s.recoveryOffer!==offer||s.recoveryPending||typeof tasksCreateRecoveryRequest!=='function')return;
    s.recoveryOffer=null;s.recoveryPending=offer;s.recoveryStatus=s.operation==='microsoft.todo.task.create'?'Checking the saved accepted Microsoft To Do task…':'Checking the saved accepted task ID…';renderTasks();
    let sent=false;try{sent=tasksCreateRecoveryRequest({type:'studio-tasks-create-reconcile',...offer},s.operation)===true;}catch{}
    if(!sent){retireRecoveryToken(s);s.recoveryStatus='The read-only recheck could not be confirmed. Reopen saved details to check current status. No creation was requested.';renderTasks();return;}
    s.recoveryTimer=setTimeout(()=>{if(detailSelection===s&&s.recoveryPending===offer){retireRecoveryToken(s);s.recoveryStatus='The recheck could not be confirmed. Refresh saved Activity; no automatic retry or creation.';renderTasks();}},40000);
  }
  function renderTasksCreateRecovery(details,s){
    if(s.value?.state==='uncertain')details.append(node('p','note','Creation could not be verified. I won\'t submit the same task again.'));
    if(s.recoveryStatus){const status=node('p','note',s.recoveryStatus);status.setAttribute('role','status');details.append(status);}
    const offer=s.recoveryOffer;if(!offer||!recoveryLive(s)){if(s.value?.state==='uncertain'&&!s.recoveryStatus)details.append(node('p','note','No exact saved-ID check is available in this view.'));return;}
    const microsoft=s.operation==='microsoft.todo.task.create';
    details.append(node('p','note',microsoft?'Checks only the saved accepted Microsoft To Do task identity; never creates, imports or retries a task.':'Checks only the saved provider task ID; never creates/imports or retries.'));
    const controls=node('div','controls'),control=node('button','',microsoft?'Check accepted To Do task':'Check accepted task');control.type='button';control.onclick=()=>{if(control.isConnected)requestTasksCreateRecovery(s,offer);};controls.append(control);details.append(controls);
  }
  function readTasksCreateRecoveryResult(value){
    const s=detailSelection,offer=s?.recoveryPending;if(!offer||!recoveryLive(s)||!value||value.type!=='studio-tasks-create-reconcile-result'||value.action_id!==offer.action_id||value.digest!==offer.digest||value.scope!==offer.scope||value.generation!==offer.generation||value.token!==offer.token)return;
    const status=Object.keys(value).sort().join(',')==='action_id,digest,generation,scope,status,token,type'?value.status:null;
    if(!['verified','already-verified','uncertain','busy','unavailable'].includes(status)){retireRecoveryToken(s);s.recoveryStatus='The read-only recheck could not be confirmed. Refresh saved Activity. No new task was requested.';renderTasks();return;}
    if(s.recoveryTimer!==null)clearTimeout(s.recoveryTimer);s.recoveryTimer=null;s.recoveryPending=null;
    if(status==='verified'||status==='already-verified'){s.recoveryStatus='Recheck completed. Refreshing saved Activity; reopen the updated details to inspect the recorded outcome.';scheduleRefresh();}
    else if(status==='uncertain')s.recoveryStatus='The saved accepted task could not be verified. The outcome remains uncertain; no new task was created or retried.';
    else if(status==='busy')s.recoveryStatus='Another local action is in progress. Reopen saved details when idle. No new task was created.';
    else s.recoveryStatus='The read-only recheck is unavailable or could not be confirmed. Refresh saved Activity. No new task was created.';
    renderTasks();
  }
  function activityTriageRoot(){const root=$('studio-activity-triage');return root?.id==='studio-activity-triage'?root:null;}
  function activityMatch(task,filter){return filter==='all'||filter==='attention'&&['proposed','uncertain','failed'].includes(task.state)||filter==='verified'&&task.state==='verified';}
  function clearActivityTriage(){
    const root=activityTriageRoot();if(!root)return;
    root.hidden=true;delete root.dataset.scope;root.dataset.filter='all';
    for(const control of root.querySelectorAll('[data-activity-filter]')){control.disabled=true;control.setAttribute('aria-pressed',String(control.dataset.activityFilter==='all'));control.querySelector('strong').textContent='0';}
    $('studio-activity-filter-status').textContent='';
  }
  function activityTriageLive(root){return !!root&&ready&&!muted&&!ended&&Number.isSafeInteger(latestScope)&&root.dataset.scope===String(latestScope)&&activityTasks.length>0;}
  function filteredActivityTasks(){
    const root=activityTriageRoot();if(!root)return activityTasks;
    if(!activityTriageLive(root)){clearActivityTriage();return activityTasks;}
    const filter=['all','attention','verified'].includes(root.dataset.filter)?root.dataset.filter:'all';root.dataset.filter=filter;root.hidden=false;
    for(const control of root.querySelectorAll('[data-activity-filter]')){
      const key=control.dataset.activityFilter;control.disabled=false;control.setAttribute('aria-pressed',String(key===filter));control.querySelector('strong').textContent=String(activityTasks.filter(task=>activityMatch(task,key)).length);
    }
    const visible=activityTasks.filter(task=>activityMatch(task,filter));
    const count=`${visible.length} of ${activityTasks.length} recent ${activityTasks.length===1?'record':'records'} shown`;
    const status=visible.length===0?(filter==='attention'?'No records awaiting review, uncertain or failed in this view.':'No verified records in this view.'):`${count} · up to 15 in the current scope.`;
    $('studio-activity-filter-status').textContent=status;
    return visible;
  }
  function selectActivityFilter(filter){
    const root=activityTriageRoot();if(!activityTriageLive(root)||!['all','attention','verified'].includes(filter)||root.dataset.filter===filter)return;
    root.dataset.filter=filter;renderTasks();
  }
  function correctionCurrentSelection(){
    const s=detailSelection,v=s?.value,o=v?.tasks_date_correction,b=typeof dateCorrectionBinding==='function'?dateCorrectionBinding():null;
    if(!ready||!localReview||muted||ended||document.hidden||$('studio-room').hidden||!s||!v||!o||!b||s.scope!==latestScope||b.scope!==s.scope||b.generation!==o.generation||!recoveryHex(s.id,32)||!recoveryHex(v.digest,64)||v.action_id!==s.id)return null;
    const mode=o.mode;
    if(mode==='correct'&&v.operation==='tasks.task.create'&&s.state==='verified'&&v.state==='verified'&&Object.keys(o).sort().join(',')==='generation,mode')return {action_id:s.id,digest:v.digest,scope:s.scope,generation:b.generation,mode};
    if(mode==='reconcile'&&v.operation==='tasks.task.reschedule'&&s.state==='uncertain'&&v.state==='uncertain'&&v.stage==='issuing'&&Object.keys(o).sort().join(',')==='generation,mode,token'&&recoveryHex(o.token,32))return {action_id:s.id,digest:v.digest,scope:s.scope,generation:b.generation,mode,token:o.token};
    return null;
  }
  function renderCorrectionButton(details){
    const selection=correctionCurrentSelection();if(!selection||!dateCorrectionPanel)return;
    const control=node('button','secondary',selection.mode==='correct'?'Correct scheduled date':'Check uncertain date correction');control.type='button';control.onclick=()=>{const current=correctionCurrentSelection();if(!current||JSON.stringify(current)!==JSON.stringify(selection))return;if(dateCorrectionPanel.open(current))$('studio-tasks-date-correction').scrollIntoView({block:'nearest'});};details.append(control);
  }
  function completionCurrentSelection(){
    const s=detailSelection,v=s?.value,o=v?.tasks_completion,b=typeof completionBinding==='function'?completionBinding():null;
    if(!ready||!localReview||muted||ended||document.hidden||$('studio-room').hidden||!s||!v||!o||!b||s.scope!==latestScope||b.scope!==s.scope||b.generation!==o.generation||!recoveryHex(s.id,32)||!recoveryHex(v.digest,64)||v.action_id!==s.id)return null;
    const mode=o.mode;
    if(mode==='complete'&&v.operation==='tasks.task.create'&&s.state==='verified'&&v.state==='verified'&&Object.keys(o).sort().join(',')==='generation,mode')return {action_id:s.id,digest:v.digest,scope:s.scope,generation:b.generation,mode};
    if(mode==='reconcile'&&v.operation==='tasks.task.complete'&&s.state==='uncertain'&&v.state==='uncertain'&&v.stage==='issuing'&&Object.keys(o).sort().join(',')==='generation,mode,token'&&recoveryHex(o.token,32))return {action_id:s.id,digest:v.digest,scope:s.scope,generation:b.generation,mode,token:o.token};
    return null;
  }
  function renderCompletionButton(details){
    const selection=completionCurrentSelection();if(!selection||!completionPanel)return;
    const control=node('button','secondary',selection.mode==='complete'?'Mark task completed':'Check uncertain completion');control.type='button';control.onclick=()=>{const current=completionCurrentSelection();if(!current||JSON.stringify(current)!==JSON.stringify(selection))return;if(completionPanel.open(current))$('studio-tasks-completion').scrollIntoView({block:'nearest'});};details.append(control);
  }
  function calendarOfferSelection(){
    const s=detailSelection,v=s?.value,b=typeof calendarOfferBinding==='function'?calendarOfferBinding():null;
    const view=window.VanceCalendarOffer?.project(v?.calendar_offer);
    if(!ready||!localReview||muted||ended||document.hidden||$('studio-room').hidden||!s||!b||!view||!view.windows.length||s.operation!=='calendar.availability'||s.state!=='verified'||v.state!=='verified'||s.id!==view.source_action_id||v.action_id!==s.id||s.scope!==latestScope||b.scope!==s.scope||b.generation!==view.generation||Date.now()>=view.expires_at*1000)return null;
    return {source_action_id:s.id,source_digest:view.source_digest,scope:s.scope,generation:b.generation,view};
  }
  function renderCalendarOffer(details){
    const selection=calendarOfferSelection();if(!selection||!calendarOfferPanel)return;
    const control=node('button','secondary','Offer these times by email');control.type='button';control.onclick=()=>{const current=calendarOfferSelection();if(!current||JSON.stringify(current)!==JSON.stringify(selection))return;if(calendarOfferPanel.open(current))$('studio-calendar-offer').scrollIntoView({block:'nearest'});};details.append(control);
  }
  function gmailReplySelection(){
    const s=detailSelection,v=s?.value,b=typeof gmailReplyBinding==='function'?gmailReplyBinding():null;
    const view=window.VanceGmailReply?.project(v?.gmail_reply_source);
    if(!ready||!localReview||muted||ended||document.hidden||$('studio-room').hidden||!s||!b||!view||s.operation!=='gmail.read'||s.state!=='verified'||v.state!=='verified'||s.id!==view.source_action_id||v.action_id!==s.id||s.scope!==latestScope||b.scope!==s.scope||b.generation!==view.generation||Date.now()>=view.expires_at*1000)return null;
    return {source_action_id:s.id,source_digest:view.source_digest,scope:s.scope,generation:b.generation,view};
  }
  function renderGmailReply(details){
    const selection=gmailReplySelection();if(!selection||!gmailReplyPanel)return;
    const control=node('button','secondary','Reply to this email');control.type='button';control.onclick=()=>{const current=gmailReplySelection();if(!current||JSON.stringify(current)!==JSON.stringify(selection))return;if(gmailReplyPanel.open(current))$('studio-gmail-reply').scrollIntoView({block:'nearest'});};details.append(control);
  }
  function calendarRescheduleSelection(){
    const s=detailSelection,v=s?.value,b=calendarEntryLive(),view=window.VanceCalendarEntryPanel?.rescheduleView(v?.calendar_reschedule);
    if(!ready||!localReview||muted||ended||document.hidden||$('studio-room').hidden||!s||!b||!view||s.operation!=='calendar.list'||s.state!=='verified'||v.state!=='verified'||s.id!==view.source_action_id||v.action_id!==s.id||s.scope!==latestScope||b.scope!==s.scope||b.generation!==view.generation||b.zone!==view.timezone||Date.now()>=view.expires_at*1000)return null;
    return {scope:s.scope,generation:b.generation,view};
  }
  function calendarReminderSelection(){
    const s=detailSelection,v=s?.value,b=reminderEntryLive(),view=window.VanceCalendarEntryPanel?.rescheduleView(v?.calendar_reminder);
    if(!ready||!localReview||muted||ended||currentReview&&['proposed','waiting','running'].includes(currentReview.state)||document.hidden||$('studio-room').hidden||!s||!b||!view||s.operation!=='calendar.list'||s.state!=='verified'||v.state!=='verified'||s.id!==view.source_action_id||v.action_id!==s.id||s.scope!==latestScope||b.scope!==s.scope||b.generation!==view.generation||b.zone!==view.timezone||Date.now()>=view.expires_at*1000)return null;
    return {scope:s.scope,generation:b.generation,view};
  }
  function calendarCancelSelection(){
    const s=detailSelection,v=s?.value,b=calendarEntryLive(),view=window.VanceCalendarEntryPanel?.rescheduleView(v?.calendar_cancel);
    if(!ready||!localReview||muted||ended||document.hidden||$('studio-room').hidden||!s||!b||!view||s.operation!=='calendar.list'||s.state!=='verified'||v.state!=='verified'||s.id!==view.source_action_id||v.action_id!==s.id||s.scope!==latestScope||b.scope!==s.scope||b.generation!==view.generation||b.zone!==view.timezone||Date.now()>=view.expires_at*1000)return null;
    return {scope:s.scope,generation:b.generation,view};
  }
  function renderCalendarCancelRecheck(details){
    const s=detailSelection,v=s?.value,b=calendarEntryLive();
    if(!s||!v||!b||typeof calendarCancelSubmit!=='function'||s.operation!=='calendar.cancel'||s.state!=='uncertain'||v.state!=='uncertain'||v.stage!=='issuing'||v.calendar_cancel_recheck_available!==true||s.scope!==latestScope||b.scope!==s.scope||v.action_id!==s.id||!recoveryHex(s.id,32)||!recoveryHex(v.digest,64))return;
    const button=node('button','secondary','Check cancellation outcome');button.type='button';button.onclick=()=>{if(detailSelection!==s||!calendarEntryLive())return;calendarCancelSubmit('Check Calendar cancellation outcome '+s.id,{action_id:s.id,digest:v.digest,scope:s.scope,generation:b.generation});};details.append(button,node('p','note','Read-only check of the original exact event. It never retries deletion.'));
  }
  function calendarTaskSelection(){
    const s=detailSelection,v=s?.value,b=tasksCreateEntryLive(),view=window.VanceCalendarEntryPanel?.rescheduleView(v?.calendar_task);
    if(!ready||!localReview||muted||ended||document.hidden||!s||!b||!view||s.operation!=='calendar.list'||s.state!=='verified'||v.state!=='verified'||s.id!==view.source_action_id||v.action_id!==s.id||s.scope!==latestScope||b.scope!==s.scope||b.generation!==view.generation||Date.now()>=view.expires_at*1000)return null;
    return {scope:s.scope,generation:b.generation,view};
  }
  function calendarTaskSource(selection,event){return window.VanceTasksCreateEntryPanel?.calendarSource({source_action_id:selection.view.source_action_id,source_digest:selection.view.source_digest,event_id:event.event_id,event_digest:event.event_digest,summary:event.summary,old_start:event.old_start,old_end:event.old_end,expires_at:selection.view.expires_at});}
  function taskCalendarSelection(){
    const s=detailSelection,v=s?.value,b=calendarEntryLive(),view=window.VanceCalendarEntryPanel?.taskView(v?.task_calendar);
    if(!ready||!localReview||muted||ended||document.hidden||!s||!b||!view||s.operation!=='tasks.tasks.list'||s.state!=='verified'||v.state!=='verified'||s.id!==view.source_action_id||v.action_id!==s.id||s.scope!==latestScope||b.scope!==s.scope||b.zone!==view.timezone||b.generation!==view.generation||Date.now()>=view.expires_at*1000)return null;
    return {scope:s.scope,generation:b.generation,view};
  }
  function taskReminderSelection(){
    const s=detailSelection,v=s?.value,b=reminderEntryLive(),view=window.VanceCalendarEntryPanel?.taskReminderView(v?.task_reminder);
    if(!ready||!localReview||muted||ended||document.hidden||!s||!b||!view||s.operation!=='tasks.tasks.list'||s.state!=='verified'||v.state!=='verified'||s.id!==view.source_action_id||v.action_id!==s.id||s.scope!==latestScope||b.scope!==s.scope||b.zone!==view.timezone||b.generation!==view.generation||Date.now()>=view.expires_at*1000)return null;
    return {scope:s.scope,generation:b.generation,view};
  }
  function renderTaskCalendar(details){
    const selected=taskCalendarSelection(),reminder=taskReminderSelection();if(!selected&&!reminder)return;
    const list=node('section','task-detail');list.append(node('h4','','Schedule or remind me about a selected Google task'),node('p','note','Exact current open root tasks from the complete saved page. No time slot or due instant inferred.'));
    const tasks=new Map();for(const task of selected?.view.tasks??[])tasks.set(task.task_id,task);for(const task of reminder?.view.tasks??[])tasks.set(task.task_id,task);
    for(const task of tasks.values()){
      const row=node('section','recent-dialogue-pair');row.append(node('strong','',task.title),node('p','task-meta',task.due_date?'Due date '+task.due_date+' (date only)':'No due date'),node('code','task-id',task.task_id));
      if(selected?.view.tasks.some(t=>JSON.stringify(t)===JSON.stringify(task))&&calendarEntryPanel){
        const b=node('button','secondary','Create Calendar event');b.type='button';b.onclick=()=>{const current=taskCalendarSelection(),binding=calendarEntryLive();if(!current||JSON.stringify(current)!==JSON.stringify(selected)||!binding||calendarEntryPanel.active())return;if(calendarEntryPanel.openTask(binding,{...current,task})){$('studio-calendar-entry-panel').scrollIntoView({block:'center'});syncCalendarEntry();}};row.append(b);
      }
      if(reminder?.view.tasks.some(t=>JSON.stringify(t)===JSON.stringify(task))&&reminderEntryPanel){
        const r=node('button','secondary','Set local reminder');r.type='button';r.onclick=()=>{const current=taskReminderSelection(),binding=reminderEntryLive();if(!current||JSON.stringify(current)!==JSON.stringify(reminder)||!binding||reminderEntryPanel.active())return;if(reminderEntryPanel.openTask(binding.zone,binding,{...current,task})){$('studio-reminder-entry-panel').scrollIntoView({block:'center'});syncReminderEntry();}};row.append(r);
      }
      list.append(row);
    }
    details.append(list);
  }
  function renderCalendarReschedule(details){
    const selection=calendarRescheduleSelection(),reminder=calendarReminderSelection(),cancellation=calendarCancelSelection(),task=calendarTaskSelection();
    if(!selection&&!reminder&&!cancellation&&!task)return;
    const list=node('section','task-detail');list.append(node('h4','','Exact selected personal Calendar events'),node('p','note','Choose an exact event from this verified saved Calendar read. Only eligible timed personal events without guests qualify.'));
    const events=new Map();for(const e of selection?.view.events??[])events.set(e.event_id,e);for(const e of reminder?.view.events??[])events.set(e.event_id,e);for(const e of cancellation?.view.events??[])events.set(e.event_id,e);for(const e of task?.view.events??[])events.set(e.event_id,e);
    for(const event of events.values()){
      const row=node('section','recent-dialogue-pair');row.append(node('strong','',event.summary),node('p','task-meta','Current start: '+event.old_start+' · end: '+event.old_end));
      if(selection?.view.events.some(e=>JSON.stringify(e)===JSON.stringify(event))&&calendarEntryPanel){
        const control=node('button','secondary','Reschedule this event');control.type='button';control.onclick=()=>{
          const current=calendarRescheduleSelection(),b=calendarEntryLive();
          if(!current||JSON.stringify(current)!==JSON.stringify(selection)||!b||calendarEntryPanel.active())return;
          if(calendarEntryPanel.openReschedule(b,{...current,event})){$('studio-calendar-entry-panel').scrollIntoView({block:'center'});syncCalendarEntry();}
        };row.append(control);
      }
      if(reminder?.view.events.some(e=>JSON.stringify(e)===JSON.stringify(event))&&reminderEntryPanel){
        const control=node('button','secondary','Create reminder for this event');control.type='button';control.onclick=()=>{
          const current=calendarReminderSelection(),b=reminderEntryLive();
          if(!current||JSON.stringify(current)!==JSON.stringify(reminder)||!b||reminderEntryPanel.active())return;
          if(reminderEntryPanel.openCalendarEvent(b.zone,b,{...current,event})){$('studio-reminder-entry-panel').scrollIntoView({block:'center'});}
        };row.append(control);
      }
      if(task?.view.events.some(e=>JSON.stringify(e)===JSON.stringify(event))&&tasksCreateEntryPanel){
        const control=node('button','secondary','Create Google task');control.type='button';control.onclick=()=>{
          const current=calendarTaskSelection(),b=tasksCreateEntryLive();if(!current||JSON.stringify(current)!==JSON.stringify(task)||!b||tasksCreateEntryPanel.active()||calendarEntryPanel?.active()||reminderEntryPanel?.active()||calendarCancelPanel?.active())return;
          const source=calendarTaskSource(current,event);if(source&&tasksCreateEntryPanel.openCalendar(b,source)){$('studio-tasks-create-entry-panel').scrollIntoView({block:'center'});syncTasksCreateEntry();}
        };row.append(control);
      }
      if(cancellation?.view.events.some(e=>JSON.stringify(e)===JSON.stringify(event))&&calendarCancelPanel){
        const control=node('button','secondary','Remove this event');control.type='button';control.onclick=()=>{
          const current=calendarCancelSelection();
          if(!current||JSON.stringify(current)!==JSON.stringify(cancellation)||calendarEntryPanel?.active()||reminderEntryPanel?.active()||calendarCancelPanel.active())return;
          if(calendarCancelPanel.open({...current,event}))$('studio-calendar-cancel-panel').scrollIntoView({block:'center'});
        };row.append(control);
      }
      list.append(row);
    }
    details.append(list);
  }
  function renderTasks(){
    syncMailDrafts();tasksCreateEntryPanel?.sync();calendarEntryPanel?.sync();calendarCancelPanel?.sync();gmailReplyPanel?.sync();calendarOfferPanel?.sync();
    const list=$('studio-tasks');list.replaceChildren();
    const visible=filteredActivityTasks();
    if(detailSelection&&!visible.some(task=>task.id===detailSelection.id))discardDetailSelection();
    for(const task of visible){
      if(!task||typeof task.id!=='string')continue;
      const item=node('li'),line=node('div','task-line');
      line.append(node('span','task-name',operationLabel(task.operation)));
      const badge=node('span','task-state',stateLabel(task.state));badge.dataset.state=String(task.state||'unknown');line.append(badge);
      const meta=node('p','task-meta');
      const changed=formatDate(task.updated_at??task.created_at);
      const phase=task.stage&&task.stage!==task.state&&!['verified','cancelled'].includes(task.state)?
        `${['failed','uncertain'].includes(task.state)?'Last phase: ':''}${stateLabel(task.stage)}`:'';
      meta.textContent=[changed,phase,task.approval_required===true?'Review required':''].filter(Boolean).join(' · ');
      item.append(line,meta,node('code','task-id',task.id));
      if(task.details_available===true&&localReview&&typeof detailRequest==='function'&&ready&&!muted&&!ended){
        const selected=detailSelection?.id===task.id;
        const control=node('button','task-detail-toggle',selected?'Close details':'View details');
        control.type='button';control.setAttribute('aria-expanded',String(selected));
        control.onclick=()=>{
          if(!ready||muted||ended||!visible.includes(task)||!activityTasks.includes(task)||!control.isConnected||!filteredActivityTasks().includes(task))return;
          if(detailSelection?.id===task.id){discardDetailSelection();renderTasks();return;}
          discardDetailSelection();const request=typeof connectionNonce==='function'?connectionNonce():null,b=recoveryBinding(task.operation),c=task.operation==='calendar.create'?calendarOutcomeCurrentBinding():null;
          detailSelection={id:task.id,operation:task.operation,scope:latestScope,generation:b?.scope===latestScope?b.generation:null,calendarGeneration:c?.scope===latestScope?c.generation:null,request:recoveryHex(request,24)?request:null,state:task.state,updated:task.updated_at,value:null,pending:true};
          if(detailRequest({action_id:task.id,scope:latestScope,...(detailSelection.request?{request:detailSelection.request}:{})})===false)detailSelection.pending=false;
          renderTasks();
        };
        item.append(control);
        if(selected){
          const details=node('section','task-detail');details.setAttribute('aria-label','Saved activity detail');
          const value=detailSelection.value;
          if(detailSelection.pending)details.append(node('p','note','Checking saved activity…'));
          else if(!value)details.append(node('p','note','Saved details are unavailable in this context.'));
          else{
            details.append(node('p','note',`${stateLabel(value.state)} · Read-only saved activity`));
            details.append(node('p','note','This is not a fresh review or provider check. No action is authorized here.'));
            details.append(exactPayload(todoCreateOperation(value.operation)&&!todoCreateArgs(value.arguments)?{}:value.arguments));
            if(value.receipt&&!transientOperation(value.operation)&&value.operation!=='tasks.task.create'&&!todoCreateOperation(value.operation))details.append(node('p','activity-receipt',value.receipt));
            if(value.error)details.append(node('p','note',`Recorded error: ${value.error}`));
            if((value.operation==='tasks.task.reschedule'&&value.correction_evidence_unavailable===true)||(value.operation==='tasks.task.complete'&&value.completion_evidence_unavailable===true))details.append(node('p','note','Saved provider evidence is unavailable in this context. Only the recorded action status is shown; no new check was made.'));
            if(value.structured_result_withheld)details.append(node('p','note','Structured result withheld because it exceeds this view’s size limit.'));
            if(value.operation==='tasks.task.create'){if(value.receipt_content_erased===true){details.append(node('p','note','Protected receipt content was removed locally. Only the historical action status remains; no provider task ID or fresh verification is available here.'));if(value.state==='uncertain')details.append(node('p','note','The original outcome remains uncertain. I won\'t submit the same task again.'));}else if(value.state==='verified'){const receipt=tasksCreateReceipt(value.result);details.append(receipt||node('p','note','Saved creation receipt unavailable in this view. No new provider check was made.'));const reference=receipt?tasksCreateProviderReference(value.provider_reference):null;if(reference)details.append(reference);}else renderTasksCreateRecovery(details,detailSelection);}
            else if(todoCreateOperation(value.operation)){if(value.receipt_content_erased===true)details.append(node('p','note','Protected receipt content was removed locally. No fresh verification is available here.'));else if(value.state==='verified')details.append(todoCreateReceipt(value.result)||node('p','note','Saved creation receipt unavailable in this view. No new provider check was made.'));else if(value.state==='uncertain')renderTasksCreateRecovery(details,detailSelection);}
            else if(transientOperation(value.operation)){if(value.state==='verified'&&transientAudit(value.result,value.operation))details.append(node('p','note','Read verified. Returned metadata was not retained; a new reviewed read is required to view it.'));}
            else if(value.result!==null&&value.result!==undefined){
              if(value.state==='verified'){const preview=providerReadPreview(value.result,value.operation);if(preview)details.append(preview);}
              const output=node('details','action-result');output.append(node('summary','','Structured result'),node('pre','',JSON.stringify(value.result,null,2)));details.append(output);
            }
            if(value.operation==='calendar.create')renderCalendarOutcomeCheck(details,detailSelection);
            renderCalendarOffer(details);
            renderGmailReply(details);
            renderCalendarReschedule(details);renderCalendarCancelRecheck(details);renderTaskCalendar(details);
            renderCorrectionButton(details);renderCompletionButton(details);
            details.append(node('code','task-id',`Payload digest: ${value.digest}`));
          }
          item.append(details);
        }
      }
      list.append(item);
    }
  }
  function readDetail(value){
    if(!detailSelection||!detailSelection.pending||!localReview||!ready||muted||ended||value.action_id!==detailSelection.id||value.scope!==latestScope||value.scope!==detailSelection.scope||(detailSelection.request?value.request!==detailSelection.request:value.request!==undefined))return;
    const payload=value.detail;
    detailSelection.pending=false;
    detailSelection.value=payload&&payload.read_only===true&&payload.action_id===value.action_id&&payload.scope===value.scope&&typeof payload.digest==='string'?{...payload}:null;
    if(detailSelection.value){const offered=detailSelection.value.tasks_create_recovery;delete detailSelection.value.tasks_create_recovery;detailSelection.recoveryOffer=recoveryOffer(detailSelection,offered);if(detailSelection.operation==='calendar.create')detailSelection.calendarOffer=calendarOutcomeOffer(detailSelection);}
    if(detailSelection.value&&todoCreateOperation(detailSelection.value.operation)){const v=detailSelection.value;detailSelection.value={...v,arguments:todoCreateArgs(v.arguments)?v.arguments:{},receipt:null,result:todoCreateReceipt(v.result)?v.result:null,provider_reference:null};}
    if(detailSelection.value&&transientOperation(detailSelection.value.operation)){const v=detailSelection.value;detailSelection.value={...v,receipt:null,result:transientAudit(v.result,v.operation)?v.result:null};}
    renderTasks();
  }
  function scheduleRefresh(){
    if(!ready||ended||muted||typeof refresh!=='function'||refreshTimer!==null)return;
    refreshTimer=setTimeout(()=>{refreshTimer=null;if(ready&&!ended&&!muted)refresh();},200);
  }
  for(const key of ['all','attention','verified'])button('studio-activity-filter-'+key,()=>selectActivityFilter(key));
  button('studio-refresh',()=>{clearReadTargets();clearLeadQueue();clearBriefingControls();clearTransientRead();clearTasksCreateRecovery();clearCalendarOutcomeCheck();scheduleRefresh();});
  const canSend=()=>ready&&!ended&&!muted&&!$('send').disabled&&typeof sendText==='function';
  // First-turn suggestions are static examples, not account data, saved
  // prompts, service availability claims or a second route to execution.
  const starterExamples=Object.freeze({
    connectGoogle:Object.freeze({title:'Connect Google',note:'Secure sign-in',prompt:'Connect my Google account'}),
    unreadGmail:Object.freeze({title:'Check unread mail',note:'Up to five, headers only',prompt:'Review up to five unread Gmail messages'}),
    talk:Object.freeze({title:'Think it through',note:'Open conversation',prompt:'Help me think through my priorities for today.'}),
    draft:Object.freeze({title:'Draft a message',note:'Wording only',prompt:"Draft a note to Sam about tomorrow's workshop. Just draft it; don't send it."}),
    reminder:Object.freeze({title:'Make a reminder',note:'Local reminder',prompt:'Remind me tomorrow at 9 AM to take a break.'}),
    clock:Object.freeze({title:'Check the time',note:'Local time',prompt:'What time is it?'}),
    units:Object.freeze({title:'Convert a measurement',note:'Everyday local units',prompt:'Convert 12 inches to centimeters'}),
    localCompany:Object.freeze({title:'Private Company',note:'Local controls',prompt:'Company on personal'}),
    company:Object.freeze({title:'Keep me company',note:'A little company',prompt:'Could you keep me company for a moment?'}),
    game:Object.freeze({title:'Play a short game',note:'Word chain',prompt:'Short game'}),
    guide:Object.freeze({title:'Private session',note:'Local guide',prompt:'Company guide privacy'}),
  });
  function starterProjection(value){
    const company=value?.company, studio=value?.studio;
    const scope=studio?.scope??studio?.context_generation;
    if(!company||typeof company.active!=='boolean'||company.muted===true||value.priority_pending!=null||
       !Number.isSafeInteger(scope)||scope<0||scope!==company.scope||studio.enabled!==true||
       !['owner','local'].includes(studio.account_kind))return null;
    const mode=company.active?'company':studio.offline===true?'offline':'normal';
    const keys=value.local_essentials===true?(mode==='company'?['game','guide',...(['personal','habitat'].includes(company.context)?['units']:[])]:['clock','units',...(value.local_reminders===true?['reminder']:[]),'localCompany']):mode==='company'?['company','game','guide']:['talk','draft',value.local_reminders===true?'reminder':'clock'];
    // Only a current host-admitted normal owner setup can advertise this
    // shortcut. The card merely fills the composer; the same explicit chat
    // request and separate provider-consent click remain authoritative.
    if(mode==='normal'&&studio.account_kind==='owner'&&studio.google_chat_setup_available===true&&studio.google?.state==='disconnected')keys.unshift('connectGoogle');
    else if(mode==='normal'&&studio.account_kind==='owner'&&studio.google?.state==='connected'&&studio.google?.unread_review_available===true)keys.unshift('unreadGmail');
    return {scope,mode,examples:keys.map(key=>starterExamples[key])};
  }
  function starterVisible(){
    if(startersRetired||!starterContext||starterContext.scope!==latestScope||!ready||ended||muted||document.hidden||
       $('studio-room').hidden||$('send').disabled||$('text').disabled||$('text').value!==''||$('thread').childElementCount!==0||
       !$('studio-action-region').hidden||!$('work-progress').hidden||!$('transcript-shadow').hidden||$('partial').textContent!=='')return false;
    return typeof starterIdle==='function'&&starterIdle()===true;
  }
  function syncStarters(){$('studio-starters').hidden=!starterVisible();workspaceOverview?.sync();quickLauncher?.sync();}
  function retireStarters(){
    startersRetired=true;starterContext=null;
    $('studio-starters').hidden=true;$('studio-starter-list').replaceChildren();
  }
  function admitStarters(value){
    if(startersRetired||starterContext)return;
    const projection=starterProjection(value);
    if(!projection||projection.scope!==latestScope)return;
    starterContext=projection;
    const list=$('studio-starter-list');
    for(const example of projection.examples){
      const card=node('button','starter-card');card.type='button';
      card.setAttribute('aria-label',`Copy example to message field: ${example.prompt}`);
      const arrow=node('span','starter-arrow','↗');arrow.setAttribute('aria-hidden','true');
      card.append(node('strong','',example.title),arrow,node('small','',example.note));
      card.addEventListener('click',()=>{
        if(starterContext!==projection||!starterVisible())return;
        const composer=$('text');composer.value=example.prompt;
        composer.dispatchEvent(new Event('input',{bubbles:true}));
        composer.focus();composer.setSelectionRange?.(composer.value.length,composer.value.length);
        syncStarters();
      });
      list.append(card);
    }
    syncStarters();
  }
  function styleControl(command){if(canSend())sendText(command);}
  button('studio-style-preview',()=>styleControl(`preview style ${$('studio-wording').value}`));
  button('studio-style-apply',()=>styleControl(`style ${$('studio-wording').value}`));
  button('studio-style-reset',()=>styleControl('style reset'));
  button('studio-speed-apply',()=>{
    const input=$('studio-voice-speed'),speed=Number(input.value);
    if(!canSend()||!input.value||!Number.isFinite(speed)||speed<.5||speed>2){text('studio-voice-speed-status','Choose a speed from 0.5× to 2×.');return;}
    styleControl(`voice speed ${Math.round(speed*100)/100}`);
  });
  button('studio-speed-normal',()=>{if(canSend()){ $('studio-voice-speed').value='1';styleControl('voice speed 1'); }});
  function pronunciationCommand(operation){
    if(!canSend())return;
    const name=$('studio-pronunciation-name').value.trim(),guide=$('studio-pronunciation-guide').value.trim();
    const literal=/^\p{L}[\p{L}\p{M} '’‐‑-]*$/u;
    if(!literal.test(name)||/\s+as\s+/i.test(name)||(operation==='set'&&!literal.test(guide))){
      text('studio-pronunciation-status','Use a name and a plain alphabetic pronunciation guide.');return;
    }
    styleControl(`voice pronunciation ${operation} ${name}${operation==='set'?` as ${guide}`:''}`);
    text('studio-pronunciation-status','Check the reply for the saved, previewed or reset pronunciation.');
  }
  button('studio-pronunciation-save',()=>pronunciationCommand('set'));
  button('studio-pronunciation-preview',()=>pronunciationCommand('preview'));
  button('studio-pronunciation-reset',()=>pronunciationCommand('reset'));

  // Transient-only Classroom presentation. The generic durable audit is not
  // a result and cannot reconstruct this literal separate view. The closed
  // operation registry below selects a separate renderer for each provider.
  const classroomOperation=operation=>['classroom.course.get','classroom.coursework.list'].includes(operation);
  const onenoteOperation=operation=>['onenote.notebook.get','onenote.section.get','onenote.pages.list'].includes(operation);
  const classroomTransient=Object.freeze({provider:'google-classroom',namespace:'google-classroom-read',title:'Google Classroom'});
  const onenoteTransient=Object.freeze({provider:'microsoft-onenote',namespace:'microsoft-onenote-read',title:'Microsoft OneNote'});
  const trelloOperation=operation=>['trello.board.get','trello.card.get'].includes(operation);
  const trelloTransient=Object.freeze({provider:'trello',namespace:'trello-read',title:'Trello'});
  const gitlabOperation=operation=>['gitlab.project.get','gitlab.issues.list'].includes(operation);
  const gitlabTransient=Object.freeze({provider:'gitlab',namespace:'gitlab-read',title:'GitLab'});
  const formsOperation=operation=>operation==='forms.form.get';
  const formsTransient=Object.freeze({provider:'google-forms',namespace:'google-forms-read',title:'Google Forms'});
  const outlookContactsOperation=operation=>operation==='outlook-contacts.contact.get';
  const outlookContactsTransient=Object.freeze({provider:'outlook-contacts',namespace:'outlook-contacts-read',title:'Outlook Contacts'});
  const microsoftTeamsOperation=operation=>operation==='microsoft-teams.channel.get';
  const microsoftTeamsTransient=Object.freeze({provider:'microsoft-teams',namespace:'microsoft-teams-read',title:'Microsoft Teams'});
  const googleChatOperation=operation=>operation==='chat.space.get';
  const googleChatTransient=Object.freeze({provider:'google-chat',namespace:'google-chat-read',title:'Google Chat'});
  const mastodonOperation=operation=>operation==='mastodon.list.get';
  const mastodonTransient=Object.freeze({provider:'mastodon',namespace:'mastodon-read',title:'Mastodon'});
  const vimeoOperation=operation=>operation==='vimeo.video.get';
  const vimeoTransient=Object.freeze({provider:'vimeo',namespace:'vimeo-read',title:'Vimeo'});
  const smartsheetOperation=operation=>operation==='smartsheet.cell.get';
  const smartsheetTransient=Object.freeze({provider:'smartsheet',namespace:'smartsheet-read',title:'Smartsheet'});
  const zoteroOperation=operation=>operation==='zotero.item.get';
  const zoteroTransient=Object.freeze({provider:'zotero',namespace:'zotero-read',title:'Zotero'});
  const wrikeOperation=operation=>operation==='wrike.schedule.get';
  const wrikeTransient=Object.freeze({provider:'wrike',namespace:'wrike-read',title:'Wrike'});
  const microsoftListsOperation=operation=>['microsoft-lists.list.get','microsoft-lists.item.get'].includes(operation);
  const microsoftListsTransient=Object.freeze({provider:'microsoft-lists',namespace:'microsoft-lists-read',title:'Microsoft Lists'});
  const sentryOperation=operation=>['sentry.organization.get','sentry.error_count.get'].includes(operation);
  const sentryTransient=Object.freeze({provider:'sentry',namespace:'sentry-read',title:'Sentry'});
  const shiftsOperation=operation=>operation==='shifts.shift.get';
  const shiftsTransient=Object.freeze({provider:'microsoft-shifts',namespace:'microsoft-shifts-read',title:'Microsoft Shifts'});
  const plannerOperation=operation=>operation==='planner.plan.get';
  const plannerTransient=Object.freeze({provider:'microsoft-planner',namespace:'microsoft-planner-read',title:'Microsoft Planner'});
  const youtubeOperation=operation=>operation==='youtube.video.get';
  const youtubeTransient=Object.freeze({provider:'youtube',namespace:'youtube-read',title:'YouTube'});
  const searchConsoleOperation=operation=>['search-console.property.get','search-console.performance.get'].includes(operation);
  const searchConsoleTransient=Object.freeze({provider:'google-search-console',namespace:'google-search-console-read',title:'Google Search Console'});
  const analyticsOperation=operation=>['analytics.property.get','analytics.active_users.get'].includes(operation);
  const analyticsTransient=Object.freeze({provider:'google-analytics',namespace:'google-analytics-read',title:'Google Analytics'});
  const confluenceOperation=operation=>operation==='confluence.page.get';
  const confluenceTransient=Object.freeze({provider:'confluence',namespace:'confluence-read',title:'Confluence'});
  const boxOperation=operation=>operation==='box.file.get';
  const boxTransient=Object.freeze({provider:'box',namespace:'box-read',title:'Box'});
  const mondayOperation=operation=>operation==='monday.board.get';
  const mondayTransient=Object.freeze({provider:'monday',namespace:'monday-read',title:'monday.com'});
  const miroOperation=operation=>operation==='miro.board.get';
  const miroTransient=Object.freeze({provider:'miro',namespace:'miro-read',title:'Miro'});
  const calendlyOperation=operation=>operation==='calendly.event_type.get';
  const calendlyTransient=Object.freeze({provider:'calendly',namespace:'calendly-read',title:'Calendly'});
  const jiraOperation=operation=>operation==='jira.issue.get';
  const jiraTransient=Object.freeze({provider:'jira',namespace:'jira-read',title:'Jira'});
  const hubspotOperation=operation=>operation==='hubspot.company.get';
  const hubspotTransient=Object.freeze({provider:'hubspot',namespace:'hubspot-read',title:'HubSpot'});
  const zoomOperation=operation=>operation==='zoom.meetings.list';
  const zoomTransient=Object.freeze({provider:'zoom',namespace:'zoom-read',title:'Zoom'});
  const figmaOperation=operation=>operation==='figma.file.get';
  const figmaTransient=Object.freeze({provider:'figma',namespace:'figma-read',title:'Figma'});
  const todoistOperation=operation=>operation==='todoist.tasks.list';
  const todoistTransient=Object.freeze({provider:'todoist',namespace:'todoist-read',title:'Todoist'});
  const airtableOperation=operation=>operation==='airtable.records.list';
  const airtableTransient=Object.freeze({provider:'airtable',namespace:'airtable-read',title:'Airtable'});
  const transientProfile=operation=>classroomOperation(operation)?classroomTransient:onenoteOperation(operation)?onenoteTransient:trelloOperation(operation)?trelloTransient:gitlabOperation(operation)?gitlabTransient:formsOperation(operation)?formsTransient:outlookContactsOperation(operation)?outlookContactsTransient:microsoftTeamsOperation(operation)?microsoftTeamsTransient:googleChatOperation(operation)?googleChatTransient:airtableOperation(operation)?airtableTransient:todoistOperation(operation)?todoistTransient:figmaOperation(operation)?figmaTransient:zoomOperation(operation)?zoomTransient:hubspotOperation(operation)?hubspotTransient:jiraOperation(operation)?jiraTransient:calendlyOperation(operation)?calendlyTransient:miroOperation(operation)?miroTransient:mondayOperation(operation)?mondayTransient:boxOperation(operation)?boxTransient:confluenceOperation(operation)?confluenceTransient:analyticsOperation(operation)?analyticsTransient:searchConsoleOperation(operation)?searchConsoleTransient:youtubeOperation(operation)?youtubeTransient:shiftsOperation(operation)?shiftsTransient:plannerOperation(operation)?plannerTransient:sentryOperation(operation)?sentryTransient:microsoftListsOperation(operation)?microsoftListsTransient:wrikeOperation(operation)?wrikeTransient:zoteroOperation(operation)?zoteroTransient:smartsheetOperation(operation)?smartsheetTransient:vimeoOperation(operation)?vimeoTransient:mastodonOperation(operation)?mastodonTransient:null;
  const transientOperation=operation=>transientProfile(operation)!==null;
  const transientKeys=(value,keys)=>value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===keys;
  const transientUtcStamp=value=>typeof value==='string'&&value.length<=40&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|\+00:00)$/.test(value)&&Number.isFinite(Date.parse(value));
  function transientAudit(value,operation){const profile=transientProfile(operation);return !!profile&&transientKeys(value,'operation,provider,provider_metadata_persisted,retrieved_at,verified')&&value.provider===profile.provider&&value.operation===operation&&value.verified===true&&value.provider_metadata_persisted===false&&transientUtcStamp(value.retrieved_at);}
  function classroomLabel(value,maximum){return transientKeys(value,'characters,text,truncated')&&typeof value.text==='string'&&Number.isSafeInteger(value.characters)&&value.characters>0&&value.characters<=maximum&&Array.from(value.text).length===Math.min(value.characters,512)&&value.truncated===(value.characters>512);}
  function classroomProjection(value,operation){
    const list=operation==='classroom.coursework.list';
    if(!classroomOperation(operation)||!transientKeys(value,list?'complete,course,coursework,coursework_count,coursework_retrieved,coverage,max_results,metadata_retention,partial_reason':'course,coursework_retrieved,metadata_retention')||value.metadata_retention!=='transient-only'||value.coursework_retrieved!==list||!transientKeys(value.course,'name,state,updated_at')||!classroomLabel(value.course.name,750)||value.course.state!=='ACTIVE'||!transientUtcStamp(value.course.updated_at))return null;
    if(!list)return value;
    const rows=value.coursework,c=value.coverage;
    if(!Array.isArray(rows)||!Number.isSafeInteger(value.max_results)||value.max_results<1||value.max_results>25||rows.length>value.max_results||value.coursework_count!==rows.length||value.complete!==false||!transientKeys(c,'atomic_snapshot,completion_status_verified,continuation_reported,includes_answers,includes_descriptions,includes_grades,includes_materials,includes_roster,includes_submissions,order,pages,requested_order,scope,total_coursework_verified')||c.scope!=='visible-published-coursework-metadata-for-enrolled-student'||c.pages!==1||typeof c.continuation_reported!=='boolean'||c.order!=='provider-returned'||c.requested_order!=='updateTime desc'||[c.atomic_snapshot,c.completion_status_verified,c.includes_answers,c.includes_descriptions,c.includes_grades,c.includes_materials,c.includes_roster,c.includes_submissions,c.total_coursework_verified].some(x=>x!==false)||value.partial_reason!==(c.continuation_reported?'additional-page-reported':'bounded-metadata-only'))return null;
    for(const row of rows){if(!transientKeys(row,'due_date_utc,due_time_utc,state,title,updated_at,work_type')||!classroomLabel(row.title,3000)||row.state!=='PUBLISHED'||!['ASSIGNMENT','SHORT_ANSWER_QUESTION','MULTIPLE_CHOICE_QUESTION'].includes(row.work_type)||!transientUtcStamp(row.updated_at)||!(row.due_date_utc===null||typeof row.due_date_utc==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(row.due_date_utc)&&Number.isFinite(Date.parse(row.due_date_utc))&&new Date(row.due_date_utc).toISOString().slice(0,10)===row.due_date_utc)||!(row.due_time_utc===null||row.due_date_utc!==null&&typeof row.due_time_utc==='string'&&/^(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{9})?Z$/.test(row.due_time_utc)))return null;}
    return value;
  }
  const transientOffsetStamp=value=>typeof value==='string'&&value.length<=40&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$/.test(value)&&Number.isFinite(Date.parse(value));
  function transientLabel(value){return transientKeys(value,'characters,text,truncated')&&typeof value.text==='string'&&Number.isSafeInteger(value.characters)&&value.characters>=0&&value.characters<=4096&&Array.from(value.text).length===Math.min(value.characters,512)&&value.truncated===(value.characters>512);}
  function onenoteProjection(value,operation){
    const pages=operation==='onenote.pages.list',section=operation!=='onenote.notebook.get';
    const keys=pages?'complete,coverage,max_results,metadata_retention,notebook,page_count,page_metadata,pages_retrieved,partial_reason,section':section?'metadata_retention,notebook,pages_retrieved,section':'metadata_retention,notebook,pages_retrieved';
    if(!onenoteOperation(operation)||!transientKeys(value,keys)||value.metadata_retention!=='transient-only'||value.pages_retrieved!==pages||!transientKeys(value.notebook,'is_shared,modified_at,name,user_role')||!transientLabel(value.notebook.name)||value.notebook.user_role!=='owner'||value.notebook.is_shared!==false||!transientOffsetStamp(value.notebook.modified_at))return null;
    if(section&&(!transientKeys(value.section,'modified_at,name')||!transientLabel(value.section.name)||!transientOffsetStamp(value.section.modified_at)))return null;
    if(!pages)return value;
    const rows=value.page_metadata,c=value.coverage;
    if(!Array.isArray(rows)||!Number.isSafeInteger(value.max_results)||value.max_results<1||value.max_results>25||rows.length>value.max_results||value.page_count!==rows.length||value.complete!==false||!transientKeys(c,'atomic_snapshot,continuation_reported,includes_content,includes_links,includes_previews,order,pages,scope,total_verified')||c.scope!=='one-bounded-first-page-within-exact-section'||c.pages!==1||c.order!=='provider-returned'||typeof c.continuation_reported!=='boolean'||[c.atomic_snapshot,c.includes_content,c.includes_links,c.includes_previews,c.total_verified].some(x=>x!==false)||value.partial_reason!==(c.continuation_reported?'additional-page-reported':'bounded-first-page-only'))return null;
    if(rows.some(row=>!transientKeys(row,'modified_at,title')||!transientLabel(row.title)||!transientOffsetStamp(row.modified_at)))return null;
    return value;
  }
  function renderOneNoteTransient(content,data){
    content.append(node('h4','',data.notebook.name.text||'(Untitled notebook)'),node('p','task-meta','Owned, unshared notebook · Modified '+data.notebook.modified_at));
    if(data.notebook.name.truncated)content.append(node('p','note','Notebook name shortened for display.'));
    if(data.section){content.append(node('h4','',data.section.name.text||'(Untitled section)'),node('p','task-meta','Exact admitted section · Modified '+data.section.modified_at));if(data.section.name.truncated)content.append(node('p','note','Section name shortened for display.'));}
    if(data.pages_retrieved){
      const count=data.page_count;content.append(node('p','note',`${count} page title${count===1?'':'s'} shown from one bounded first page. ${data.coverage.continuation_reported?'Another page reported.':'No further page reported.'} This is not a complete inventory.`));
      const list=node('ul');for(const row of data.page_metadata){const item=node('li');item.append(node('strong','',row.title.text||'(Untitled page)'),node('p','task-meta','Modified '+row.modified_at));if(row.title.truncated)item.append(node('p','note','Page title shortened for display.'));list.append(item);}if(list.children.length)content.append(list);
    }else content.append(node('p','note','Metadata only. Page titles were not retrieved.'));
    content.append(node('p','note','No page content, previews, links or resources. Not an atomic snapshot.'));
  }
  function trelloProjection(value,operation){
    const card=operation==='trello.card.get';
    if(!trelloOperation(operation)||!transientKeys(value,card?'board,card,card_retrieved,metadata_retention':'board,card_retrieved,metadata_retention')||value.metadata_retention!=='transient-only'||value.card_retrieved!==card||!transientKeys(value.board,'closed,enterprise_owned,name')||typeof value.board.closed!=='boolean'||value.board.enterprise_owned!==false||!transientLabel(value.board.name))return null;
    if(card&&(!transientKeys(value.card,'card_type,closed,due_at,due_complete,last_activity_at,name')||value.card.card_type!=='regular'||typeof value.card.closed!=='boolean'||typeof value.card.due_complete!=='boolean'||!transientLabel(value.card.name)||!(value.card.due_at===null||transientOffsetStamp(value.card.due_at))||!transientOffsetStamp(value.card.last_activity_at)))return null;
    return value;
  }
  function renderTrelloTransient(content,data){
    content.append(node('h4','',data.board.name.text||'(Untitled board)'),node('p','task-meta',`${data.board.closed?'Closed':'Open'} board · Non-enterprise workspace`));
    if(data.board.name.truncated)content.append(node('p','note','Board name shortened for display.'));
    if(data.card_retrieved){
      const card=data.card;content.append(node('h4','',card.name.text||'(Untitled card)'),node('p','task-meta',`${card.closed?'Closed':'Open'} card · Last activity ${card.last_activity_at}`),node('p','task-meta',card.due_at?'Due '+card.due_at:'No due date reported'),node('p','note',`Due completion flag: ${card.due_complete?'set':'not set'}. This is not a verified task completion or work status.`));
      if(card.name.truncated)content.append(node('p','note','Card name shortened for display.'));
      content.append(node('p','note','Card metadata only. No description, comments, links, attachments, mirror source or contents.'));
    }else content.append(node('p','note','Board metadata only. Cards and members were not retrieved.'));
    content.append(node('p','note','This is not an atomic snapshot or a new provider write.'));
  }
  function gitlabProjection(value,operation){
    const list=operation==='gitlab.issues.list';
    if(!gitlabOperation(operation)||!transientKeys(value,list?'complete,coverage,issue_count,issues,issues_retrieved,max_results,metadata_retention,partial_reason,project':'issues_retrieved,metadata_retention,project')||value.metadata_retention!=='transient-only'||value.issues_retrieved!==list||!transientKeys(value.project,'archived,last_activity_at,name')||value.project.archived!==false||!transientLabel(value.project.name)||!(value.project.last_activity_at===null||transientUtcStamp(value.project.last_activity_at)))return null;
    if(!list)return value;
    const rows=value.issues,c=value.coverage;
    if(!Array.isArray(rows)||!Number.isSafeInteger(value.max_results)||value.max_results<1||value.max_results>25||rows.length>value.max_results||value.issue_count!==rows.length||value.complete!==false||!transientKeys(c,'atomic_snapshot,continuation_reported,includes_body,includes_comments,includes_confidential,includes_links,order,pages,scope,total_verified')||c.scope!=='one-bounded-first-page-of-regular-nonconfidential-issues-in-exact-member-project'||c.pages!==1||c.order!=='provider-returned'||typeof c.continuation_reported!=='boolean'||[c.atomic_snapshot,c.includes_body,c.includes_comments,c.includes_confidential,c.includes_links,c.total_verified].some(x=>x!==false)||value.partial_reason!==(c.continuation_reported?'additional-page-reported':'bounded-first-page-only'))return null;
    const due=value=>value===null||transientUtcStamp(value)||typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&Number.isFinite(Date.parse(value))&&new Date(value).toISOString().slice(0,10)===value;
    if(rows.some(row=>!transientKeys(row,'due_at,state,title,updated_at')||!transientLabel(row.title)||!['opened','closed','locked'].includes(row.state)||!due(row.due_at)||!transientUtcStamp(row.updated_at)))return null;
    return value;
  }
  function renderGitLabTransient(content,data){
    content.append(node('h4','',data.project.name.text||'(Untitled project)'),node('p','task-meta','Active member project · '+(data.project.last_activity_at?'Last activity '+data.project.last_activity_at:'No last activity reported')));
    if(data.project.name.truncated)content.append(node('p','note','Project name shortened for display.'));
    if(data.issues_retrieved){
      const count=data.issue_count;content.append(node('p','note',`${count} ordinary nonconfidential issue${count===1?'':'s'} shown from one bounded first page. ${data.coverage.continuation_reported?'Another page reported.':'No further page reported.'} This is not a complete inventory.`));
      const list=node('ul');for(const row of data.issues){const item=node('li');item.append(node('strong','',row.title.text||'(Untitled issue)'),node('p','task-meta',`${{opened:'Open',closed:'Closed',locked:'Locked'}[row.state]} · Updated ${row.updated_at}`),node('p','task-meta',row.due_at?'Due '+row.due_at:'No due date reported'));if(row.title.truncated)item.append(node('p','note','Issue title shortened for display.'));list.append(item);}if(list.children.length)content.append(list);
    }else content.append(node('p','note','Project metadata only. Issues were not retrieved.'));
    content.append(node('p','note','No issue bodies, comments, links, confidential issues or repository content. Not an atomic snapshot.'));
  }
  function mastodonProjection(value,operation){
    if(operation!=='mastodon.list.get'||!transientKeys(value,'list,member_or_timeline_retrieved,metadata_retention')||value.metadata_retention!=='transient-only'||value.member_or_timeline_retrieved!==false)return null;
    const l=value.list;
    if(!transientKeys(l,'exclusive,replies_policy,title')||typeof l.title!=='string'||!l.title.trim()||Array.from(l.title).length>512||!['followed','list','none'].includes(l.replies_policy)||typeof l.exclusive!=='boolean')return null;
    return value;
  }
  function renderMastodonTransient(content,data){
    const l=data.list,policies={followed:'any followed user',list:'list members only',none:'none'};
    content.append(node('h4','',l.title),node('p','task-meta','Replies: '+policies[l.replies_policy]),node('p','task-meta','Excluded from home feed: '+(l.exclusive?'Yes':'No')),node('p','note','Own list settings only. No member or timeline data, posts, relationship identities, links or writes.'));
  }
  function vimeoProjection(value,operation){
    if(operation!=='vimeo.video.get'||!transientKeys(value,'metadata_retention,playback_verified,video')||value.metadata_retention!=='transient-only'||value.playback_verified!==false)return null;
    const v=value.video;
    if(!transientKeys(v,'duration_seconds,modified_at,status,title')||typeof v.title!=='string'||!v.title.trim()||Array.from(v.title).length>512||!['available','failed','processing','quota_exceeded','total_cap_exceeded'].includes(v.status)||!transientUtcStamp(v.modified_at)||(v.duration_seconds!==null&&(typeof v.duration_seconds!=='string'||v.duration_seconds.length>64||!/^(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$/.test(v.duration_seconds)||Number(v.duration_seconds)<=0||Number(v.duration_seconds)>604800)))return null;
    return value;
  }
  function renderVimeoTransient(content,data){
    const v=data.video,labels={available:'Available',failed:'Rendering failed',processing:'Processing',quota_exceeded:'Upload quota exceeded',total_cap_exceeded:'Storage limit exceeded'};
    content.append(node('h4','',v.title),node('p','task-meta','Provider status: '+labels[v.status]),node('p','task-meta',v.duration_seconds===null?'Duration not calculated':'Reported duration '+v.duration_seconds+' seconds'),node('p','task-meta','Modified UTC '+v.modified_at),node('p','note','Metadata only. No playback or distribution verified; no files, video content, links or analytics.'));
  }
  function smartsheetProjection(value,operation){
    const literal=(v,max,allowEmpty=false)=>typeof v==='string'&&(allowEmpty||!!v.trim())&&Array.from(v).length<=max;
    if(operation!=='smartsheet.cell.get'||!transientKeys(value,'cell,formula_evaluated,metadata_retention')||value.metadata_retention!=='transient-only'||value.formula_evaluated!==false)return null;
    const c=value.cell;
    if(!transientKeys(c,'cell_kind,column_title,row_number,sheet_title,sheet_version,value')||!literal(c.sheet_title,512)||!literal(c.column_title,256)||!Number.isSafeInteger(c.row_number)||c.row_number<1||typeof c.sheet_version!=='string'||!/^(?:0|[1-9][0-9]{0,18})$/.test(c.sheet_version)||BigInt(c.sheet_version)>9223372036854775807n)return null;
    if(c.cell_kind==='empty'&&c.value===null||c.cell_kind==='text'&&literal(c.value,512,true)||c.cell_kind==='number'&&typeof c.value==='string'&&c.value.length<=128&&/^-?(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$/.test(c.value)||c.cell_kind==='boolean'&&typeof c.value==='boolean')return value;
    return null;
  }
  function renderSmartsheetTransient(content,data){
    const c=data.cell;
    content.append(node('h4','',c.sheet_title),node('p','task-meta','Row '+c.row_number+' · '+c.column_title),node('p','task-meta','Saved '+c.cell_kind+' value'),node('p','',c.cell_kind==='empty'?'Empty cell':c.value===''?'Empty text':String(c.value)),node('p','task-meta','Sheet version '+c.sheet_version),node('p','note','One selected literal cell only. No formula evaluated, linked record, attachments or other cell data.'));
  }
  function zoteroProjection(value,operation){
    const literal=(v,max)=>typeof v==='string'&&!!v.trim()&&Array.from(v).length<=max;
    if(operation!=='zotero.item.get'||!transientKeys(value,'item,metadata_retention,source_authenticity_verified')||value.metadata_retention!=='transient-only'||value.source_authenticity_verified!==false)return null;
    const i=value.item;
    if(!transientKeys(i,'creator_summary,item_type,publication_date,title,version')||!literal(i.title,512)||!['book','journalArticle'].includes(i.item_type)||typeof i.version!=='string'||!(/^[1-9][0-9]{0,15}$/).test(i.version)||!Number.isSafeInteger(Number(i.version))||(i.creator_summary!==null&&!literal(i.creator_summary,256))||(i.publication_date!==null&&!literal(i.publication_date,128)))return null;
    return value;
  }
  function renderZoteroTransient(content,data){
    const i=data.item;
    content.append(node('h4','',i.title),node('p','task-meta',i.item_type==='book'?'Book':'Journal article'),node('p','task-meta','Creator summary: '+(i.creator_summary??'Not reported')),node('p','task-meta','Entered publication date: '+(i.publication_date??'Not reported')),node('p','task-meta','Record version '+i.version));
    content.append(node('p','note','Saved bibliography metadata only; source authenticity and contents not verified. No notes, files, links or search.'));
  }
  function wrikeProjection(value,operation){
    if(!transientKeys(value,'actual_availability_verified,metadata_retention,schedule')||value.metadata_retention!=='transient-only'||value.actual_availability_verified!==false)return null;
    const s=value.schedule,days=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'];
    if(!transientKeys(s,'schedule_type,title,workdays')||typeof s.title!=='string'||!s.title.trim()||Array.from(s.title).length>512||!['Custom','Default'].includes(s.schedule_type)||!Array.isArray(s.workdays)||s.workdays.length<1||s.workdays.length>7)return null;
    let last=-1;
    for(const row of s.workdays){if(!transientKeys(row,'capacity_minutes,day')||days.indexOf(row.day)<=last||(row.capacity_minutes!==null&&(!Number.isInteger(row.capacity_minutes)||row.capacity_minutes<=0||row.capacity_minutes>1440)))return null;last=days.indexOf(row.day);}
    return operation==='wrike.schedule.get'?value:null;
  }
  function renderWrikeTransient(content,data){
    const s=data.schedule;
    content.append(node('h4','',s.title),node('p','task-meta',s.schedule_type+' base working days only'));
    for(const row of s.workdays)content.append(node('p','task-meta',row.day+' — '+(row.capacity_minutes===null?'Capacity not reported':'Base capacity '+row.capacity_minutes+' min')));
    content.append(node('p','note','Not actual availability. Holidays, exceptions, PTO, work hours and calendar conflicts not checked.'));
  }
  function microsoftListsProjection(value,operation){
    const metadata=m=>transientKeys(m,'created_at,modified_at,title')&&typeof m.title==='string'&&!!m.title.trim()&&Array.from(m.title).length<=512&&transientUtcStamp(m.created_at)&&transientUtcStamp(m.modified_at);
    if(!transientKeys(value,'group_membership_verified,item,list,metadata_retention,ownership_verified')||value.metadata_retention!=='transient-only'||value.group_membership_verified!==false||value.ownership_verified!==false||!metadata(value.list))return null;
    return operation==='microsoft-lists.list.get'?(value.item===null?value:null):metadata(value.item)?value:null;
  }
  function renderMicrosoftListsTransient(content,data){
    const l=data.list,i=data.item;content.append(node('h4','',l.title),node('p','task-meta','List created UTC '+l.created_at),node('p','task-meta','List modified UTC '+l.modified_at));
    if(i)content.append(node('h4','',i.title),node('p','task-meta','Selected item Title only'),node('p','task-meta','Item created UTC '+i.created_at),node('p','task-meta','Item modified UTC '+i.modified_at));
    content.append(node('p','note','Provider-reported creator/access, not site membership or ownership. No other item fields, listing, attachments, links or writes.'));
  }
  function sentryProjection(value,operation){
    const o=value?.organization,r=value?.report,count=x=>typeof x==='string'&&/^(?:0|[1-9][0-9]{0,18})$/.test(x)&&(x.length<19||x<='9223372036854775807');
    if(!transientKeys(value,'metadata_retention,organization,ownership_verified,report')||value.metadata_retention!=='transient-only'||value.ownership_verified!==false||!transientKeys(o,'created_at,status,title')||typeof o.title!=='string'||!o.title.trim()||Array.from(o.title).length>512||o.status!=='active'||!transientUtcStamp(o.created_at))return null;
    if(operation==='sentry.organization.get')return r===null?value:null;
    if(!transientKeys(r,'accepted_errors,date,metric,time_zone')||r.metric!=='accepted-error-ingestion'||r.time_zone!=='UTC'||typeof r.date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(r.date)||!count(r.accepted_errors))return null;
    return value;
  }
  function renderSentryTransient(content,data){
    const o=data.organization,r=data.report;content.append(node('h4','',o.title),node('p','task-meta','Active organization / Created UTC '+o.created_at));
    if(r)content.append(node('h4','',r.accepted_errors+' accepted error events'),node('p','task-meta',r.date+' (UTC)'),node('p','note','Provider-reported accepted ingestion only, not all errors or a vulnerability assessment; counts may change.'));
    content.append(node('p','note','Provider-reported owner-filtered access. No issue, trace, event payload, project security settings, secrets, links or writes.'));
  }
  function shiftsProjection(value){
    const p=value?.shift;
    if(!transientKeys(value,'attendance_verified,metadata_retention,ownership_verified,shift,team_membership_verified')||value.metadata_retention!=='transient-only'||value.team_membership_verified!==false||value.ownership_verified!==false||value.attendance_verified!==false||!transientKeys(p,'end_at,modified_at,start_at')||!transientUtcStamp(p.start_at)||!transientUtcStamp(p.end_at)||!transientUtcStamp(p.modified_at))return null;
    const key=stamp=>stamp.slice(0,19)+(stamp[19]==='.'?stamp.slice(20).split(/[Z+]/)[0]:'').padEnd(9,'0');
    if(key(p.start_at)>=key(p.end_at))return null;
    return value;
  }
  function renderShiftsTransient(content,data){
    const p=data.shift;content.append(node('h4','','Your selected shared shift'),node('p','task-meta','Starts UTC '+p.start_at),node('p','task-meta','Ends UTC '+p.end_at),node('p','task-meta','Last modified UTC '+p.modified_at),node('p','note','Provider-reported self-assigned shared shift only. Not attendance, availability, team membership or ownership. No draft, coworker or note details retained.'));
  }
  function plannerProjection(value){
    const p=value?.plan;
    if(!transientKeys(value,'group_membership_verified,metadata_retention,ownership_verified,plan')||value.metadata_retention!=='transient-only'||value.group_membership_verified!==false||value.ownership_verified!==false||!transientKeys(p,'created_at,title')||typeof p.title!=='string'||!p.title.trim()||Array.from(p.title).length>512||!transientUtcStamp(p.created_at))return null;
    return value;
  }
  function renderPlannerTransient(content,data){
    const p=data.plan;content.append(node('h4','',p.title),node('p','task-meta','Created UTC '+p.created_at),node('p','note','Selected self-created group plan metadata; provider-reported creator and container are not group membership or ownership. No tasks, bucket, details, group links, collaborators or writes.'));
  }
  function youtubeProjection(value){
    const v=value?.video;
    if(!transientKeys(value,'metadata_retention,ownership_verified,video')||value.metadata_retention!=='transient-only'||value.ownership_verified!==false||!transientKeys(v,'title,upload_status,visibility')||typeof v.title!=='string'||!v.title.trim()||Array.from(v.title).length>100||/[<>]/.test(v.title)||!['processed','uploaded'].includes(v.upload_status)||!['private','public','unlisted'].includes(v.visibility))return null;
    return value;
  }
  function renderYouTubeTransient(content,data){
    const v=data.video;content.append(node('h4','',v.title),node('p','task-meta','YouTube-reported visibility: '+v.visibility),node('p','task-meta','Upload status: '+v.upload_status),node('p','note','Exact authorized selected channel; provider-reported relationship only. No video content, descriptions, thumbnails, links, comments, analytics, other channels or writes.'));
  }
  function searchConsoleProjection(value,operation){
    const p=value?.property,r=value?.report,count=x=>typeof x==='string'&&/^(?:0|[1-9][0-9]{0,15})$/.test(x)&&Number.isSafeInteger(Number(x));
    if(!transientKeys(value,'metadata_retention,ownership_verified,property,report')||value.metadata_retention!=='transient-only'||value.ownership_verified!==false||!transientKeys(p,'permission,property_kind')||!['domain','https-prefix'].includes(p.property_kind)||!['siteOwner','siteFullUser'].includes(p.permission))return null;
    if(operation==='search-console.property.get')return r===null?value:null;
    if(!transientKeys(r,'clicks,data_state,date,impressions,search_type,time_zone')||r.search_type!=='web'||r.data_state!=='final'||r.time_zone!=='America/Los_Angeles'||typeof r.date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(r.date)||!count(r.clicks)||!count(r.impressions)||Number(r.clicks)>Number(r.impressions))return null;
    return value;
  }
  function renderSearchConsoleTransient(content,data){
    const p=data.property,r=data.report;content.append(node('h4','',p.property_kind==='domain'?'Domain property':'HTTPS root property'),node('p','task-meta','Provider-reported role: '+(p.permission==='siteOwner'?'Owner':'Full user')));
    if(r)content.append(node('h4','',r.clicks+' clicks'),node('p','task-meta',r.impressions+' impressions'),node('p','task-meta',r.date+' (Pacific time) / Finalized Google web search'),node('p','note','Provider-reported aggregate as retrieved only. Not total web traffic; Google does not guarantee complete data.'));
    content.append(node('p','note','Reported access is not independent ownership or authority to contact anyone. No queries, page URLs, visitor data, discovery, writes or retention.'));
  }
  function analyticsProjection(value,operation){
    const p=value?.property,r=value?.report;
    if(!transientKeys(value,'metadata_retention,ownership_verified,property,report')||value.metadata_retention!=='transient-only'||value.ownership_verified!==false||!transientKeys(p,'currency,service_level,time_zone,title')||typeof p.title!=='string'||!p.title.trim()||Array.from(p.title).length>512||p.service_level!=='standard'||!/^[A-Z]{3}$/.test(p.currency)||typeof p.time_zone!=='string'||!/^[A-Za-z0-9_+/-]{1,128}$/.test(p.time_zone))return null;
    if(operation==='analytics.property.get')return r===null?value:null;
    if(!transientKeys(r,'active_users,end_date,start_date,time_zone')||r.time_zone!==p.time_zone||typeof r.active_users!=='string'||!/^(?:0|[1-9][0-9]{0,18})$/.test(r.active_users)||(r.active_users.length===19&&r.active_users>'9223372036854775807')||![r.start_date,r.end_date].every(x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x))||r.end_date<r.start_date)return null;
    return value;
  }
  function renderAnalyticsTransient(content,data){
    const p=data.property,r=data.report;content.append(node('h4','',p.title),node('p','task-meta','Standard property · '+p.time_zone+' · '+p.currency));
    if(r)content.append(node('h4','',r.active_users+' active users'),node('p','task-meta',r.start_date+' through '+r.end_date+' ('+r.time_zone+')'),node('p','note','One undimensioned provider-reported aggregate as retrieved; may change with processing.'));
    content.append(node('p','note','Access is not ownership. No individual users, events, dimensions, identity inference, discovery, writes or retention.'));
  }
  function confluenceProjection(value){
    const title=text=>typeof text==='string'&&text.trim()===text&&Array.from(text).length>0&&Array.from(text).length<=240;
    if(!transientKeys(value,'auto_import,metadata_retention,ownership_verified,page,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.page,'created_at,title,updated_at,version')||!title(value.page.title)||!Number.isSafeInteger(value.page.version)||value.page.version<1||value.page.version>2147483647||!transientUtcStamp(value.page.created_at)||!transientUtcStamp(value.page.updated_at))return null;
    return value;
  }
  function renderConfluenceTransient(content,data){
    const page=data.page;content.append(node('h4','',page.title),node('p','task-meta','Version '+page.version+' / Current page metadata'),node('p','task-meta','Created UTC '+page.created_at),node('p','task-meta','Updated UTC '+page.updated_at),node('p','note','No page body, draft, comments, attachments, version history, collaborators, links, export or writes. Reported page ownership does not establish privacy or recipient authority.'));
  }
  function boxProjection(value){
    const title=text=>typeof text==='string'&&text.trim()===text&&Array.from(text).length>0&&Array.from(text).length<=240;
    const size=text=>typeof text==='string'&&/^(?:0|[1-9][0-9]{0,18})$/.test(text)&&(text.length<19||text<='9223372036854775807');
    if(!transientKeys(value,'auto_import,file,metadata_retention,ownership_verified,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.file,'modified_at,name,size_bytes')||!title(value.file.name)||!size(value.file.size_bytes)||!transientUtcStamp(value.file.modified_at))return null;
    return value;
  }
  function renderBoxTransient(content,data){
    const file=data.file;content.append(node('h4','',file.name),node('p','task-meta',file.size_bytes+' bytes'),node('p','task-meta','Modified UTC '+file.modified_at),node('p','note','No file content, download, preview, description, links, folder browsing, people, export or writes. The reported file owner is not independent ownership/privacy verification.'));
  }
  function mondayProjection(value){
    const title=text=>typeof text==='string'&&text.trim()===text&&Array.from(text).length>0&&Array.from(text).length<=240;
    if(!transientKeys(value,'auto_import,board,metadata_retention,ownership_verified,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.board,'board_kind,name,state,updated_at')||!title(value.board.name)||value.board.board_kind!=='private'||value.board.state!=='active'||!transientUtcStamp(value.board.updated_at))return null;
    return value;
  }
  function renderMondayTransient(content,data){
    const board=data.board;content.append(node('h4','',board.name),node('p','task-meta','Reported private / active'),node('p','task-meta','Updated UTC '+board.updated_at),node('p','note','No board content, items, groups, descriptions, links, subscriber lists, attachments, export or writes. Reported private classification does not prove exclusive access or legal ownership.'));
  }
  function miroProjection(value){
    const title=text=>typeof text==='string'&&text.trim()===text&&Array.from(text).length>0&&Array.from(text).length<=240;
    if(!transientKeys(value,'auto_import,board,metadata_retention,ownership_verified,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.board,'created_at,modified_at,name')||!title(value.board.name)||!transientUtcStamp(value.board.created_at)||!transientUtcStamp(value.board.modified_at))return null;
    return value;
  }
  function renderMiroTransient(content,data){
    const board=data.board;content.append(node('h4','',board.name),node('p','task-meta','Created UTC '+board.created_at),node('p','task-meta','Modified UTC '+board.modified_at),node('p','note','No board content, items, description, links, members, images, export or writes. The reported board role is not independent ownership/privacy verification.'));
  }
  function calendlyProjection(value){
    const title=text=>typeof text==='string'&&text.trim()===text&&Array.from(text).length>0&&Array.from(text).length<=240;
    if(!transientKeys(value,'auto_import,event_type,metadata_retention,ownership_verified,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.event_type,'active,duration_minutes,meeting_type,name')||!title(value.event_type.name)||typeof value.event_type.active!=='boolean'||value.event_type.meeting_type!=='solo'||!Number.isSafeInteger(value.event_type.duration_minutes)||value.event_type.duration_minutes<1||value.event_type.duration_minutes>1440)return null;
    return value;
  }
  function renderCalendlyTransient(content,data){
    const event=data.event_type;content.append(node('h4','',event.name),node('p','task-meta','Reported duration: '+event.duration_minutes+' min / Solo event type'),node('p','task-meta',event.active?'Reported active':'Reported inactive'),node('p','note','Configuration metadata only. No scheduling links, location, invitees, descriptions, private availability, booking or writes.'));
  }
  function jiraProjection(value){
    const title=text=>typeof text==='string'&&text.trim()===text&&Array.from(text).length>0&&Array.from(text).length<=240;
    if(!transientKeys(value,'auto_import,issue,metadata_retention,ownership_verified,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.issue,'created_at,issue_type,status,summary,updated_at')||![value.issue.summary,value.issue.issue_type,value.issue.status].every(title)||!transientUtcStamp(value.issue.created_at)||!transientUtcStamp(value.issue.updated_at))return null;
    return value;
  }
  function renderJiraTransient(content,data){
    const issue=data.issue;content.append(node('h4','',issue.summary),node('p','task-meta','Reported status: '+issue.status+' / Type: '+issue.issue_type),node('p','task-meta','Created UTC '+issue.created_at),node('p','task-meta','Updated UTC '+issue.updated_at),node('p','note','Issue metadata only. No description, comments, attachments, assignee, links, ownership, recipient authority or writes. Reported status is not independently verified work completion.'));
  }
  function hubspotProjection(value){
    const title=text=>text===null||typeof text==='string'&&text.trim()===text&&Array.from(text).length>0&&Array.from(text).length<=240;
    if(!transientKeys(value,'auto_import,company,metadata_retention,ownership_verified,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.company,'created_at,industry,name,updated_at')||!title(value.company.name)||!title(value.company.industry)||!transientUtcStamp(value.company.created_at)||!transientUtcStamp(value.company.updated_at))return null;
    return value;
  }
  function renderHubspotTransient(content,data){
    const company=data.company;content.append(node('h4','',company.name||'(Company name unavailable)'),node('p','task-meta',company.industry||'Industry not reported'),node('p','task-meta','Created UTC '+company.created_at),node('p','task-meta','Updated UTC '+company.updated_at),node('p','note','Company metadata only. No contact details, associations, notes, deals, recipient authorization, ownership or write access.'));
  }
  function zoomProjection(value){
    const title=text=>typeof text==='string'&&text.trim()===text&&Array.from(text).length>0&&Array.from(text).length<=240;
    if(!transientKeys(value,'auto_import,metadata_retention,ownership_verified,page,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.page,'coverage,more_available,omitted_count,rows')||value.page.coverage!=='bounded-first-page-future-single-hosted-meetings'||typeof value.page.more_available!=='boolean'||!Array.isArray(value.page.rows)||!Number.isSafeInteger(value.page.omitted_count)||value.page.omitted_count<0||value.page.rows.length+value.page.omitted_count>10)return null;
    if(value.page.rows.some(row=>!transientKeys(row,'duration_minutes,start_at,topic')||!title(row.topic)||!transientUtcStamp(row.start_at)||!Number.isSafeInteger(row.duration_minutes)||row.duration_minutes<1||row.duration_minutes>1440))return null;
    return value;
  }
  function renderZoomTransient(content,data){
    const page=data.page;content.append(node('h4','', 'Your hosted Zoom meetings'),node('p','note',`${page.rows.length} future single meeting${page.rows.length===1?'':'s'} from one returned page. ${page.omitted_count} other row${page.omitted_count===1?'':'s'} omitted; ${page.more_available?'more pages reported.':'no further page reported.'} This is not a complete schedule.`));
    const list=node('ul');for(const row of page.rows){const li=node('li');li.append(node('strong','',row.topic),node('p','task-meta',`Scheduled UTC ${row.start_at} · ${row.duration_minutes} min`));list.append(li);}if(list.children.length)content.append(list);
    content.append(node('p','note','Topic previews and schedule metadata only. No join credentials, invitation, agenda, attendees, recordings or ability to join; actual meeting status is not verified.'));
  }
  function figmaProjection(value){
    const title=text=>typeof text==='string'&&text.trim()===text&&Array.from(text).length>0&&Array.from(text).length<=240;
    if(!transientKeys(value,'auto_import,file,metadata_retention,ownership_verified,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.file,'editor_type,last_modified_at,name,role')||value.file.editor_type!=='figma'||!title(value.file.name)||!transientUtcStamp(value.file.last_modified_at)||!['owner','editor','viewer'].includes(value.file.role))return null;
    return value;
  }
  function renderFigmaTransient(content,data){
    const file=data.file;content.append(node('h4','',file.name),node('p','task-meta','Design file · Last modified '+file.last_modified_at),node('p','task-meta','Reported access role: '+file.role),node('p','note','Temporary title preview and metadata only. No design content, image, link, folder, comments, write authority or ownership/privacy verification.'));
  }
  function todoistProjection(value){
    const preview=text=>typeof text==='string'&&text.trim()===text&&text.length>0&&Array.from(text).length<=240;
    const day=text=>typeof text==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(text)&&Number.isFinite(Date.parse(text))&&new Date(text).toISOString().slice(0,10)===text;
    if(!transientKeys(value,'auto_import,metadata_retention,ownership_verified,page,project,recipient_authorized')||value.metadata_retention!=='transient-only'||[value.auto_import,value.ownership_verified,value.recipient_authorized].some(x=>x!==false)||!transientKeys(value.project,'name')||!preview(value.project.name)||!transientKeys(value.page,'coverage,more_available,rows')||value.page.coverage!=='bounded-first-page-unspecified-order'||typeof value.page.more_available!=='boolean'||!Array.isArray(value.page.rows)||value.page.rows.length>10)return null;
    if(value.page.rows.some(row=>!transientKeys(row,'due_date,due_precision,priority,title')||!preview(row.title)||!Number.isSafeInteger(row.priority)||row.priority<1||row.priority>4||!['date','none','timed-not-shown'].includes(row.due_precision)||(row.due_precision==='date'?!day(row.due_date):row.due_date!==null)))return null;
    return value;
  }
  function renderTodoistTransient(content,data){
    content.append(node('h4','',data.project.name),node('p','note',`${data.page.rows.length} active tasks in one temporary first page. ${data.page.more_available?'Another page reported.':'No additional page reported.'} Not a complete inventory.`));
    const list=node('ul');for(const row of data.page.rows){const li=node('li');li.append(node('strong','',row.title),node('p','task-meta',`Priority ${5-row.priority} · ${row.due_precision==='date'?'Due '+row.due_date:row.due_precision==='timed-not-shown'?'Timed due date not displayed':'No due date reported'}`));list.append(li);}if(list.children.length)content.append(list);
    content.append(node('p','note','No completed tasks, notes, links, attachments or action authority. Not an atomic snapshot or saved memory.'));
  }
  function formsProjection(value,operation){
    if(!formsOperation(operation)||!transientKeys(value,'form,metadata_retention,ownership_verified,responses_retrieved')||value.metadata_retention!=='transient-only'||value.ownership_verified!==false||value.responses_retrieved!==false||!transientKeys(value.form,'accepting_responses,document_title,published,title'))return null;
    const f=value.form,label=value=>value===null||transientLabel(value),flag=value=>value===null||typeof value==='boolean';
    if(!label(f.title)||!label(f.document_title)||f.title===null&&f.document_title===null||!flag(f.published)||!flag(f.accepting_responses)||f.published===false&&f.accepting_responses===true)return null;
    return value;
  }
  function renderFormsTransient(content,data){
    const f=data.form;
    for(const [title,value] of [['Form title',f.title],['Document title',f.document_title]]){
      content.append(node('h4','',title),node('p','',value===null?'Not reported':value.text||'(Blank title)'));
      if(value?.truncated)content.append(node('p','note',title+' shortened for display.'));
    }
    content.append(node('p','task-meta','Publication: '+(f.published===null?'Not reported':f.published?'Published':'Not published')),node('p','task-meta','Response acceptance: '+(f.accepting_responses===null?'Not reported':f.accepting_responses?'Accepting responses':'Not accepting responses')),node('p','note','Exact form access, not verified ownership or sharing authority. No questions, answers, responses, links or writes.'));
  }
  function outlookContactsProjection(value,operation){
    if(!outlookContactsOperation(operation)||!transientKeys(value,'auto_import,contact,metadata_retention,recipient_authorized')||value.metadata_retention!=='transient-only'||value.recipient_authorized!==false||value.auto_import!==false||!transientKeys(value.contact,'company_name,display_name,given_name,job_title,surname'))return null;
    const literal=v=>v===null||typeof v==='string'&&Array.from(v).length<=512&&Array.from(v).every(c=>c==='\u200c'||c==='\u200d'||!/\p{C}/u.test(c));
    return Object.values(value.contact).every(literal)?value:null;
  }
  function renderOutlookContactsTransient(content,data){
    const c=data.contact;
    for(const [label,value] of [['Display name',c.display_name],['Given name',c.given_name],['Surname',c.surname],['Company',c.company_name],['Job title',c.job_title]]){
      content.append(node('h4','',label),node('p','reminder-entry-text',value===null?'Not reported':value===''?'(Blank text)':value));
    }
    content.append(node('p','note','Basic contact metadata only. No email addresses, phone numbers, notes, addresses or photos were retrieved. No recipient was selected or authorized; nothing was imported.'));
  }
  function microsoftTeamsProjection(value,operation){
    if(!microsoftTeamsOperation(operation)||!transientKeys(value,'auto_import,channel,metadata_retention,recipient_authorized,user_membership_verified')||value.metadata_retention!=='transient-only'||value.user_membership_verified!==false||value.recipient_authorized!==false||value.auto_import!==false||!transientKeys(value.channel,'created_at,display_name,is_archived,membership_type'))return null;
    const c=value.channel,name=c.display_name;
    if(c.membership_type!=='standard'||typeof name!=='string'||!name.trim()||Array.from(name).length>512||Array.from(name).some(x=>x!=='\u200c'&&x!=='\u200d'&&/\p{C}/u.test(x))||c.is_archived!==null&&typeof c.is_archived!=='boolean'||c.created_at!==null&&!transientUtcStamp(c.created_at))return null;
    return value;
  }
  function renderMicrosoftTeamsTransient(content,data){
    const c=data.channel;
    content.append(node('h4','','Channel name'),node('p','reminder-entry-text',c.display_name),node('p','task-meta','Channel type: Standard channel'),node('p','task-meta','Archive state: '+(c.is_archived===null?'Not reported':c.is_archived?'Archived':'Not archived')),node('p','task-meta','Created: '+(c.created_at===null?'Not reported':c.created_at)),node('p','note','Channel access is not proof of user membership. No messages, members, descriptions, links, email, recipient authority or imports.'));
  }
  function googleChatProjection(value,operation){
    if(!googleChatOperation(operation)||!transientKeys(value,'auto_import,metadata_retention,ownership_verified,recipient_authorized,space,user_membership_verified')||value.metadata_retention!=='transient-only'||value.ownership_verified!==false||value.user_membership_verified!==false||value.recipient_authorized!==false||value.auto_import!==false||!transientKeys(value.space,'created_at,display_name,space_type'))return null;
    const c=value.space,name=c.display_name;
    if(c.space_type!=='SPACE'||typeof name!=='string'||!name.trim()||Array.from(name).length>128||Array.from(name).some(x=>x!=='\u200c'&&x!=='\u200d'&&/\p{C}/u.test(x))||c.created_at!==null&&(!transientUtcStamp(c.created_at)||new Date(c.created_at).toISOString().slice(0,19)!==c.created_at.slice(0,19)))return null;
    return value;
  }
  function renderGoogleChatTransient(content,data){
    const c=data.space;
    content.append(node('h4','','Space name'),node('p','reminder-entry-text',c.display_name),node('p','task-meta','Space type: Named space'),node('p','task-meta','Created: '+(c.created_at===null?'Not reported':c.created_at)),node('p','note','Space access is not proof of ownership or user membership. No messages, members, pins, descriptions, links, recipient authority or imports.'));
  }
  function clearTransientRead(notify=true){
    const prior=transientBinding;transientBinding=null;clearTimeout(transientTimer);transientTimer=null;
    $('studio-transient-read').hidden=true;$('studio-transient-content').replaceChildren();$('studio-transient-title').textContent='Temporary read';
    if(prior&&notify&&typeof transientRetire==='function')transientRetire();
  }
  function transientEligible(operation){const profile=transientProfile(operation);return !!profile&&ready&&!ended&&!muted&&!document.hidden&&!$('studio-room').hidden&&localReview&&directoryVisibility==='normal'&&directoryEntries.some(entry=>entry.namespace===profile.namespace&&entry.authorization==='connected');}
  function beginTransientRead(review){
    clearTransientRead();if(!transientEligible(review.operation)||!transientOperation(review.operation)||typeof review.action_id!=='string'||!/^[a-f0-9]{32}$/.test(review.action_id)||review.action_id.length!==32||typeof review.digest!=='string'||!/^[a-f0-9]{64}$/.test(review.digest)||review.digest.length!==64||!Number.isSafeInteger(latestScope)||latestScope<0||!Number.isSafeInteger(latestTurnGeneration)||latestTurnGeneration<0)return;
    const b={scope:latestScope,generation:latestTurnGeneration,action_id:review.action_id,digest:review.digest,operation:review.operation,seen:false};transientBinding=b;
    transientTimer=setTimeout(()=>{if(transientBinding===b)clearTransientRead();},60000);
  }
  function readTransientFrame(frame){
    const b=transientBinding;if(!b||!transientEligible(b.operation)||b.scope!==latestScope||b.generation!==latestTurnGeneration||frame.scope!==b.scope||frame.generation!==b.generation||frame.action_id!==b.action_id||frame.digest!==b.digest)return;
    if(frame.type==='studio-transient-retired'){if(transientKeys(frame,'action_id,digest,generation,scope,type'))clearTransientRead(false);return;}
    if(!transientKeys(frame,'action_id,digest,generation,operation,projection,scope,ttl_ms,type')||frame.type!=='studio-transient-read')return;
    if(b.seen||frame.operation!==b.operation||!Number.isSafeInteger(frame.ttl_ms)||frame.ttl_ms<1||frame.ttl_ms>60000||currentReview?.action_id!==b.action_id||currentReview.digest!==b.digest||currentReview.state!=='verified'||currentReview.verified!==true||!transientAudit(currentReview.result,b.operation))return;
    const profile=transientProfile(b.operation),data=classroomOperation(b.operation)?classroomProjection(frame.projection,b.operation):onenoteOperation(b.operation)?onenoteProjection(frame.projection,b.operation):trelloOperation(b.operation)?trelloProjection(frame.projection,b.operation):gitlabOperation(b.operation)?gitlabProjection(frame.projection,b.operation):formsOperation(b.operation)?formsProjection(frame.projection,b.operation):outlookContactsOperation(b.operation)?outlookContactsProjection(frame.projection,b.operation):microsoftTeamsOperation(b.operation)?microsoftTeamsProjection(frame.projection,b.operation):airtableOperation(b.operation)?window.VanceAirtableTransient?.projection(frame.projection,b.operation):todoistOperation(b.operation)?todoistProjection(frame.projection):figmaOperation(b.operation)?figmaProjection(frame.projection):zoomOperation(b.operation)?zoomProjection(frame.projection):hubspotOperation(b.operation)?hubspotProjection(frame.projection):jiraOperation(b.operation)?jiraProjection(frame.projection):calendlyOperation(b.operation)?calendlyProjection(frame.projection):miroOperation(b.operation)?miroProjection(frame.projection):mondayOperation(b.operation)?mondayProjection(frame.projection):boxOperation(b.operation)?boxProjection(frame.projection):confluenceOperation(b.operation)?confluenceProjection(frame.projection):analyticsOperation(b.operation)?analyticsProjection(frame.projection,b.operation):searchConsoleOperation(b.operation)?searchConsoleProjection(frame.projection,b.operation):youtubeOperation(b.operation)?youtubeProjection(frame.projection):shiftsOperation(b.operation)?shiftsProjection(frame.projection):plannerOperation(b.operation)?plannerProjection(frame.projection):sentryOperation(b.operation)?sentryProjection(frame.projection,b.operation):microsoftListsOperation(b.operation)?microsoftListsProjection(frame.projection,b.operation):wrikeOperation(b.operation)?wrikeProjection(frame.projection,b.operation):zoteroOperation(b.operation)?zoteroProjection(frame.projection,b.operation):smartsheetOperation(b.operation)?smartsheetProjection(frame.projection,b.operation):vimeoOperation(b.operation)?vimeoProjection(frame.projection,b.operation):mastodonOperation(b.operation)?mastodonProjection(frame.projection,b.operation):googleChatProjection(frame.projection,b.operation);if(!data){clearTransientRead();return;}
    b.seen=true;clearTimeout(transientTimer);const content=$('studio-transient-content');content.replaceChildren();$('studio-transient-title').textContent=profile.title;
    if(onenoteOperation(b.operation))renderOneNoteTransient(content,data);
    else if(trelloOperation(b.operation))renderTrelloTransient(content,data);
    else if(gitlabOperation(b.operation))renderGitLabTransient(content,data);
    else if(formsOperation(b.operation))renderFormsTransient(content,data);
    else if(outlookContactsOperation(b.operation))renderOutlookContactsTransient(content,data);
    else if(microsoftTeamsOperation(b.operation))renderMicrosoftTeamsTransient(content,data);
    else if(googleChatOperation(b.operation))renderGoogleChatTransient(content,data);
    else if(mastodonOperation(b.operation))renderMastodonTransient(content,data);
    else if(vimeoOperation(b.operation))renderVimeoTransient(content,data);
    else if(smartsheetOperation(b.operation))renderSmartsheetTransient(content,data);
    else if(zoteroOperation(b.operation))renderZoteroTransient(content,data);
    else if(wrikeOperation(b.operation))renderWrikeTransient(content,data);
    else if(microsoftListsOperation(b.operation))renderMicrosoftListsTransient(content,data);
    else if(sentryOperation(b.operation))renderSentryTransient(content,data);
    else if(shiftsOperation(b.operation))renderShiftsTransient(content,data);
    else if(plannerOperation(b.operation))renderPlannerTransient(content,data);
    else if(youtubeOperation(b.operation))renderYouTubeTransient(content,data);
    else if(searchConsoleOperation(b.operation))renderSearchConsoleTransient(content,data);
    else if(analyticsOperation(b.operation))renderAnalyticsTransient(content,data);
    else if(confluenceOperation(b.operation))renderConfluenceTransient(content,data);
    else if(boxOperation(b.operation))renderBoxTransient(content,data);
    else if(mondayOperation(b.operation))renderMondayTransient(content,data);
    else if(miroOperation(b.operation))renderMiroTransient(content,data);
    else if(calendlyOperation(b.operation))renderCalendlyTransient(content,data);
    else if(jiraOperation(b.operation))renderJiraTransient(content,data);
    else if(hubspotOperation(b.operation))renderHubspotTransient(content,data);
    else if(zoomOperation(b.operation))renderZoomTransient(content,data);
    else if(figmaOperation(b.operation))renderFigmaTransient(content,data);
    else if(todoistOperation(b.operation))renderTodoistTransient(content,data);
    else if(airtableOperation(b.operation)){if(window.VanceAirtableTransient?.render({document,root:content,value:data,operation:b.operation})!==true){clearTransientRead();return;}}
    else renderClassroomTransient(content,data);
    $('studio-transient-read').hidden=false;transientTimer=setTimeout(()=>{if(transientBinding===b)clearTransientRead();},frame.ttl_ms);
  }
  function renderClassroomTransient(content,data){
    content.append(node('h4','',data.course.name.text),node('p','task-meta','Active course · Updated '+data.course.updated_at));
    if(data.course.name.truncated)content.append(node('p','note','Course name shortened for display.'));
    if(data.coursework_retrieved){
      const count=data.coursework_count;content.append(node('p','note',`${count} published coursework item${count===1?'':'s'} shown from one bounded page. ${data.coverage.continuation_reported?'Another page reported.':'No further page reported.'} This is not a complete inventory or a completion-status check.`));
      const list=node('ul');for(const row of data.coursework){const item=node('li');const kind={ASSIGNMENT:'Assignment',SHORT_ANSWER_QUESTION:'Short-answer question',MULTIPLE_CHOICE_QUESTION:'Multiple-choice question'}[row.work_type];item.append(node('strong','',row.title.text),node('p','task-meta',`${kind} · Published · Updated ${row.updated_at}`),node('p','task-meta',row.due_date_utc?`Due date ${row.due_date_utc}${row.due_time_utc?' '+row.due_time_utc+' (UTC)':' (no due time reported)'}`:'No due date reported'));if(row.title.truncated)item.append(node('p','note','Title shortened for display.'));list.append(item);}if(list.children.length)content.append(list);
      content.append(node('p','note','No grades, submissions, roster, descriptions, materials, or answers. Not an atomic snapshot.'));
    }else content.append(node('p','note','Course metadata only. Coursework was not retrieved.'));
  }
  button('studio-transient-close',()=>clearTransientRead());
  for(const event of ['copy','cut','dragstart'])$('studio-transient-read').addEventListener(event,value=>value.preventDefault());
  function clearMailDrafts(){mailDraftsPanel?.close();}
  function syncMailDrafts(){const b=mailDraftsBinding?.();$('studio-mail-drafts-control').hidden=!b;$('studio-mail-drafts-open').disabled=!b;mailDraftsPanel?.sync();}
  button('studio-mail-drafts-open',()=>{if(!mailDraftsBinding?.())return;if(mailDraftsPanel?.active())mailDraftsPanel.close();else mailDraftsPanel?.open();});
  function clearReview(){
    clearMailDrafts();actionReviewDeadline?.clear();clearTransientRead();currentReview=null;reviewPending=false;
    $('studio-action-region').replaceChildren();$('studio-action-region').hidden=true;
  }
  function exactPayload(args){
    const section=node('dl','action-payload');
    if(!args||typeof args!=='object'||Array.isArray(args))return section;
    // Preserve every exact value, but make reviewed explicit time windows
    // readable in chronological order rather than serialized key order.
    const windowKeys=['calendar_id','start_at','end_at','max_results'];
    const mailKeys=['to','subject','body'];
    const mailExact=Object.keys(args).length===mailKeys.length&&mailKeys.every(k=>Object.hasOwn(args,k)&&typeof args[k]==='string');
    const projectKeys=['project_id','max_results'];
    const tasksKeys=['tasklist_id','title',...(Object.hasOwn(args,'due_date')?['due_date']:[])];
    const calendarKeys=['summary','start','end','timezone','calendar_id','attendees','send_updates'];
    const availabilityKeys=[...(Object.hasOwn(args,'calendar_ids')?['calendar_ids']:[]),'time_min','time_max'];
    const availabilityExact=Object.keys(args).length===availabilityKeys.length&&availabilityKeys.every(k=>Object.hasOwn(args,k));
    const tasksExact=Object.keys(args).length===tasksKeys.length&&tasksKeys.every(k=>Object.hasOwn(args,k));
    const calendarExact=Object.keys(args).length===calendarKeys.length&&calendarKeys.every(k=>Object.hasOwn(args,k))&&args.calendar_id==='primary'&&Array.isArray(args.attendees)&&args.attendees.length===0&&args.send_updates==='none';
    const ordered=[...(mailExact?[mailKeys]:[]),windowKeys,projectKeys,tasksKeys,...(availabilityExact?[availabilityKeys]:[]),...(calendarExact?[calendarKeys]:[])].find(keys=>Object.keys(args).length===keys.length&&keys.every(k=>Object.hasOwn(args,k)));
    const entries=ordered?ordered.map(k=>[k,args[k]]):Object.entries(args);
    for(const [key,value] of entries){
      const labels=mailExact?{to:'Recipient',subject:'Subject',body:'Message'}:availabilityExact?{calendar_ids:'Checked calendars',time_min:'From (exact)',time_max:'Until (exact)'}:tasksExact?{tasklist_id:'Task list ID',title:'Literal title',due_date:'Due date (date only)'}:calendarExact?{summary:'Literal event title',start:'Exact start',end:'Exact end',timezone:'Saved time zone',calendar_id:'Calendar',attendees:'Attendees',send_updates:'Invitations / notifications'}:null;
      const line=node('div');line.append(node('dt','',labels?.[key]||key.replace(/_/g,' ')));
      const display=node('dd');
      if(value!==null&&typeof value==='object')display.append(node('pre','',JSON.stringify(value,null,2)));
      else display.textContent=value===null?'null':String(value);
      line.append(display);section.append(line);
    }
    return section;
  }
  function tasksCreateReceipt(value){
    if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).sort().join(',')!=='externally_verified,operation,provider,provider_accepted,retrieved_at,verified'||value.provider!=='google-tasks-create'||value.operation!=='tasks.task.create'||value.verified!==true||value.provider_accepted!==true||value.externally_verified!==true||typeof value.retrieved_at!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(value.retrieved_at)||!Number.isFinite(Date.parse(value.retrieved_at)))return null;
    const output=node('section','action-result');output.append(node('h4','','Verified creation receipt'),node('p','','Google Tasks accepted creation and the exact new task was independently verified in the approved list.'),node('p','task-meta',`Verified retrieval: ${value.retrieved_at}`),node('p','note','The generic receipt contains no provider task ID. This is saved evidence, not a fresh provider check.'));return output;
  }
  const todoCreateOperation=operation=>operation==='microsoft.todo.task.create';
  const todoCreateId=value=>typeof value==='string'&&value.length<=512&&/^[A-Za-z0-9_+/-]{1,510}={0,2}$/.test(value)&&!/[\r\n]/.test(value)&&/[A-Za-z0-9]/.test(value);
  const todoCreateTitle=value=>typeof value==='string'&&!!value.trim()&&Array.from(value).length<=200&&Array.from(value).every(c=>c==='\u200c'||c==='\u200d'||!/\p{C}/u.test(c));
  const todoCreateDue=value=>typeof value==='string'&&value.length===20&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\dZ$/.test(value)&&value.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(value))&&new Date(value).toISOString().replace('.000Z','Z')===value;
  function todoCreateArgs(value){return !!value&&typeof value==='object'&&!Array.isArray(value)&&['list_id,title','due_utc,list_id,title'].includes(Object.keys(value).sort().join(','))&&todoCreateId(value.list_id)&&todoCreateTitle(value.title)&&(!Object.hasOwn(value,'due_utc')||todoCreateDue(value.due_utc));}
  function todoCreateReceipt(value){
    if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).sort().join(',')!=='externally_verified,operation,provider,provider_accepted,retrieved_at,verified'||value.provider!=='microsoft-todo-create'||!todoCreateOperation(value.operation)||value.verified!==true||value.provider_accepted!==true||value.externally_verified!==true||typeof value.retrieved_at!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(value.retrieved_at)||!Number.isFinite(Date.parse(value.retrieved_at))||new Date(value.retrieved_at).toISOString().slice(0,19)!==value.retrieved_at.slice(0,19))return null;
    const output=node('section','action-result');output.append(node('h4','','Verified creation receipt'),node('p','','Microsoft To Do accepted creation and the exact new task was independently verified in the approved list.'),node('p','task-meta',`Verified retrieval: ${value.retrieved_at}`),node('p','note','The generic receipt contains no provider task ID. This is saved evidence, not a fresh provider check.'));return output;
  }
  function tasksCreateProviderReference(value){
    if(typeof value!=='string'||value.length>256||/[\r\n]/.test(value)||!/^[A-Za-z0-9_-]{1,254}={0,2}$/.test(value))return null;
    const output=node('section','action-result');output.append(node('h4','','Provider task ID'),node('p','task-meta','Exact saved task identity from the current protected write grant.'),node('p','reminder-entry-text',value));return output;
  }
  function retireCombinedDayPlan(){if(currentReview?.combined_day_plan_view){currentReview={...currentReview,combined_day_plan_view:null};renderReview();}}
  function renderReview(){
    actionReviewDeadline?.clear();
    const region=$('studio-action-region');region.replaceChildren();
    const review=currentReview;
    if(!review||!localReview||ended||muted){region.hidden=true;return;}
    region.hidden=false;
    const proposed=review.state==='proposed';
    const replacement=review.replacement,replaceValid=replacement?.version==='studio-reminder-replace-v1'&&review.operation==='reminder.create'&&/^[a-f0-9]{32}$/.test(replacement.original_action_id)&&/^[a-f0-9]{64}$/.test(replacement.original_digest)&&Number.isFinite(replacement.original_due_at)&&typeof replacement.original_text==='string'&&replacement.original_text.trim();
    const canApprove=proposed&&!!actionReviewDeadline&&window.VanceActionReviewDeadline.expired(review)===false&&(!replacement||!!replaceValid);
    region.append(node('p','eyebrow','ACTION REVIEW'),node('h3','',replaceValid?'Replace local reminder':operationLabel(review.operation)));
    const createReceipt=review.operation==='tasks.task.create'?tasksCreateReceipt(review.result):todoCreateOperation(review.operation)?todoCreateReceipt(review.result):null;
    const note=node('p','note',reviewPending?'Waiting for the session to confirm the requested change.':(review.operation==='tasks.task.create'||todoCreateOperation(review.operation))&&review.state==='verified'&&!createReceipt?'Saved creation receipt unavailable in this view.':review.status||stateLabel(review.state));
    note.setAttribute('role','status');region.append(note);
    if(review.state==='proposed')region.append(node('p','note',review.operation==='calendar.cancel'?'This is a destructive change: approving removes the exact selected event from Calendar. No other event, guests or invitations are authorized; no undo is promised.':review.operation==='briefing.prepare'?'Approve only these current briefing categories and source window. The briefing is prepared and saved here. It does not send a message, modify Calendar or change a schedule. Unavailable sources will be labelled.':'Check the exact arguments below. Approval authorizes only this action and its displayed payload; the spoken request alone does not approve it.'));
    const dayPlan=review.combined_day_plan_view;
    const planCalendar=dayPlan?.calendar,planLocal=dayPlan?.local;
    const dayPlanDisplayed=review.operation==='calendar.list'&&(!['complete','partial'].includes(planCalendar?.state)||(review.verified===true&&review.state==='verified'))&&dayPlan?.version==='studio-combined-day-plan-v1'&&dayPlan.action_id===review.action_id&&dayPlan.action_digest===review.digest&&dayPlan.scope===latestScope&&/^\d{4}-\d{2}-\d{2}$/.test(dayPlan.day)&&typeof dayPlan.timezone==='string'&&['complete','partial','stale','unavailable'].includes(planCalendar?.state)&&typeof planCalendar.summary==='string'&&Number.isFinite(Date.parse(planLocal?.snapshot_at))&&typeof planLocal.checklist==='string'&&typeof planLocal.reminders==='string';
    if(dayPlanDisplayed){
      const panel=node('section','action-result');panel.id='studio-combined-day-plan';
      panel.append(node('h4','','Daily plan · '+dayPlan.day),node('p','task-meta','Your saved timezone: '+dayPlan.timezone));
      const section=(heading,provenance,content)=>{const part=node('section','task-detail day-plan-section'),body=node('p','activity-receipt',content);body.style.whiteSpace='pre-wrap';part.append(node('h4','',heading),node('p','task-meta',provenance),body);return part;};
      const calendarState={complete:'Verified selected calendar page',partial:'Partial selected calendar page',stale:'Stale saved Calendar read',unavailable:'Calendar unavailable'}[planCalendar.state];
      panel.append(section('Calendar events',calendarState+(planCalendar.retrieved_at?' · Retrieved '+planCalendar.retrieved_at:'')+'. Primary calendar only; no availability inferred.',planCalendar.summary));
      panel.append(section('Local checklist','Saved owner-entered dates · current local snapshot '+planLocal.snapshot_at,planLocal.checklist));
      panel.append(section('Local reminders','One-time and recurring schedule records · same local snapshot '+planLocal.snapshot_at,planLocal.reminders));
      panel.append(node('p','note','No work was scheduled. Checklist entries are not completed-work evidence; reminder records are not notification delivery. Open Activity > Local checklist or Reminders > Manage for exact records.'));
      region.append(panel);
    }
    const followup=review.gmail_reply_followup;
    const gmailSourceDisplayed=review.operation==='gmail.read'&&review.verified===true&&review.state==='verified'&&followup&&followup.version==='studio-gmail-reply-display-v1'&&followup.source_action_id===review.action_id&&/^[a-f0-9]{64}$/.test(followup.source_digest)&&/^[a-f0-9]{64}$/.test(followup.receipt_digest)&&typeof followup.recipient==='string'&&typeof followup.subject==='string'&&typeof review.receipt==='string'&&!!review.receipt;
    if(gmailSourceDisplayed){
      const card=node('section','action-result');card.id='studio-gmail-read-source';card.dataset.actionId=review.action_id;card.dataset.sourceDigest=followup.source_digest;card.dataset.receiptDigest=followup.receipt_digest;
      const heading=node('h4','','Verified message'),preview=node('p','activity-receipt',review.receipt),context=node('dl','action-payload');
      preview.id='studio-gmail-read-receipt';preview.style.whiteSpace='pre-wrap';context.append(node('dt','','Reply recipient'),node('dd','',followup.recipient),node('dt','','Original subject'),node('dd','',followup.subject));
      card.append(heading,preview,context);if(followup.reply_available===true)card.append(node('p','note','Say or type “Reply to that email with: …” to review your exact reply before sending.'));if(followup.calendar_available===true)card.append(node('p','note','Say or type “Create a calendar event from that email” to prepare an exact personal Calendar review. No guests are invited.'));if(remindersEnabled)card.append(node('p','note','Or say “Remind me to reply to that email tomorrow at 3 PM” to review a local follow-up reminder.'));region.append(card);
    }
    if(replaceValid){const old=node('section','task-detail');old.append(node('h4','','Original scheduled reminder'),node('p','reminder-entry-text',replacement.original_text),node('p','task-meta','Original due '+formatDate(replacement.original_due_at)),node('code','task-id',replacement.original_action_id),node('p','note','Approving replaces this exact current local schedule atomically. The original stays scheduled unless the new reminder and retirement both commit.'));region.append(old);}
    region.append(exactPayload(todoCreateOperation(review.operation)&&!todoCreateArgs(review.arguments)?{}:review.arguments));
    const detail=node('p','note',`Action ID: ${review.action_id}${review.expires_at?` · Review expires ${formatDate(review.expires_at)}`:''}`);
    region.append(detail);
    if(review.digest)region.append(node('code','task-id',`Payload digest: ${review.digest}`));
    if(review.error)region.append(node('p','note',`Recorded error: ${String(review.error)}`));
    if(transientOperation(review.operation)&&review.state==='verified'&&transientAudit(review.result,review.operation))region.append(node('p','note','Read verified. Returned metadata is not retained.'));
    if((review.operation==='tasks.task.create'||todoCreateOperation(review.operation))&&review.state==='verified'&&createReceipt)region.append(createReceipt);
    if(!dayPlanDisplayed&&!gmailSourceDisplayed&&review.operation!=='tasks.task.create'&&!todoCreateOperation(review.operation)&&!transientOperation(review.operation)&&review.receipt!==undefined&&review.receipt!==null){
      const output=node('section','action-result');
      output.append(node('h4','',review.verified===true?(review.operation==='reminder.create'?'Saved local schedule':'Verified receipt'):'Recorded receipt'));
      output.append(typeof review.receipt==='string'?node('p','',review.receipt):node('pre','',JSON.stringify(review.receipt,null,2)));region.append(output);
    }
    const inbox=review.gmail_inbox_choices;
    if(review.operation==='gmail.search'&&review.state==='verified'&&review.verified===true&&inbox&&inbox.source_id===review.action_id&&inbox.digest===review.digest&&Array.isArray(inbox.choices)&&inbox.choices.length<=5&&inbox.choices.every(item=>typeof item.id==='string'&&/^[A-Za-z0-9_-]{1,64}$/.test(item.id)&&typeof item.subject==='string'&&typeof item.sender==='string')){
      const section=node('section','task-detail');section.append(node('h4','','Read an email'));
      for(const item of inbox.choices){
        const button=node('button','secondary',item.subject||'(No subject)');button.type='button';button.setAttribute('aria-label','Review reading '+(item.subject||'email'));
        const choice=node('div','task-detail');choice.append(node('p','note',item.sender||'Sender unavailable'),button);section.append(choice);
        button.onclick=()=>{if(currentReview!==review||reviewPending||!canSend()||$('text').value!==''||document.hidden)return;button.disabled=true;sendText('Review selected Gmail message '+JSON.stringify({source_id:inbox.source_id,digest:inbox.digest,message_id:item.id}));};
      }
      if(inbox.choices.length)region.append(section);
    }
    if((!dayPlanDisplayed||['complete','partial'].includes(planCalendar.state))&&review.operation!=='tasks.task.create'&&!todoCreateOperation(review.operation)&&!transientOperation(review.operation)&&review.result!==undefined&&review.result!==null){
      const output=node('details','action-result');
      output.append(node('summary','','Structured result'));
      output.append(node('pre','',JSON.stringify(review.result,null,2)));region.append(output);
    }
    const controls=node('div','action-controls');
    const deadlineButtons=[];
    function add(label,operation,enabled,primary=false){
      const button=node('button',primary?'primary':'',label);button.type='button';button.disabled=!enabled||reviewPending||typeof reviewRequest!=='function'||!ready;
      button.onclick=()=>{
        if(currentReview!==review||button.disabled||ended||muted||typeof reviewRequest!=='function')return;
        // Every approve/cancel button binds the action ID and exact digest
        // captured when its payload was rendered, not a later chat message.
        if((operation==='approve'||operation==='cancel')&&(!proposed||actionReviewDeadline?.allowed(review)!==true))return;
        reviewPending=true;renderReview();
        if(operation==='approve'&&transientOperation(review.operation))beginTransientRead(review);
        if(reviewRequest({operation,action_id:review.action_id,digest:review.digest})===false){
          if(transientOperation(review.operation))clearTransientRead();
          reviewPending=false;currentReview={...review,status:'Review unavailable in this session.'};renderReview();
        }
      };
      controls.append(button);
      if(operation==='approve'||operation==='cancel')deadlineButtons.push(button);
    }
    let deadlineOutput=null,deadlineAnnouncement=null;
    if(proposed){
      deadlineOutput=node('p','action-review-deadline','Review deadline unavailable. Approval is unavailable.');deadlineOutput.setAttribute('aria-live','off');
      deadlineAnnouncement=node('p','sr-only');deadlineAnnouncement.setAttribute('role','status');deadlineAnnouncement.setAttribute('aria-live','polite');
      region.append(deadlineOutput,deadlineAnnouncement);
      if(review.save_draft_available===true&&review.operation==='gmail.send'&&mailDraftsPanel){const later=node('button','secondary','Save draft for later');later.type='button';later.disabled=!canApprove||reviewPending||!mailDraftsBinding?.();later.onclick=()=>{if(currentReview!==review||later.disabled||!mailDraftsBinding?.()||actionReviewDeadline?.allowed(review)!==true)return;if(mailDraftsPanel.save(review.action_id,review.digest)){reviewPending=true;renderReview();}};controls.append(later);deadlineButtons.push(later);}
      add(review.operation==='calendar.cancel'?'Approve event removal':replaceValid?'Approve reminder replacement':'Approve exact action','approve',canApprove,true);add('Cancel action','cancel',canApprove);
    }
    add('Check status','status',Boolean(review.action_id&&review.digest));
    region.append(controls);
    if(proposed&&actionReviewDeadline){actionReviewDeadline.attach({review,output:deadlineOutput,announcement:deadlineAnnouncement,buttons:deadlineButtons,current:()=>currentReview===review&&ready&&localReview&&!ended&&!muted&&!document.hidden});}

  }
  function readReview(value){
    const review=value.review;
    if(!ready||ended||muted||!localReview)return;
    // The authenticated voice controller already binds prepare frames to
    // the current turn; retain the same generation fence at this renderer
    // after scope retirement. Results also need the still-current action.
    if(!Number.isSafeInteger(value.generation)||value.generation!==latestTurnGeneration||value.generation<=reviewGenerationFloor)return;
    if(!review||typeof review.action_id!=='string'||typeof review.digest!=='string'||review.state!=='proposed'||todoCreateOperation(review.operation)&&!todoCreateArgs(review.arguments)){
      clearReview();const region=$('studio-action-region');region.hidden=false;
      region.append(node('p','note','Exact in-app review is unavailable. Do not assume the action ran. Refresh recent work to check its recorded state.'));return;
    }
    clearTransientRead();currentReview={...review};reviewPending=false;renderReview();scheduleRefresh();
  }
  function reviewResult(value){
    if(!currentReview||typeof value.action_id!=='string'||value.action_id!==currentReview.action_id||muted||ended)return;
    let activity=value.activity;
    const unavailable=value.status==='temporary-view-unavailable';
    if(unavailable)clearTransientRead();
    if(todoCreateOperation(currentReview.operation)&&activity){if(activity.operation!==currentReview.operation||!todoCreateArgs(activity.arguments)||!todoCreateArgs(currentReview.arguments)||activity.arguments.list_id!==currentReview.arguments.list_id||activity.arguments.title!==currentReview.arguments.title||activity.arguments.due_utc!==currentReview.arguments.due_utc||activity.state==='verified'&&!todoCreateReceipt(activity.result))return;activity={...activity,receipt:null,result:todoCreateReceipt(activity.result)?activity.result:null,provider_reference:null};}
    if(transientOperation(currentReview.operation)&&activity){activity={...activity,receipt:null,result:transientAudit(activity.result,currentReview.operation)?activity.result:null};if(activity.state!=='verified'&&!['waiting','running','proposed'].includes(activity.state))clearTransientRead();}
    // Activity data is host-supplied; without it retain the recorded state
    // and never imply a verified outcome from a generic status string.
    if(activity&&activity.action_id===currentReview.action_id&&activity.digest===currentReview.digest){
      currentReview={...currentReview,...activity,gmail_reply_followup:activity.gmail_reply_followup||null,gmail_inbox_choices:activity.gmail_inbox_choices||null,combined_day_plan_view:activity.combined_day_plan_view||null,status:unavailable?'The temporary result cannot be shown. Start a fresh reviewed read.':typeof value.status==='string'?value.status:undefined};
    }else{
      currentReview={...currentReview,...(currentReview.combined_day_plan_view?{receipt:null,result:null}:{}),combined_day_plan_view:null,gmail_inbox_choices:null,status:unavailable?'The temporary result cannot be shown. Start a fresh reviewed read.':typeof value.status==='string'?value.status:'Status unavailable'};
    }
    reviewPending=false;renderReview();scheduleRefresh();
    if(currentReview?.operation==='reminder.create'&&currentReview?.verified===true&&manageReminders)requestReminderList(reminderOffset);
  }

  const reminderLabels={scheduled:'Scheduled',due:'Due',acknowledged:'Read',cancelled:'Cancelled',expired:'Expired',invalidated:'Unavailable'};
  function validReminder(value){
    return value&&typeof value.action_id==='string'&&/^[a-f0-9]{32}$/.test(value.action_id)&&
      typeof value.digest==='string'&&/^[a-f0-9]{64}$/.test(value.digest)&&
      typeof value.text==='string'&&value.text.length>0&&value.text.length<=2400&&
      Object.hasOwn(reminderLabels,value.state)&&Number.isFinite(value.due_at)&&Number.isFinite(value.notify_until)&&
      Number.isSafeInteger(value.snooze_revision)&&value.snooze_revision>=0&&value.snooze_revision<2147483647&&
      (value.snoozed_until===null||(value.state==='due'&&value.snooze_revision>0&&Number.isFinite(value.snoozed_until)&&value.snoozed_until<value.notify_until));
  }
  function clearReminders(){
    clearReminderEntry();reminderSeriesPanel?.clear();
    reminderAvailable=false;dueReminders=[];savedReminders=[];manageReminders=false;reminderOffset=0;
    reminderListPending=null;reminderMutation=null;
    $('studio-reminders-panel').hidden=true;
    $('studio-reminder-due').replaceChildren();$('studio-reminder-saved').replaceChildren();
    $('studio-reminder-history').hidden=true;$('studio-reminder-count').hidden=true;
    $('studio-reminder-manage').textContent='Manage';$('studio-reminder-manage').setAttribute('aria-expanded','false');
    text('studio-reminder-status','');text('studio-reminder-history-note','');
  }
  function reminderControlsLive(){return remindersEnabled&&reminderAvailable&&ready&&!muted&&!ended&&typeof reminderRequest==='function';}
  function reminderEntryLive(){
    if(!reminderEntryPanel||!localReview||!reminderControlsLive()||typeof reminderEntryBinding!=='function'||document.hidden||$('studio-room').hidden)return null;
    const zone=$('studio-zone').textContent,b=reminderEntryBinding();
    return b&&typeof zone==='string'&&/^[A-Za-z0-9_+/-]{1,128}$/.test(zone)&&zone!=='Unavailable'&&b.scope===reminderScope&&b.scope===latestScope&&Number.isSafeInteger(b.generation)&&b.generation>=0?{...b,zone}:null;
  }
  function checklistReminderEligible(item){
    const b=reminderEntryLive();
    return !!b&&!!item&&b.scope===item.scope&&b.generation===item.generation&&b.zone===item.timezone;
  }
  function openChecklistReminder(item){
    const b=reminderEntryLive();
    if(!b||!checklistReminderEligible(item)||reminderEntryPanel.active())return false;
    const opened=reminderEntryPanel.open(b.zone,b,{date:item.due_date,text:item.title});
    if(opened)$('studio-reminder-entry-panel').scrollIntoView({block:'center',behavior:'auto'});
    return opened;
  }
  function clearReminderEntry(){reminderEntryPanel?.retire();reminderSeriesPanel?.clearReview();$('studio-reminder-new').setAttribute('aria-expanded','false');}
  function nwsPublicForecastLive(){return nwsPublicForecastPanel&&ready&&!ended&&!muted&&typeof nwsPublicForecastBinding==='function'&&!document.hidden&&!$('studio-room').hidden?nwsPublicForecastBinding():null;}
  function clearNwsPublicForecast(){nwsPublicForecastPanel?.retire();text('studio-nws-public-forecast-status','');}
  function syncNwsPublicForecast(){
    const b=nwsPublicForecastLive();$('studio-nws-public-forecast').hidden=!b;$('studio-nws-public-forecast-open').disabled=!b;
    if(!b&&nwsPublicForecastPanel?.active())clearNwsPublicForecast();else nwsPublicForecastPanel?.sync();
  }
  button('studio-nws-public-forecast-open',()=>{
    if(!nwsPublicForecastLive())return;
    if(nwsPublicForecastPanel.active())clearNwsPublicForecast();else{ clearCrossrefPublicDoi();clearOpenLibraryPublicIsbn();clearLearnPublicDocs();clearWikipediaPublicArticle();text('studio-nws-public-forecast-status','');nwsPublicForecastPanel.open(); }
    syncNwsPublicForecast();syncCrossrefPublicDoi();syncOpenLibraryPublicIsbn();syncLearnPublicDocs();syncWikipediaPublicArticle();
  });
  function crossrefPublicDoiLive(){return crossrefPublicDoiPanel&&ready&&!ended&&!muted&&typeof crossrefPublicDoiBinding==='function'&&!document.hidden&&!$('studio-room').hidden?crossrefPublicDoiBinding():null;}
  function clearCrossrefPublicDoi(){crossrefPublicDoiPanel?.retire();text('studio-crossref-public-doi-status','');}
  function syncCrossrefPublicDoi(){
    const b=crossrefPublicDoiLive();$('studio-crossref-public-doi').hidden=!b;$('studio-crossref-public-doi-open').disabled=!b;
    if(!b&&crossrefPublicDoiPanel?.active())clearCrossrefPublicDoi();else crossrefPublicDoiPanel?.sync();
  }
  button('studio-crossref-public-doi-open',()=>{
    if(!crossrefPublicDoiLive())return;
    if(crossrefPublicDoiPanel.active())clearCrossrefPublicDoi();else{clearNwsPublicForecast();clearOpenLibraryPublicIsbn();clearLearnPublicDocs();clearWikipediaPublicArticle();text('studio-crossref-public-doi-status','');crossrefPublicDoiPanel.open();}
    syncCrossrefPublicDoi();syncOpenLibraryPublicIsbn();syncLearnPublicDocs();syncWikipediaPublicArticle();
  });
  function openLibraryPublicIsbnLive(){return openLibraryPublicIsbnPanel&&ready&&!ended&&!muted&&typeof openLibraryPublicIsbnBinding==='function'&&!document.hidden&&!$('studio-room').hidden?openLibraryPublicIsbnBinding():null;}
  function clearOpenLibraryPublicIsbn(){openLibraryPublicIsbnPanel?.retire();text('studio-openlibrary-public-isbn-status','');}
  function syncOpenLibraryPublicIsbn(){
    const section=$('studio-openlibrary-public-isbn'),btn=$('studio-openlibrary-public-isbn-open');if(!section||!btn)return;
    const b=openLibraryPublicIsbnLive();section.hidden=!b;btn.disabled=!b;
    if(!b&&openLibraryPublicIsbnPanel?.active())clearOpenLibraryPublicIsbn();else openLibraryPublicIsbnPanel?.sync();
  }
  button('studio-openlibrary-public-isbn-open',()=>{
    if(!openLibraryPublicIsbnLive())return;
    if(openLibraryPublicIsbnPanel.active())clearOpenLibraryPublicIsbn();else{clearNwsPublicForecast();clearCrossrefPublicDoi();clearWikipediaPublicArticle();clearLearnPublicDocs();text('studio-openlibrary-public-isbn-status','');openLibraryPublicIsbnPanel.open();}
    syncOpenLibraryPublicIsbn();
  });
  function learnPublicDocsLive(){return learnPublicDocsPanel&&ready&&!ended&&!muted&&typeof learnPublicDocsBinding==='function'&&!document.hidden&&!$('studio-room').hidden?learnPublicDocsBinding():null;}
  function clearLearnPublicDocs(){learnPublicDocsPanel?.retire();if($('studio-learn-public-docs-status'))text('studio-learn-public-docs-status','');}
  function syncLearnPublicDocs(){
    const section=$('studio-learn-public-docs'),btn=$('studio-learn-public-docs-open');if(!section||!btn)return;
    const b=learnPublicDocsLive();section.hidden=!b;btn.disabled=!b;
    if(!b&&learnPublicDocsPanel?.active())clearLearnPublicDocs();else learnPublicDocsPanel?.sync();
  }
  button('studio-learn-public-docs-open',()=>{
    if(!learnPublicDocsLive())return;
    if(learnPublicDocsPanel.active())clearLearnPublicDocs();else{clearNwsPublicForecast();clearCrossrefPublicDoi();clearWikipediaPublicArticle();clearOpenLibraryPublicIsbn();text('studio-learn-public-docs-status','');learnPublicDocsPanel.open();}
    syncLearnPublicDocs();
  });
  function wikipediaPublicArticleLive(){return wikipediaPublicArticlePanel&&ready&&!ended&&!muted&&typeof wikipediaPublicArticleBinding==='function'&&!document.hidden&&!$('studio-room').hidden?wikipediaPublicArticleBinding():null;}
  function clearWikipediaPublicArticle(){wikipediaPublicArticlePanel?.retire();text('studio-wikipedia-public-article-status','');}
  function syncWikipediaPublicArticle(){const visible=ready&&!ended&&!muted&&!document.hidden&&!$('studio-room').hidden&&wikipediaPublicArticleVisibility?.()===true;const b=wikipediaPublicArticleLive();$('studio-wikipedia-public-article').hidden=!visible;$('studio-wikipedia-public-article-open').disabled=!b;$('studio-wikipedia-public-article-availability').hidden=!visible||wikipediaPublicArticleConfigured?.()===true;if(!b&&wikipediaPublicArticlePanel?.active())clearWikipediaPublicArticle();else wikipediaPublicArticlePanel?.sync();}
  button('studio-wikipedia-public-article-open',()=>{if(!wikipediaPublicArticleLive())return;if(wikipediaPublicArticlePanel.active())clearWikipediaPublicArticle();else{clearCrossrefPublicDoi();clearOpenLibraryPublicIsbn();clearLearnPublicDocs();clearNwsPublicForecast();text('studio-wikipedia-public-article-status','');wikipediaPublicArticlePanel.open();}syncWikipediaPublicArticle();});
  function checklistComposerNotice(message='',original=null){
    localChecklistComposerText=original;
    const line=$('studio-local-checklist-composer-status');line.textContent=message;line.hidden=!message;
  }
  function prepareLocalChecklistComposer(original){
    if(!window.VanceLocalChecklist?.recognizeComposer(original))return false;
    const input=$('text');if(input.value!==original)return true;
    if(!window.VanceLocalChecklist.composerDraft(original)){
      checklistComposerNotice('Enter an exact title and optional planning date (today, tomorrow or YYYY-MM-DD). Nothing was saved.',original);return true;
    }
    checklistComposerNotice('Opening the local checklist draft. Nothing has been saved.',original);
    const sent=localChecklistPanel?.prepare(original,{
      getComposer:()=>input.value,
      onOpened:expected=>{
        if(input.value!==expected)return;
        checklistComposerNotice();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));
        $('studio-local-checklist').scrollIntoView({block:'center',behavior:'auto'});
      },
      onFailed:message=>{if(input.value===original)checklistComposerNotice(message||'The checklist draft was not opened. Nothing was saved.',original);}
    })===true;
    if(!sent)checklistComposerNotice('The local checklist draft is unavailable in this session. Nothing was saved. Your message remains.',original);
    return true;
  }
  function syncLocalChecklistComposer(){
    localChecklistPanel?.sync();
    if(localChecklistComposerText!==null&&($('text').value!==localChecklistComposerText||document.hidden||ended))checklistComposerNotice();
  }
  function openPublicResearchReview(details){
    const selected={
      'crossref-doi':{panel:crossrefPublicDoiPanel,binding:crossrefPublicDoiLive,section:'studio-crossref-public-doi'},
      'openlibrary-isbn':{panel:openLibraryPublicIsbnPanel,binding:openLibraryPublicIsbnLive,section:'studio-openlibrary-public-isbn'},
      'learn-docs':{panel:learnPublicDocsPanel,binding:learnPublicDocsLive,section:'studio-learn-public-docs'},
      'wikipedia-article':{panel:wikipediaPublicArticlePanel,binding:wikipediaPublicArticleLive,section:'studio-wikipedia-public-article'},
      'nws-forecast':{panel:nwsPublicForecastPanel,binding:nwsPublicForecastLive,section:'studio-nws-public-forecast'}
    }[details?.kind];
    const b=selected?.binding();if(!b||!selected.panel||b.scope!==details.scope||b.generation!==details.generation)return false;
    // Only fill the already-reviewed public panel entry. Review and explicit
    // public-target consent remain separate owner clicks.
    clearNwsPublicForecast();clearCrossrefPublicDoi();clearOpenLibraryPublicIsbn();clearLearnPublicDocs();clearWikipediaPublicArticle();
    const opened=selected.panel.open(details.args)===true;
    if(opened){$(selected.section).scrollIntoView({block:'center',behavior:'auto'});syncNwsPublicForecast();syncCrossrefPublicDoi();syncOpenLibraryPublicIsbn();syncLearnPublicDocs();syncWikipediaPublicArticle();}
    return opened;
  }
  function syncReminderEntry(){
    const b=reminderEntryLive();if(!b&&reminderEntryPanel?.active())clearReminderEntry();else reminderEntryPanel?.sync();
    const button=$('studio-reminder-new');button.disabled=!b;button.setAttribute('aria-expanded',String(!!reminderEntryPanel?.active()));
  }
  function calendarEntryLive(){return calendarEntryPanel&&ready&&!ended&&!muted&&!document.hidden&&!$('studio-room').hidden&&typeof calendarEntryBinding==='function'?calendarEntryBinding():null;}
  function checklistCalendarEligible(item){
    const b=calendarEntryLive();
    return !!b&&!!item&&!calendarEntryPanel.active()&&b.scope===item.scope&&b.generation===item.generation&&b.zone===item.timezone&&window.VanceCalendarEntryPanel?.validPrefill({title:item.title,due_date:item.due_date})===true;
  }
  function openChecklistCalendar(item){
    const b=calendarEntryLive();
    if(!b||!checklistCalendarEligible(item))return false;
    const opened=calendarEntryPanel.open(b,{title:item.title,due_date:item.due_date});
    if(opened){syncCalendarEntry();$('studio-calendar-entry-panel').scrollIntoView({block:'center',behavior:'auto'});}
    return opened;
  }
  function clearCalendarEntry(){calendarCancelPanel?.clear();calendarEntryPanel?.retire();text('studio-calendar-entry-status','');$('studio-calendar-entry-open').setAttribute('aria-expanded','false');}
  function syncCalendarEntry(){
    const b=calendarEntryLive();$('studio-calendar-entry-control').hidden=!b;$('studio-calendar-entry-open').disabled=!b;
    if(!b&&(calendarEntryPanel?.active()||calendarCancelPanel?.active()))clearCalendarEntry();else{calendarEntryPanel?.sync();calendarCancelPanel?.sync();}
  }
  button('studio-calendar-entry-open',()=>{
    const b=calendarEntryLive();if(!b)return;
    if(calendarEntryPanel.active())clearCalendarEntry();else{text('studio-calendar-entry-status','');calendarEntryPanel.open(b);}
    syncCalendarEntry();
  });
  // Normal owner-only explicit To Do form. IDs stay in one current RAM slot;
  // option labels and values never disclose the complete opaque ID.
  const todoField=id=>$('studio-todo-create-'+id);
  function todoCreateLive(){return ready&&!ended&&!muted&&!document.hidden&&!$('studio-room').hidden&&typeof todoCreateBinding==='function'?todoCreateBinding():null;}
  function todoCreateCurrent(s,b=todoCreateLive()){return !!s&&s===todoCreateSelection&&!!b&&s.scope===b.scope&&s.generation===b.generation;}
  function clearTodoCreateEntry(message=''){
    todoCreateSelection=null;clearTimeout(todoCreateTimer);todoCreateTimer=null;
    todoField('entry-panel').hidden=true;todoField('fields').hidden=true;todoField('review').hidden=true;todoField('open').setAttribute('aria-expanded','false');
    todoField('list').replaceChildren();todoField('list').value='';todoField('title').value='';todoField('due').value='';todoField('reviewed-list').textContent='';todoField('reviewed-title').textContent='';todoField('reviewed-due').textContent='';text('studio-todo-create-list-status','');text('studio-todo-create-status',message);
  }
  function syncTodoCreateEntry(){const b=todoCreateLive();todoField('control').hidden=!b;todoField('open').disabled=!b;if(todoCreateSelection&&!todoCreateCurrent(todoCreateSelection,b))clearTodoCreateEntry();}
  function todoCreateOpen(){
    const b=todoCreateLive();if(!b)return;
    if(todoCreateSelection){clearTodoCreateEntry();return;}
    clearTasksCreateEntry();const request=connectionNonce();if(typeof request!=='string'||request.length!==24||/[^a-f0-9]/.test(request))return;
    const s={scope:b.scope,generation:b.generation,request,phase:'loading',ids:[],reviewed:null};todoCreateSelection=s;todoField('entry-panel').hidden=false;todoField('open').setAttribute('aria-expanded','true');text('studio-todo-create-list-status','Reading saved, separately write-admitted list IDs…');
    if(b.previousUncertain)text('studio-todo-create-status','The previous task outcome is uncertain. Do not repeat an identical task.');
    if(todoCreateRequest({scope:s.scope,generation:s.generation,request})!==true){clearTodoCreateEntry('Saved lists are unavailable. Nothing was prepared.');return;}
    todoCreateTimer=setTimeout(()=>{if(todoCreateSelection===s&&s.phase==='loading')clearTodoCreateEntry('Saved lists could not be confirmed. Nothing was prepared.');},8000);
  }
  function todoCreateReceive(frame){
    const s=todoCreateSelection;if(!todoCreateCurrent(s)||s.phase!=='loading'||!frame||Object.keys(frame).sort().join(',')!=='generation,request,scope,type,view'||frame.type!=='studio-todo-create-lists'||frame.scope!==s.scope||frame.generation!==s.generation||frame.request!==s.request)return;
    clearTimeout(todoCreateTimer);todoCreateTimer=null;s.request=null;
    const ids=frame.view?.list_ids;if(!frame.view||Object.keys(frame.view).sort().join(',')!=='list_ids'||!Array.isArray(ids)||ids.length<1||ids.length>8||!ids.every(todoCreateId)||new Set(ids).size!==ids.length){clearTodoCreateEntry('No exact write-admitted To Do list could be confirmed. Nothing was prepared.');return;}
    s.ids=[...ids];s.phase='entry';const select=todoField('list'),choose=node('option','','Choose a saved list');choose.value='';choose.disabled=true;choose.selected=true;select.replaceChildren(choose);
    ids.forEach((value,i)=>{const option=node('option','',`List ${i+1} · …${value.length>6?value.slice(-6):'•••'}`);option.value=String(i+1);select.append(option);});select.value='';todoField('fields').hidden=false;text('studio-todo-create-list-status',`${ids.length} saved write-admitted ${ids.length===1?'list':'lists'} · local metadata, not a live read`);select.focus();
  }
  function todoCreateInput(s){const index=todoField('list').value,title=todoField('title').value,due=todoField('due').value;if(!/^[1-8]$/.test(index))return null;const args={list_id:s.ids[Number(index)-1],title,...(due!==''?{due_utc:due}:{})};return todoCreateArgs(args)?args:null;}
  function todoCreateEdit(){const s=todoCreateSelection;if(!todoCreateCurrent(s)||s.phase!=='review')return;s.phase='entry';s.reviewed=null;todoField('review').hidden=true;todoField('fields').hidden=false;todoField('reviewed-list').textContent='';todoField('reviewed-title').textContent='';todoField('reviewed-due').textContent='';todoField('title').focus();}
  function todoCreatePreview(){const s=todoCreateSelection;if(!todoCreateCurrent(s)||s.phase!=='entry')return;const args=todoCreateInput(s);if(!args){text('studio-todo-create-status','Choose a saved list, enter a nonblank literal title and a valid optional exact UTC date-time.');return;}s.reviewed=args;s.phase='review';todoField('fields').hidden=true;todoField('review').hidden=false;todoField('reviewed-list').textContent=args.list_id;todoField('reviewed-title').textContent=args.title;todoField('reviewed-due').textContent=args.due_utc?'Due UTC: '+args.due_utc:'No due time';text('studio-todo-create-status','');todoField('prepare').focus();}
  function todoCreatePrepareCommand(){const s=todoCreateSelection;if(!todoCreateCurrent(s)||s.phase!=='review')return;const args=todoCreateInput(s);if(!args||JSON.stringify(args)!==JSON.stringify(s.reviewed)){todoCreateEdit();return;}
    const command='Create Microsoft To Do task '+JSON.stringify(s.reviewed);if(todoCreatePrepare(command)!==true){text('studio-todo-create-status','Nothing was prepared. Keep the unsent composer draft or clear it before preparing this task.');return;}
    clearTodoCreateEntry('Exact task prepared in chat. Review the composer and send only when ready.');
  }
  button('studio-todo-create-open',todoCreateOpen);button('studio-todo-create-preview',todoCreatePreview);button('studio-todo-create-prepare',todoCreatePrepareCommand);button('studio-todo-create-edit',todoCreateEdit);
  for(const id of ['close','cancel-entry','cancel-review'])button('studio-todo-create-'+id,()=>clearTodoCreateEntry());
  for(const id of ['list','title','due'])todoField(id).addEventListener('input',()=>{if(todoCreateSelection?.phase==='review')todoCreateEdit();});
  function tasksCreateEntryLive(){return tasksCreateEntryPanel&&ready&&!ended&&!muted&&!document.hidden&&!$('studio-room').hidden&&typeof tasksCreateEntryBinding==='function'?tasksCreateEntryBinding():null;}
  function tasksCreateDraftLive(){return tasksCreateEntryPanel&&ready&&!ended&&!muted&&!document.hidden&&!$('studio-room').hidden&&typeof tasksCreateDraftBinding==='function'?tasksCreateDraftBinding():null;}
  function clearTasksCreateDraft(){tasksCreateDraftCandidate=null;const root=$('studio-tasks-create-draft');if(root){root.replaceChildren();root.hidden=true;}}
  function syncTasksCreateDraft(){
    if(!tasksCreateDraftCandidate)return;
    const live=tasksCreateDraftLive(),draft=tasksCreateDraftCandidate;
    if(!live||live.scope!==draft.scope||live.generation!==draft.generation){clearTasksCreateDraft();return;}
    const edit=$('studio-tasks-create-draft-edit'),b=tasksCreateEntryLive();if(edit)edit.disabled=!b||b.scope!==draft.scope||b.generation!==draft.generation;
  }
  function offerTasksCreateDraft(value){
    clearTasksCreateDraft();const b=tasksCreateDraftLive(),root=$('studio-tasks-create-draft');
    const draft=window.VanceTasksCreateEntryPanel?.suggestion(value,b);if(!draft||!root)return;
    tasksCreateDraftCandidate=draft;
    const edit=node('button','primary','Edit task draft');edit.id='studio-tasks-create-draft-edit';edit.type='button';
    const dismiss=node('button','text-button','Dismiss');dismiss.type='button';dismiss.onclick=()=>{if(tasksCreateDraftCandidate===draft&&dismiss.isConnected)clearTasksCreateDraft();};
    edit.onclick=()=>{
      const current=tasksCreateEntryLive();if(tasksCreateDraftCandidate!==draft||!edit.isConnected||!current||current.scope!==draft.scope||current.generation!==draft.generation)return;
      clearTasksCreateDraft();text('studio-tasks-create-status','');
      if(tasksCreateEntryPanel.open(current,draft))workspaceNavigation?.buttons.find(item=>item.key==='activity')?.item.click();
      syncTasksCreateEntry();
    };
    const controls=node('div','controls');controls.append(edit,dismiss);
    root.replaceChildren(node('p','eyebrow','SUGGESTED TASK'),node('h3','','Google Tasks draft'),node('p','reminder-entry-text',draft.title),node('p','task-meta',draft.due_date===null?'No due date suggested':`Suggested due date: ${draft.due_date} (date only)`),node('p','note','Nothing has been created. Edit the wording or date, choose an admitted list, and request a separate exact review.'),controls);root.hidden=false;syncTasksCreateDraft();
  }
  function clearTasksCreateEntry(){clearTodoCreateEntry();clearTasksCreateDraft();tasksCreateEntryPanel?.retire();text('studio-tasks-create-status','');$('studio-tasks-create-open').setAttribute('aria-expanded','false');}
  function syncTasksCreateEntry(){
    const b=tasksCreateEntryLive();$('studio-tasks-create-control').hidden=!b;$('studio-tasks-create-open').disabled=!b;
    if(!b&&tasksCreateEntryPanel?.active())clearTasksCreateEntry();else tasksCreateEntryPanel?.sync();
    syncTasksCreateDraft();
  }
  button('studio-tasks-create-open',()=>{
    const b=tasksCreateEntryLive();if(!b)return;
    if(tasksCreateEntryPanel.active())clearTasksCreateEntry();else{clearTasksCreateDraft();text('studio-tasks-create-status',b.previousUncertain?'The previous task outcome is uncertain. Start a distinct task only; use Check status for the previous task.':'');tasksCreateEntryPanel.open(b);}
    syncTasksCreateEntry();
  });
  button('studio-reminder-new',()=>{
    const b=reminderEntryLive();if(!b)return;
    if(reminderEntryPanel.active())clearReminderEntry();else reminderEntryPanel.open(b.zone,b);
    syncReminderEntry();reminderSeriesPanel?.sync();
  });
  function reminderReplacementSelection(row){
    const b=reminderEntryLive(),offer=window.VanceReminderEntryPanel?.replacement(row?.replacement_offer);
    if(!b||!manageReminders||reminderMutation||!offer||row.state!=='scheduled'||row.action_id!==offer.action_id||row.digest!==offer.digest||row.text!==offer.text||row.due_at!==offer.due_at||offer.timezone!==b.zone||!savedReminders.some(r=>r.action_id===row.action_id&&r.digest===row.digest&&r.state==='scheduled'&&JSON.stringify(r.replacement_offer)===JSON.stringify(offer)))return null;
    return {offer,binding:b};
  }
  function reminderItem(row){
    const item=node('li'),line=node('div','task-line'),title=node('span','task-name','Local reminder');
    const snoozed=row.snoozed_until!==null;
    const badge=node('span','task-state',snoozed?'Snoozed':row.state==='cancelled'&&typeof row.replaced_by==='string'&&/^[a-f0-9]{32}$/.test(row.replaced_by)?'Replaced':reminderLabels[row.state]);badge.dataset.state=snoozed?'snoozed':row.state;line.append(title,badge);
    item.dataset.actionId=row.action_id;item.append(line,node('p','reminder-text',row.text),node('p','task-meta',`Scheduled for ${formatDate(row.due_at)}`));
    if(row.state==='expired')item.append(node('p','note','The local notice window ended without a read acknowledgment.'));
    if(row.state==='due'&&row.due_recorded_at)item.append(node('p','task-meta',`Due notice saved ${formatDate(row.due_recorded_at)}`));
    if(snoozed)item.append(node('p','task-meta',`Same notice can return ${formatDate(row.snoozed_until)}`));
    const controls=node('div','controls');
    const exactVisibleDue=()=>dueReminders.some(r=>r.action_id===row.action_id&&r.digest===row.digest&&r.state==='due'&&r.snoozed_until===null&&r.snooze_revision===row.snooze_revision);
    function add(label,operation,minutes){
      const control=node('button','',label);control.type='button';control.disabled=!reminderControlsLive()||!!reminderMutation;
      const scope=reminderScope;
      control.onclick=()=>{
        if(!control.isConnected||!reminderControlsLive()||reminderMutation||scope!==reminderScope)return;
        if(![...dueReminders,...savedReminders].some(r=>r.action_id===row.action_id&&r.digest===row.digest&&r.state===row.state))return;
        if(operation==='snooze'&&!exactVisibleDue())return;
        reminderMutation={operation,scope,action_id:row.action_id,digest:row.digest};
        if(operation==='snooze')Object.assign(reminderMutation,{revision:row.snooze_revision,minutes});
        text('studio-reminder-status','Updating local reminder…');renderReminders();
        if(reminderRequest(reminderMutation)===false){reminderMutation=null;text('studio-reminder-status','This reminder is unavailable in the current session.');renderReminders();}
      };
      controls.append(control);
    }
    if(row.state==='due')add('Mark read','ack');
    if(row.state==='due'&&!snoozed&&exactVisibleDue()){
      add('Snooze 10 min','snooze',10);add('Snooze 1 hour','snooze',60);
    }
    const selected=reminderReplacementSelection(row);if(selected){const edit=node('button','secondary','Edit reminder');edit.type='button';edit.onclick=()=>{const current=reminderReplacementSelection(row);if(!current||JSON.stringify(current)!==JSON.stringify(selected)||!edit.isConnected||reminderEntryPanel.active())return;if(reminderEntryPanel.openReplacement(current.binding.zone,current.binding,current.offer)){$('studio-reminder-entry-panel').scrollIntoView({block:'center'});syncReminderEntry();}};controls.append(edit);}
    if(row.state==='scheduled'||row.state==='due')add('Cancel reminder','cancel');
    if(controls.childElementCount)item.append(controls);
    return item;
  }
  function renderReminders(){
    if(!remindersEnabled||!reminderAvailable||!ready||muted||ended){clearReminders();return;}
    $('studio-reminders-panel').hidden=false;
    const count=$('studio-reminder-count');count.hidden=!dueReminders.length;count.textContent=dueReminders.length===25?'25+':String(dueReminders.length);
    text('studio-reminder-note',dueReminders.length?'Due notices':'No visible due notices. Quiet hours or snooze may hold reminders.');
    $('studio-reminder-due').replaceChildren(...dueReminders.map(reminderItem));
    const manage=$('studio-reminder-manage');manage.disabled=!reminderControlsLive();manage.textContent=manageReminders?'Close':'Manage';
    manage.setAttribute('aria-expanded',String(manageReminders));
    $('studio-reminder-history').hidden=!manageReminders;
    $('studio-reminder-saved').replaceChildren(...savedReminders.map(reminderItem));
    $('studio-reminder-refresh').disabled=!reminderControlsLive()||!!reminderListPending;
    $('studio-reminder-prev').disabled=!reminderControlsLive()||!!reminderListPending||reminderOffset===0;
    $('studio-reminder-next').disabled=!reminderControlsLive()||!!reminderListPending||savedReminders.length<25||reminderOffset>=10000;
    syncReminderEntry();reminderSeriesPanel?.sync();
  }
  function requestReminderList(offset){
    if(!manageReminders||!reminderControlsLive()||reminderListPending||!Number.isSafeInteger(offset)||offset<0||offset>10000)return;
    reminderListPending={scope:reminderScope,offset};text('studio-reminder-history-note','Reading saved reminders…');renderReminders();
    if(reminderRequest({operation:'list',...reminderListPending})===false){reminderListPending=null;text('studio-reminder-history-note','Saved reminders unavailable.');renderReminders();}
  }
  button('studio-reminder-manage',()=>{
    if(!reminderControlsLive())return;
    manageReminders=!manageReminders;savedReminders=[];reminderOffset=0;reminderListPending=null;
    renderReminders();if(manageReminders)requestReminderList(0);
  });
  button('studio-reminder-refresh',()=>requestReminderList(reminderOffset));
  button('studio-reminder-prev',()=>requestReminderList(Math.max(0,reminderOffset-25)));
  button('studio-reminder-next',()=>requestReminderList(reminderOffset+25));
  function readReminderProjection(value){
    if(!remindersEnabled||!ready||muted||ended)return;
    if(value.scope===null){clearReminders();return;}
    if(!Number.isSafeInteger(value.scope)||value.scope<latestScope||value.scope<reminderScope)return;
    if(value.scope!==reminderScope){clearReminders();reminderScope=value.scope;}
    if(!Array.isArray(value.notifications)){clearReminders();return;}
    const previous=JSON.stringify(dueReminders.map(r=>[r.action_id,r.digest,r.due_recorded_at,r.snooze_revision]));
    reminderAvailable=true;dueReminders=value.notifications.slice(0,25).filter(r=>validReminder(r)&&r.state==='due'&&r.snoozed_until===null);
    // An explicitly opened history may stay visible while a due notice
    // arrives. Match the same exact action rather than showing it both
    // "Scheduled" and "Due" until the next manual refresh.
    savedReminders=savedReminders.map(row=>dueReminders.find(r=>r.action_id===row.action_id&&r.digest===row.digest)||row);
    renderReminders();
    if(manageReminders&&previous!==JSON.stringify(dueReminders.map(r=>[r.action_id,r.digest,r.due_recorded_at,r.snooze_revision])))requestReminderList(reminderOffset);
  }
  function readReminderList(value){
    if(!reminderControlsLive()||!manageReminders||!reminderListPending||value.scope!==reminderScope||value.offset!==reminderListPending.offset)return;
    reminderListPending=null;reminderOffset=value.offset;
    savedReminders=Array.isArray(value.reminders)?value.reminders.slice(0,25).filter(validReminder):[];
    text('studio-reminder-history-note',Array.isArray(value.reminders)?savedReminders.length?`Showing saved reminders ${reminderOffset+1}–${reminderOffset+savedReminders.length}.`:'No saved reminders on this page.':'Saved reminders unavailable in this context.');
    renderReminders();
  }
  function reminderResult(value){
    const pending=reminderMutation;
    if(!pending||!reminderControlsLive()||value.scope!==reminderScope||value.operation!==pending.operation||value.action_id!==pending.action_id||value.digest!==pending.digest)return;
    if(pending.operation==='snooze'&&(value.revision!==pending.revision||value.minutes!==pending.minutes))return;
    reminderMutation=null;
    const status={acknowledged:'Marked read.',cancelled:'Local reminder cancelled.',expired:'This reminder’s notice window has ended.',snoozed:'Snoozed. The same local notice can return after the selected delay.',stale:'The reminder changed. Check its current saved status.','window-too-short':'Not enough time remains in this reminder’s original notice window.'}[value.status]||'The reminder could not be updated. Check its saved status.';
    text('studio-reminder-status',status);
    if(['acknowledged','cancelled','expired'].includes(value.status)){
      dueReminders=dueReminders.filter(r=>r.action_id!==value.action_id);
      savedReminders=savedReminders.map(r=>r.action_id===value.action_id?{...r,state:value.status,snoozed_until:null}:r);
    }else if(value.status==='snoozed'){
      // Re-read the exact server-resolved timestamp; do not invent a resume
      // time from the browser clock or treat the snooze as a read receipt.
      dueReminders=dueReminders.filter(r=>r.action_id!==value.action_id);
      savedReminders=savedReminders.filter(r=>r.action_id!==value.action_id);
    }
    renderReminders();if(manageReminders)requestReminderList(reminderOffset);
  }
  function memoryLive(){return memoryEnabled&&memoryContextReady&&ready&&!muted&&!ended&&!$('send').disabled&&latestScope>=0&&typeof memoryRequest==='function'&&typeof mediaIdle==='function'&&mediaIdle();}

  const directoryStateLabels={connected:'Saved authorization',disconnected:'Not connected','not-configured':'Setup needed',unavailable:'Verification unavailable'};
  const knownSetupDependency=Object.freeze({'outlook-contacts-read':'provider-policy-and-admission','microsoft-teams-read':'provider-policy-and-admission','mastodon-read':'provider-policy-and-admission','vimeo-read':'provider-policy-and-admission','smartsheet-read':'provider-policy-and-admission','zotero-read':'provider-policy-and-admission','wrike-read':'provider-policy-and-admission','microsoft-lists-read':'provider-policy-and-admission','sentry-read':'provider-policy-and-admission','microsoft-shifts-read':'provider-policy-and-admission','microsoft-planner-read':'provider-policy-and-admission','youtube-read':'provider-policy-and-admission','google-search-console-read':'provider-policy-and-admission','google-analytics-read':'provider-policy-and-admission','confluence-read':'provider-policy-and-admission','box-read':'provider-policy-and-admission','monday-read':'provider-policy-and-admission','miro-read':'provider-policy-and-admission','calendly-read':'provider-policy-and-admission','jira-read':'provider-policy-and-admission','hubspot-read':'provider-policy-and-admission','zoom-read':'provider-policy-and-admission','figma-read':'provider-policy-and-admission','todoist-read':'provider-policy-and-admission','airtable-read':'provider-policy-and-admission','google-classroom-read':'provider-policy-and-admission','microsoft-onenote-read':'provider-policy-and-admission','trello-read':'provider-policy-and-admission','gitlab-read':'provider-policy-and-admission','google-forms-read':'provider-policy-and-admission','google-chat-read':'provider-policy-and-admission','discord-read':'signed-interaction-relay','slack-read':'private-https-redirect'});
  const setupDependencyLabels=Object.freeze({'provider-policy-and-admission':'Provider policy, app admission and consent required.','signed-interaction-relay':'Approved signed interaction relay required.','private-https-redirect':'Private HTTPS redirect host required.'});
  function directorySetupDependency(namespace,declared){
    // Exact host metadata, never an arbitrary reason or a live status. The
    // closed local list also conservatively covers older snapshots without
    // this field; malformed/foreign declarations cannot unlock setup.
    const expected=Object.hasOwn(knownSetupDependency,namespace)?knownSetupDependency[namespace]:null;
    return declared===expected?declared:expected;
  }
  const setupBlocked=entry=>!!entry&&directorySetupDependency(entry.namespace,entry.setup_dependency)!==null;
  const authorizationLabel=(entry,state)=>setupBlocked(entry)&&state==='not-configured'?'Not configured':directoryStateLabels[state];

  const defaultDirectoryGroups=[{id:'work',label:'Work & planning'},{id:'school',label:'School'},{id:'developer',label:'Developer'}];
  const setupGuides={
    notion:{
      title:'Connect Notion',
      intro:'Notion setup is a separate owner-local OAuth flow. It is not launched or executed from Studio.',
      steps:[
        'In the Notion Developer portal create a standard OAuth integration with Read content only, no template or other capabilities. Register the exact local callback accepted by the portal.',
        'Use the existing local owner configuration and exact page UUIDs. Preserve the separate Notion encryption key; the secure local launcher can save missing client values outside Git.',
        'Close Studio, open a private PowerShell terminal in the VANCE checkout, and run the template after replacing its placeholders. Review Read Only consent and the exact workspace, bot and page IDs before saving.',
      ],
      command:'.\\ops\\vance-notion-setup.ps1 -Config <local-config> -Account <owner-id> -PageId <page-uuid>',
      note:'For genuinely new empty Notion state only, add -InitializeEncryptionKey and -SaveClientCredentials. An existing grant requires its original key; use -ReplaceExisting only for an intentional reviewed replacement. Read docs/notion-owner-setup.md.',
    },
    'microsoft-todo':{
      title:'Connect Microsoft To Do',
      intro:'Microsoft sign-in and list selection run only in the explicit owner-local setup terminal.',
      steps:[
        'Register a Microsoft Entra desktop/public client for the intended account type, with the exact localhost callback documented in the setup record. Configure only delegated User.Read and Tasks.Read.',
        'Enable the narrow Microsoft To Do profile in the existing owner configuration with its own protected encryption key. Do not provide a client secret or paste credentials into Studio.',
        'Close Studio and use a private PowerShell terminal in the checkout. Replace the placeholders; use consumer only for a personal account, or the exact tenant UUID for work or school. Review the actual consent and selected owned list IDs before saving.',
      ],
      command:'.\\ops\\vance-microsoft-todo-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <app-id> -TenantId <tenant-or-consumer> -DiscoverOwnedLists',
      note:'Use -ExactListIds instead of discovery for known exact list IDs. Only genuinely new empty state may use -InitializeEncryptionKey. Read docs/microsoft-todo-setup.md. Setup does not imply live task reachability.',
    },
    'google-sheets':{
      title:'Connect Google Sheets',
      intro:'A separate owner-local authorization for exact spreadsheet reads. Gmail, Calendar, Drive and Docs grants are not reused.',
      steps:[
        'In the intended Google Cloud project enable the Sheets API and register a distinct Desktop OAuth client. Keep the JSON file outside Git. Do not enable billing.',
        'Enable the narrow google_sheets profile with its own encryption key in your local VANCE configuration. Choose the intended Google email and exact spreadsheet IDs; do not paste credentials into Studio.',
        'Close Studio and run the local setup command. Review the read-only scope and exact admitted spreadsheet IDs in the terminal; the browser handles Google consent. Verify the same identity and exact file metadata before saving.',
      ],
      command:'.\\ops\\vance-google-sheets-setup.ps1 -Config <local-config> -Account <owner-id> -SpreadsheetId <file-id> -ExpectedEmail <google-email>',
      note:'Use a distinct existing encryption key, or create one only for genuinely new empty Sheets state. An expired grant requires new explicit consent; the online token is not refreshed. Read docs/google-sheets-portable-read.md. Setup does not imply a verified cell read.',
    },
    'google-contacts':{
      title:'Connect Google Contacts',
      intro:'Choose exact contact records in a private local setup. This does not select or authorize a message recipient.',
      steps:[
        'Enable Google People API and register a distinct Desktop OAuth client in the intended Google Cloud project. Keep the client JSON outside Git; do not enable billing.',
        'Enable the separate google_contacts profile with its own protected key and exact intended Google email. Do not enter credentials into Studio.',
        'Close Studio and run the private terminal picker. After separate consent and query review, enter a literal name and select from at most 10 masked candidates. Review exact records again before saving. No name search runs in Studio or authorizes sending.',
      ],
      command:'.\\ops\\vance-google-contacts-setup.ps1 -Config <local-config> -Account <owner-id> -ExpectedEmail <google-email> -PickContact',
      note:'If you already know the exact resource/source IDs, replace -PickContact with -ContactBinding <resource=source-id>. A separate protected key is required. No contact is imported or recipient selected automatically. Read docs/google-contacts-setup-picker.md.',
    },
    'google-tasks':{
      title:'Connect Google Tasks',
      intro:'Admit one or more exact task lists in private setup. Task contents stay outside the setup picker.',
      steps:[
        'Enable the Google Tasks API and register a distinct Desktop OAuth client. Keep client credentials outside Git and billing disabled.',
        'Enable the separate google_tasks profile with its own protected key and intended Google email.',
        'Close Studio. Use the reviewed private-terminal picker for at most 20 list metadata entries; choose exact IDs and review them again before saving. No task contents, modifications or local imports during setup.',
      ],
      command:'.\\ops\\vance-google-tasks-setup.ps1 -Config <local-config> -Account <owner-id> -ExpectedEmail <google-email> -PickTaskLists',
      note:'For known exact IDs, replace -PickTaskLists with -TaskListId <list-id>. This is a separate read-only connection, not local reminders. Read docs/google-tasks-owner-setup.md.',
    },
    'outlook-mail':{
      title:'Connect Outlook Mail',
      intro:'Sign in and choose exact visible folders in the separate private owner-local setup. The picker does not read messages.',
      steps:[
        'Register a separate Microsoft Entra desktop/public client for Outlook Mail, with the exact localhost callback http://localhost/vance-outlook-mail. Use delegated User.Read and Mail.ReadBasic only, with the fixed sign-in identity scopes; no Mail.Read, Mail.Send or refresh access.',
        'Record the separate public client GUID in the private owner configuration. Keep the independent protected Outlook encryption key. Use consumer for a personal Microsoft account or the exact organization tenant GUID for work/school.',
        'Close Studio, run the local terminal template after replacing its placeholders, review read-only consent and the exact signed account, tenant and chosen folders. Setup selects folder metadata only, not messages, bodies, attachments or recipients.',
      ],
      command:'.\\ops\\vance-outlook-mail-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <public-guid> -TenantId consumer -DiscoverFolders',
      note:'Use -ExactFolderIds <opaque-folder-id> instead of -DiscoverFolders for exact IDs, never folder aliases. Use -TenantId <organization-tenant-guid> for work/school. For genuinely new empty Outlook state only, add -InitializeEncryptionKey; use -ReplaceExisting only for an intentional reviewed replacement. Read docs/outlook-mail-owner-setup.md.',
    },
    discord:{
      title:'Connect Discord',
      intro:'Discord read setup needs a trusted signed interaction relay and separate installation consent. No local setup command is available yet.',
      steps:[
        'Configure and approve a trusted signed Discord interaction relay before starting identity or installation proof. That relay is not available in this build.',
        'A guild administrator must explicitly install the dedicated read-only bot for the intended server. Review the Discord content-access policy, required consent and permitted public-to-members channel scope first.',
        'Use a separate trusted owner setup interaction for exact guild and channel admission after those prerequisites are verified. Never paste user tokens, credentials or proof into Studio.',
      ],
      command:null,
      note:'No Discord app installation, live channel read or public ingress is implied. Setup remains gated; read docs/discord-owner-read-setup.md.',
    },
    dropbox:{
      title:'Connect Dropbox',
      intro:'Choose exact admitted file or folder IDs in a separate owner-local Dropbox setup. Only metadata is available; setup never reads file contents.',
      steps:[
        'Register the Dropbox application with the intended user-linked account and exact loopback redirect http://localhost:8797/vance-dropbox. Enable only account_info.read and files.metadata.read. Do not enable billing or add content/write/sharing scopes.',
        'Use your existing local owner configuration and independent protected Dropbox encryption key. Setup uses PKCE and an online short-lived token with no refresh token. Use the personal or work account role for the intended individual user, not a team-linked token.',
        'Close Studio and run the private PowerShell template after replacing its placeholders. Review the exact account/root and chosen file or folder IDs before saving. Root discovery returns metadata only; it does not admit a whole root or follow further pages.',
      ],
      command:'.\\ops\\vance-dropbox-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <app-key> -AccountRole personal -CallbackPort 8797 -DiscoverRoot',
      note:'Use -ExactItemIds <opaque-item-id> instead of -DiscoverRoot for known exact IDs, never paths or links. For work accounts use -AccountRole work. Preserve the existing independent encryption key. No automatic connection or refresh; read docs/dropbox-portable-read.md.',
    },
    'google-slides':{
      title:'Connect Google Slides',
      intro:'Save one exact presentation and optional exact page IDs through separate owner-local Google Slides read consent.',
      steps:[
        'Enable the Google Slides API for a separate Google Desktop OAuth application. Keep its client JSON at a private path, outside the repository and account state. The only provider scopes are identity and presentations.readonly.',
        'Use the independent protected Google Slides encryption key and your already configured local owner identity. Setup accepts one exact presentation ID; reviewed metadata supplies bounded page IDs, not a search of Drive.',
        'Close Studio, replace the template placeholders and run the local PowerShell setup. Select or explicitly enter the admitted page IDs; review the identity and exact presentation/page choices before saving.',
      ],
      command:'.\\ops\\vance-google-slides-setup.ps1 -Config <local-config> -Account <owner-id> -ExpectedEmail <Google-email> -PresentationId <presentation-id> -PickPages',
      note:'Use -MetadataOnly for presentation metadata or -PageId for exact IDs you already know. No Drive discovery, editing, image reading, notes, tables or refresh. Read docs/google-slides-portable-read.md.',
    },
    'google-chat':{title:'Google Chat · restricted read',intro:'Named-space metadata only, displayed temporarily. Live setup unavailable here.',steps:['Verify Google Chat API terms, the intended use, retention and provider admission before any live connection. An existing eligible managed Google Workspace account is required.','Independent delegated read authorization and an exact admitted named-space ID are required. Access does not establish ownership or membership authority.','Each read requires exact owner-local Studio review. No direct messages, group messages, message content, members, pins, descriptions, links, recipient authority or imports.'],command:null,note:'There is no runnable live setup command. Provider admission, consent, policy and retention review remain separate prerequisites.'},
    'google-forms':{title:'Google Forms · restricted read',intro:'Google Forms support is temporary title and explicitly reported publication metadata; live access is not enabled here.',steps:['Verify Google Forms API terms, permitted use and data handling before any live connection.','Separate delegated read authorization and an exact admitted form ID are required. The provider forms.body.readonly scope can access more than this limited metadata contract; access does not establish ownership or sharing authority.','Each read requires an exact owner-local Studio review. Titles and explicitly returned publication or response-acceptance flags are temporary. No questions, answers, responses, links or writes.'],command:null,note:'There is no runnable live setup command. Provider access, consent, policy and retention review remain separate prerequisites.'},
    'gitlab':{title:'GitLab · restricted read',intro:'GitLab.com support is temporary project and issue metadata; live access is not enabled here.',steps:['Confirm current GitLab API terms, the intended use, and independent read-only consent before any live read.','An active human account with current reporter or higher project membership and exact admitted case-sensitive full project path is required. Ordinary nonconfidential issues only.','Each read requires an exact owner-local Studio review. Returned metadata is temporary and cannot be recovered from Activity. No issue contents, comments, links, repository contents or writes.'],command:null,note:'There is no runnable live setup command. Provider access, consent, policy and retention review remain separate prerequisites.'},
    'trello':{title:'Trello · restricted read',intro:'Trello support is temporarily displayed metadata; live access is not enabled here.',steps:['Verify the applicable Trello non-Power-Up delegated API access, current provider terms and intended use before any live read.','Independent read-only authorization and an exact admitted non-enterprise workspace, board and optional regular card/list pins are required. No descriptions, comments, members, attachments, links or mirror source.','Every read requires an exact owner-local Studio review. Returned metadata is temporary and cannot be recovered from Activity.'],command:null,note:'There is no runnable live setup command. Provider access, consent, policy and retention review remain separate prerequisites.'},
    'microsoft-onenote':{title:'Microsoft OneNote · restricted read',intro:'OneNote support is a temporary metadata view; live access is not enabled here.',steps:['Verify Microsoft OneNote API terms, the account and the intended use before any live access.','Separate delegated User.Read and Notes.Read and an exact owned, unshared notebook are required. Sections must be explicitly admitted within that notebook.','Each read needs an exact local owner Studio review. Only notebook/section names and bounded page titles or modification times are shown temporarily; no bodies, previews, links, resources or writes.'],command:null,note:'There is no runnable live setup command. Provider access, consent, policy and retention review remain separate prerequisites.'},
    'google-classroom':{title:'Google Classroom · restricted read',intro:'Classroom support is a fixture-verified, temporary metadata view; live access is not enabled here.',steps:['Verify the applicable Google Workspace/Classroom API policies and school authorization before using any live data.','A separate student-only delegated identity and exact admitted active course are required. No roster, grades, submissions, descriptions, or materials are used.','Each read must be explicitly reviewed in the normal private local owner Studio. Results are temporary and cannot be recovered from history.'],command:null,note:'There is no runnable live setup command. Consent, policy review and registered app access remain separate prerequisites.'},
    'onedrive':{
      title:'Connect OneDrive',
      intro:'Separate exact pre-existing owned OneDrive drive and selected file or folder metadata only.',
      steps:[
        'Register a separate Microsoft Entra public Desktop app with exact registered loopback redirect http://localhost/vance-onedrive. Request only User.Read and Files.Read plus OIDC sign-in.',
        'Use the private configuration with expected existing drive ID, separate client/tenant and independent protected key. No drive will be provisioned; an owner identity representation mismatch is refused, not guessed.',
        'Close Studio and run the local template. Enter exact existing item IDs in the private terminal and review the owner, drive and selected item metadata/kind before saving. No traversal or download.',
      ],
      command:'.\\ops\\vance-onedrive-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <app-guid> -TenantId consumer -ExactItemIds',
      note:'For work accounts use the exact organization tenant GUID. Actual personal drive-owner representation compatibility and provider consent remain unverified; no automatic refresh or provisioning. Read docs/onedrive-portable-read.md.',
    },
    'asana':{
      title:'Connect Asana',
      intro:'Separate delegated read-only authorization for explicitly admitted projects and task metadata.',
      steps:[
        'Confirm the dedicated Asana REST app permits the exact registered redirect http://localhost:3334/oauth/callback and workspace access. Request only users:read, projects:read and tasks:read with PKCE.',
        'Use the separate local configuration with expected workspace GID, client ID, key reference and protected app-secret reference. Save the app secret only via the documented private protected-secret prompt, never in this browser or a command argument.',
        'Close Studio and run the local template. Review the authenticated user, workspace and selected exact project metadata before saving; no task data is read by the picker.',
      ],
      command:'.\\ops\\vance-asana-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <registered-app-GID> -CallbackPort 3334 -DiscoverProjects',
      note:'Use -ExactProjectIds for exact known GIDs. Actual dedicated app callback registration and owner consent remain prerequisites, not verified. Finite access only, no refresh or task writes. Read docs/asana-portable-read.md.',
    },
    'linear':{
      title:'Connect Linear',
      intro:'Separate user read authorization for exact projects and bounded issue metadata.',
      steps:[
        'Register a separate Linear OAuth application with the exact loopback redirect http://localhost:8798/vance-linear (or your explicitly registered matching port). Request only read scope with actor=user and PKCE.',
        'Use your private owner configuration, independent protected Linear key, and the app client ID. Close Studio before setup.',
        'Run the local setup template; review the exact account/workspace and selected project metadata before saving. The picker does not read issues.',
      ],
      command:'.\\ops\\vance-linear-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <registered-app> -CallbackPort 8798 -DiscoverProjects',
      note:'Use -ExactProjectIds for known UUIDs. Finite access token only, no automatic refresh. One bounded metadata page; no descriptions, comments, assignees, links or writes. Read docs/linear-portable-read.md.',
    },
    'outlook-calendar':{
      title:'Connect Outlook Calendar',
      intro:'Choose exact non-shared calendars in a separate owner-local Outlook Calendar basic-metadata setup.',
      steps:[
        'Register a separate Microsoft Entra public Desktop app for the intended personal or work account with the exact registered loopback redirect http://localhost/vance-outlook-calendar. Request only User.Read and Calendars.ReadBasic plus OIDC sign-in.',
        'Use your existing private owner configuration, independent protected Outlook Calendar key, and separate app client GUID. Choose consumer for a personal Microsoft account or the exact organization tenant GUID for work.',
        'Close Studio and run the local template with your values. Review the intended Microsoft account and exact calendar metadata before saving; the bounded calendar picker reads no events.',
      ],
      command:'.\\ops\\vance-outlook-calendar-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <app-guid> -TenantId consumer -DiscoverCalendars',
      note:'Use -ExactCalendarIds for exact IDs already known, and an organization tenant GUID for work. For event reads, specify both start and end timestamps with offsets, seconds, and a maximum 31-day interval; no availability inference, bodies, attendee data or writes. Read docs/outlook-calendar-portable-read.md.',
    },
    'outlook-contacts':{
      title:'Connect Outlook Contacts',
      intro:'Admit exact immutable personal Outlook contact IDs in a separate private owner-local setup. This does not discover contacts, infer identities or add recipients.',
      steps:[
        'Use an existing eligible Outlook mailbox and independently registered Microsoft Entra public desktop app with exact redirect http://localhost/vance-outlook-contacts. The delegated permission pair is User.Read and Contacts.Read, plus OIDC identity; no write, application permission or refresh access.',
        'Configure the actual independent client GUID, tenant, expected Microsoft object ID and protected Outlook Contacts key in the ignored private owner configuration. Use consumer for a personal account or your exact work/school tenant GUID. Keep credentials out of chat.',
        'Close Studio and use the local private terminal setup with known immutable IDs. Review the signed Microsoft identity and exact admitted records before saving. No search or picker, email/phone data, import, recipient authority or automatic consent.',
      ],
      command:'.\\ops\\vance-outlook-contacts-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <public-guid> -TenantId consumer -ExactContactIds',
      note:'Use -TenantId <organization-tenant-guid> for work/school. Only use an existing eligible account and app; do not upgrade or enable a paid resource. Metadata is temporary and independently reviewed; no email, phone, notes, recipient authorization or writes. Read docs/outlook-contacts-owner-setup.md.',
    },
    'mastodon':{
      title:'Mastodon independent personal list requirements',
      intro:'Fixture verified only; mastodon.social only, compatible Mastodon 4.4+ and existing eligible account/app required. No newly registered app or live account.',
      steps:[
        'Separate registered app and trusted authorization-code exchange with exact profile and read:lists scopes. The latter permits list membership reads upstream; Vance never requests them. Pin canonical actor URI, registered app numeric ID and exact list ID.',
        'Current same-token OIDC actor/issuer and exact registered app scope checks before/after two owner-only list reads. Registered scopes are not live token-scope introspection; trusted grant and operation scope enforcement remain required.',
        'Literal title, replies policy and exclusive home-feed setting only. No member, relationship, timeline, post or link data. Upstream token is nonexpiring; local lease up to 24h with exact local expiry erase and revoke. See docs/mastodon-exact-list-settings.md.',
      ],note:'Existing account, server rules and compliant app only. No remote server traversal, registration, consent, spend or live setup.',
    },
    'vimeo':{
      title:'Vimeo independent processing metadata requirements',
      intro:'Temporary exact standard owner video metadata, fixture verified only; no live Vimeo connected. API access is available on Free and other plans; account eligibility and developer terms still apply.',
      steps:[
        'Separate existing authenticated Vimeo OAuth app, exactly public and private read-only scopes; private permits broader data and may expose file metadata upstream. Vance never requests files, media or links. Pin numeric canonical app/user/video IDs and local lease at most 24 hours.',
        'Verify actual current scope, account and app via field-filtered /oauth/verify without echoed secrets, then two exact metadata reads and final same grant check. Local expiry/revoke erases protected token on local check; no automatic refresh.',
        'Title, provider processing status, reported duration and modified time only. No playback or distribution proof, AI training or data mining. See docs/vimeo-exact-video-metadata.md.',
      ],note:'Existing eligible account and compliant app only. Vimeo developer terms require express consent, disconnect, and written permission before charging users for the app. No registration, consent, upgrade, fee or live setup.',
    },
    'smartsheet':{
      title:'Smartsheet independent exact cell requirements',
      intro:'Fixture verified only, no live Smartsheet account connected. API requires existing Business or Enterprise eligibility; Free/Pro not supported. No signup, trial or upgrade.',
      steps:[
        'Separate existing compliant OAuth app and exact READ_SHEETS read-only scope. It permits broader sheet reads upstream, including attachments/discussions; Vance only requests one admitted sheet, row and column. Trusted grant pins client, regional API host and licensed owner/account.',
        'Validate current owner and exact one ordinary TEXT_NUMBER/CHECKBOX cell twice. No formulas, links, contacts, summary sheets, workspace, hierarchy traversal or other cell reads.',
        'Temporary literal projection; decimal numbers shown exactly as returned, empty stays empty, no formula calculation or formatting inference. See docs/smartsheet-exact-cell.md.',
      ],note:'No live credentials, registration, consent, public callback, trial, billing or provider-side revoke.',
    },
    'zotero':{
      title:'Zotero independent bibliography requirements',
      intro:'Temporary exact personal library book/journal article metadata. Fixture verified only; no live Zotero account connected. Zotero data syncing is free; no file syncing or storage upgrade needed.',
      steps:[
        'Use a dedicated separately obtained personal Zotero read-only key from an existing account, via official OAuth 1.0a exchange or owner-created key. Personal library read inherently grants file read too; notes, writes and group permissions must be absent. Vance never reads files.',
        'Trusted admission pins exact user ID and saved book/journal article key and type, with at most 24-hour local lease (the provider key itself does not expire). Rechecks /keys/current identity and actual privileges; the server echoes the held key, discarded immediately.',
        'Exact reviewed read only, not verified source authenticity. Title, creator summary, entered date and version, no references followed, notes, attachments, abstracts, search or writes. See docs/zotero-exact-bibliography.md.',
      ],note:'No registration, consent, key creation, paid storage, live connection or provider-side revocation.',
    },
    'wrike':{
      title:'Wrike independent base work schedule requirements',
      intro:'Fixture verified only; no live Wrike account connected. Work Schedules unavailable on Free; current Team, Business, Pinnacle and Apex, or eligible legacy Business/Enterprise. Existing entitlement required, no signup or upgrade.',
      steps:[
        'Separate expiring owner OAuth grant with exactly wsReadOnly and amReadOnlyWorkSchedule; trusted admission pins app, OAuth-issued API host, active owner account, subject and exact assigned schedule. One-hour access token; no refresh secret or other account reuse.',
        'Each exact Studio read rechecks self assignment and the selected base schedule. No task/project reads, other users, membership, exceptions or calendar availability.',
        'Capacity not reported stays unknown. No actual free slots, hours or availability claim. See docs/wrike-exact-work-schedule.md.',
      ],note:'No live consent, registration, trial, purchase or account provisioning. Existing eligible entitlement only.',
    },
    'microsoft-lists':{
      title:'Microsoft Lists separate read-only requirements',
      intro:'Temporary exact self-created ordinary list metadata and separately reviewed saved item Title. Fixture verified; no live account connected.',
      steps:[
        'Use an independent eligible work/school Microsoft delegated OAuth app with exactly User.Read and Sites.Read.All (read-only scope still covers accessible sites). No existing Microsoft grant reuse or personal/app-only credentials.',
        'Trusted admission pins app, user, tenant, exact site composite and list GUID, plus known item IDs and unique GUIDs. Choose saved metadata or item Title; each requires separate exact owner review, no item discovery.',
        'Creator and resource access do not prove membership or ownership. No arbitrary fields, attachments or list scan. See docs/microsoft-lists-exact-item-title.md.',
      ],note:'Existing eligible SharePoint/Microsoft Lists account and entitlement required. No registration, consent, billing, trial or live setup.',
    },
    'sentry':{
      title:'Sentry separate owner-organization read-only requirements',
      intro:'Temporary exact active owner organization and separately reviewed accepted error-ingestion aggregate. Fixture verified; no live account connected.',
      steps:[
        'Use an eligible separate Sentry OAuth app and select exactly the admitted organization with org:read only. Trusted admission pins subject, organization, app client, US or DE region and known project IDs; actual scope and subject rechecked.',
        'Prepare saved organization metadata, or type Read Sentry accepted error count for organization ID "123" project ID "456" on YYYY-MM-DD using your admitted targets and completed UTC day. Separate exact owner review.',
        'Accepted ingestion only, not total errors or vulnerability assessment. No issue/event/trace or raw project security metadata. See docs/sentry-exact-owner-metadata.md.',
      ],note:'Existing eligible Sentry account and OAuth app required. No registration, consent, paid upgrade or live setup.',
    },
    'microsoft-shifts':{
      title:'Microsoft Shifts separate read-only requirements',
      intro:'Exact self-assigned shared shift UTC start/end and modification time. Fixture verified only; existing eligible licensed organizational Teams user, enabled Shifts app, global Graph and administrator consent required.',
      steps:[
        'Separate registered work/school delegated app and actual exact User.Read + Schedule.Read.All grant. Schedule.Read.All covers broader schedules upstream; Vance only requests the exact selected shift route. No other Microsoft grant reuse, personal account, app-only or guest access.',
        'Trusted protected admission pins client, actor, tenant, team and known shift IDs plus locally confirmed existing entitlement. Same-token member and singleton organization identity rechecked before and after two exact shift reads. No proof of team ownership or membership.',
        'Graph exact shift response cannot be field-masked; creator/modifier identity, draft, labels, activity and notes may arrive in the raw response. Vance discards these immediately, rejects draft/staged deletion/other actor, projects only UTC times and never imports raw data. See docs/microsoft-shifts-exact-shared-shift.md.',
      ],note:'No trial signup, purchase, registration, consent or live setup. No performance monitoring or attendance inference.',
    },
    'microsoft-planner':{
      title:'Microsoft Planner separate read-only requirements',
      intro:'Temporary exact self-created group plan title and creation time. Fixture verified; no live account connected.',
      steps:[
        'Use a separate eligible work/school Microsoft OAuth delegated app with exactly User.Read and Tasks.Read. Existing Planner entitlement and organization access are required; no personal, app-only or shared To Do grant.',
        'Trusted admission pins exact app client, user, tenant, group container and known plan IDs. Two exact selected plan reads and bracketed current user and singleton organization checks must agree.',
        'Separate exact review, no plan task, bucket, details or group discovery. Creator is not group membership or ownership. See docs/microsoft-planner-exact-plan-metadata.md.',
      ],note:'No trial signup, license purchase, app registration, consent or live setup. Organizational policy and eligible existing Planner access remain required.',
    },
    'youtube':{
      title:'YouTube own video read-only requirements',
      intro:'Temporary exact selected video title, upload status and visibility only. Fixture verified; no live account connected.',
      steps:[
        'Use an independently eligible Google OAuth app with exactly openid, userinfo.email and youtube.readonly. Trusted admission pins the verified Google subject, exact current owned channel ID and known video IDs; no shared token.',
        'Saved video metadata requires separate exact review. Two bounded singleton mine-channel proofs and two exact selected video reads must agree; no discovery, media, thumbnails, statistics, links or writes.',
        'Production YouTube API Services Terms, privacy, consent, attribution, deletion and quota requirements must be satisfied before live setup. See docs/youtube-exact-video-metadata.md.',
      ],note:'No registration, consent, billing or upload. Live setup has not been admitted.',
    },
    'google-search-console':{
      title:'Google Search Console separate read-only requirements',
      intro:'Temporary exact property permission and separately reviewed finalized web-search metrics. Fixture only; no live account connected.',
      steps:[
        'Use an independent eligible Google OAuth app with exactly openid, userinfo.email and webmasters.readonly. Trusted admission pins the Google subject and exact Domain or HTTPS-root property IDs; no shared token.',
        'Prepare saved property metadata, or type Read Google Search Console web performance for property "sc-domain:example.com" on YYYY-MM-DD using your admitted property and explicit completed Pacific day. Each read is separately reviewed.',
        'Finalized provider-reported clicks and impressions only. Not total web traffic; complete data is not guaranteed. No rows is uncertainty, not zero. See docs/google-search-console-exact-property-read.md.',
      ],note:'No live setup flow, app registration, consent, billing or upgrade. Read-only owner/full-user permission must already exist.',
    },
    'google-analytics':{
      title:'Google Analytics separate read-only requirements',
      intro:'Temporary exact standard GA4 property metadata and independently reviewed active-user total. Fixture only; no live account connected.',
      steps:[
        'Use an eligible independent Google OAuth app with exactly openid, userinfo.email and analytics.readonly scope. Trusted admission pins Google subject, Analytics account ID and exact known property IDs. No token reuse or secrets in chat.',
        'Use saved property metadata or enter Read Google Analytics active users for property ID "123" from YYYY-MM-DD through YYYY-MM-DD with your admitted ID and absolute dates. Each read is separately reviewed. Only 1–31 completed property-local days; no person-level data or dimensions.',
        'Read docs/google-analytics-exact-property-read.md for independent protected key and account/profile setup prerequisites. No live setup flow is admitted.',
      ],note:'Standard properties only. No account registration, consent, paid resource or upgrade. Aggregate is not a count of identifiable people.',
    },
    'confluence':{
      title:'Confluence own current page read-only requirements',
      intro:'Temporary title, current version and creation/modification times for an exact owned current page. Fixture verified only; no live account connected.',
      steps:[
        'Use an existing eligible independent Atlassian OAuth 2.0 3LO app with resource-level (site-restricted) consent to exactly one Confluence site and exactly read:content-details:confluence plus read:page:confluence. No Jira grant reuse or broad account-level token.',
        'Pin the verified account ID, Confluence cloud UUID, canonical atlassian.net site URL, account_context=site-restricted and independent protected key reference in ignored owner configuration. No tokens or secrets in config or chat.',
        'Trusted admission must establish exact known numeric current page IDs. VANCE verifies current site and actor before and after an exact page read with no body-format or expansions; current owner must match. No page body, draft, search, history, traversal, links or writes. Live setup has not yet been admitted.',
      ],
      note:'Actual app/site/user eligibility, permissions and consent remain required. No registration, billing, upgrade or live sign-in. See docs/confluence-exact-page-metadata.md.',
    },
    'box':{
      title:'Box own file read-only requirements',
      intro:'Temporary filename, exact byte size and last modification time for an exact owned active Box file. Fixture verified only; no live account connected.',
      steps:[
        'Use an existing eligible separate Box OAuth 2.0 user app with exactly root_readonly configured and authorized. The provider scope is broader than one file; VANCE restricts every request independently. No admin, service token or write scope.',
        'Pin verified user ID, enterprise ID (explicit null only if no enterprise is reported), account_context=oauth-user and independent protected key reference in ignored owner configuration. No token, refresh token or app secret in config or chat. Trusted admission must independently establish exact scope and finite issuance/expiry provenance.',
        'VANCE reads current user and one selected exact owned active file with fixed field selection, then verifies user again. No provider scope introspection claim. No file content/download, links, folder traversal, search or writes. Live setup has not yet been admitted.',
      ],
      note:'Actual account/app and any licensed API usage must be checked before live access. No registration, billing, upgrade or live sign-in performed. See docs/box-exact-file-metadata.md.',
    },
    'monday':{
      title:'monday.com private board read-only requirements',
      intro:'Temporary title, reported private/active type and last updated time for an exact own board. Fixture verified only; no live account connected.',
      steps:[
        'Use an existing eligible separately registered monday.com OAuth 2.1 app with exactly me:read and boards:read, and a finite token. The provider read scope is broader than one board; VANCE restricts each request.',
        'Pin verified numeric user/account IDs, account_context=oauth-2.1 and an independent protected key reference in ignored owner configuration. No legacy token, personal API token, refresh token or secret in config or chat. Trusted admission must independently establish exact scope and token issuance/expiry provenance.',
        'VANCE uses fixed versioned read-only GraphQL queries for exact current actor/account and one previously admitted private active own board. No arbitrary queries, search, board contents or mutation. Current provider docs do not expose scope introspection; no scope re-verification claim. Live setup has not yet been admitted.',
      ],
      note:'Actual account/app eligibility and explicit consent remain requirements. No registration, billing, upgrade or live sign-in. See docs/monday-exact-board-metadata.md.',
    },
    'miro':{
      title:'Miro own board read-only requirements',
      intro:'Temporary title, creation and modification times for an exact own board in an independently admitted team. Fixture verified only; no live account connected.',
      steps:[
        'Use an existing eligible separately registered Miro OAuth application with exactly boards:read and an expiring user access token. The read scope is broader than one board; VANCE independently restricts each exact reviewed request.',
        'Pin the verified Miro user and team IDs, account_context=expiring-user-oauth and an independent protected encryption key in ignored owner configuration. Do not paste access tokens, refresh tokens or app secrets into config or chat.',
        'Trusted admission must establish actual expiring grant provenance and exact known own board IDs. Current token context checks user, creator, team and scope; the board must report exact owner and current membership owner. No board content, items, descriptions, links, members, inventory, export or mutation. Live setup has not yet been admitted.',
      ],
      note:'Actual app/account eligibility, consent and policy review remain requirements. No registration, billing, upgrade or live sign-in. See docs/miro-exact-board-metadata.md.',
    },
    'calendly':{
      title:'Set up Calendly locally (Sandbox only)',
      intro:'An eligible separately registered scoped Calendly Sandbox app supports an exact documented localhost OAuth 2.1 PKCE callback. Temporary own event-type configuration metadata only. Fixture verified; no live account connected.',
      steps:[
        'Use an existing eligible Sandbox app with exactly users:read and event_types:read, S256 PKCE and a registered exact localhost callback (for example http://localhost:8797/vance-calendly). No legacy default scope or PAT; production requires HTTPS.',
        'Pin the verified user/organization IDs, registered client ID, account_context=scoped-oauth, oauth_environment=sandbox, oauth_local_test=true, exact callback port and URI, independent protected key and protected DPAPI client-secret references in ignored owner configuration. Never paste tokens or app secrets into Studio or chat.',
        'Close Studio, inspect the no-network PlanOnly command in docs/calendly-exact-event-type-metadata.md, then explicitly approve sign-in, exact account, and up to three already-known own standard solo event type IDs in the private setup terminal. VANCE checks the current token and account, reads each exact configuration once for proof, then discards metadata.',
      ],
      note:'Actual app, owner eligibility and consent remain requirements. No registration, billing, upgrade or live sign-in performed. Local removal does not establish provider revocation. See docs/calendly-exact-event-type-metadata.md.',
    },
    'jira':{
      title:'Jira Cloud issue read-only requirements',
      intro:'Read summary, status, issue type and recorded creation/modification times of an exact Jira Cloud issue in your independently admitted site. Fixture verified only; no live connection.',
      steps:[
        'Use an existing eligible Atlassian OAuth 2.0 3LO app with resource-level (site-restricted) consent for exactly one Jira site and exactly read:jira-user plus read:jira-work. The work scope is broader than a single issue; VANCE independently restricts every request.',
        'Pin the verified Atlassian account ID, Jira cloud ID, canonical atlassian.net site URL, account_context=site-restricted and an independent key reference in ignored owner configuration. Keep access tokens and credentials out of config and chat.',
        'Trusted owner admission must establish the exact numeric issue IDs, not moved issue keys or search. No descriptions, comments, attachments, links, assignees, mutation or refresh. Live onboarding is not yet admitted.',
      ],
      note:'Actual account/app/site permissions, product eligibility and explicit consent remain requirements. No registration, billing, upgrade or live sign-in. See docs/jira-exact-issue-metadata.md.',
    },
    'hubspot':{
      title:'HubSpot company read-only requirements',
      intro:'Read the name, industry and recorded creation/modification times of an exact company in your explicitly admitted CRM account. Fixture verified only; no live connection or provider setup.',
      steps:[
        'Use an existing eligible HubSpot OAuth installation with the separate registered confidential client and exactly oauth plus crm.objects.companies.read. This installation-level permission is broader than one company; VANCE restricts each read independently.',
        'Pin the verified installation user ID, Hub ID, app ID, client ID, account_context=oauth-installation and an independent protected key in ignored owner configuration. The client secret and temporary access token belong only in an independent encrypted grant, never config or chat.',
        'A trusted owner admission must establish the exact company IDs. No CRM search, contact details, associations, notes, deals, external links, recipient authority, automatic token refresh or writes. Live onboarding is not yet admitted.',
      ],
      note:'Existing eligible account, app and explicit consent are required. No registration, billing, upgrade or live sign-in performed. See docs/hubspot-company-metadata.md.',
    },
    'zoom':{
      title:'Set up Zoom locally (test only)',
      intro:'An eligible, separately registered Zoom public client can use a documented numeric loopback OAuth flow for owner-local testing. No live account or production app is claimed.',
      steps:[
        'For an existing eligible development user-managed General OAuth app, enable Use Public Client OAuth, select exactly user:read:user and meeting:read:list_meetings, and register http://127.0.0.1/vance-zoom for the public client or shared allow list. VANCE uses S256 PKCE and a fresh ephemeral local port, never localhost or a confidential secret.',
        'In the ignored owner configuration pin the verified Zoom user and account IDs, account_context=user-managed, public_client_id, public_client_oauth=true, oauth_local_test=true, the registered public_redirect_uri and an independent protected key reference. No admin, token, client secret or cached port.',
        'Close Studio, inspect the no-network PlanOnly command in docs/zoom-self-meeting-metadata.md, then explicitly approve sign-in, exact account identity and self-meeting proof in the private terminal. The raw list may contain join URLs, PMI and agenda; VANCE never follows, presents or retains them.',
      ],
      note:'Existing developer/app permissions and Basic or Licensed Meetings eligibility remain required. No provider registration, billing, upgrade or live consent was performed. See docs/zoom-self-meeting-metadata.md.',
    },
    'figma':{
      title:'Figma read-only requirements',
      intro:'Temporary metadata for an exact Figma Design file: title preview, modification time and reported access role, never design content or thumbnails. Fixture verified; no live account connected.',
      steps:[
        'Use an existing eligible Figma OAuth app associated with your team or organization. Select exactly current_user:read and file_metadata:read, never files:read, file_content:read, personal or plan tokens. Figma requires a separately registered client and protected secret; account eligibility is not verified.',
        'Use a separate protected encrypted grant with the verified numeric-string Figma user ID and exact file keys. The app must explicitly authorize the account and file pins; a live OAuth onboarding path has not yet been admitted.',
        'Figma reports resource-plan, seat and endpoint rate limits. No subscription upgrade, registration, live sign-in or provider write is performed here.',
      ],
      note:'Metadata-only, transient display. Live OAuth setup and account/plan eligibility remain requirements. See docs/figma-exact-file-metadata.md.',
    },
    'todoist':{
      title:'Set up Todoist locally (test only)',
      intro:'A separately registered read-only public OAuth client can be tested locally. The provider documents localhost for testing, not production; this is not a live connected account.',
      steps:[
        'Use an existing eligible dynamic public client (tdd_ ID), with exactly data:read, PKCE, an authorization-code and refresh-token grant, and the registered localhost callback http://localhost:8796/vance-todoist. VANCE does not register the client or store refresh tokens.',
        'In the ignored owner configuration set the verified Todoist user ID, exact client ID, callback port 8796, oauth_local_test=true, and an independent protected encryption-key reference. No PAT, client secret or token in the browser or config.',
        'Close Studio, run the PlanOnly command in docs/todoist-private-project-read.md, and review the exact provider prerequisites. In the private terminal explicitly approve sign-in, account identity and up to three exact private root project pins. VANCE checks one task per admitted project, then discards all proof data.',
      ],
      note:'No production OAuth callback, account approval, registration or live eligibility is claimed. No spend or additional access is needed to inspect the plan. See docs/todoist-private-project-read.md.',
    },
    'airtable':{
      title:'Connect Airtable',
      intro:'Review one exact selected table and scalar field set from your existing eligible Airtable account. No imports or writes.',
      steps:[
        'Use your independently registered public OAuth client with exact numeric loopback redirect http://127.0.0.1:8795/vance-airtable and only data.records:read. Do not add a client secret or token to the configuration.',
        'Configure the independent protected key, registered client, callback port and expected Airtable subject in the ignored local owner configuration.',
        'Close Studio and use the private terminal template. Review identity, resources and exact base/table/field IDs before approving a bounded proof read. Only use an existing eligible free setup.',
      ],
      command:'.\\ops\\vance-airtable-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <public-client-id> -ExactTableFields',
      note:'Temporary scalar reads only; no search, continuation, record writes or automatic import. Read docs/airtable-portable-read.md. Actual account eligibility and consent remain required.',
    },
    'microsoft-teams':{
      title:'Connect Microsoft Teams',
      intro:'Admit exact standard team/channel pairs from an existing eligible work or school account. This is a separate owner-local read-only setup, not channel discovery or membership verification.',
      steps:[
        'Use an independently registered Microsoft Entra public desktop app in your intended work/school tenant, with the exact redirect http://localhost/vance-microsoft-teams. Request delegated User.Read and Channel.ReadBasic.All plus OIDC sign-in; no message, roster, write or application scopes.',
        'Configure the actual independent client GUID, work/school tenant GUID, expected Microsoft object ID and protected Teams key in the ignored private owner configuration. Personal/consumer accounts are not supported; existing account eligibility and consent may be required.',
        'Close Studio and run the private local terminal template with known exact standard-channel and team IDs. Review the signed identity and exact pairs before saving. No picker, automatic consent, membership claim or recipient selection.',
      ],
      command:'.\\ops\\vance-microsoft-teams-setup.ps1 -Config <local-config> -Account <owner-id> -ClientId <existing-client-guid> -TenantId <work-school-tenant-guid> -ExactChannelPairs',
      note:'Use an existing eligible app and work/school account only; do not upgrade or enable paid resources. Basic channel metadata is temporary. No messages, members, descriptions, links, email, imports or writes. Read docs/microsoft-teams-setup.md.',
    },
  };
  const directoryState=value=>Object.hasOwn(directoryStateLabels,value)?value:'unavailable';
  function legacyDirectory(studio){
    if(studio.offline===true)return {visibility:'offline',entries:[],groups:[]};
    if(studio.account_kind==='local')return {visibility:'private',entries:[],groups:[]};
    const entries=[];
    const add=(namespace,group,label,summary,mark,info,apps)=>{
      if(!info)return;
      const state=directoryState(info.state),appRows=apps.map(([id,name])=>({id,label:name,authorization:directoryState(info.apps?.[id]??state)}));
      entries.push({namespace,group,label,summary,mark,authorization:state,reachability:'not-checked',apps:appRows,removable:false,setup_guide:null,setup_dependency:directorySetupDependency(namespace,undefined)});
    };
    add('google','work','Google account','Gmail and Calendar · reviewed actions','G',studio.google??{state:'unavailable'},[['google','Gmail & Calendar']]);
    add('google-workspace-read','work','Google Workspace','Drive and Docs · separate read access','W',studio.workspace,[['drive','Google Drive'],['docs','Google Docs']].filter(([id])=>typeof studio.workspace?.apps?.[id]==='string'));
    add('notion-read','work','Notion','Exact page direct text','N',studio.notion,[['notion','Notion']]);
    add('microsoft-todo-read','work','Microsoft To Do','Admitted lists and task metadata','T',studio.microsoft_todo,[['microsoft','Microsoft To Do']]);
    add('slack-read','work','Slack','Exact public channel reads - HTTPS setup host required','S',studio.slack,[['slack','Slack']]);
    add('google-sheets-read','work','Google Sheets','Exact spreadsheet metadata and entered-value range','GS',studio.google_sheets,[['sheets','Google Sheets']]);
    add('google-contacts-read','work','Google Contacts','Exact admitted contact record · no recipient binding','GC',studio.google_contacts,[['people','Google Contacts']]);
    add('google-tasks-read','work','Google Tasks','Exact task list metadata and visible task page','GT',studio.google_tasks,[['tasks','Google Tasks']]);
    add('outlook-mail-read','work','Outlook Mail','Exact folder counts and basic message metadata','OM',studio.outlook_mail,[['outlook','Outlook Mail']]);
    add('dropbox-read','work','Dropbox','Exact file or folder metadata and bounded folder page','DB',studio.dropbox,[['dropbox','Dropbox']]);
    add('google-chat-read','work','Google Chat','Exact temporary named-space metadata','GCH',studio.google_chat,[['chat','Google Chat']]);
    add('google-forms-read','work','Google Forms','Exact temporary form and publication metadata','GF',studio.google_forms,[['forms','Google Forms']]);
    add('google-slides-read','work','Google Slides','Exact presentation metadata and admitted direct slide text','GL',studio.google_slides,[['slides','Google Slides']]);
    add('outlook-calendar-read','work','Outlook Calendar','Exact calendar metadata and bounded event window','OC',studio.outlook_calendar,[['outlook-calendar','Outlook Calendar']]);
    add('outlook-contacts-read','work','Outlook Contacts','Exact immutable contact metadata; temporary display','CT',studio.outlook_contacts,[['outlook-contacts','Outlook Contacts']]);
    add('mastodon-read','work','Mastodon','Exact personal follow-list settings','MS',studio.mastodon,[['mastodon','Mastodon']]);
    add('vimeo-read','work','Vimeo','Exact standard video processing metadata','VM',studio.vimeo,[['vimeo','Vimeo']]);
    add('smartsheet-read','work','Smartsheet','Exact literal cell (Business/Enterprise only)','SM',studio.smartsheet,[['smartsheet','Smartsheet']]);
    add('zotero-read','school','Zotero','Exact personal bibliography record','ZT',studio.zotero,[['zotero','Zotero']]);
    add('wrike-read','work','Wrike','Base work schedule (existing entitlement only; not Free)','WK',studio.wrike,[['wrike','Wrike']]);
    add('microsoft-lists-read','work','Microsoft Lists','Exact list and saved item title metadata','ML',studio.microsoft_lists,[['microsoft-lists','Microsoft Lists']]);
    add('sentry-read','developer','Sentry','Exact owner organization and accepted error aggregate','SE',studio.sentry,[['sentry','Sentry']]);
    add('microsoft-shifts-read','work','Microsoft Shifts','Exact self-assigned shared shift times','SH',studio.shifts,[['shifts','Microsoft Shifts']]);
    add('microsoft-planner-read','work','Microsoft Planner','Exact self-created group plan metadata','MP',studio.planner,[['planner','Microsoft Planner']]);
    add('youtube-read','work','YouTube','Own selected video title, upload and visibility metadata','YT',studio.youtube,[['youtube','YouTube']]);
    add('google-search-console-read','work','Google Search Console','Exact property and finalized web-search aggregate','SC',studio.search_console,[['search-console','Google Search Console']]);
    add('google-analytics-read','work','Google Analytics','Exact property and active-user aggregate · temporary','GA',studio.analytics,[['analytics','Google Analytics']]);
    add('confluence-read','work','Confluence','Own current page \u00b7 temporary metadata only','CF',studio.confluence,[['confluence','Confluence']]);
    add('box-read','work','Box','Own file \u00b7 temporary metadata only','BX',studio.box,[['box','Box']]);
    add('monday-read','work','monday.com','Own private board \u00b7 temporary metadata only','MO',studio.monday,[['monday','monday.com']]);
    add('miro-read','work','Miro','Own board \u00b7 temporary metadata only','MI',studio.miro,[['miro','Miro']]);
    add('calendly-read','work','Calendly','Own solo event type \u00b7 temporary metadata only','CY',studio.calendly,[['calendly','Calendly']]);
    add('jira-read','work','Jira','Exact Cloud issue \u00b7 temporary metadata only','JR',studio.jira,[['jira','Jira']]);
    add('hubspot-read','work','HubSpot','Exact company \u00b7 temporary metadata only','HS',studio.hubspot,[['hubspot','HubSpot']]);
    add('zoom-read','work','Zoom','Own hosted meetings · temporary first page','ZM',studio.zoom,[['zoom','Zoom']]);
    add('figma-read','work','Figma','Exact Design file · temporary metadata only','FG',studio.figma,[['figma','Figma']]);
    add('todoist-read','work','Todoist','Exact private project · one temporary active-task page','TD',studio.todoist,[['todoist','Todoist']]);
    add('airtable-read','work','Airtable','Exact selected scalar fields; temporary record page','AT',studio.airtable,[['airtable','Airtable']]);
    add('microsoft-teams-read','work','Microsoft Teams','Exact standard-channel metadata; temporary display','MT',studio.microsoft_teams,[['microsoft-teams','Microsoft Teams']]);
    add('linear-read','work','Linear','Exact project and bounded issue metadata','L',studio.linear,[['linear','Linear']]);
    add('asana-read','work','Asana','Exact project and bounded task metadata','A',studio.asana,[['asana','Asana']]);
    add('trello-read','work','Trello','Exact board/card metadata; temporary display','TR',studio.trello,[['trello','Trello']]);
    add('microsoft-onenote-read','work','Microsoft OneNote','Owned notebook and section metadata; temporary page titles','ON',studio.microsoft_onenote,[['onenote','Microsoft OneNote']]);
    add('google-classroom-read','school','Google Classroom','Exact student course and temporary coursework metadata','CL',studio.google_classroom,[['classroom','Google Classroom']]);
    add('onedrive-read','work','OneDrive','Exact owned file/folder metadata and bounded folder page','OD',studio.onedrive,[['onedrive','OneDrive']]);
    add('discord-read','school','Discord','Exact public-to-members text channel reads','D',studio.discord,[['discord','Discord']]);
    add('canvas','school','Canvas LMS','Courses and assignments','C',studio.canvas,[['canvas','Canvas']]);
    add('gitlab-read','developer','GitLab','Exact project and bounded issue metadata; temporary display','GL',studio.gitlab,[['gitlab','GitLab']]);
    add('github-read','developer','GitHub','Repository, issue and pull request metadata','GH',studio.github,[['github','GitHub']]);
    return {visibility:'normal',entries,groups:defaultDirectoryGroups};
  }
  function directoryProjection(studio){
    if(!Object.hasOwn(studio,'connection_directory'))return legacyDirectory(studio);
    const value=studio.connection_directory;
    if(!value||value.version!=='vance-connections-v1'||!['normal','offline','private','unavailable'].includes(value.visibility))return {visibility:'unavailable',entries:[],groups:[]};
    if(value.visibility!=='normal')return {visibility:value.visibility,entries:[],groups:[]};
    if(!Array.isArray(value.entries)||!Array.isArray(value.groups))return {visibility:'unavailable',entries:[],groups:[]};
    const groups=defaultDirectoryGroups.filter(group=>value.groups.some(item=>item?.id===group.id&&item.label===group.label));
    const ids=new Set(),appIds=new Set(),entries=[];
    for(const raw of value.entries.slice(0,100)){
      if(!raw||typeof raw.namespace!=='string'||!/^[a-z-]{1,64}$/.test(raw.namespace)||ids.has(raw.namespace)||!groups.some(g=>g.id===raw.group)||typeof raw.label!=='string'||raw.label.length>80||typeof raw.summary!=='string'||raw.summary.length>150||typeof raw.mark!=='string'||!/^[A-Z0-9]{1,3}$/.test(raw.mark)||!Array.isArray(raw.apps))continue;
      const apps=[];
      for(const app of raw.apps.slice(0,12)){
        if(!app||typeof app.id!=='string'||!/^[a-z0-9-]{1,32}$/.test(app.id)||appIds.has(app.id)||typeof app.label!=='string'||app.label.length>80)continue;
        appIds.add(app.id);apps.push({id:app.id,label:app.label,authorization:directoryState(app.authorization)});
      }
      if(!apps.length)continue;
      const setup=raw.namespace==='notion-read'&&raw.setup_guide==='notion'?'notion':raw.namespace==='microsoft-todo-read'&&raw.setup_guide==='microsoft-todo'?'microsoft-todo':raw.namespace==='google-sheets-read'&&raw.setup_guide==='google-sheets'?'google-sheets':raw.namespace==='google-contacts-read'&&raw.setup_guide==='google-contacts'?'google-contacts':raw.namespace==='google-tasks-read'&&raw.setup_guide==='google-tasks'?'google-tasks':raw.namespace==='outlook-mail-read'&&raw.setup_guide==='outlook-mail'?'outlook-mail':raw.namespace==='discord-read'&&raw.setup_guide==='discord'?'discord':raw.namespace==='dropbox-read'&&raw.setup_guide==='dropbox'?'dropbox':raw.namespace==='google-slides-read'&&raw.setup_guide==='google-slides'?'google-slides':raw.namespace==='outlook-calendar-read'&&raw.setup_guide==='outlook-calendar'?'outlook-calendar':raw.namespace==='outlook-contacts-read'&&raw.setup_guide==='outlook-contacts'?'outlook-contacts':raw.namespace==='mastodon-read'&&raw.setup_guide==='mastodon'?'mastodon':raw.namespace==='vimeo-read'&&raw.setup_guide==='vimeo'?'vimeo':raw.namespace==='smartsheet-read'&&raw.setup_guide==='smartsheet'?'smartsheet':raw.namespace==='zotero-read'&&raw.setup_guide==='zotero'?'zotero':raw.namespace==='wrike-read'&&raw.setup_guide==='wrike'?'wrike':raw.namespace==='microsoft-lists-read'&&raw.setup_guide==='microsoft-lists'?'microsoft-lists':raw.namespace==='sentry-read'&&raw.setup_guide==='sentry'?'sentry':raw.namespace==='microsoft-shifts-read'&&raw.setup_guide==='microsoft-shifts'?'microsoft-shifts':raw.namespace==='microsoft-planner-read'&&raw.setup_guide==='microsoft-planner'?'microsoft-planner':raw.namespace==='youtube-read'&&raw.setup_guide==='youtube'?'youtube':raw.namespace==='google-search-console-read'&&raw.setup_guide==='google-search-console'?'google-search-console':raw.namespace==='google-analytics-read'&&raw.setup_guide==='google-analytics'?'google-analytics':raw.namespace==='confluence-read'&&raw.setup_guide==='confluence'?'confluence':raw.namespace==='box-read'&&raw.setup_guide==='box'?'box':raw.namespace==='monday-read'&&raw.setup_guide==='monday'?'monday':raw.namespace==='miro-read'&&raw.setup_guide==='miro'?'miro':raw.namespace==='calendly-read'&&raw.setup_guide==='calendly'?'calendly':raw.namespace==='jira-read'&&raw.setup_guide==='jira'?'jira':raw.namespace==='hubspot-read'&&raw.setup_guide==='hubspot'?'hubspot':raw.namespace==='zoom-read'&&raw.setup_guide==='zoom'?'zoom':raw.namespace==='figma-read'&&raw.setup_guide==='figma'?'figma':raw.namespace==='todoist-read'&&raw.setup_guide==='todoist'?'todoist':raw.namespace==='airtable-read'&&raw.setup_guide==='airtable'?'airtable':raw.namespace==='microsoft-teams-read'&&raw.setup_guide==='microsoft-teams'?'microsoft-teams':raw.namespace==='linear-read'&&raw.setup_guide==='linear'?'linear':raw.namespace==='asana-read'&&raw.setup_guide==='asana'?'asana':raw.namespace==='onedrive-read'&&raw.setup_guide==='onedrive'?'onedrive':raw.namespace==='google-classroom-read'&&raw.setup_guide==='google-classroom'?'google-classroom':raw.namespace==='microsoft-onenote-read'&&raw.setup_guide==='microsoft-onenote'?'microsoft-onenote':raw.namespace==='trello-read'&&raw.setup_guide==='trello'?'trello':raw.namespace==='gitlab-read'&&raw.setup_guide==='gitlab'?'gitlab':raw.namespace==='google-forms-read'&&raw.setup_guide==='google-forms'?'google-forms':raw.namespace==='google-chat-read'&&raw.setup_guide==='google-chat'?'google-chat':null;
      ids.add(raw.namespace);entries.push({namespace:raw.namespace,group:raw.group,label:raw.label,summary:raw.summary,mark:raw.mark,authorization:directoryState(raw.authorization),reachability:'not-checked',apps,removable:raw.removable===true,setup_guide:setup,setup_dependency:directorySetupDependency(raw.namespace,raw.setup_dependency)});
    }
    return {visibility:'normal',entries,groups};
  }
  // `tasks` is the closed Google Tasks operation/app prefix, but
  // studio-tasks is already the independent Activity list DOM ID.
  const connectionBadgeId=appId=>appId==='tasks'?'studio-google-tasks':appId==='forms'?'studio-google-forms':appId==='chat'?'studio-google-chat':'studio-'+appId;
  function renderDirectoryFallback(value){
    const fallback=$('studio-connection-fallback');
    fallback.replaceChildren(node('span','','Connections'));
    const status=node('strong','',value);status.id='studio-google';fallback.append(status);
    fallback.hidden=false;
  }
  function closeConnectionGuide(){
    guideSelection=null;$('studio-connection-guide').hidden=true;text('studio-connection-guide-title','');$('studio-connection-guide-body').replaceChildren();
  }
  function openConnectionGuide(entry){
    if(!ready||muted||ended||directoryVisibility!=='normal'||connectionSelection?.pending||!setupGuides[entry.setup_guide])return;
    clearReadTargets();
    clearConnectionReview(true);guideSelection=entry.namespace;
    const guide=setupGuides[entry.setup_guide],body=$('studio-connection-guide-body');
    const steps=node('ol','connection-guide-steps');
    for(const step of guide.steps)steps.append(node('li','',step));
    const contents=[node('p','note',guide.intro),steps];
    if(!setupBlocked(entry)&&typeof guide.command==='string'&&guide.command){
      const command=node('pre','connection-guide-command',guide.command);command.tabIndex=0;command.setAttribute('aria-label','Local terminal command template');
      contents.push(node('p','connection-guide-caption','LOCAL COMMAND TEMPLATE'),command);
    }
    contents.push(node('p','note',guide.note));body.replaceChildren(...contents);
    text('studio-connection-guide-title',guide.title);$('studio-connection-guide').hidden=false;
    $('studio-connection-guide').scrollIntoView({block:'nearest'});renderConnectionControls();
  }
  const setupNeeded=entry=>!setupBlocked(entry)&&(entry.authorization==='not-configured'||entry.authorization==='disconnected');
  const directoryUnavailable=entry=>setupBlocked(entry)||entry.authorization==='unavailable';
  function directoryCounts(entries){
    const counts={saved:0,setup:0,blocked:0,unverified:0};
    for(const entry of entries){if(entry.authorization==='connected')counts.saved++;else if(setupNeeded(entry))counts.setup++;else if(setupBlocked(entry))counts.blocked++;else counts.unverified++;}
    return counts;
  }
  function directoryMatch(entry,filter,query){
    if(!entry||!(filter==='all'||filter==='saved'&&entry.authorization==='connected'||filter==='setup'&&setupNeeded(entry)||filter==='unavailable'&&directoryUnavailable(entry)))return false;
    const labels=[entry.label,entry.summary,...entry.apps.flatMap(app=>[app.label,authorizationLabel(entry,app.authorization)]),authorizationLabel(entry,entry.authorization)];
    if(setupBlocked(entry))labels.push('Live setup unavailable',setupDependencyLabels[directorySetupDependency(entry.namespace,entry.setup_dependency)]);
    return !query||labels.some(value=>typeof value==='string'&&value.toLocaleLowerCase().includes(query));
  }

  function applyDirectoryFilter(){
    const query=$('studio-connection-search').value.trim().toLocaleLowerCase(),list=$('studio-read-connection-list');
    let visible=0;
    for(const row of list.querySelectorAll('.connection-directory-row')){
      const entry=directoryEntries.find(item=>item.namespace===row.dataset.connectionId);
      const matches=directoryMatch(entry,directoryFilter,query);
      row.hidden=!matches;
      if(matches)visible++;
    }
    for(const group of list.querySelectorAll('.connection-directory-group'))group.hidden=!group.querySelector('.connection-directory-row:not([hidden])');
    $('studio-connection-empty').hidden=visible!==0;
    text('studio-connection-results',visible===directoryEntries.length?`${visible} connection surface${visible===1?'':'s'}`:`${visible} of ${directoryEntries.length} connection surfaces`);
    for(const control of $('studio-connection-filters').querySelectorAll('button'))control.setAttribute('aria-pressed',String(control.dataset.connectionFilter===directoryFilter));
  }
  // Composer navigation only: current host-projected connection metadata is
  // already visible in this owner room. Never open OAuth, send credentials,
  // dispatch work or manufacture a conversational receipt from this shortcut.
  function prepareConnectionComposer(original){
    if(typeof original!=='string'||original.length>120||/[\r\n]/.test(original))return false;
    if(!ready||ended||muted||document.hidden||$('studio-room').hidden||directoryVisibility!=='normal'||
       !directoryEntries.length||connectionSelection||typeof mediaIdle!=='function'||!mediaIdle())return false;
    const input=$('text');if(input.value!==original)return false;
    const command=original.trim().toLowerCase().replace(/ +/g,' ').replace(/[.!?]+$/,'');
    const all=/^(?:please )?(?:show|open|list) (?:me )?(?:my |the )?connections(?: please)?$/.test(command);
    const match=/^(?:please )?(?:(?:can|could|would) you )?(?:connect|link|set up) (?:to )?(?:my )?(.+?)(?: (?:to|with) vance)?(?: please)?$/.exec(command);
    const name=match?.[1];
    const entries=all?[]:directoryEntries.filter(entry=>entry.namespace!=='google'&&
      [entry.label,...entry.apps.map(app=>app.label)].some(label=>label.toLowerCase()===name));
    if(!all&&entries.length!==1)return false;
    const target=entries[0];
    clearReadTargets();closeConnectionGuide();directoryFilter='all';
    $('studio-connection-search').value=target?.label||'';applyDirectoryFilter();
    $('studio-read-connections').open=true;
    const row=target&&Array.from($('studio-read-connection-list').querySelectorAll('.connection-directory-row')).find(item=>item.dataset.connectionId===target.namespace);
    const message=target?
      `${target.label} · ${target.authorization==='connected'?'Saved authorization; live access not checked.':setupBlocked(target)?'Live setup unavailable. Review the requirements above.':'Review setup above. Nothing was connected.'}`:
      'Connection directory opened. Saved authorization is not a live check.';
    if(target&&target.authorization!=='connected'&&setupGuides[target.setup_guide])openConnectionGuide(target);
    else (row||$('studio-read-connections')).scrollIntoView({block:'start'});
    text('studio-read-connection-status',message);
    input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));
    return {message};
  }
  function renderConnectionDirectory(){
    const list=$('studio-read-connection-list');list.replaceChildren();
    if(directoryVisibility!=='normal'){
      renderDirectoryFallback(directoryVisibility==='offline'?'Offline · not loaded':directoryVisibility==='private'?'Hidden in private context':'Unavailable');
      text('studio-directory-summary','');text('studio-connection-results','');$('studio-connection-empty').hidden=true;return;
    }
    $('studio-connection-fallback').replaceChildren();$('studio-connection-fallback').hidden=true;
    const counts=directoryCounts(directoryEntries);
    text('studio-directory-summary',[`${counts.saved} saved`,counts.setup?`${counts.setup} setup`:'',counts.blocked?`${counts.blocked} setup unavailable`:'',counts.unverified?`${counts.unverified} verification unavailable`:''].filter(Boolean).join(' · '));
    for(const group of directoryGroups){
      const entries=directoryEntries.filter(entry=>entry.group===group.id);
      if(!entries.length)continue;
      const container=node('section','connection-directory-group');container.append(node('h3','connection-group-title',group.label));
      for(const entry of entries){
        const row=node('article','connection-directory-row');row.dataset.connectionId=entry.namespace;
        const mark=node('div','connection-mark',entry.mark);mark.setAttribute('aria-hidden','true');
        const copy=node('div','connection-copy');copy.append(node('h4','connection-title',entry.label),node('p','connection-description',entry.summary));
        const appStates=node('div','connection-app-states');
        for(const app of entry.apps){
          const line=node('div','connection-app-status');
          if(entry.apps.length>1)line.append(node('span','connection-app-label',app.label));
          const badge=node('span','connection-badge',authorizationLabel(entry,app.authorization));badge.id=connectionBadgeId(app.id);badge.dataset.state=app.authorization;badge.dataset.good=String(app.authorization==='connected');line.append(badge);appStates.append(line);
        }
        copy.append(appStates);
        if(setupBlocked(entry)){const dependency=node('div','connection-dependency'),badge=node('span','connection-badge','Live setup unavailable');badge.dataset.state='setup-unavailable';dependency.append(badge,node('p','connection-dependency-detail',setupDependencyLabels[directorySetupDependency(entry.namespace,entry.setup_dependency)]));copy.append(dependency);}
        row.append(mark,copy);
        const actions=node('div','connection-directory-actions'),allow=connectionEntries.find(item=>item.namespace===entry.namespace);
        if(targetRowAllowed(entry)){
          const choose=node('button','connection-action connection-target-link','Choose saved target');choose.type='button';choose.dataset.targetNamespace=entry.namespace;
          choose.setAttribute('aria-label','Choose a saved target for '+entry.label);
          choose.onclick=()=>{if(choose.isConnected)openReadTargets(entry);};actions.append(choose);
        }
        if(allow){
          const remove=node('button','connection-action','Review removal');remove.type='button';remove.dataset.namespace=allow.namespace;
          remove.setAttribute('aria-label','Review local removal of '+entry.label);
          remove.onclick=()=>{if(remove.isConnected&&connectionLive()&&!connectionSelection?.pending){clearReadTargets();closeConnectionGuide();requestConnectionReview(allow);}};
          actions.append(remove);
        }
        if(entry.setup_guide){
          const blocked=setupBlocked(entry),guide=node('button','connection-action connection-guide-link',blocked?'Requirements':'Setup guide');guide.type='button';guide.dataset.setupGuide=entry.setup_guide;
          guide.setAttribute('aria-label',(blocked?'Show live setup requirements for ':'Show setup guide for ')+entry.label);guide.onclick=()=>openConnectionGuide(entry);actions.append(guide);
        }
        if(actions.children.length)row.append(actions);container.append(row);
      }
      list.append(container);
    }
    applyDirectoryFilter();
  }
  function connectionLive(){return connectionControlsEnabled&&directoryVisibility==='normal'&&ready&&!muted&&!ended&&latestScope>=0&&typeof connectionRequest==='function'&&typeof mediaIdle==='function'&&mediaIdle();}
  function renderConnectionControls(){
    $('studio-read-connections').hidden=directoryVisibility!=='normal'||!directoryEntries.length||ended||muted;
    const can=connectionLive()&&!connectionSelection?.pending;
    for(const control of $('studio-read-connection-list').querySelectorAll('button[data-namespace]'))control.disabled=!can;
    for(const control of $('studio-read-connection-list').querySelectorAll('button[data-setup-guide]'))control.disabled=!ready||muted||ended||!!connectionSelection?.pending;
    for(const control of $('studio-read-connection-list').querySelectorAll('button[data-target-namespace]'))control.disabled=!targetLive(control.dataset.targetNamespace);
    $('studio-read-connection-review').hidden=!connectionSelection?.proof;
    $('studio-read-connection-confirm').disabled=!can||!connectionSelection?.proof;
    $('studio-read-connection-cancel').disabled=!!connectionSelection?.pending;
    text('studio-read-connection-target',connectionSelection?.proof?.label??'');
    syncReadTargets();
  }
  function clearConnectionReview(cancel=false){
    clearTimeout(connectionTimer);connectionTimer=null;
    if(cancel&&connectionSelection&&typeof connectionRequest==='function')connectionRequest({operation:'cancel'});
    connectionSelection=null;text('studio-read-connection-status','');renderConnectionControls();
  }
  function clearConnectionControls(){
    clearReadTargets();
    clearTimeout(connectionTimer);connectionTimer=null;connectionEntries=[];connectionSelection=null;
    directoryVisibility='unavailable';directoryEntries=[];directoryGroups=[];directorySignature='';directoryFilter='all';
    $('studio-connection-search').value='';closeConnectionGuide();text('studio-read-connection-status','');
    renderConnectionDirectory();renderConnectionControls();
  }
  function setConnectionDirectory(studio){
    const meta=directoryProjection(studio),raw=studio.removable_read_connections;
    const entries=connectionControlsEnabled&&meta.visibility==='normal'&&Array.isArray(raw)?raw.filter(x=>x&&typeof x.namespace==='string'&&/^[a-z-]{1,64}$/.test(x.namespace)&&typeof x.label==='string'&&x.label.length<=80&&meta.entries.some(item=>item.namespace===x.namespace&&(item.removable||!Object.hasOwn(studio,'connection_directory')))).slice(0,100):[];
    if(connectionSelection&&!entries.some(x=>x.namespace===connectionSelection.namespace))clearConnectionReview();
    if(meta.visibility!=='normal'){
      directoryFilter='all';$('studio-connection-search').value='';closeConnectionGuide();
    }else if(guideSelection&&!meta.entries.some(item=>item.namespace===guideSelection&&item.setup_guide))closeConnectionGuide();
    const signature=JSON.stringify([meta,entries]);
    if(readTargetSelection&&(signature!==directorySignature||meta.visibility!=='normal'||!meta.entries.some(entry=>entry.namespace===readTargetSelection.namespace&&entry.authorization==='connected')))clearReadTargets();
    if(transientBinding&&(meta.visibility!=='normal'||!meta.entries.some(entry=>entry.namespace===transientProfile(transientBinding.operation)?.namespace&&entry.authorization==='connected')))clearTransientRead();
    directoryVisibility=meta.visibility;directoryEntries=meta.entries;directoryGroups=meta.groups;connectionEntries=entries;
    if(signature!==directorySignature){directorySignature=signature;renderConnectionDirectory();}
    const messaging=studio.channel?.available===false?'No messaging transport is available to this session.':'';
    const reason=meta.visibility==='offline'?'Provider credentials and earlier connected work are not loaded.':meta.visibility==='private'?'Connections are hidden in this private context.':meta.visibility==='normal'?'Saved authorization is not a live provider check.':'Authorization could not be verified.';
    const legacy=Object.hasOwn(studio,'connection_directory')?'':[studio.google,studio.canvas,studio.workspace,studio.github,studio.notion,studio.microsoft_todo,studio.slack,studio.google_sheets,studio.google_contacts,studio.google_tasks,studio.outlook_mail,studio.discord,studio.dropbox,studio.google_slides,studio.outlook_calendar,studio.outlook_contacts,studio.microsoft_teams,studio.linear,studio.asana,studio.onedrive,studio.google_classroom,studio.microsoft_onenote,studio.trello,studio.gitlab,studio.google_forms].map(provider=>typeof provider?.reason==='string'?provider.reason:'').filter(Boolean).join(' ');
    text('studio-connection-note',[reason,legacy,messaging].filter(Boolean).join(' '));
    renderConnectionControls();
  }
  $('studio-connection-search').addEventListener('input',()=>{clearReadTargets();closeConnectionGuide();applyDirectoryFilter();});
  $('studio-connection-filters').addEventListener('click',event=>{
    const value=event.target?.dataset?.connectionFilter;if(!['all','saved','setup','unavailable'].includes(value))return;
    directoryFilter=value;clearReadTargets();closeConnectionGuide();applyDirectoryFilter();
  });
  button('studio-connection-guide-close',closeConnectionGuide);
  function connectionNonce(){return Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');}
  function watchConnectionResponse(request){
    clearTimeout(connectionTimer);connectionTimer=setTimeout(()=>{
      if(connectionSelection?.request!==request)return;
      clearConnectionReview();text('studio-read-connection-status','No confirmed response. Refresh or reopen this session before making another request.');
    },10000);
  }
  function requestConnectionReview(entry){
    clearConnectionReview(true);const request=connectionNonce();
    connectionSelection={namespace:entry.namespace,scope:latestScope,request,pending:true,proof:null};
    text('studio-read-connection-status','Checking the exact saved connection…');renderConnectionControls();
    if(connectionRequest({operation:'preview',namespace:entry.namespace,scope:latestScope,request})===false){connectionSelection=null;text('studio-read-connection-status','Connection review is unavailable.');renderConnectionControls();}else watchConnectionResponse(request);
  }
  function readConnectionReview(value){
    if(!connectionSelection||value.request!==connectionSelection.request||value.namespace!==connectionSelection.namespace||value.scope!==connectionSelection.scope||value.scope!==latestScope)return;
    clearTimeout(connectionTimer);connectionTimer=null;
    const p=value.proof;connectionSelection.pending=false;
    connectionSelection.proof=p&&p.namespace===value.namespace&&p.scope===value.scope&&typeof p.label==='string'&&typeof p.digest==='string'&&/^[a-f0-9]{64}$/.test(p.digest)?p:null;
    text('studio-read-connection-status',connectionSelection.proof?'Review the local removal above.':'Saved connection review is unavailable. Refresh the session.');renderConnectionControls();
  }
  function submitConnectionRemoval(){
    const selection=connectionSelection;
    if(!connectionLive()||!selection?.proof||selection.pending||selection.scope!==latestScope)return;
    selection.pending=true;selection.request=connectionNonce();text('studio-read-connection-status','Removing the reviewed local grant…');renderConnectionControls();
    if(connectionRequest({operation:'confirm',namespace:selection.namespace,scope:selection.scope,digest:selection.proof.digest,request:selection.request})===false){clearConnectionReview();text('studio-read-connection-status','No confirmation received. Refresh before making another request.');}else watchConnectionResponse(selection.request);
  }
  function connectionResult(value){
    if(!connectionSelection||value.request!==connectionSelection.request||value.namespace!==connectionSelection.namespace||value.scope!==connectionSelection.scope)return;
    clearConnectionReview();text('studio-read-connection-status',value.status==='removed-local'?'Local connection removed. Open a fresh private session to check remaining connections.':'Local removal could not be verified. Reopen or refresh the session before retrying.');
  }
  button('studio-read-connection-confirm',submitConnectionRemoval);
  button('studio-read-connection-cancel',()=>clearConnectionReview(true));
  $('studio-read-connections').addEventListener('toggle',event=>{if(!event.target.open){clearReadTargets();if(!connectionSelection?.pending){clearConnectionReview(true);closeConnectionGuide();}}renderConnectionControls();});
  // This chooser only exposes exact local read admissions. Closed command
  // syntax, masked labels and exact scope/generation/nonce are presentation
  // checks; the server still independently binds/reviews any later Send.
  const outlookFolderAliases=new Set(['archive','clutter','conflicts','conversationhistory','deleteditems','drafts','inbox','junkemail','localfailures','msgfolderroot','outbox','recoverableitemsdeletions','scheduled','searchfolders','sentitems','serverfailures','syncissues']);
  const readTargetSpecs=Object.freeze({
    'google-tasks-read':{title:'Google Tasks',kind:'List',commands:[
      {label:'Prepare list metadata',pattern:/^Read Google Tasks metadata for list ID ([A-Za-z0-9_-]{1,254}={0,2})$/},
      {label:'Prepare 10-task page',pattern:/^Read 10 tasks from Google Tasks list ID ([A-Za-z0-9_-]{1,254}={0,2})$/},
    ]},
    'google-contacts-read':{title:'Google Contacts',kind:'Contact record',commands:[
      {label:'Prepare contact read',pattern:/^Read Google Contacts resource (people\/c[A-Za-z0-9_-]{1,255})$/},
    ]},
    'google-sheets-read':{title:'Google Sheets',kind:'Spreadsheet',commands:[
      {label:'Prepare sheet metadata',pattern:/^Read Google Sheets metadata for spreadsheet ID ([A-Za-z0-9_-]{1,256})$/},
    ]},
    'outlook-mail-read':{title:'Outlook Mail',kind:'Folder',validId:value=>/[A-Za-z0-9]/.test(value)&&!outlookFolderAliases.has(value.toLowerCase()),commands:[
      {label:'Prepare folder metadata',pattern:/^Read Outlook Mail metadata for folder ID "([A-Za-z0-9_+/-]{1,510}={0,2})"$/},
      {label:'Prepare 5-message page',pattern:/^Read 5 Outlook Mail messages from folder ID "([A-Za-z0-9_+/-]{1,510}={0,2})"$/},
    ]},
    'discord-read':{title:'Discord',kind:'Channel',validId:value=>BigInt(value)<18446744073709551616n,commands:[
      {label:'Prepare channel metadata',pattern:/^Read Discord metadata for channel ID ([1-9][0-9]{16,19})$/},
      {label:'Prepare 5-message page',pattern:/^Read 5 Discord messages from channel ID ([1-9][0-9]{16,19})$/},
    ]},
    'dropbox-read':{title:'Dropbox',kind:'Item',commands:[
      {label:'Prepare item metadata',pattern:/^Read Dropbox metadata for item ID (id:[A-Za-z0-9_-]{6,256})$/},
      {label:'Prepare 10-item page',pattern:/^List 10 Dropbox items from folder ID (id:[A-Za-z0-9_-]{6,256})$/},
    ]},
    'google-slides-read':{title:'Google Slides',kind:'Presentation',commands:[
      {label:'Prepare presentation metadata',pattern:/^Read Google Slides metadata for presentation ID ([A-Za-z0-9_-]{1,256})$/},
      ...Array.from({length:20},(_,i)=>({label:`Prepare saved page ${i+1} text`,pattern:/^Read Google Slides text from presentation ID ([A-Za-z0-9_-]{1,256}) page ID ([A-Za-z0-9_][A-Za-z0-9_:-]{4,127})$/,page:true})),
    ]},
    'outlook-calendar-read':{title:'Outlook Calendar',kind:'Calendar',validId:value=>/[A-Za-z0-9]/.test(value)&&!['calendar','calendars','default','primary','me','mycalendar','calendarview'].includes(value.toLowerCase()),commands:[
      {label:'Prepare calendar metadata',pattern:/^Read Outlook Calendar metadata for calendar ID "([A-Za-z0-9_+/-]{1,510}={0,2})"$/},
    ]},
    'outlook-contacts-read':{title:'Outlook Contacts',kind:'Contact record',validId:value=>/[A-Za-z0-9]/.test(value),commands:[
      {label:'Prepare contact metadata',pattern:/^Read Outlook Contacts metadata for contact ID "([A-Za-z0-9_+/-]{1,510}={0,2})"$/},
    ]},
    'mastodon-read':{title:'Mastodon',kind:'List',maxTargets:1,validId:value=>/^[1-9][0-9]{0,18}$/.test(value)&&BigInt(value)<=9223372036854775807n,commands:[
      {label:'Prepare list metadata',pattern:/^Read Mastodon list metadata ID "([1-9][0-9]{0,18})"$/},
    ]},
    'vimeo-read':{title:'Vimeo',kind:'Video',maxTargets:1,validId:value=>/^[1-9][0-9]{0,18}$/.test(value)&&BigInt(value)<=9223372036854775807n,commands:[
      {label:'Prepare video metadata',pattern:/^Read Vimeo video metadata ID "([1-9][0-9]{0,18})"$/},
    ]},
    'smartsheet-read':{title:'Smartsheet',kind:'Sheet',maxTargets:1,validId:value=>/^[1-9][0-9]{0,18}$/.test(value)&&BigInt(value)<=9223372036854775807n,commands:[
      {label:'Prepare selected cell',pattern:/^Read Smartsheet cell sheet ID "([1-9][0-9]{0,18})" row ID "([1-9][0-9]{0,18})" column ID "([1-9][0-9]{0,18})"$/,validate:match=>[match[2],match[3]].every(value=>BigInt(value)<=9223372036854775807n)},
    ]},
    'zotero-read':{title:'Zotero',kind:'Item',maxTargets:1,validId:value=>/^[23456789ABCDEFGHIJKLMNPQRSTUVWXYZ]{8}$/.test(value),commands:[
      {label:'Prepare bibliography record',pattern:/^Read Zotero bibliography item key "([23456789ABCDEFGHIJKLMNPQRSTUVWXYZ]{8})"$/},
    ]},
    'wrike-read':{title:'Wrike',kind:'Schedule',maxTargets:1,validId:value=>/^[A-Z0-9]{16}$/.test(value),commands:[
      {label:'Prepare base schedule',pattern:/^Read Wrike base work schedule ID "([A-Z0-9]{16})"$/},
    ]},
    'microsoft-lists-read':{title:'Microsoft Lists',kind:'List',maxTargets:1,validId:value=>value!=='00000000-0000-0000-0000-000000000000',commands:[
      {label:'Prepare list metadata',pattern:/^Read Microsoft Lists metadata for list ID "([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"$/},
      ...Array.from({length:20},(_,i)=>({label:`Prepare saved item ${i+1} title`,pattern:/^Read Microsoft Lists item title for list ID "([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})" item ID "([1-9][0-9]{0,9})"$/,page:true})),
    ]},
    'sentry-read':{title:'Sentry',kind:'Organization',maxTargets:1,commands:[
      {label:'Prepare organization metadata',pattern:/^Read Sentry metadata for organization ID "([1-9][0-9]{0,18})"$/},
    ]},
    'microsoft-shifts-read':{title:'Microsoft Shifts',kind:'Saved target',maxTargets:20,pair:true,pairMax:77,validParentId:value=>/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value)&&value!=='00000000-0000-0000-0000-000000000000',validChildId:value=>/^SHFT_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value)&&value!=='SHFT_00000000-0000-0000-0000-000000000000',commands:[
      {label:'Prepare shared shift times',pattern:/^Read Microsoft Shifts metadata for team ID "([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})" shift ID "(SHFT_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"$/,childPair:true},
    ]},
    'microsoft-planner-read':{title:'Microsoft Planner',kind:'Plan',maxTargets:20,commands:[
      {label:'Prepare plan metadata',pattern:/^Read Microsoft Planner metadata for plan ID "([A-Za-z0-9_-]{28})"$/},
    ]},
    'youtube-read':{title:'YouTube',kind:'Video',maxTargets:20,commands:[
      {label:'Prepare video metadata',pattern:/^Read YouTube metadata for video ID "([A-Za-z0-9_-]{11})"$/},
    ]},
    'google-search-console-read':{title:'Google Search Console',kind:'Property',maxTargets:20,validId:value=>value.replace(/^sc-domain:|^https:\/\//,'').replace(/\/$/,'').length<=253,commands:[
      {label:'Prepare property metadata',pattern:/^Read Google Search Console metadata for property "((?:sc-domain:(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?|https:\/\/(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\/))"$/},
    ]},
    'google-analytics-read':{title:'Google Analytics',kind:'Property',maxTargets:20,commands:[
      {label:'Prepare property metadata',pattern:/^Read Google Analytics metadata for property ID "([1-9][0-9]{0,18})"$/},
    ]},
    'confluence-read':{title:'Confluence',kind:'Page',maxTargets:20,commands:[
      {label:'Prepare page metadata',pattern:/^Read Confluence metadata for page ID "([1-9][0-9]{0,18})"$/},
    ]},
    'box-read':{title:'Box',kind:'File',maxTargets:20,commands:[
      {label:'Prepare file metadata',pattern:/^Read Box metadata for file ID "([1-9][0-9]{0,18})"$/},
    ]},
    'monday-read':{title:'monday.com',kind:'Board',maxTargets:20,commands:[
      {label:'Prepare board metadata',pattern:/^Read monday\.com metadata for board ID "([1-9][0-9]{0,18})"$/},
    ]},
    'miro-read':{title:'Miro',kind:'Board',maxTargets:20,commands:[
      {label:'Prepare board metadata',pattern:/^Read Miro metadata for board ID "([A-Za-z0-9_-]{8,126}={0,2})"$/},
    ]},
    'calendly-read':{title:'Calendly',kind:'Event type',maxTargets:20,commands:[
      {label:'Prepare event type metadata',pattern:/^Read Calendly metadata for event type ID "([A-Za-z0-9_-]{8,128})"$/},
    ]},
    'jira-read':{title:'Jira',kind:'Issue',maxTargets:20,commands:[
      {label:'Prepare issue metadata',pattern:/^Read Jira metadata for issue ID "([1-9][0-9]{0,18})"$/},
    ]},
    'hubspot-read':{title:'HubSpot',kind:'Company',maxTargets:20,commands:[
      {label:'Prepare company metadata',pattern:/^Read HubSpot metadata for company ID "([1-9][0-9]{0,18})"$/},
    ]},
    'zoom-read':{title:'Zoom',kind:'Account',maxTargets:1,commands:[
      {label:'Prepare 5-meeting page',pattern:/^Read Zoom upcoming hosted meetings for user ID "([A-Za-z0-9_-]{4,128})" limit 5$/},
    ]},
    'figma-read':{title:'Figma',kind:'File',maxTargets:20,commands:[
      {label:'Prepare file metadata',pattern:/^Read Figma metadata for file key "([A-Za-z0-9]{8,128})"$/},
    ]},
    'todoist-read':{title:'Todoist',kind:'Project',maxTargets:20,commands:[
      {label:'Prepare 5-task page',pattern:/^Read Todoist active tasks for project ID "([A-Za-z0-9]{1,64})" limit 5$/},
    ]},
    'airtable-read':{title:'Airtable',kind:'Table',maxTargets:20,commands:[]},
    'microsoft-teams-read':{title:'Microsoft Teams',kind:'Saved target',maxTargets:20,pair:true,pairMax:256,validParentId:value=>/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value)&&value!=='00000000-0000-0000-0000-000000000000',validChildId:value=>/^19:[A-Za-z0-9_-]{1,200}@thread\.tacv2$/.test(value),tailSource:value=>value.slice(0,-'@thread.tacv2'.length),commands:[
      {label:'Prepare channel metadata',pattern:/^Read Microsoft Teams channel metadata for team ID "([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})" channel ID "(19:[A-Za-z0-9_-]{1,200}@thread\.tacv2)"$/,childPair:true},
    ]},
    'linear-read':{title:'Linear',kind:'Project',validId:value=>value!=='00000000-0000-0000-0000-000000000000',commands:[
      {label:'Prepare project metadata',pattern:/^Read Linear metadata for project ID ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/},
      {label:'Prepare issue metadata',pattern:/^Read Linear issues from project ID ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}) limit 10$/},
    ]},
    'asana-read':{title:'Asana',kind:'Project',commands:[
      {label:'Prepare project metadata',pattern:/^Read Asana metadata for project ID ([1-9][0-9]{0,63})$/},
      {label:'Prepare task metadata',pattern:/^Read Asana tasks from project ID ([1-9][0-9]{0,63}) limit 10$/},
    ]},
    'google-classroom-read':{title:'Google Classroom',kind:'Course',commands:[
      {label:'Prepare course metadata',pattern:/^Read Google Classroom metadata for course ID ([1-9][0-9]{0,63})$/},
      {label:'Prepare coursework metadata',pattern:/^Read Google Classroom coursework from course ID ([1-9][0-9]{0,63}) limit 10$/},
    ]},
    'google-chat-read':{title:'Google Chat',kind:'Space',commands:[
      {label:'Prepare space metadata',pattern:/^Read Google Chat space metadata for space ID "([A-Za-z0-9_-]{1,256})"$/},
    ]},
    'google-forms-read':{title:'Google Forms',kind:'Form',commands:[
      {label:'Prepare form metadata',pattern:/^Read Google Forms metadata for form ID "([A-Za-z0-9_-]{1,256})"$/},
    ]},
    'gitlab-read':{title:'GitLab',kind:'Project',validId:value=>value.length<=256&&value.split('/').every(part=>!part.endsWith('.')&&!part.endsWith('.git')),commands:[
      {label:'Prepare project metadata',pattern:/^Read GitLab project metadata for project path "([A-Za-z0-9][A-Za-z0-9._-]{0,63}(?:\/[A-Za-z0-9][A-Za-z0-9._-]{0,63}){1,5})"$/},
      {label:'Prepare 10-issue metadata',pattern:/^Read GitLab issues from project path "([A-Za-z0-9][A-Za-z0-9._-]{0,63}(?:\/[A-Za-z0-9][A-Za-z0-9._-]{0,63}){1,5})" limit 10$/},
    ]},
    'trello-read':{title:'Trello',kind:'Saved target',maxTargets:40,pair:true,pairMax:48,validId:value=>typeof value==='string'&&/^[0-9a-f]{24}$/.test(value)&&value.length===24,commands:[
      {label:'Prepare board metadata',pattern:/^Read Trello board metadata for board ID "([0-9a-f]{24})"$/},
      {label:'Prepare card metadata',pattern:/^Read Trello card metadata for board ID "([0-9a-f]{24})" card ID "([0-9a-f]{24})"$/,childPair:true},
    ]},
    'microsoft-onenote-read':{title:'Microsoft OneNote',kind:'Saved target',maxTargets:40,pair:true,pairMax:900,validId:value=>!['me','root','notebooks','sections','pages','content','preview','resources','recent','default','sectiongroups'].includes(value.toLowerCase()),commands:[
      {label:'Prepare notebook metadata',pattern:/^Read OneNote notebook metadata for notebook ID "([A-Za-z0-9_!-]{1,512})"$/},
      {label:'Prepare section metadata',pattern:/^Read OneNote section metadata for notebook ID "([A-Za-z0-9_!-]{1,512})" section ID "([A-Za-z0-9_!-]{1,512})"$/,childPair:true},
      {label:'Prepare 10-page metadata',pattern:/^Read OneNote pages from notebook ID "([A-Za-z0-9_!-]{1,512})" section ID "([A-Za-z0-9_!-]{1,512})" limit 10$/,childPair:true},
    ]},
    'onedrive-read':{title:'OneDrive',kind:'Item',validId:value=>!['root','me','drive','items','children','special','content','sharedwithme','recent'].includes(value.toLowerCase()),commands:[
      {label:'Prepare item metadata',pattern:/^Read OneDrive metadata for item ID "([A-Za-z0-9_!-]{1,512})"$/},
      {label:'Prepare 10-item page',pattern:/^Read OneDrive children from folder ID "([A-Za-z0-9_!-]{1,512})" limit 10$/},
    ]},
  });
  function targetRowAllowed(entry){return connectionControlsEnabled&&entry?.authorization==='connected'&&Object.hasOwn(readTargetSpecs,entry.namespace);}
  function targetLive(namespace){
    if(!connectionControlsEnabled||directoryVisibility!=='normal'||!ready||muted||ended||document.hidden||$('studio-room').hidden||
       connectionSelection?.pending||!$('studio-read-connections').open||$('send').disabled||$('text').disabled||typeof readTargetRequest!=='function'||typeof readTargetBinding!=='function'||
       !directoryEntries.some(entry=>entry.namespace===namespace&&targetRowAllowed(entry)))return null;
    const binding=readTargetBinding();
    return binding&&Number.isSafeInteger(binding.scope)&&binding.scope>=0&&binding.scope===latestScope&&Number.isSafeInteger(binding.generation)&&binding.generation>=0?binding:null;
  }
  function targetBound(selection){
    if(!selection||readTargetSelection!==selection)return false;
    const binding=targetLive(selection.namespace);
    return !!binding&&binding.scope===selection.scope&&binding.generation===selection.generation;
  }
  function readTargetProjection(page,selection){
    const spec=readTargetSpecs[selection.namespace];
    if(!spec||!page||Object.keys(page).sort().join(',')!=='generation,namespace,scope,targets'||page.namespace!==selection.namespace||page.scope!==selection.scope||page.generation!==selection.generation||!Array.isArray(page.targets)||page.targets.length<1||page.targets.length>(spec.maxTargets||20))return null;
    if(selection.namespace==='airtable-read')return window.VanceAirtableTransient?.targetProjection(page,selection)||null;
    if(spec.pair)return pairedTargetProjection(page,spec);
    const rows=[],seenIds=new Set(),seenNumbers=new Set();
    for(const raw of page.targets){
      if(!raw||Object.keys(raw).sort().join(',')!=='commands,label'||typeof raw.label!=='string'||!Array.isArray(raw.commands)||raw.commands.length<1||raw.commands.length>spec.commands.length)return null;
      const labelPrefix=spec.kind+' ', labelMatch=raw.label.startsWith(labelPrefix)&&/^([1-9]|1[0-9]|20) · …(.{1,6})$/.exec(raw.label.slice(labelPrefix.length));
      if(!labelMatch||seenNumbers.has(labelMatch[1]))return null;
      const commands=[],seenOperations=new Set(),seenPages=new Set();let identifier=null;
      for(const item of raw.commands){
        if(!item||Object.keys(item).sort().join(',')!=='label,text'||typeof item.text!=='string'||typeof item.label!=='string'||seenOperations.has(item.label))return null;
        const operation=spec.commands.find(command=>command.label===item.label),match=operation?.pattern.exec(item.text);
        if(!match||match[0]!==item.text||spec.validId&&!spec.validId(match[1])||operation.validate&&!operation.validate(match)||identifier!==null&&identifier!==match[1])return null;
        if(operation.page){if(!match[2]||seenPages.has(match[2]))return null;seenPages.add(match[2]);}
        identifier=match[1];seenOperations.add(item.label);commands.push({label:item.label,text:item.text});
      }
      if(!identifier||seenIds.has(identifier)||labelMatch[2]!== (identifier.length>6?identifier.slice(-6):'•••'))return null;
      seenNumbers.add(labelMatch[1]);seenIds.add(identifier);rows.push({label:raw.label,commands});
    }
    return rows;
  }
  // Exact parent and independently admitted parent/child targets cannot be
  // treated as one-ID rows or unrelated secondary pages.
  function pairedTargetProjection(page,spec){
    const rows=[],seenTargets=new Set(),seenNumbers=new Set(),counts={parent:0,child:0};
    const validParent=spec.validParentId||spec.validId,validChild=spec.validChildId||spec.validId;
    for(const raw of page.targets){
      if(!raw||Object.keys(raw).sort().join(',')!=='commands,label'||typeof raw.label!=='string'||!Array.isArray(raw.commands)||raw.commands.length<1||raw.commands.length>Math.min(2,spec.commands.length))return null;
      const label=/^Saved target ([1-9]|[1-3][0-9]|40) · …(.{1,6})$/.exec(raw.label);
      if(!label||label[0]!==raw.label||Number(label[1])>(spec.maxTargets||40)||seenNumbers.has(label[1]))return null;
      const commands=[],seen=new Set();let parent=null,child=null,kind=null;
      for(const item of raw.commands){
        if(!item||Object.keys(item).sort().join(',')!=='label,text'||typeof item.label!=='string'||typeof item.text!=='string'||seen.has(item.label))return null;
        const op=spec.commands.find(command=>command.label===item.label),match=op?.pattern.exec(item.text),isChild=op?.childPair===true;
        if(!match||match[0]!==item.text||!validParent(match[1])||(isChild&&(!match[2]||!validChild(match[2])||match[1].length+match[2].length>spec.pairMax)))return null;
        const nextKind=isChild?'child':'parent',nextChild=isChild?match[2]:null;
        if(kind!==null&&(kind!==nextKind||parent!==match[1]||child!==nextChild))return null;
        kind=nextKind;parent=match[1];child=nextChild;seen.add(item.label);commands.push({label:item.label,text:item.text});
      }
      const identifier=child||parent,key=kind+':'+identifier,tail=identifier&&spec.tailSource?spec.tailSource(identifier):identifier;
      if(!identifier||!tail||seenTargets.has(key)||++counts[kind]>20||label[2]!== (tail.length>6?tail.slice(-6):'•••'))return null;
      seenNumbers.add(label[1]);seenTargets.add(key);rows.push({label:raw.label,commands});
    }
    return rows;
  }
  function clearReadTargets(){
    clearTimeout(readTargetTimer);readTargetTimer=null;readTargetSelection=null;
    $('studio-read-targets').hidden=true;text('studio-read-target-title','');text('studio-read-target-status','');$('studio-read-target-list').replaceChildren();
  }
  function syncReadTargets(){
    const selection=readTargetSelection;
    if(!selection)return;
    if(!targetBound(selection)){clearReadTargets();return;}
    const empty=$('text').value==='';
    for(const control of $('studio-read-target-list').querySelectorAll('button'))control.disabled=!empty;
    if(selection.rows)text('studio-read-target-status',empty?'Saved admission only. Nothing has been retrieved.':'Clear your current message before copying a saved-target request.');
  }
  function copyReadTarget(selection,command){
    if(!targetBound(selection)||!selection.rows?.some(row=>row.commands.includes(command))||$('text').value!=='')return;
    const composer=$('text');composer.value=command.text;
    composer.dispatchEvent(new Event('input',{bubbles:true}));clearReadTargets();composer.focus();composer.setSelectionRange?.(composer.value.length,composer.value.length);
  }
  function openReadTargets(entry){
    const binding=targetLive(entry.namespace);if(!binding)return;
    clearReadTargets();closeConnectionGuide();if(connectionSelection)clearConnectionReview(true);
    const selection={namespace:entry.namespace,scope:binding.scope,generation:binding.generation,request:connectionNonce(),pending:true,rows:null};
    readTargetSelection=selection;text('studio-read-target-title',readTargetSpecs[entry.namespace].title);text('studio-read-target-status','Reading saved admissions on this device…');$('studio-read-targets').hidden=false;
    if(!targetBound(selection)||readTargetRequest({namespace:selection.namespace,scope:selection.scope,generation:selection.generation,request:selection.request})!==true){clearReadTargets();return;}
    readTargetTimer=setTimeout(()=>{if(readTargetSelection===selection&&selection.pending){selection.pending=false;text('studio-read-target-status','No saved-target response. Close and refresh before trying again.');}},8000);
    $('studio-read-targets').scrollIntoView({block:'nearest'});
  }
  function readTargetResponse(value){
    const selection=readTargetSelection;
    if(!selection?.pending||value.request!==selection.request||value.scope!==selection.scope||value.generation!==selection.generation||value.namespace!==selection.namespace)return;
    if(!targetBound(selection)){clearReadTargets();return;}
    clearTimeout(readTargetTimer);readTargetTimer=null;selection.pending=false;
    const rows=Object.keys(value).sort().join(',')==='generation,namespace,page,request,scope,type'?readTargetProjection(value.page,selection):null;
    if(!rows){text('studio-read-target-status','Saved targets are unavailable. Refresh before trying again.');return;}
    selection.rows=rows;
    for(const row of rows){
      const target=node('article','read-target-row'),operations=node('div','read-target-operations');target.append(node('h4','',row.label));
      for(const command of row.commands){
        const control=node('button','read-target-operation',command.label);control.type='button';control.setAttribute('aria-label',command.label+' for '+row.label);
        control.onclick=()=>copyReadTarget(selection,command);operations.append(control);
      }
      target.append(operations);$('studio-read-target-list').append(target);
    }
    syncReadTargets();
  }
  button('studio-read-target-close',clearReadTargets);
  $('text').addEventListener('input',syncReadTargets);
  function memoryEditLive(){return memoryLive()&&memoryEditEnabled&&memoryWritable&&memoryOpen&&!memoryPending&&!memoryMutation&&typeof memoryWrite==='function'&&typeof mediaIdle==='function'&&mediaIdle();}
  function closeMemoryEditor(){
    memoryEditor=null;$('studio-memory-editor').hidden=true;$('studio-memory-forget-panel').hidden=true;
    $('studio-memory-name').value='';$('studio-memory-name').readOnly=false;$('studio-memory-value').value='';
    text('studio-memory-forget-name','');
  }
  function renderMemoryControls(){
    $('studio-memory-panel').hidden=!memoryEnabled||ended;
    $('studio-memory-open').disabled=!memoryLive();
    $('studio-memory-open').textContent=memoryOpen?'Hide saved facts':'Inspect saved facts';
    $('studio-memory-open').setAttribute('aria-expanded',String(memoryOpen));
    $('studio-memory-content').hidden=!memoryOpen;
    $('studio-memory-prev').disabled=!memoryLive()||!!memoryPending||!!memoryMutation||memoryOffset===0;
    $('studio-memory-next').disabled=!memoryLive()||!!memoryPending||!!memoryMutation||!memoryMore||memoryOffset>=10000;
    $('studio-memory-refresh').disabled=!memoryLive()||!!memoryPending||!!memoryMutation;
    $('studio-memory-add').hidden=!memoryWritable;
    $('studio-memory-add').disabled=!memoryEditLive();
    $('studio-memory-save').disabled=!memoryEditLive()||memoryEditor?.operation!=='save';
    $('studio-memory-forget-confirm').disabled=!memoryEditLive()||memoryEditor?.operation!=='forget';
    for(const control of $('studio-memory-facts').querySelectorAll('[data-memory-action]'))control.disabled=control.dataset.memoryAction==='private-forget'?!(privateFactForget&&memoryLive()&&memoryOpen&&!memoryPending&&!memoryMutation):!memoryEditLive();
  }
  function clearMemory(){
    memoryOpen=false;memoryPending=null;memoryOffset=0;memoryMore=false;
    memoryWritable=false;memoryMutation=null;closeMemoryEditor();privateFactForget?.retire();
    $('studio-memory-facts').replaceChildren();text('studio-memory-status','');text('studio-memory-help','');
    renderMemoryControls();
  }
  function requestMemory(offset){
    if(!memoryLive()||!memoryOpen||memoryPending||memoryMutation||offset<0||offset>10000)return;
    closeMemoryEditor();memoryWritable=false;privateFactForget?.retire();
    $('studio-memory-facts').replaceChildren();text('studio-memory-help','');text('studio-memory-status','Reading saved facts…');
    const request=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
    memoryPending={scope:latestScope,offset,request};renderMemoryControls();
    if(memoryRequest(memoryPending)===false){memoryPending=null;text('studio-memory-status','Facts unavailable in this session.');renderMemoryControls();}
  }
  function readMemory(value){
    if(!memoryLive()||!memoryOpen||!memoryPending||value.request!==memoryPending.request||value.scope!==latestScope||value.offset!==memoryPending.offset)return;
    memoryOffset=value.offset;memoryPending=null;memoryMore=false;
    const page=value.page;
    if(!page||!Array.isArray(page.facts)){text('studio-memory-status','Facts unavailable in this context.');renderMemoryControls();return;}
    const facts=page.facts.slice(0,20).filter(f=>f&&typeof f.name==='string'&&typeof f.content==='string'&&['owner-saved','local-record'].includes(f.source));
    memoryWritable=memoryEditEnabled&&page.editable===true&&page.context===null;
    const label=typeof page.context==='string'?`Company · ${page.context}`:'Normal assistant';
    text('studio-memory-status',`${label} · ${facts.length?`Saved facts ${memoryOffset+1}–${memoryOffset+facts.length}`:'No saved facts on this page'}`);
    $('studio-memory-facts').replaceChildren(...facts.map(f=>{
      const li=node('li');li.append(node('strong','',f.name),node('p','fact-content',f.content),node('p','task-meta',`${f.source==='owner-saved'?'Owner-saved':'Local record'} · ${formatDate(f.updated_at)}`));
      if(memoryWritable&&typeof f.digest==='string'&&/^[a-f0-9]{64}$/.test(f.digest)){
        const controls=node('div','controls');
        for(const [operation,label] of [['save','Edit'],['forget','Forget']]){const control=node('button','',label);control.type='button';control.dataset.memoryAction=operation;control.addEventListener('click',()=>{if(control.isConnected&&memoryEditLive())openMemoryEditor(operation,f);});controls.append(control);}
        li.append(controls);
      }else if(privateFactForget&&['personal','habitat'].includes(page.context)&&typeof f.private_forget_digest==='string'&&/^[a-f0-9]{64}$/.test(f.private_forget_digest)){
        const controls=node('div','controls'),control=node('button','','Forget exact private fact');control.type='button';control.dataset.memoryAction='private-forget';
        control.addEventListener('click',()=>{if(control.isConnected&&memoryLive()&&memoryOpen&&!memoryPending&&!memoryMutation){privateFactForget.select(f,latestScope);$('studio-private-forget-panel').scrollIntoView({block:'nearest'});}});controls.append(control);li.append(controls);
      }
      return li;
    }));
    text('studio-memory-help',typeof page.context==='string'?'Correct a fact with Remember name: new fact, or Forget name to remove it and clear this company conversation.':memoryWritable?'Add or edit a local fact without contacting a provider. Forget requires confirmation because it also clears stored conversation context.':'To change a saved fact, use the existing authenticated text or Company controls.');
    memoryMore=page.more===true;renderMemoryControls();
  }
  function openMemoryEditor(operation,fact=null){
    if(!memoryEditLive())return;closeMemoryEditor();text('studio-memory-feedback','');
    memoryEditor={operation,digest:fact?.digest??null,name:fact?.name??null,scope:latestScope};
    if(operation==='save'){
      $('studio-memory-editor').hidden=false;text('studio-memory-editor-title',fact?'Edit saved fact':'Save a fact');
      $('studio-memory-name').value=fact?.name??'';$('studio-memory-name').readOnly=Boolean(fact);
      $('studio-memory-value').value=fact?.content??'';(fact?$('studio-memory-value'):$('studio-memory-name')).focus();
    }else{$('studio-memory-forget-panel').hidden=false;text('studio-memory-forget-name',fact.name);$('studio-memory-forget-confirm').focus();}
    renderMemoryControls();
  }
  function submitMemory(operation){
    if(!memoryEditLive()||memoryEditor?.operation!==operation||memoryEditor.scope!==latestScope)return;
    const name=operation==='save'?$('studio-memory-name').value.trim():memoryEditor.name,content=operation==='save'?$('studio-memory-value').value:null;
    if(!name||name.length>80||(operation==='save'&&(!content?.trim()||content.length>2000))){text('studio-memory-feedback','Enter a fact name and value.');return;}
    const request=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
    memoryMutation={operation,scope:latestScope,request,name,content,digest:memoryEditor.digest,confirm_clear:operation==='forget'};
    text('studio-memory-feedback',operation==='save'?'Saving exact fact…':'Removing exact fact and clearing conversation copies…');renderMemoryControls();
    if(memoryWrite(memoryMutation)===false){memoryMutation=null;text('studio-memory-feedback','Unavailable. No confirmation received. Refresh saved facts.');renderMemoryControls();}
  }
  function memoryResult(value){
    if(!memoryMutation||value.request!==memoryMutation.request||value.scope!==memoryMutation.scope||value.scope!==latestScope)return;
    const status=value.status;memoryMutation=null;
    if(['saved','forgotten'].includes(status)&&Number.isSafeInteger(value.new_scope)&&value.new_scope>latestScope){
      memoryContextReady=false;latestScope=value.new_scope;clearMemory();
      text('studio-memory-feedback',status==='saved'?'Fact saved. Open saved facts again to see the current context.':'Fact forgotten and conversation copies cleared. Open a fresh private session.');
      if(status==='saved')scheduleRefresh();return;
    }
    closeMemoryEditor();text('studio-memory-feedback',status==='changed'?'The fact or context changed. Refresh, select the current value and try again.':'No confirmed update. Refresh saved facts before trying again.');renderMemoryControls();
  }
  button('studio-memory-open',()=>{if(!memoryLive())return;if(memoryOpen){clearMemory();return;}memoryOpen=true;text('studio-memory-feedback','');requestMemory(0);});
  button('studio-memory-prev',()=>requestMemory(Math.max(0,memoryOffset-20)));
  button('studio-memory-next',()=>requestMemory(memoryOffset+20));
  button('studio-memory-refresh',()=>requestMemory(memoryOffset));
  button('studio-memory-add',()=>openMemoryEditor('save'));
  $('studio-memory-editor').addEventListener('submit',event=>{event.preventDefault();submitMemory('save');});
  button('studio-memory-editor-cancel',()=>{if(!memoryMutation)closeMemoryEditor();renderMemoryControls();});
  button('studio-memory-forget-cancel',()=>{if(!memoryMutation)closeMemoryEditor();renderMemoryControls();});
  button('studio-memory-forget-confirm',()=>submitMemory('forget'));
  $('studio-memory-panel').closest('details').addEventListener('toggle',event=>{if(!event.target.open)clearMemory();});
  // The lead journal is a separate, explicit read-only projection. Nothing
  // here selects a recipient, invokes a model, opens a review or dispatches.
  const leadQueueStates={enabled:'Enabled',disabled:'Disabled',expired:'Expired'};
  const leadQueueQualifications={qualified:'Qualified',needs_information:'Needs information',disqualified:'Disqualified'};
  const leadQueueStages={...leadQueueQualifications,followup_proposed:'Follow-up proposed',followup_verified:'Follow-up verified in saved stage',meeting_proposed:'Meeting proposed',meeting_verified:'Meeting verified in saved stage'};
  const leadQueueActionStates={proposed:'Review needed',waiting:'Queued',running:'In progress',verified:'Verified in journal',failed:'Failed',uncertain:'Uncertain',cancelled:'Cancelled',submitted:'Submitted',accepted:'Provider accepted',delivered:'Delivered in journal'};
  function leadQueueLive(){
    if(!leadQueueAvailable||!ready||muted||ended||document.hidden||$('studio-room').hidden||typeof leadQueueBinding!=='function'||typeof leadQueueRequest!=='function')return null;
    const binding=leadQueueBinding();
    return binding&&Number.isSafeInteger(binding.scope)&&binding.scope===latestScope&&Number.isSafeInteger(binding.generation)&&binding.generation>=0?binding:null;
  }
  function leadQueueBound(selection){
    const binding=leadQueueLive();
    return !!binding&&leadQueueSelection===selection&&binding.scope===selection.scope&&binding.generation===selection.generation;
  }
  function clearLeadQueue(){
    clearLeadIntake();
    clearLeadLifecycle();
    leadFollowupPanel?.retire();leadOutcomePanel?.retire();
    clearTimeout(leadQueueTimer);leadQueueTimer=null;leadQueueSelection=null;
    $('studio-lead-queue-panel').hidden=true;$('studio-lead-queue-open').setAttribute('aria-expanded','false');
    text('studio-lead-queue-status','');$('studio-lead-queue-content').replaceChildren();
  }
  function syncLeadQueueControls(){
    const visible=leadQueueAvailable&&ready&&!muted&&!ended;
    $('studio-lead-queue-control').hidden=!visible;
    const binding=leadQueueLive();
    $('studio-lead-queue-open').disabled=!binding;
    $('studio-lead-queue-refresh').disabled=!binding;
    if(leadQueueSelection&&(!visible||!leadQueueBound(leadQueueSelection)))clearLeadQueue();
    if(leadIntakeSelection&&!leadIntakeLive(leadIntakeSelection))clearLeadIntake();
    if(leadLifecycleSelection&&!leadLifecycleLive(leadLifecycleSelection))clearLeadLifecycle();
    leadFollowupPanel?.sync();leadOutcomePanel?.sync();
  }
  function leadQueueProjection(page,selection){
    const keys=(value,expected)=>value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===expected;
    const date=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(value)&&!/[\r\n]/.test(value)&&Number.isFinite(Date.parse(value));
    const masked=value=>typeof value==='string'&&/^…[a-f0-9]{6}$/.test(value)&&value.length===7;
    if(!keys(page,'captured_at,coverage,generation,leads,scope,version,workflows')||page.version!=='studio-lead-queue-v1'||page.scope!==selection.scope||page.generation!==selection.generation||!date(page.captured_at)||!Array.isArray(page.workflows)||page.workflows.length>8||!Array.isArray(page.leads)||page.leads.length>20)return null;
    const workflowIds=new Set();
    for(const row of page.workflows){
      if(!keys(row,'owner_intake_enabled,revision,state,workflow_id')||typeof row.workflow_id!=='string'||!/^[A-Za-z0-9_-]{1,128}$/.test(row.workflow_id)||/[\r\n]/.test(row.workflow_id)||workflowIds.has(row.workflow_id)||!Number.isSafeInteger(row.revision)||row.revision<1||!Object.hasOwn(leadQueueStates,row.state)||typeof row.owner_intake_enabled!=='boolean'||(row.owner_intake_enabled&&row.state!=='enabled'))return null;
      workflowIds.add(row.workflow_id);
    }
    for(const row of page.leads){
      if(!keys(row,'followup_eligible,lead_label,linked_action,manageable,saved_qualification,saved_stage,updated_at,workflow_id')||!workflowIds.has(row.workflow_id)||!masked(row.lead_label)||!Object.hasOwn(leadQueueQualifications,row.saved_qualification)||!Object.hasOwn(leadQueueStages,row.saved_stage)||!date(row.updated_at)||typeof row.manageable!=='boolean'||row.manageable&&(row.linked_action!==null||row.saved_stage!==row.saved_qualification)||typeof row.followup_eligible!=='boolean'||row.followup_eligible&&(!row.manageable||row.saved_qualification!=='qualified'||row.saved_stage!=='qualified'))return null;
      const action=row.linked_action;
      if(action===null)continue;
      if(keys(action,'state')&&action.state==='unavailable')continue;
      if(!keys(action,'current_workflow_revision,kind,original_due_at,phase,state,task_label')||!['followup','meeting'].includes(action.kind)||!Object.hasOwn(leadQueueActionStates,action.state)||!['ready','issuing'].includes(action.phase)||!date(action.original_due_at)||!masked(action.task_label)||typeof action.current_workflow_revision!=='boolean')return null;
    }
    const c=page.coverage;
    if(!keys(c,'lead_candidates,more_leads,more_workflows,omitted_leads,omitted_workflows,scope,workflow_candidates')||c.scope!=='owner-entered-local-journal'||!Number.isInteger(c.workflow_candidates)||c.workflow_candidates<0||c.workflow_candidates>8||!Number.isInteger(c.lead_candidates)||c.lead_candidates<0||c.lead_candidates>20||c.omitted_workflows!==c.workflow_candidates-page.workflows.length||c.omitted_leads!==c.lead_candidates-page.leads.length||c.omitted_workflows<0||c.omitted_leads<0||typeof c.more_workflows!=='boolean'||typeof c.more_leads!=='boolean'||(c.more_workflows&&c.workflow_candidates!==8)||(c.more_leads&&c.lead_candidates!==20))return null;
    return page;
  }
  function renderLeadQueue(page){
    const content=$('studio-lead-queue-content'),c=page.coverage;
    text('studio-lead-queue-status',`Saved local journal as of ${page.captured_at} (UTC). No provider check.`);
    content.replaceChildren(node('p','note',`${page.workflows.length} workflow${page.workflows.length===1?'':'s'} shown · ${page.leads.length} owner-entered lead${page.leads.length===1?'':'s'} shown. Gmail imports are excluded.`));
    if(c.more_workflows||c.more_leads||c.omitted_workflows||c.omitted_leads)content.append(node('p','note','Partial view: additional or unavailable journal rows are not shown. No total count is implied.'));
    const workflows=node('ul','lead-workflow-list');for(const item of page.workflows){
      const row=node('li');row.append(node('strong','',item.workflow_id),node('p','task-meta',`${leadQueueStates[item.state]} · configuration revision ${item.revision}`),node('p','task-meta',item.owner_intake_enabled?'Owner intake enabled':'Owner intake unavailable'));
      if(item.owner_intake_enabled&&typeof leadIntakeRequest==='function'&&typeof leadIntakeBinding==='function'&&leadIntakeBinding()){
        const add=node('button','text-button lead-intake-open','Add owner lead');add.type='button';add.onclick=()=>openLeadIntake(row,item);row.append(add);
      }
      workflows.append(row);
    }
    if(workflows.children.length)content.append(node('h4','','Workflow configuration'),workflows);
    else content.append(node('p','note','No available workflow configuration was found in this page.'));
    const groups=new Map([
      ['Check the outcome',[]],['Ready to draft a follow-up',[]],
      ['Needs more information',[]],['Other saved leads',[]]
    ]);
    for(const item of page.leads){
      const row=node('li');row.append(node('strong','',`Lead ${item.lead_label}`),node('p','task-meta',item.workflow_id),node('p','task-meta',`Saved qualification: ${leadQueueQualifications[item.saved_qualification]}`),node('p','task-meta',`Last saved stage: ${leadQueueStages[item.saved_stage]}`),node('p','task-meta',`Updated ${item.updated_at} (UTC)`));
      if(item.manageable&&typeof leadLifecycleRequest==='function'&&typeof leadLifecycleBinding==='function'&&leadLifecycleBinding()){
        const manage=node('button','text-button lead-lifecycle-open','Manage local lead');manage.type='button';manage.onclick=()=>openLeadLifecycle(row,item,page.workflows.find(workflow=>workflow.workflow_id===item.workflow_id));row.append(manage);
      }
      if(item.followup_eligible&&leadFollowupPanel&&typeof leadFollowupBinding==='function'&&leadFollowupBinding()){
        const draft=node('button','text-button lead-followup-open','Prepare follow-up draft');draft.type='button';draft.onclick=()=>openLeadFollowup(row,item,page.workflows.find(workflow=>workflow.workflow_id===item.workflow_id));row.append(draft);
      }
      const action=item.linked_action;
      if(action?.state==='unavailable')row.append(node('p','task-meta lead-queue-stale','Latest linked action metadata could not be verified.'));
      else if(action){
        row.append(node('p','task-meta',`Latest linked ${action.kind==='followup'?'follow-up':'meeting'} · ${action.task_label} · ${leadQueueActionStates[action.state]}${action.phase==='issuing'?' · Issuing phase':''}`),node('p','task-meta',`Original due ${action.original_due_at} (UTC)`));
        if(item.saved_stage==='followup_proposed'&&item.saved_qualification==='qualified'&&action.kind==='followup'&&action.state==='verified'&&action.phase==='issuing'&&action.current_workflow_revision&&leadOutcomePanel&&leadOutcomeBinding?.()){
          const outcome=node('button','text-button lead-outcome-open','Review verified follow-up');outcome.type='button';outcome.onclick=()=>openLeadOutcome(row,item);row.append(outcome);
        }
        if(!action.current_workflow_revision)row.append(node('p','task-meta lead-queue-stale','Older workflow revision; no current authority is implied.'));
      }else row.append(node('p','task-meta','No current linked action is shown.'));
      let group='Other saved leads';
      if(action?.state==='unavailable'||action?.state==='uncertain'||action?.state==='failed')group='Check the outcome';
      else if(item.followup_eligible)group='Ready to draft a follow-up';
      else if(item.manageable&&item.saved_qualification==='needs_information')group='Needs more information';
      groups.get(group).push(row);
    }
    for(const [title,rows] of groups){
      if(!rows.length)continue;
      const list=node('ul','lead-workflow-list');
      list.append(...rows);
      content.append(node('h4','',title),list);
    }
    if(!page.leads.length)content.append(node('p','note','No owner-entered leads were shown in this page.'));
    content.append(node('p','note','Saved qualification and stage are not re-evaluated here. Journal state is not a new delivery or provider verification. Estimates are not revenue.'));
    content.append(node('p','note','The journal projection is read-only. Eligible records have separate intake, management, draft and saved-outcome review controls. Inspecting or recording a saved outcome does not send a message.'));
  }
  function openLeadQueue(refresh=false){
    const binding=leadQueueLive();if(!binding)return;
    if(leadQueueSelection&&!refresh){clearLeadQueue();return;}
    clearLeadQueue();const selection={scope:binding.scope,generation:binding.generation,request:connectionNonce(),pending:true};
    leadQueueSelection=selection;$('studio-lead-queue-panel').hidden=false;$('studio-lead-queue-open').setAttribute('aria-expanded','true');
    text('studio-lead-queue-status','Reading saved local journal…');
    if(!leadQueueBound(selection)||leadQueueRequest({scope:selection.scope,generation:selection.generation,request:selection.request})!==true){clearLeadQueue();return;}
    leadQueueTimer=setTimeout(()=>{if(leadQueueBound(selection)&&selection.pending){selection.pending=false;text('studio-lead-queue-status','The saved queue could not be confirmed. Refresh to try again.');}},8000);
  }
  function readLeadQueue(value){
    const selection=leadQueueSelection;
    if(!selection||!selection.pending||value.request!==selection.request||value.scope!==selection.scope||value.generation!==selection.generation)return;
    if(!leadQueueBound(selection)){clearLeadQueue();return;}
    selection.pending=false;clearTimeout(leadQueueTimer);leadQueueTimer=null;
    const page=leadQueueProjection(value.page,selection);
    if(!page){$('studio-lead-queue-content').replaceChildren();text('studio-lead-queue-status','The saved queue is unavailable. No local status was confirmed.');return;}
    renderLeadQueue(page);
  }
  button('studio-lead-queue-open',()=>openLeadQueue());
  button('studio-lead-queue-refresh',()=>openLeadQueue(true));
  button('studio-lead-queue-close',()=>{clearLeadQueue();$('studio-lead-queue-open').focus({preventScroll:true});});
  // An owner-entered lead is separate from conversation, recipient selection,
  // provider receipts and outgoing tasks. Exact fields are temporary until Save.
  const leadIntakeNames={name:'Name',email:'Email',need:'Need / note'};
  function leadIntakeLive(selection){
    if(!selection||selection!==leadIntakeSelection||!leadQueueBound(selection.queue)||typeof leadIntakeBinding!=='function')return false;
    const b=leadIntakeBinding();return !!b&&b.scope===selection.scope&&b.generation===selection.generation;
  }
  function clearLeadIntake(notify=true){
    const prior=leadIntakeSelection;leadIntakeSelection=null;clearTimeout(leadIntakeTimer);leadIntakeTimer=null;
    if(prior){prior.panel.replaceChildren();prior.panel.remove();prior.fields=null;if(notify&&typeof leadIntakeRequest==='function')leadIntakeRequest({operation:'retire'});}
  }
  function openLeadIntake(row,workflow){
    if(leadIntakeSelection?.phase==='saving'||leadLifecycleSelection?.phase==='committing'||leadFollowupPanel?.busy()||leadOutcomePanel?.busy())return;
    leadFollowupPanel?.retire();leadOutcomePanel?.retire();
    clearLeadLifecycle();
    clearLeadIntake();const b=typeof leadIntakeBinding==='function'?leadIntakeBinding():null,queue=leadQueueSelection;
    if(!b||!leadQueueBound(queue)||!workflow.owner_intake_enabled||workflow.state!=='enabled')return;
    const panel=node('section','lead-intake-form');panel.setAttribute('aria-label','Owner lead intake');row.append(panel);
    const selection={queue,panel,scope:b.scope,generation:b.generation,workflow_id:workflow.workflow_id,revision:workflow.revision,phase:'entry',fields:null,request:null};leadIntakeSelection=selection;
    panel.append(node('h4','','New owner-entered lead'),node('p','note','Enter only facts you want saved in this workflow. At least one field is required. Nothing will be sent.'));
    const inputs={};for(const [key,label] of Object.entries(leadIntakeNames)){
      const field=node('label','lead-intake-field'),control=node('input');field.append(node('span','',label));control.type=key==='email'?'email':'text';control.maxLength=key==='need'?2000:254;control.autocomplete='off';control.spellcheck=false;field.append(control);panel.append(field);inputs[key]=control;
    }
    const feedback=node('p','note');feedback.setAttribute('role','status');panel.append(feedback);
    const actions=node('div','controls'),preview=node('button','primary','Review fields'),cancel=node('button','text-button','Cancel');preview.type=cancel.type='button';actions.append(preview,cancel);panel.append(actions);
    cancel.onclick=()=>clearLeadIntake();preview.onclick=()=>{
      if(!leadIntakeLive(selection)||selection.phase!=='entry')return;
      const fields=Object.fromEntries(Object.entries(inputs).filter(([,input])=>input.value.length).map(([key,input])=>[key,input.value]));
      if(!Object.keys(fields).length){feedback.textContent='Enter at least one field.';return;}
      selection.fields=fields;selection.phase='previewing';selection.request=connectionNonce();
      for(const input of Object.values(inputs))input.value='';panel.replaceChildren(node('p','note','Preparing the exact local review…'),cancel);
      if(leadIntakeRequest({operation:'preview',request:selection.request,scope:selection.scope,generation:selection.generation,workflow_id:selection.workflow_id,revision:selection.revision,fields})!==true){clearLeadIntake();return;}
      leadIntakeTimer=setTimeout(()=>{if(leadIntakeLive(selection)&&selection.phase==='previewing'){clearLeadIntake();text('studio-lead-queue-status','The review could not be confirmed. No lead was saved.');}},8000);
    };
    inputs.name.focus();
  }
  function leadIntakeProof(value,selection){
    if(!value||Object.keys(value).sort().join(',')!=='digest,expires_at,fields,generation,revision,scope,version,workflow_id'||value.version!=='studio-lead-intake-v1'||value.scope!==selection.scope||value.generation!==selection.generation||value.workflow_id!==selection.workflow_id||value.revision!==selection.revision||!Number.isFinite(value.expires_at)||typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest)||value.digest.length!==64||!value.fields||Array.isArray(value.fields)||Object.keys(value.fields).sort().join(',')!==Object.keys(selection.fields).sort().join(','))return null;
    for(const [key,raw] of Object.entries(selection.fields)){if(!Object.hasOwn(leadIntakeNames,key)||value.fields[key]!== (key==='email'?raw.toLowerCase():raw))return null;}
    return value;
  }
  function readLeadIntake(value){
    const selection=leadIntakeSelection;
    if(!leadIntakeLive(selection)||value.scope!==selection.scope||value.generation!==selection.generation)return;
    if(value.type==='studio-lead-intake-retired'){if(value.request===selection.previewRequest||value.request===selection.request){clearLeadIntake(false);text('studio-lead-queue-status','The local review expired or changed. No new lead was confirmed.');}return;}
    if(value.request!==selection.request)return;
    if(value.type==='studio-lead-intake-preview'&&selection.phase==='previewing'){
      clearTimeout(leadIntakeTimer);leadIntakeTimer=null;const proof=leadIntakeProof(value.preview,selection);
      if(!proof){clearLeadIntake();text('studio-lead-queue-status','Fields or workflow could not be confirmed. No lead was saved.');return;}
      selection.phase='review';selection.previewRequest=selection.request;selection.fields=null;selection.digest=proof.digest;
      const panel=selection.panel;panel.replaceChildren(node('h4','','Review owner lead'),node('p','task-meta',`${proof.workflow_id} · revision ${proof.revision}`));
      const list=node('dl','action-payload');for(const [key,label] of Object.entries(leadIntakeNames)){if(Object.hasOwn(proof.fields,key)){const item=node('div');item.append(node('dt','',label),node('dd','',proof.fields[key]));list.append(item);}}panel.append(list,node('p','note','These exact fields will be stored locally, not sent. Qualification follows the saved workflow rules.'));
      const actions=node('div','controls'),save=node('button','primary','Save local lead'),cancel=node('button','text-button','Cancel');save.type=cancel.type='button';actions.append(save,cancel);panel.append(actions);cancel.onclick=()=>clearLeadIntake();
      save.onclick=()=>{
        if(!leadIntakeLive(selection)||selection.phase!=='review')return;
        selection.phase='saving';selection.request=connectionNonce();panel.replaceChildren(node('p','note','Saving the reviewed local lead…'));
        if(leadIntakeRequest({operation:'confirm',request:selection.request,preview_request:selection.previewRequest,digest:selection.digest,scope:selection.scope,generation:selection.generation})!==true){clearLeadIntake();text('studio-lead-queue-status','Save was not submitted.');return;}
        clearTimeout(leadIntakeTimer);leadIntakeTimer=setTimeout(()=>{if(leadIntakeLive(selection)&&selection.phase==='saving'){clearLeadIntake();text('studio-lead-queue-status','Save could not be confirmed. Inspect the journal before another attempt.');}},8000);
      };
      leadIntakeTimer=setTimeout(()=>{if(leadIntakeLive(selection)&&selection.phase==='review'){clearLeadIntake();text('studio-lead-queue-status','Review expired. No lead was saved.');}},120000);save.focus();
    }else if(value.type==='studio-lead-intake-result'&&selection.phase==='saving'){
      const result=value.result,keys=result&&Object.keys(result).sort().join(',');clearLeadIntake(false);
      if(keys==='lead_label,qualification,status'&&result.status==='saved'&&typeof result.lead_label==='string'&&/^…[a-f0-9]{6}$/.test(result.lead_label)&&result.lead_label.length===7&&Object.hasOwn(leadQueueQualifications,result.qualification))text('studio-lead-queue-status',`Local lead ${result.lead_label} saved · ${leadQueueQualifications[result.qualification]}. No message sent. Refresh queue to inspect.`);
      else if(keys==='status'&&result.status==='changed')text('studio-lead-queue-status','The review changed or expired. No lead was saved.');
      else text('studio-lead-queue-status','Save could not be confirmed. Inspect the journal before another attempt.');
    }
  }
  // Exact private local-record review, separate from outgoing work or the
  // masked journal. Even previously cancelled linked actions preclude changes.
  function leadLifecycleLive(selection){
    if(!selection||selection!==leadLifecycleSelection||!leadQueueBound(selection.queue)||typeof leadLifecycleBinding!=='function')return false;
    const b=leadLifecycleBinding();return !!b&&b.scope===selection.scope&&b.generation===selection.generation;
  }
  function clearLeadLifecycle(notify=true){
    const prior=leadLifecycleSelection;leadLifecycleSelection=null;clearTimeout(leadLifecycleTimer);leadLifecycleTimer=null;
    if(prior){for(const input of prior.inputs||[])input.value='';prior.panel.replaceChildren();prior.panel.remove();prior.currentFields=prior.proposedFields=null;prior.inputs=null;if(notify&&typeof leadLifecycleRequest==='function')leadLifecycleRequest({operation:'retire'});}
  }
  function leadLifecycleFail(selection,message){if(selection!==leadLifecycleSelection)return;clearLeadLifecycle();text('studio-lead-queue-status',message);}
  function lifecycleTimeout(selection,phase,message,ms=8000){clearTimeout(leadLifecycleTimer);leadLifecycleTimer=setTimeout(()=>{if(leadLifecycleLive(selection)&&selection.phase===phase)leadLifecycleFail(selection,message);},ms);}
  function openLeadLifecycle(row,item,workflow){
    if(leadLifecycleSelection?.phase==='committing'||leadIntakeSelection?.phase==='saving'||leadFollowupPanel?.busy()||leadOutcomePanel?.busy())return;
    leadFollowupPanel?.retire();leadOutcomePanel?.retire();
    clearLeadLifecycle();clearLeadIntake();const b=typeof leadLifecycleBinding==='function'?leadLifecycleBinding():null,queue=leadQueueSelection;
    if(!b||!leadQueueBound(queue)||!item.manageable||!workflow||item.linked_action!==null)return;
    const panel=node('section','lead-intake-form lead-lifecycle-form');panel.setAttribute('aria-label','Manage local lead');row.append(panel);
    const s={queue,panel,scope:b.scope,generation:b.generation,workflow_id:item.workflow_id,lead_label:item.lead_label,updated_at:item.updated_at,revision:workflow.revision,phase:'inspecting',request:connectionNonce()};leadLifecycleSelection=s;
    panel.append(node('p','note','Opening the exact local record…'));
    if(leadLifecycleRequest({operation:'inspect',request:s.request,scope:s.scope,generation:s.generation,workflow_id:s.workflow_id,lead_label:s.lead_label,updated_at:s.updated_at})!==true){clearLeadLifecycle();return;}
    lifecycleTimeout(s,'inspecting','The local record could not be confirmed. Nothing changed.');
  }
  function lifecycleFields(value){return !!value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).length>0&&Object.entries(value).every(([key,v])=>Object.hasOwn(leadIntakeNames,key)&&typeof v==='string'&&v.length>0&&Array.from(v).length<=(key==='need'?2000:254)&&!/[\u0000-\u001f]/.test(v));}
  function lifecycleSameFields(a,b){return lifecycleFields(a)&&lifecycleFields(b)&&Object.keys(a).sort().join(',')===Object.keys(b).sort().join(',')&&Object.keys(a).every(key=>a[key]===b[key]);}
  function leadLifecycleProof(value,s,operation){
    if(!value||Object.keys(value).sort().join(',')!=='current_fields,digest,expires_at,generation,lead_label,operation,proposed_fields,revision,scope,updated_at,version,workflow_id'||value.version!=='studio-lead-lifecycle-v1'||value.scope!==s.scope||value.generation!==s.generation||value.workflow_id!==s.workflow_id||value.lead_label!==s.lead_label||value.updated_at!==s.updated_at||value.revision!==s.revision||value.operation!==operation||!Number.isFinite(value.expires_at)||typeof value.digest!=='string'||!/^[a-f0-9]{64}$/.test(value.digest)||value.digest.length!==64||!lifecycleFields(value.current_fields))return null;
    if(operation==='inspect')return value.proposed_fields===null?value:null;
    if(!lifecycleSameFields(value.current_fields,s.currentFields))return null;
    if(operation==='remove')return value.proposed_fields===null?value:null;
    const normalized={...s.proposedFields};if(Object.hasOwn(normalized,'email'))normalized.email=normalized.email.toLowerCase();
    return lifecycleSameFields(value.proposed_fields,normalized)?value:null;
  }
  function lifecycleFieldList(title,fields){
    const region=node('div');region.append(node('h4','',title));const list=node('dl','action-payload');for(const [key,label] of Object.entries(leadIntakeNames))if(Object.hasOwn(fields,key)){const item=node('div');item.append(node('dt','',label),node('dd','',fields[key]));list.append(item);}region.append(list);return region;
  }
  function renderLifecycleEntry(s,proof){
    s.phase='editing';s.inspectRequest=s.request;s.digest=proof.digest;s.currentFields=proof.current_fields;
    const panel=s.panel;panel.replaceChildren(node('h4','','Manage '+s.lead_label),node('p','task-meta',`${s.workflow_id} · revision ${s.revision}`),node('p','note','Edit these exact local fields, or review removal from the active journal. No linked work will be changed.'));
    const inputs={};for(const [key,label] of Object.entries(leadIntakeNames)){
      const field=node('label','lead-intake-field'),control=node('input');field.append(node('span','',label));control.type=key==='email'?'email':'text';control.maxLength=key==='need'?2000:254;control.autocomplete='off';control.spellcheck=false;control.value=proof.current_fields[key]||'';field.append(control);panel.append(field);inputs[key]=control;
    }
    s.inputs=Object.values(inputs);const feedback=node('p','note');feedback.setAttribute('role','status');panel.append(feedback);
    const actions=node('div','controls'),correct=node('button','primary','Review correction'),remove=node('button','text-button danger-text','Review removal'),cancel=node('button','text-button','Cancel');correct.type=remove.type=cancel.type='button';actions.append(correct,remove,cancel);panel.append(actions);
    cancel.onclick=()=>clearLeadLifecycle();
    const ask=(operation,fields)=>{
      if(!leadLifecycleLive(s)||s.phase!=='editing')return;
      s.phase='reviewing';s.request=connectionNonce();s.change=operation;s.proposedFields=fields;
      for(const input of s.inputs)input.value='';s.inputs=null;panel.replaceChildren(node('p','note','Preparing exact local review…'),cancel);
      if(leadLifecycleRequest({operation:'review',request:s.request,scope:s.scope,generation:s.generation,inspect_request:s.inspectRequest,digest:s.digest,change:operation,fields})!==true){clearLeadLifecycle();return;}
      lifecycleTimeout(s,'reviewing','The local review could not be confirmed. Nothing changed.');
    };
    correct.onclick=()=>{const fields=Object.fromEntries(Object.entries(inputs).filter(([,input])=>input.value.length).map(([key,input])=>[key,input.value]));if(!lifecycleFields(fields)){feedback.textContent='Enter at least one valid field.';return;}ask('correct',fields);};
    remove.onclick=()=>ask('remove',null);lifecycleTimeout(s,'editing','The local review expired. Nothing changed.',120000);inputs.name.focus();
  }
  function renderLifecycleReview(s,proof){
    s.phase='review';s.reviewRequest=s.request;s.digest=proof.digest;s.currentFields=s.proposedFields=null;
    const panel=s.panel,removing=s.change==='remove';panel.replaceChildren(node('h4','',removing?'Review removal':'Review correction'),node('p','task-meta',`${s.workflow_id} · ${s.lead_label} · revision ${s.revision}`),lifecycleFieldList('Currently saved',proof.current_fields));
    if(removing)panel.append(node('p','note','This removes the exact record from the active local journal. Prior generic audit and replay protection remain. Existing backups or external information are not erased.'));
    else panel.append(lifecycleFieldList('Replace with',proof.proposed_fields),node('p','note','The displayed fields replace the existing local fields. Qualification is recalculated using the saved rules. Nothing is sent.'));
    const actions=node('div','controls'),confirm=node('button',removing?'danger-text':'primary',removing?'Remove local lead':'Save correction'),cancel=node('button','text-button','Cancel');confirm.type=cancel.type='button';actions.append(confirm,cancel);panel.append(actions);cancel.onclick=()=>clearLeadLifecycle();
    confirm.onclick=()=>{
      if(!leadLifecycleLive(s)||s.phase!=='review')return;
      s.phase='committing';s.request=connectionNonce();panel.replaceChildren(node('p','note','Updating the exact local journal…'));
      if(leadLifecycleRequest({operation:'confirm',request:s.request,scope:s.scope,generation:s.generation,review_request:s.reviewRequest,digest:s.digest})!==true){leadLifecycleFail(s,'The change was not submitted.');return;}
      lifecycleTimeout(s,'committing','The change could not be confirmed. Inspect the journal before another attempt.');
    };
    lifecycleTimeout(s,'review','The local review expired. Nothing changed.',120000);cancel.focus();
  }
  function readLeadLifecycle(value){
    const s=leadLifecycleSelection;if(!leadLifecycleLive(s)||value.scope!==s.scope||value.generation!==s.generation)return;
    if(value.type==='studio-lead-lifecycle-retired'){if([s.request,s.inspectRequest,s.reviewRequest].includes(value.request)){clearLeadLifecycle(false);text('studio-lead-queue-status','The local review changed or expired. No change was confirmed.');}return;}
    if(value.request!==s.request)return;
    if(value.type==='studio-lead-lifecycle-inspect'&&s.phase==='inspecting'){
      const proof=leadLifecycleProof(value.view,s,'inspect');if(!proof){leadLifecycleFail(s,'The selected local record is unavailable. Nothing changed.');return;}renderLifecycleEntry(s,proof);
    }else if(value.type==='studio-lead-lifecycle-review'&&s.phase==='reviewing'){
      const proof=leadLifecycleProof(value.view,s,s.change);if(!proof){leadLifecycleFail(s,'The exact change or record could not be confirmed. Nothing changed.');return;}renderLifecycleReview(s,proof);
    }else if(value.type==='studio-lead-lifecycle-result'&&s.phase==='committing'){
      const r=value.result,keys=r&&Object.keys(r).sort().join(',');clearLeadLifecycle(false);
      if(s.change==='correct'&&keys==='lead_label,qualification,status'&&r.status==='corrected'&&r.lead_label===s.lead_label&&Object.hasOwn(leadQueueQualifications,r.qualification))text('studio-lead-queue-status',`Local lead ${r.lead_label} corrected · ${leadQueueQualifications[r.qualification]}. Nothing sent. Refresh queue.`);
      else if(s.change==='remove'&&keys==='lead_label,status'&&r.status==='removed'&&r.lead_label===s.lead_label)text('studio-lead-queue-status',`Local lead ${r.lead_label} removed from active journal. No external change. Refresh queue.`);
      else if(keys==='status'&&r.status==='changed')text('studio-lead-queue-status','The record or review changed. No change was made. Refresh queue.');
      else text('studio-lead-queue-status','The change could not be confirmed. Inspect the journal before another attempt.');
    }
  }
  function openLeadOutcome(row,item){
    if(leadIntakeSelection?.phase==='saving'||leadLifecycleSelection?.phase==='committing'||leadFollowupPanel?.busy()||leadOutcomePanel?.busy())return;
    const b=leadOutcomeBinding?.(),queue=leadQueueSelection;
    if(!b||!leadQueueBound(queue)||!leadOutcomePanel)return;
    clearLeadIntake();clearLeadLifecycle();leadFollowupPanel?.retire();leadOutcomePanel.open(row,item,queue,b);
  }
  function openLeadFollowup(row,item,workflow){
    if(leadIntakeSelection?.phase==='saving'||leadLifecycleSelection?.phase==='committing'||leadFollowupPanel?.busy())return;
    const queue=leadQueueSelection,b=typeof leadFollowupBinding==='function'?leadFollowupBinding():null;
    if(!b||!leadQueueBound(queue)||!item.followup_eligible||!workflow||!leadFollowupPanel)return;
    clearLeadIntake();clearLeadLifecycle();leadOutcomePanel?.retire();leadFollowupPanel.open(row,item,workflow,queue,b);
  }
  // Explicit saved daily briefing stop. This is not a new scheduler or
  // provider operation: the host rechecks a single-use exact preview and
  // invokes the existing local schedule cancellation.
  function briefingLive(){
    if(!briefingAvailable||!ready||ended||muted||document.hidden||$('studio-room').hidden||typeof briefingRequest!=='function'||typeof briefingBinding!=='function')return null;
    const b=briefingBinding();return b&&Number.isSafeInteger(b.scope)&&b.scope===latestScope&&Number.isSafeInteger(b.generation)&&b.generation>=0?b:null;
  }
  function briefingBound(selection){
    const b=briefingLive();return !!b&&briefingSelection===selection&&b.scope===selection.scope&&b.generation===selection.generation;
  }
  function cancelBriefingPreview(selection,notify=true){
    if(selection&&(selection.proof||selection.pending==='preview')&&selection.pending!=='confirm'&&notify&&typeof briefingRequest==='function')briefingRequest({operation:'cancel'});
    if(selection){selection.proof=null;selection.previewRequest=null;selection.selected=null;selection.pending=null;selection.mode=null;selection.newTime=null;}
    $('studio-briefing-time-entry').hidden=true;$('studio-briefing-time-clock').value='';
    text('studio-briefing-review-title','Stop future briefings?');text('studio-briefing-review-note','This stops the saved schedule and cancels only pending, not-yet-issuing local work. It does not retract anything already sent or issuing. A new reviewed schedule is required to start again.');
    text('studio-briefing-confirm','Stop future briefings');$('studio-briefing-confirm').className='outline-danger';
    $('studio-briefing-review').hidden=true;$('studio-briefing-confirm').disabled=true;text('studio-briefing-review-exact','');
  }
  function clearBriefingControls(){
    savedBriefingPanel?.clear();
    clearTimeout(briefingTimer);briefingTimer=null;
    cancelBriefingPreview(briefingSelection);briefingSelection=null;
    $('studio-briefing-panel').hidden=true;$('studio-briefing-open').setAttribute('aria-expanded','false');
    text('studio-briefing-status','');$('studio-briefing-list').replaceChildren();
  }
  function briefingNowBlocked(){
    const review=currentReview;
    if(['waiting','running'].includes(review?.state))return true;
    if(review?.state!=='proposed')return false;
    return review.operation!=='briefing.prepare'||window.VanceActionReviewDeadline?.expired(review)!==true;
  }
  function syncBriefingControls(){
    savedBriefingPanel?.sync();
    const visible=briefingAvailable&&ready&&!muted&&!ended;$('studio-briefing-control').hidden=!visible;
    const binding=briefingLive(),selection=briefingSelection;
    clearTimeout(briefingNowTimer);briefingNowTimer=null;
    $('studio-briefing-now').disabled=!binding||!localReview||!canSend()||$('text').value!==''||briefingNowBlocked();
    if(binding&&localReview&&currentReview?.operation==='briefing.prepare'&&currentReview.state==='proposed'&&briefingNowBlocked())briefingNowTimer=setTimeout(syncBriefingControls,1000);
    $('studio-briefing-open').disabled=!binding;$('studio-briefing-refresh').disabled=!binding||selection?.pending==='confirm';
    if(selection&&(!visible||!briefingBound(selection))){clearBriefingControls();return;}
    $('studio-briefing-confirm').disabled=!selection?.proof||!!selection.pending;
    $('studio-briefing-cancel').disabled=selection?.pending==='confirm';$('studio-briefing-time-check').disabled=!!selection?.pending;
    for(const b of $('studio-briefing-list').querySelectorAll('button'))b.disabled=!!selection?.pending;
  }
  const briefingKeys=(value,expected)=>value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===expected;
  const briefingDate=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(value)&&!/[\r\n]/.test(value)&&Number.isFinite(Date.parse(value));
  function validBriefingSchedule(row){
    return briefingKeys(row,'due,enabled,local_time,next_at,schedule_id,timezone')&&typeof row.schedule_id==='string'&&/^[a-f0-9]{32}$/.test(row.schedule_id)&&row.schedule_id.length===32&&typeof row.local_time==='string'&&/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(row.local_time)&&row.local_time.length===5&&typeof row.timezone==='string'&&/^[A-Za-z0-9_+/-]{1,128}$/.test(row.timezone)&&!/[\r\n]/.test(row.timezone)&&typeof row.enabled==='boolean'&&typeof row.due==='boolean'&&(row.enabled?briefingDate(row.next_at):row.next_at===null&&row.due===false);
  }
  function briefingProjection(page,selection){
    if(!briefingKeys(page,'as_of,generation,schedules,scope,setup_pending,version,visible_schedule_limit')||page.version!=='studio-briefing-stop-v1'||page.scope!==selection.scope||page.generation!==selection.generation||!briefingDate(page.as_of)||page.visible_schedule_limit!==8||typeof page.setup_pending!=='boolean'||!Array.isArray(page.schedules)||page.schedules.length>8)return null;
    const seen=new Set();for(const row of page.schedules){if(!validBriefingSchedule(row)||seen.has(row.schedule_id))return null;seen.add(row.schedule_id);}
    return page;
  }
  function exactBriefing(row){return [row.schedule_id,row.local_time,row.timezone,row.enabled,row.next_at].join('|');}
  function renderBriefingPage(selection){
    const content=$('studio-briefing-list'),page=selection.page;content.replaceChildren();
    if(!page){syncBriefingControls();return;}
    if(page.setup_pending)content.append(node('p','note','A briefing setup is pending, not a verified schedule.'));
    if(!page.schedules.length)content.append(node('p','note','No verified daily briefing schedule is shown in this context.'));
    const list=node('ul','lead-workflow-list');
    for(const row of page.schedules){
      const item=node('li','briefing-schedule-row');item.append(node('strong','',`${row.local_time} · ${row.timezone}`),node('p','task-meta',`Schedule …${row.schedule_id.slice(-6)} · ${row.enabled?'Enabled':'Off'}`));
      if(row.enabled){item.append(node('p','task-meta',`Next saved run ${row.next_at} (UTC)`));if(row.due)item.append(node('p','note','Due in the saved journal; delivery not confirmed.'));
        const stop=node('button','','Review stop');stop.type='button';stop.addEventListener('click',()=>previewBriefing(selection,row));item.append(stop);if(!row.due){const time=node('button','','Review new daily time');time.type='button';time.addEventListener('click',()=>editBriefingTime(selection,row));item.append(time);}}
      list.append(item);
    }
    if(list.children.length)content.append(list);
    content.append(node('p','note','Up to eight current verified saved schedules; this is not delivery or live provider status.'));
    syncBriefingControls();
  }
  function briefingTimeout(selection,operation){
    clearTimeout(briefingTimer);briefingTimer=setTimeout(()=>{
      if(!briefingBound(selection)||selection.pending!==operation)return;
      if(operation==='confirm'){
        selection.pending=null;selection.proof=null;selection.page=null;cancelBriefingPreview(selection,false);$('studio-briefing-list').replaceChildren();
        text('studio-briefing-status','Schedule change outcome could not be confirmed. Refresh the saved schedule before trying again.');
      }else{cancelBriefingPreview(selection);text('studio-briefing-status','Saved schedule could not be confirmed. Refresh to try again.');}
      syncBriefingControls();
    },8000);
  }
  function openBriefing(refresh=false){
    const b=briefingLive();if(!b)return;
    if(briefingSelection&&!refresh){clearBriefingControls();return;}
    if(briefingSelection?.pending==='confirm')return;
    clearBriefingControls();
    const selection={scope:b.scope,generation:b.generation,request:connectionNonce(),pending:'list',page:null,proof:null,selected:null,previewRequest:null};
    briefingSelection=selection;$('studio-briefing-panel').hidden=false;$('studio-briefing-open').setAttribute('aria-expanded','true');text('studio-briefing-status','Reading verified saved schedules…');
    if(!briefingRequest({operation:'list',scope:b.scope,generation:b.generation,request:selection.request})){clearBriefingControls();return;}
    briefingTimeout(selection,'list');syncBriefingControls();
  }
  function previewBriefing(selection,row){
    if(!briefingBound(selection)||selection.pending||!selection.page?.schedules.includes(row)||!row.enabled)return;
    cancelBriefingPreview(selection);selection.selected=row;selection.pending='preview';selection.request=connectionNonce();
    $('studio-briefing-review').hidden=false;text('studio-briefing-review-exact','Checking exact saved schedule…');
    if(!briefingRequest({operation:'preview',scope:selection.scope,generation:selection.generation,request:selection.request,schedule_id:row.schedule_id})){cancelBriefingPreview(selection);return;}
    briefingTimeout(selection,'preview');syncBriefingControls();
  }
  function editBriefingTime(selection,row){
    if(!briefingBound(selection)||selection.pending||!selection.page?.schedules.includes(row)||!row.enabled||row.due)return;
    cancelBriefingPreview(selection);selection.selected=row;selection.mode='time';
    $('studio-briefing-review').hidden=false;$('studio-briefing-time-entry').hidden=false;$('studio-briefing-time-clock').value=row.local_time;
    text('studio-briefing-review-title','Review new daily time');
    text('studio-briefing-review-exact',`Current: ${row.local_time} · ${row.timezone}. Next saved run ${row.next_at} (UTC).`);
    text('studio-briefing-review-note','Choose a different daily clock in the saved time zone. Nothing changes until you check the exact next occurrence and approve.');
    text('studio-briefing-confirm','Approve new daily time');$('studio-briefing-confirm').className='primary';
    syncBriefingControls();$('studio-briefing-time-clock').focus({preventScroll:true});
  }
  function checkBriefingTime(){
    const selection=briefingSelection,row=selection?.selected,time=$('studio-briefing-time-clock').value;
    if(!selection||!briefingBound(selection)||selection.mode!=='time'||selection.pending||selection.proof||!selection.page?.schedules.includes(row))return;
    if(!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(time)||time.length!==5||time===row.local_time){text('studio-briefing-status','Choose a different valid daily time.');return;}
    selection.newTime=time;selection.pending='preview';selection.request=connectionNonce();
    if(!briefingRequest({operation:'time-preview',scope:selection.scope,generation:selection.generation,request:selection.request,schedule_id:row.schedule_id,new_time:time})){cancelBriefingPreview(selection);return;}
    text('studio-briefing-status','Checking exact new occurrence…');briefingTimeout(selection,'preview');syncBriefingControls();
  }
  function confirmBriefing(){
    const selection=briefingSelection,proof=selection?.proof;
    if(!selection||!briefingBound(selection)||!proof||selection.pending)return;
    selection.pending='confirm';selection.request=connectionNonce();
    if(!briefingRequest({operation:selection.mode==='time'?'time-confirm':'confirm',scope:selection.scope,generation:selection.generation,request:selection.request,schedule_id:selection.mode==='time'?proof.snapshot.schedule_id:proof.schedule.schedule_id,digest:proof.digest,preview_request:selection.previewRequest})){
      cancelBriefingPreview(selection);text('studio-briefing-status','Schedule change request was not sent. Inspect again.');syncBriefingControls();return;
    }
    text('studio-briefing-status',selection.mode==='time'?'Saving the exact new daily time…':'Stopping the exact saved schedule…');briefingTimeout(selection,'confirm');syncBriefingControls();
  }
  function readBriefing(value){
    const selection=briefingSelection,op=selection?.pending;
    if(!selection||!op||value.request!==selection.request||value.scope!==selection.scope||value.generation!==selection.generation)return;
    if(!briefingBound(selection)){clearBriefingControls();return;}
    if(value.type==='studio-briefing-list'&&op==='list'){
      clearTimeout(briefingTimer);briefingTimer=null;selection.pending=null;selection.page=briefingProjection(value.page,selection);
      text('studio-briefing-status',selection.page?`Saved journal as of ${selection.page.as_of} (UTC).`:'Saved schedules unavailable.');renderBriefingPage(selection);return;
    }
    if(value.type==='studio-briefing-time-preview'&&selection.mode==='time'&&op==='preview'&&value.schedule_id===selection.selected?.schedule_id){
      clearTimeout(briefingTimer);briefingTimer=null;selection.pending=null;
      const proof=value.proof,s=proof?.snapshot,row=selection.selected,hex=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x)&&x.length===64;
      if(!briefingKeys(proof,'digest,expires_at,generation,scope,snapshot,version')||proof.version!=='studio-briefing-time-v1'||proof.scope!==selection.scope||proof.generation!==selection.generation||!hex(proof.digest)||!Number.isFinite(proof.expires_at)||!briefingKeys(s,'chain_digest,new_next,new_time,old_next,old_time,policy_digest,revision,route_digest,schedule_id,source_digest,timezone')||s.schedule_id!==row.schedule_id||s.timezone!==row.timezone||s.old_time!==row.local_time||!Number.isFinite(s.old_next)||Math.abs(Date.parse(row.next_at)/1000-s.old_next)>0.002||s.new_time!==selection.newTime||!Number.isFinite(s.new_next)||s.new_next<proof.expires_at||!Number.isSafeInteger(s.revision)||s.revision<0||!hex(s.chain_digest)||!hex(s.route_digest)||!hex(s.source_digest)||!hex(s.policy_digest)){
        selection.pending='preview';cancelBriefingPreview(selection);text('studio-briefing-status','New occurrence could not be verified. Refresh the saved schedule and check contact preferences.');syncBriefingControls();return;
      }
      selection.proof=proof;selection.previewRequest=value.request;$('studio-briefing-time-entry').hidden=true;
      text('studio-briefing-review-exact',`Change ${row.local_time} → ${s.new_time} · ${s.timezone}. Next saved run: ${new Date(s.new_next*1000).toISOString()} (UTC). Schedule …${row.schedule_id.slice(-6)}.`);
      text('studio-briefing-review-note','Same saved schedule. Repeated local times use the first occurrence; a missing local time moves to the first valid minute. Previously queued or issuing briefings are unchanged. Duplicate same-day runs are skipped; contact preferences still apply. This is not delivery confirmation.');
      text('studio-briefing-status','Exact next run checked. Approve only if the time is right.');
      briefingTimer=setTimeout(()=>{if(briefingBound(selection)&&selection.proof===proof&&!selection.pending){cancelBriefingPreview(selection);text('studio-briefing-status','Review expired. Refresh before reviewing again.');syncBriefingControls();}},120000);
      syncBriefingControls();return;
    }
    if(value.type==='studio-briefing-time-result'&&selection.mode==='time'&&op==='confirm'&&value.schedule_id===selection.proof?.snapshot?.schedule_id){
      clearTimeout(briefingTimer);briefingTimer=null;selection.pending=null;selection.proof=null;cancelBriefingPreview(selection,false);
      selection.page=briefingProjection(value.page,selection);renderBriefingPage(selection);
      const status={rescheduled:'New daily time saved. Previously queued or issuing work is unchanged.',changed:'The saved schedule changed. Refresh before reviewing again.',uncertain:'Change outcome could not be confirmed. Inspect the saved schedule before trying again.',unavailable:'The exact schedule change was not accepted.'};
      text('studio-briefing-status',status[value.status]||'Change outcome unconfirmed.');syncBriefingControls();return;
    }
    if(value.type==='studio-briefing-preview'&&op==='preview'&&value.schedule_id===selection.selected?.schedule_id){
      clearTimeout(briefingTimer);briefingTimer=null;selection.pending=null;
      const proof=value.proof;
      if(!briefingKeys(proof,'digest,expires_at,generation,schedule,scope')||proof.scope!==selection.scope||proof.generation!==selection.generation||!validBriefingSchedule(proof.schedule)||exactBriefing(proof.schedule)!==exactBriefing(selection.selected)||typeof proof.digest!=='string'||!/^[a-f0-9]{64}$/.test(proof.digest)||proof.digest.length!==64||typeof proof.expires_at!=='number'||!Number.isFinite(proof.expires_at)){
        selection.pending='preview';cancelBriefingPreview(selection);text('studio-briefing-status','The saved schedule changed or could not be verified. Refresh before reviewing.');syncBriefingControls();return;
      }
      selection.proof=proof;selection.previewRequest=value.request;const row=proof.schedule;
      text('studio-briefing-review-exact',`${row.local_time} · ${row.timezone} · schedule …${row.schedule_id.slice(-6)}. Next saved run ${row.next_at} (UTC).`);
      briefingTimer=setTimeout(()=>{if(briefingBound(selection)&&selection.proof===proof&&!selection.pending){cancelBriefingPreview(selection);text('studio-briefing-status','Review expired. Refresh before reviewing again.');syncBriefingControls();}},120000);
      syncBriefingControls();return;
    }
    if(value.type==='studio-briefing-result'&&op==='confirm'&&value.schedule_id===selection.proof?.schedule?.schedule_id){
      clearTimeout(briefingTimer);briefingTimer=null;selection.pending=null;selection.proof=null;cancelBriefingPreview(selection,false);
      selection.page=briefingProjection(value.page,selection);renderBriefingPage(selection);
      const status={stopped:'Future briefing schedule stopped. Already sent or issuing work is not retracted.',changed:'The saved schedule changed. Refresh before reviewing again.',uncertain:'Stop outcome could not be confirmed. Inspect the saved schedule before trying again.',unavailable:'The exact stop request was not accepted.'};
      text('studio-briefing-status',status[value.status]||'Stop outcome unconfirmed.');syncBriefingControls();
    }
  }
  button('studio-briefing-now',()=>{if(briefingLive()&&localReview&&canSend()&&$('text').value===''&&!briefingNowBlocked())sendText('Prepare a briefing now');});
  button('studio-briefing-open',()=>openBriefing());
  button('studio-briefing-refresh',()=>openBriefing(true));
  button('studio-briefing-close',()=>{clearBriefingControls();$('studio-briefing-open').focus({preventScroll:true});});
  button('studio-briefing-cancel',()=>{if(briefingSelection?.pending!=='confirm'){clearTimeout(briefingTimer);cancelBriefingPreview(briefingSelection);text('studio-briefing-status','No stop requested.');syncBriefingControls();}});
  button('studio-briefing-time-check',checkBriefingTime);
  button('studio-briefing-confirm',confirmBriefing);
  function syncControls(){
    dateCorrectionPanel?.sync();completionPanel?.sync();
    // Muting/exit immediately hides the UI's retained private proposal and
    // activity. Existing voice.js also clears its conversation/media state.
    const status=$('status').textContent;
    text('setup-status',status);
    if(/Muted for human communication|Paused for human communication/i.test(status)){
      if(!muted){muted=true;retireStarters();stopChecks();clearReview();clearReminders();clearSummary('Session muted.');}
    }
    if(/Private session ended/i.test(status)&&!ended)end();
    if(ready&&!ended){text('studio-header-state',muted?'Session muted':'Private local session');$('studio-ready-dot').className=muted?'':'ready';}
    $('setup-again').disabled=!mayRevisit();
    $('setup-again').title=mayRevisit()?'':'Finish or stop the current turn and microphone before revisiting setup.';
    $('studio-refresh').disabled=!ready||ended||muted||typeof refresh!=='function';
    for(const id of ['studio-style-preview','studio-style-apply','studio-style-reset','studio-speed-apply','studio-speed-normal','studio-pronunciation-save','studio-pronunciation-preview','studio-pronunciation-reset'])$(id).disabled=!canSend();
    $('setup-exit').disabled=$('leave').disabled;
    renderMemoryControls();
    renderConnectionControls();
    syncStarters();
    syncWorkspaceNavigation();syncLeadQueueControls();syncBriefingControls();
    syncReminderEntry();reminderSeriesPanel?.sync();
    conversationActivityPanel?.sync();recentDialoguePanel?.sync();dialogueErasurePanel?.sync();conversationFocusPanel?.sync();conversationLanesPanel?.sync();conversationLaneBadge?.sync();referenceShelfPanel?.sync();localChecklistPanel?.sync();
    syncNwsPublicForecast();syncCrossrefPublicDoi();syncOpenLibraryPublicIsbn();syncLearnPublicDocs();syncWikipediaPublicArticle();publicResearchIntent?.sync();
    syncTasksCreateEntry();
    syncTodoCreateEntry();
    syncTasksCreateRecovery();
    syncCalendarOutcomeCheck();
    syncCalendarEntry();
    workspaceOverview?.sync();
    quickLauncher?.sync();
  }
  function end(){
    ready=false;ended=true;muted=false;retireStarters();clearReadTargets();localReview=false;remindersEnabled=false;memoryEnabled=false;stopChecks();clearReview();clearReminders();clearSummary('Private session ended.');
    clearTimeout(refreshTimer);refreshTimer=null;
    text('studio-header-state','Session ended');$('studio-ready-dot').className='offline';syncWorkspaceNavigation();
    $('studio-refresh').disabled=true;
    for(const id of ['studio-style-preview','studio-style-apply','studio-style-reset','studio-speed-apply','studio-speed-normal','studio-pronunciation-save','studio-pronunciation-preview','studio-pronunciation-reset'])$(id).disabled=true;
  }
  // Capture phase ensures review details disappear immediately on an explicit
  // mute/exit even if the existing controller's transport response is delayed.
  $('priority').addEventListener('click',()=>{muted=true;retireStarters();clearReadTargets();stopChecks();clearReview();clearReminders();clearSummary('Session muted.');syncWorkspaceNavigation();},true);
  $('leave').addEventListener('click',end,true);
  $('text').addEventListener('input',syncStarters);
  const observer=new MutationObserver(syncControls);
  observer.observe($('status'),{childList:true,characterData:true,subtree:true});
  observer.observe($('mic'),{childList:true,attributes:true,subtree:true});
  observer.observe($('send'),{attributes:true,attributeFilter:['disabled']});
  observer.observe($('leave'),{attributes:true,attributeFilter:['disabled']});
  observer.observe($('thread'),{childList:true});
  observer.observe($('partial'),{childList:true,characterData:true,subtree:true});
  for(const id of ['studio-action-region','work-progress','transcript-shadow'])observer.observe($(id),{attributes:true,attributeFilter:['hidden']});
  window.VanceStudio=Object.freeze({
    setRefresh(callback){refresh=callback;syncControls();},
    setSend(callback){sendText=callback;syncControls();},
    setReview(callback){reviewRequest=callback;renderReview();},
    setDetail(callback){detailRequest=callback;renderTasks();},
    setTasksCreateRecovery(send,binding){tasksCreateRecoveryRequest=send;tasksCreateRecoveryBinding=binding;syncTasksCreateRecovery();},
    setTasksDateCorrection(send,binding){dateCorrectionBinding=binding;dateCorrectionPanel?.clear();completionPanel?.clear();dateCorrectionPanel=window.VanceTasksDateCorrection?.create({document,root:$('studio-tasks-date-correction'),request:send,binding:correctionCurrentSelection,nonce:connectionNonce,onResult:()=>scheduleRefresh()})||null;},
    setTasksCompletion(send,binding){completionBinding=binding;completionPanel?.clear();completionPanel=window.VanceTasksCompletion?.create({document,root:$('studio-tasks-completion'),request:send,binding:completionCurrentSelection,nonce:connectionNonce,onResult:()=>scheduleRefresh()})||null;},
    clearTasksCompletion(){completionPanel?.clear();},
    clearTasksDateCorrection(){dateCorrectionPanel?.clear();completionPanel?.clear();},
    syncTasksDateCorrection(){dateCorrectionPanel?.sync();completionPanel?.sync();},
    clearTasksCreateRecovery,
    setCalendarOffer(submit,binding){calendarOfferBinding=binding;calendarOfferPanel?.clear();calendarOfferPanel=window.VanceCalendarOffer?.create({document,root:$('studio-calendar-offer'),binding:calendarOfferSelection,submit})||null;},
    clearCalendarOffer(){calendarOfferPanel?.clear();},
    clearCombinedDayPlan(){retireCombinedDayPlan();},
    setGmailReply(submit,binding){gmailReplyBinding=binding;gmailReplyPanel?.clear();gmailReplyPanel=window.VanceGmailReply?.create({document,root:$('studio-gmail-reply'),binding:gmailReplySelection,submit})||null;},
    clearGmailReply(){gmailReplyPanel?.clear();},
    setCalendarOutcomeCheck(callback,binding){calendarOutcomeCheck=callback;calendarOutcomeBinding=binding;syncCalendarOutcomeCheck();},
    clearCalendarOutcomeCheck,
    setReminders(callback){reminderRequest=callback;renderReminders();},
    setReminderSeries(request,binding,noticeBinding){
      reminderSeriesPanel=window.VanceReminderSeries?.create({document,root:$('studio-reminder-series-control'),noticeRoot:$('studio-reminder-series-due'),request,binding:()=>ready&&!ended&&!muted?binding():null,noticeBinding:()=>ready&&!ended&&!muted?noticeBinding():null,nonce:connectionNonce})||null;
      reminderSeriesPanel?.sync();
    },
    clearReminderSeries(){reminderSeriesPanel?.clear();},
    setReminderEntry(checkTime,binding,submit){
      reminderEntryPanel?.retire();reminderEntryBinding=binding;
      reminderEntryPanel=window.VanceReminderEntryPanel?.create({document,root:$('studio-reminder-entry-panel'),checkTime,submit,nonce:connectionNonce,notice:value=>text('studio-reminder-status',value),onState:expanded=>$('studio-reminder-new').setAttribute('aria-expanded',String(expanded)),current:s=>{const b=reminderEntryLive();if(!b||b.scope!==s.scope||b.generation!==s.generation||b.zone!==s.zone)return false;if(s.selectedCalendar){const chosen=calendarReminderSelection();return !!chosen&&JSON.stringify(chosen.view)===JSON.stringify(s.selectedCalendar.view)&&chosen.view.events.some(e=>JSON.stringify(e)===JSON.stringify(s.selectedCalendar.event));}if(s.selectedTask){const chosen=taskReminderSelection();return !!chosen&&JSON.stringify(chosen.view)===JSON.stringify(s.selectedTask.view)&&chosen.view.tasks.some(t=>JSON.stringify(t)===JSON.stringify(s.selectedTask.task));}if(s.selectedReplacement){const row=savedReminders.find(r=>r.action_id===s.selectedReplacement.action_id),current=reminderReplacementSelection(row);return !!current&&JSON.stringify(current.offer)===JSON.stringify(s.selectedReplacement);}return true;}})||null;
      syncReminderEntry();reminderSeriesPanel?.sync();
    },
    clearReminderEntry,
    setCalendarEntry(check,binding,submit){
      calendarEntryPanel?.retire();calendarEntryBinding=binding;
      calendarEntryPanel=window.VanceCalendarEntryPanel?.create({document,root:$('studio-calendar-entry-panel'),check,submit,nonce:connectionNonce,notice:value=>text('studio-calendar-entry-status',value),onState:expanded=>$('studio-calendar-entry-open').setAttribute('aria-expanded',String(expanded)),current:s=>{const b=calendarEntryLive();if(!b||b.scope!==s.scope||b.generation!==s.generation||b.zone!==s.zone)return false;if(s.reschedule){const chosen=calendarRescheduleSelection();return !!chosen&&JSON.stringify(chosen.view)===JSON.stringify(s.reschedule.view)&&chosen.view.events.some(e=>JSON.stringify(e)===JSON.stringify(s.reschedule.event));}if(s.task){const selected=taskCalendarSelection();return !!selected&&JSON.stringify(selected.view)===JSON.stringify(s.task.view)&&selected.view.tasks.some(t=>JSON.stringify(t)===JSON.stringify(s.task.task));}return true;}})||null;
      syncCalendarEntry();
    },
    setCalendarCancellation(submit){calendarCancelSubmit=submit;calendarCancelPanel?.clear();calendarCancelPanel=window.VanceCalendarCancel?.create({document,root:$('studio-calendar-cancel-panel'),current:calendarCancelSelection,submit})||null;},
    clearCalendarEntry,
    calendarEntryNotice(value){text('studio-calendar-entry-status',value);},
    setTasksCreateEntry(requestLists,binding,submit){
      tasksCreateEntryPanel?.retire();tasksCreateEntryBinding=binding;
      tasksCreateEntryPanel=window.VanceTasksCreateEntryPanel?.create({document,root:$('studio-tasks-create-entry-panel'),requestLists,submit,nonce:connectionNonce,notice:value=>text('studio-tasks-create-status',value),onState:expanded=>$('studio-tasks-create-open').setAttribute('aria-expanded',String(expanded)),current:s=>{const b=tasksCreateEntryLive();if(!b||b.scope!==s.scope||b.generation!==s.generation)return false;if(s.calendar){const selected=calendarTaskSelection();return !!selected&&selected.view.events.some(e=>JSON.stringify(calendarTaskSource(selected,e))===JSON.stringify(s.calendar));}return true;}})||null;
      syncTasksCreateEntry();
    },
    clearTasksCreateEntry,
    setTodoCreateEntry(request,binding,prepare){clearTodoCreateEntry();todoCreateRequest=request;todoCreateBinding=binding;todoCreatePrepare=prepare;syncTodoCreateEntry();},
    clearTodoCreateEntry,
    setTasksCreateDraftBinding(binding){clearTasksCreateDraft();tasksCreateDraftBinding=binding;},
    offerTasksCreateDraft,
    clearTasksCreateDraft,
    tasksCreateNotice(value){text('studio-tasks-create-status',value);},
    setMemory(callback){memoryRequest=callback;renderMemoryControls();},
    setPrivateFactForget(panel){privateFactForget=panel;renderMemoryControls();},
    privateFactForgetReceipt(receipt){memoryContextReady=false;clearMemory();text('studio-memory-feedback',`Exact saved fact removed; ${receipt.cleared_copies} saved conversation message ${receipt.cleared_copies===1?'copy':'copies'} cleared in ${receipt.context} only. Other facts and work unchanged. Backups and external copies are separate.`);scheduleRefresh();},
    setConversationActivity(send,binding){conversationActivityPanel=window.VanceConversationActivity?.create({document,send,binding:()=>ready&&!ended&&!muted?binding():null,nonce:connectionNonce})||null;conversationActivityPanel?.sync();},
    clearConversationActivity(){conversationActivityPanel?.clear();},
    setRecentDialogue(send,binding){recentDialoguePanel=window.VanceRecentDialogue?.create({document,send,binding:()=>ready&&!ended&&!muted?binding():null,nonce:connectionNonce})||null;recentDialoguePanel?.sync();dialogueErasurePanel?.sync();conversationFocusPanel?.sync();conversationLanesPanel?.sync();conversationLaneBadge?.sync();referenceShelfPanel?.sync();localChecklistPanel?.sync();},
    clearRecentDialogue(){recentDialoguePanel?.clear();dialogueErasurePanel?.clear();conversationFocusPanel?.clear();conversationLanesPanel?.clear();referenceShelfPanel?.clear();localChecklistPanel?.clear();},
    setConversationLaneBadge(binding,canChoose){conversationLaneBadge=window.VanceConversationLaneBadge?.create({document,root:$('studio-current-lane'),binding:()=>ready&&!ended&&!muted?binding():null,canChoose,onChoose:()=>{const panel=$('studio-conversation-lanes'),details=panel?.closest('details'),open=$('studio-conversation-lanes-open');if(!details||!open||open.disabled)return;details.open=true;if(open.getAttribute('aria-expanded')==='false')open.click();panel.scrollIntoView({block:'center',behavior:'auto'});open.focus({preventScroll:true});}})||null;conversationLaneBadge?.sync();},
    setConversationLanes(send,binding,onSwitched){conversationLanesPanel=window.VanceConversationLanes?.create({document,root:$('studio-conversation-lanes'),send,binding:()=>ready&&!ended&&!muted?binding():null,nonce:connectionNonce,onSwitched:review=>{conversationLaneBadge?.invalidate();scheduleRefresh();conversationFocusPanel?.clear();recentDialoguePanel?.clear();conversationActivityPanel?.clear();dialogueErasurePanel?.clear();referenceShelfPanel?.clear();localChecklistPanel?.clear();retireCombinedDayPlan();return onSwitched(review);}})||null;conversationLanesPanel?.sync();conversationLaneBadge?.sync();},
    setConversationFocus(send,binding,onStarted){conversationFocusPanel=window.VanceConversationFocus?.create({document,root:$('studio-conversation-focus'),send,binding:()=>ready&&!ended&&!muted?binding():null,nonce:connectionNonce,onStarted:review=>{conversationLaneBadge?.invalidate();scheduleRefresh();conversationLanesPanel?.clear();recentDialoguePanel?.clear();conversationActivityPanel?.clear();dialogueErasurePanel?.clear();retireCombinedDayPlan();return onStarted(review);}})||null;conversationFocusPanel?.sync();conversationLanesPanel?.sync();conversationLaneBadge?.sync();referenceShelfPanel?.sync();localChecklistPanel?.sync();},
    setReferenceShelf(request,binding){referenceShelfPanel=window.VanceReferenceShelf?.create({document,root:$('studio-reference-shelf'),request,binding:()=>ready&&!ended&&!muted?binding():null,nonce:connectionNonce})||null;referenceShelfPanel?.sync();localChecklistPanel?.sync();},
    clearReferenceShelf(){referenceShelfPanel?.clear();localChecklistPanel?.clear();},
    setMailDrafts(request,binding,submit){mailDraftsBinding=()=>ready&&!ended&&!muted?binding():null;mailDraftsPanel=window.VanceMailDrafts?.create({document,root:$('studio-mail-drafts'),binding:mailDraftsBinding,request,submit,nonce:connectionNonce,onState:value=>$('studio-mail-drafts-open').setAttribute('aria-expanded',String(value)),onSaved:(ok,row)=>{reviewPending=false;if(currentReview?.operation==='gmail.send'){currentReview={...currentReview,...(ok?{state:'cancelled',verified:false,status:'Saved locally. The original unsent proposal was retired; nothing was sent.'}:{status:'Save not confirmed. Check saved Activity before retrying.'})};renderReview();}if(ok){workspaceNavigation?.buttons.find(item=>item.key==='activity')?.item.click();mailDraftsPanel?.open();}scheduleRefresh();}})||null;syncMailDrafts();},
    setLocalChecklist(request,binding){localChecklistPanel=window.VanceLocalChecklist?.create({document,root:$('studio-local-checklist'),request,binding:()=>ready&&!ended&&!muted?binding():null,nonce:connectionNonce,openReminder:openChecklistReminder,canOpenReminder:checklistReminderEligible,openCalendar:openChecklistCalendar,canOpenCalendar:checklistCalendarEligible})||null;localChecklistPanel?.sync();},
    clearLocalChecklist(){localChecklistPanel?.clear();checklistComposerNotice();},
    prepareLocalChecklistComposer,
    prepareConnectionComposer,
    syncLocalChecklistComposer,
    setDialogueErasure(send,binding,match,onDeleted){dialogueErasurePanel=window.VanceRecentDialogue?.createErasure({document,send,binding:()=>ready&&!ended&&!muted?binding():null,nonce:connectionNonce,match,onDeleted:review=>{recentDialoguePanel?.clear();conversationActivityPanel?.clear();return onDeleted(review);}})||null;dialogueErasurePanel?.sync();conversationFocusPanel?.sync();conversationLanesPanel?.sync();conversationLaneBadge?.sync();referenceShelfPanel?.sync();localChecklistPanel?.sync();},
    setNwsPublicForecast(send,binding){
      nwsPublicForecastPanel?.retire();nwsPublicForecastBinding=binding;
      nwsPublicForecastPanel=window.VanceNwsPublicForecastPanel?.create({document,send,binding:nwsPublicForecastLive,nonce:connectionNonce,notice:value=>text('studio-nws-public-forecast-status',value),onState:open=>$('studio-nws-public-forecast-open').setAttribute('aria-expanded',String(open))})||null;
      syncNwsPublicForecast();syncCrossrefPublicDoi();syncOpenLibraryPublicIsbn();syncLearnPublicDocs();syncWikipediaPublicArticle();
    },
    clearNwsPublicForecast,
    setPublicResearchIntent(request,binding){publicResearchIntent=window.VancePublicResearchIntent?.create({document,root:$('studio-public-research-suggestion'),request,binding:()=>ready&&!ended&&!muted?binding():null,nonce:connectionNonce,getComposer:()=>$('text').value,onOpen:openPublicResearchReview,consumeComposer:original=>{const input=$('text');if(input.value!==original)return false;input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));return true;}})||null;publicResearchIntent?.sync();},
    preparePublicResearch(text){if(!window.VancePublicResearchIntent?.recognize(text))return false;clearNwsPublicForecast();clearCrossrefPublicDoi();clearOpenLibraryPublicIsbn();clearLearnPublicDocs();clearWikipediaPublicArticle();return publicResearchIntent?.prepare(text)===true;},
    clearPublicResearchIntent(){publicResearchIntent?.clear();},
    syncPublicResearchIntent(){publicResearchIntent?.sync();},
    setWikipediaPublicArticle(send,binding,visibility,configured){wikipediaPublicArticleBinding=binding;wikipediaPublicArticleVisibility=visibility;wikipediaPublicArticleConfigured=configured;wikipediaPublicArticlePanel=window.VanceWikipediaPublicArticlePanel?.create({document,send,binding:wikipediaPublicArticleLive,nonce:connectionNonce,notice:value=>text('studio-wikipedia-public-article-status',value),onState:open=>$('studio-wikipedia-public-article-open').setAttribute('aria-expanded',String(open))})||null;syncWikipediaPublicArticle();},
    clearWikipediaPublicArticle,
    setCrossrefPublicDoi(send,binding){
      crossrefPublicDoiPanel?.retire();crossrefPublicDoiBinding=binding;
      crossrefPublicDoiPanel=window.VanceCrossrefPublicDoiPanel?.create({document,send,binding:crossrefPublicDoiLive,nonce:connectionNonce,notice:value=>text('studio-crossref-public-doi-status',value),onState:open=>$('studio-crossref-public-doi-open').setAttribute('aria-expanded',String(open))})||null;
      syncCrossrefPublicDoi();syncOpenLibraryPublicIsbn();syncLearnPublicDocs();syncWikipediaPublicArticle();
    },
    clearCrossrefPublicDoi,
    setOpenLibraryPublicIsbn(send,binding){openLibraryPublicIsbnPanel?.retire();openLibraryPublicIsbnBinding=binding;openLibraryPublicIsbnPanel=window.VanceOpenLibraryPublicIsbnPanel?.create({document,send,binding:openLibraryPublicIsbnLive,nonce:connectionNonce,notice:value=>text('studio-openlibrary-public-isbn-status',value),onState:open=>$('studio-openlibrary-public-isbn-open').setAttribute('aria-expanded',String(open))})||null;syncOpenLibraryPublicIsbn();},
    clearOpenLibraryPublicIsbn,
    setLearnPublicDocs(send,binding){learnPublicDocsPanel?.retire();learnPublicDocsBinding=binding;learnPublicDocsPanel=window.VanceLearnPublicDocsPanel?.create({document,send,binding:learnPublicDocsLive,nonce:connectionNonce,notice:value=>text('studio-learn-public-docs-status',value),onState:open=>$('studio-learn-public-docs-open').setAttribute('aria-expanded',String(open))})||null;syncLearnPublicDocs();},
    clearLearnPublicDocs,
    setMemoryMutation(callback){memoryWrite=callback;renderMemoryControls();},
    setConnectionRequest(callback){connectionRequest=callback;renderConnectionControls();},
    setReadTargets(request,binding){readTargetRequest=request;readTargetBinding=binding;renderConnectionControls();},
    clearReadTargets,
    clearLeadQueue,
    setLeadQueue(request,binding){leadQueueRequest=request;leadQueueBinding=binding;syncLeadQueueControls();},
    setLeadIntake(request,binding){leadIntakeRequest=request;leadIntakeBinding=binding;},
    setLeadLifecycle(request,binding){leadLifecycleRequest=request;leadLifecycleBinding=binding;},
    setLeadOutcome(request,binding){
      leadOutcomePanel?.retire();leadOutcomeBinding=binding;
      leadOutcomePanel=window.VanceLeadOutcome?.create({document,send:request,nonce:connectionNonce,notice:value=>text('studio-lead-queue-status',value),recorded:()=>{openLeadQueue(true);text('studio-lead-queue-status','Verified follow-up recorded locally. Refreshing the saved journal…');},current:s=>{const b=leadOutcomeBinding();return !!b&&leadQueueBound(s.queue)&&b.scope===s.scope&&b.generation===s.generation;}})||null;
    },
    setLeadFollowup(request,binding,clipboard,propose){
      leadFollowupPanel?.retire();leadFollowupBinding=binding;
      leadFollowupPanel=window.VanceLeadFollowupPanel?.create({document,send:request,nonce:connectionNonce,clipboard,propose,notice:value=>text('studio-lead-queue-status',value),current:s=>{const b=leadFollowupBinding();return !!b&&leadQueueBound(s.queue)&&b.scope===s.scope&&b.generation===s.generation;}})||null;
    },
    clearBriefingControls,
    setTransientRetire(callback){transientRetire=callback;},
    clearTransientRead,
    setBriefingControls(request,binding){briefingRequest=request;briefingBinding=binding;syncBriefingControls();},
    setSavedBriefing(request,binding){savedBriefingPanel=window.VanceSavedBriefing?.create({document,root:$('studio-saved-briefing-control'),request,binding:()=>ready&&!ended&&!muted&&briefingAvailable?binding():null,nonce:connectionNonce})||null;savedBriefingPanel?.sync();},
    setMediaIdle(callback){mediaIdle=callback;syncControls();},
    setStarterIdle(callback){starterIdle=callback;syncStarters();},
    syncStarterAvailability:syncStarters,
    retireStarters,
    onMessage(value){
      if(!value||typeof value.type!=='string')return;
      if(value.type==='connection-ended'){end();return;}
      if(ended)return;
      if(value.type==='ready'){
        ready=true;conversationLaneBadge?.clear({reset:true});muted=value.company?.muted===true;latestScope=-1;latestTurnGeneration=-1;reviewGenerationFloor=-1;
        quickCompany=null;captureQuickCompany(value.company);
        localReview=value.local_review===true||value.studio?.local_review===true;
        remindersEnabled=value.local_reminders===true;reminderScope=-1;clearReminders();
        memoryEnabled=value.studio_memory===true;memoryEditEnabled=value.studio_memory_edit===true;text('studio-memory-feedback','');clearMemory();
        connectionControlsEnabled=value.studio_read_connection_controls===true;clearConnectionControls();
        text('studio-header-state','Private local session');$('studio-ready-dot').className='ready';
        if(!muted)renderSummary(value.studio);else clearSummary('Session muted.');
        if(value.local_essentials===true&&!$('studio-essentials-note')){
          const note=document.createElement('p');note.id='studio-essentials-note';note.className='availability';
          note.setAttribute('role','note');
          note.textContent='Local Essentials · No conversational model or microphone. Local reminders and private Company controls are available; an installed system voice may read text if selected.';
          $('thread').parentElement.before(note);
          document.querySelector('.room-top h1').replaceChildren(document.createTextNode('Local essentials'),node('span','accent','.'));
          document.querySelector('.room-top .room-intro').textContent='Use local reminders and private controls. Open regular Offline Studio for model-generated conversation.';
        }
        admitStarters(value);
      }else if(value.type==='studio-state'){
        if(ready&&!muted)renderSummary(value.studio);
      }else if(value.type==='context-changed'||value.type==='priority-stop'){
        if(value.type==='context-changed'&&Number.isSafeInteger(value.company?.scope)&&value.company.scope<latestScope)return;
        captureQuickCompany(value.company);
        retireStarters();
        clearReadTargets();
        muted=value.type==='priority-stop'||value.company?.muted===true;
        advanceScope(value.company?.scope);
        reviewGenerationFloor=Math.max(reviewGenerationFloor,latestTurnGeneration);
        clearReview();clearReminders();clearSummary(muted?'Session muted.':'Conversation context changed.');
        if(muted)stopChecks();else scheduleRefresh();
      }else if(value.type==='turn'){
        if(Number.isSafeInteger(value.generation)){
          if(value.generation<latestTurnGeneration)return;
          latestTurnGeneration=value.generation;
        }
        retireStarters();
        conversationActivityPanel?.clear();recentDialoguePanel?.clear();dialogueErasurePanel?.clear();conversationFocusPanel?.clear();conversationLanesPanel?.clear();referenceShelfPanel?.clear();localChecklistPanel?.clear();
        clearNwsPublicForecast();clearCrossrefPublicDoi();clearOpenLibraryPublicIsbn();clearLearnPublicDocs();clearWikipediaPublicArticle();publicResearchIntent?.clear();
        clearTasksCreateEntry();
        dateCorrectionPanel?.clear();completionPanel?.clear();
        clearTasksCreateRecovery();
        clearCalendarOutcomeCheck();
        clearCalendarEntry();
        clearReadTargets();clearLeadQueue();clearBriefingControls();clearTransientRead();
        clearMemory();
        clearConnectionReview();
        if(currentReview?.state==='proposed')clearReview();
      }else if(value.type==='local-review'){readReview(value);}
      else if(value.type==='local-review-result'){reviewResult(value);}
      else if(value.type==='studio-transient-read'||value.type==='studio-transient-retired'){readTransientFrame(value);}
      else if(value.type==='studio-action-detail'){readDetail(value);}
      else if(value.type==='studio-tasks-create-reconcile-result'){readTasksCreateRecoveryResult(value);}
      else if(['studio-tasks-date-correction-preview-result','studio-tasks-date-correction-result'].includes(value.type)){dateCorrectionPanel?.receive(value);}
      else if(['studio-tasks-completion-preview-result','studio-tasks-completion-result'].includes(value.type)){completionPanel?.receive(value);}
      else if(value.type==='studio-reminders'){readReminderProjection(value);}
      else if(['studio-reminder-series-browse','studio-reminder-series-preview','studio-reminder-series-result','studio-reminder-series-notices','studio-reminder-series-ack-result'].includes(value.type)){reminderSeriesPanel?.receive(value);}
      else if(value.type==='studio-reminder-list'){readReminderList(value);}
      else if(value.type==='studio-reminder-result'){reminderResult(value);}
      else if(value.type==='studio-reminder-time-check'){reminderEntryPanel?.receive(value);}
      else if(value.type==='studio-calendar-entry-check'){calendarEntryPanel?.receive(value);}
      else if(value.type==='studio-tasks-create-lists'){tasksCreateEntryPanel?.receive(value);}
      else if(value.type==='studio-todo-create-lists'){todoCreateReceive(value);}
      else if(value.type==='studio-memory-list'){readMemory(value);}
      else if(value.type==='studio-conversation-activity'){conversationActivityPanel?.receive(value);}
      else if(value.type==='studio-recent-dialogue'){recentDialoguePanel?.receive(value);}
      else if(value.type==='studio-dialogue-erase-preview'||value.type==='studio-dialogue-erase-result'){dialogueErasurePanel?.receive(value);}
      else if(['studio-conversation-lanes-read','studio-conversation-lanes-preview','studio-conversation-lanes-result'].includes(value.type)){conversationLanesPanel?.receive(value);}
      else if(value.type==='studio-conversation-focus-preview'||value.type==='studio-conversation-focus-result'){conversationFocusPanel?.receive(value);}
      else if(['studio-reference-shelf-browse','studio-reference-shelf-get','studio-reference-shelf-preview','studio-reference-shelf-result','studio-reference-shelf-extract'].includes(value.type)){referenceShelfPanel?.receive(value);}
      else if(['studio-mail-drafts-browse','studio-mail-drafts-save','studio-mail-drafts-edit','studio-mail-drafts-delete'].includes(value.type)){mailDraftsPanel?.receive(value);}
      else if(['studio-local-checklist-browse','studio-local-checklist-calendar-draft','studio-local-checklist-preview','studio-local-checklist-result'].includes(value.type)){localChecklistPanel?.receive(value);}
      else if(value.type==='nws-public-forecast-preview'||value.type==='nws-public-forecast-result'){nwsPublicForecastPanel?.receive(value);}
      else if(value.type==='crossref-public-doi-preview'||value.type==='crossref-public-doi-result'){crossrefPublicDoiPanel?.receive(value);}
      else if(value.type==='openlibrary-public-isbn-preview'||value.type==='openlibrary-public-isbn-result'){openLibraryPublicIsbnPanel?.receive(value);}
      else if(value.type==='learn-public-docs-preview'||value.type==='learn-public-docs-result'){learnPublicDocsPanel?.receive(value);}
      else if(value.type==='wikipedia-public-article-preview'||value.type==='wikipedia-public-article-result'){wikipediaPublicArticlePanel?.receive(value);}
      else if(value.type==='studio-public-research-prepared'){publicResearchIntent?.receive(value);}
      else if(value.type==='studio-memory-result'){memoryResult(value);}
      else if(value.type==='studio-read-connection-review'){readConnectionReview(value);}
      else if(value.type==='studio-read-connection-result'){connectionResult(value);}
      else if(value.type==='studio-read-targets'){readTargetResponse(value);}
      else if(value.type==='studio-lead-queue'){readLeadQueue(value);}
      else if(['studio-lead-intake-preview','studio-lead-intake-result','studio-lead-intake-retired'].includes(value.type)){readLeadIntake(value);}
      else if(['studio-lead-lifecycle-inspect','studio-lead-lifecycle-review','studio-lead-lifecycle-result','studio-lead-lifecycle-retired'].includes(value.type)){readLeadLifecycle(value);}
      else if(['studio-lead-outcome-preview','studio-lead-outcome-result','studio-lead-outcome-retired'].includes(value.type)){leadOutcomePanel?.receive(value);}
      else if(['studio-lead-followup-inspect','studio-lead-followup-review','studio-lead-followup-result','studio-lead-followup-retired'].includes(value.type)){leadFollowupPanel?.receive(value);}
      else if(['studio-briefing-list','studio-briefing-preview','studio-briefing-result','studio-briefing-time-preview','studio-briefing-time-result'].includes(value.type)){readBriefing(value);}
      else if(value.type==='studio-saved-briefing'){savedBriefingPanel?.receive(value);}
      else if(value.type==='studio-memory-reset'){if(Number.isSafeInteger(value.scope)){if(value.scope<latestScope)return;advanceScope(value.scope);memoryContextReady=false;scheduleRefresh();}clearMemory();}
      else if(value.type==='reply'||value.type==='work-result'||value.type==='work-progress'){
        if(Number.isSafeInteger(value.company?.scope)&&value.company.scope<latestScope)return;
        captureQuickCompany(value.company);
        advanceScope(value.company?.scope);
        if(value.company?.muted===true){muted=true;retireStarters();reviewGenerationFloor=Math.max(reviewGenerationFloor,latestTurnGeneration);clearReview();clearReminders();clearSummary('Session muted.');stopChecks();}
        else if(value.company?.muted===false&&muted){muted=false;}
        scheduleRefresh();
      }
      // Existing voice.js may process the same host frame after this hook.
      queueMicrotask(syncControls);
    },
  });
  installWorkspaceNavigation();
  installQuickLauncher();
  installWorkspaceOverview();
  let visited=false;try{visited=localStorage.getItem(storageKey)==='1';}catch{}
  if(visited)openRoom({remember:false,focus:false});else stage(0,false);
  syncControls();
})();
