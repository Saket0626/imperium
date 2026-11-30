/* Explicit owner quiet-hours preference; read-only current Company schedule. */
(()=>{
  'use strict';
  const clock=v=>typeof v==='string'&&/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(v),hex=v=>typeof v==='string'&&/^[a-f0-9]{24}$/.test(v);
  const keys=(v,s)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const zone=v=>typeof v==='string'&&v.length>=1&&v.length<=64&&/^[A-Za-z0-9_+/-]+$/.test(v),instant=v=>typeof v==='string'&&v.length<=40&&Number.isFinite(Date.parse(v));
  const reasons={'allowed':'Allowed by contact rules','quiet-hours':'Blocked by quiet hours','channel-not-preferred':'Channel not preferred','temporary-restriction':'Paused by temporary restriction','invalid-policy':'Contact rule unavailable','urgent-exception':'Allowed by an existing exception'};
  const decision=v=>keys(v,'allowed,reason')&&typeof v.allowed==='boolean'&&Object.hasOwn(reasons,v.reason)&&v.allowed===['allowed','urgent-exception'].includes(v.reason);
  const saved=v=>keys(v,'end,mode,start,timezone')&&zone(v.timezone)&&(v.mode==='off'&&v.start===null&&v.end===null||v.mode==='window'&&clock(v.start)&&clock(v.end)&&v.start!==v.end||v.mode==='all-day'&&clock(v.start)&&v.start===v.end);
  const quiet=(v,scope)=>keys(v,'checked_at,routine,saved,scope,version')&&v.version==='studio-quiet-hours-v1'&&v.scope===scope&&instant(v.checked_at)&&saved(v.saved)&&keys(v.routine,'sms,voice')&&decision(v.routine.sms)&&decision(v.routine.voice);
  const schedule=(v,scope,context)=>v&&v.version==='studio-checkin-schedule-v1'&&v.scope===scope&&v.context===context&&instant(v.checked_at)&&(
    ['off','unavailable'].includes(v.state)&&keys(v,'checked_at,context,scope,state,version')||['scheduled','needs-opt-in'].includes(v.state)&&keys(v,'cadence,checked_at,context,link,routine_at_slot,scope,slot_at,slot_due,slot_local,state,time,timezone,version,weekday')&&
    ['daily','weekly'].includes(v.cadence)&&clock(v.time)&&zone(v.timezone)&&(v.cadence==='daily'&&v.weekday===null||v.cadence==='weekly'&&Number.isSafeInteger(v.weekday)&&v.weekday>=0&&v.weekday<=6)&&instant(v.slot_at)&&typeof v.slot_local==='string'&&v.slot_local.length<=48&&typeof v.slot_due==='boolean'&&['online','offline','unknown'].includes(v.link)&&decision(v.routine_at_slot));
  const bound=v=>v&&Number.isSafeInteger(v.scope)&&v.scope>=0&&Number.isSafeInteger(v.generation)&&v.generation>=0&&['normal','company'].includes(v.mode)&&typeof v.idle==='boolean'&&typeof v.visible==='boolean'&&typeof v.offline==='boolean'&&(v.mode==='normal'?v.context===null:typeof v.context==='string'&&!v.offline);
  const same=(a,b)=>bound(a)&&bound(b)&&a.scope===b.scope&&a.generation===b.generation&&a.mode===b.mode&&a.context===b.context&&a.offline===b.offline;
  const expectation=v=>({timezone:v.saved.timezone,start:v.saved.start,end:v.saved.end});
  const equal=(a,b)=>a&&b&&a.timezone===b.timezone&&a.start===b.start&&a.end===b.end;
  const matches=(value,choice,timezone)=>value.saved.timezone===timezone&&value.saved.mode===choice.mode&&value.saved.start===(choice.mode==='all-day'?'00:00':choice.start)&&value.saved.end===(choice.mode==='all-day'?'00:00':choice.end);
  function mount(root,{binding,request,refresh,nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('')}={}){
    if(!root||typeof binding!=='function'||typeof request!=='function'||typeof refresh!=='function')throw Error('Invalid quiet-hours host');
    const node=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id='studio-quiet-hours-'+id;if(text!==undefined)e.textContent=text;return e;};
    const button=(id,text,fn)=>{const e=node('button',id,text);e.type='button';e.addEventListener('click',fn);return e;};
    const heading=node('h3','title','Contact quiet hours');root.setAttribute('aria-labelledby',heading.id);
    const intro=node('p','intro','');intro.className='note';
    const editor=node('section','editor');editor.hidden=true;
    const savedLine=node('p','saved');savedLine.className='quiet-hours-saved';
    const currentRules=node('p','routine');currentRules.className='note';
    const modeLabel=node('label','mode-label','Quiet-hours choice');modeLabel.className='stacked-label';const mode=node('select','mode');modeLabel.htmlFor=mode.id;modeLabel.append(mode);
    for(const [v,label] of [['off','Off'],['window','Daily time window'],['all-day','All day']]){const o=node('option','',label);o.value=v;mode.append(o);}
    const clocks=node('div','clocks');clocks.className='quiet-hours-clocks';
    const field=(id,label)=>{const wrapper=node('label',id+'-label',label);wrapper.className='stacked-label';const input=node('input',id);input.type='time';input.step='60';wrapper.htmlFor=input.id;wrapper.append(input);clocks.append(wrapper);return input;};
    const start=field('start','Starts'),end=field('end','Ends');
    const notice=node('p','notice','Quiet hours affect routine contact and local reminder cues under your existing rules. Turning them off does not enable check-ins, but may allow already-authorized contacts.');notice.className='note';
    const preview=button('preview','Preview rule change',()=>send('preview')),apply=button('apply','Apply quiet hours',()=>send('save'));apply.className='primary';
    const controls=node('div','controls');controls.className='controls';controls.append(preview,apply);
    const candidate=node('p','candidate');candidate.className='quiet-hours-candidate';candidate.hidden=true;
    const refreshButton=button('refresh','Refresh saved settings',()=>{refresh();});
    editor.append(savedLine,currentRules,modeLabel,clocks,notice,controls,candidate,refreshButton);
    const read=node('section','checkin');read.hidden=true;const scheduleText=node('p','schedule'),slotText=node('p','slot'),policyText=node('p','slot-policy'),checkNote=node('p','check-note','Saved schedule only. No live carrier or provider check. Blocked/missed check-ins are not accumulated. Existing opt-in, pause, link and budget rules still apply.');checkNote.className='note';read.append(scheduleText,slotText,policyText,checkNote);
    const status=node('p','status','');status.className='note';status.setAttribute('role','status');root.replaceChildren(heading,intro,editor,read,status);
    const container=root.closest?.('details')||null;
    let currentBinding=null,view=null,check=null,pending=null,timer=null,previewed=null,needsFresh=false,ended=false;
    function current(){if(ended||document.hidden||document.visibilityState!=='visible')return null;try{const b=binding();return bound(b)?b:null;}catch{return null;}}
    function clear(){if(timer!==null)clearTimeout(timer);timer=null;view=check=pending=previewed=null;needsFresh=false;mode.value='off';start.value=end.value='';status.textContent='';}
    function sync(){const b=current();if(!same(b,currentBinding))clear();else if(!b.idle&&(pending||previewed)){if(timer!==null)clearTimeout(timer);timer=null;needsFresh=!!pending;pending=previewed=null;status.textContent='Conversation changed. Refresh or preview again.';}currentBinding=b;render();return b;}
    function choice(){return mode.value==='off'||mode.value==='all-day'?{mode:mode.value,start:null,end:null}:mode.value==='window'&&clock(start.value)&&clock(end.value)&&start.value!==end.value?{mode:'window',start:start.value,end:end.value}:null;}
    function fromSaved(){mode.value=view.saved.mode;start.value=view.saved.mode==='window'?view.saved.start:'22:00';end.value=view.saved.mode==='window'?view.saved.end:'07:00';}
    function summary(v){const s=v.saved;return s.mode==='off'?`Off · ${s.timezone}`:s.mode==='all-day'?`All day · ${s.timezone}`:`${s.start}–${s.end}${s.start>s.end?' · overnight':''} · ${s.timezone}`;}
    function rule(v){return `Routine texts: ${reasons[v.routine.sms.reason]}. Calls: ${reasons[v.routine.voice.reason]}.` ;}
    function render(){const b=currentBinding,normal=b?.mode==='normal'&&view&&quiet(view,b.scope),company=b?.mode==='company'&&check&&schedule(check,b.scope,b.context),visible=!!(b?.visible&&(normal||company));root.hidden=!visible;editor.hidden=!normal;read.hidden=!company;
      heading.textContent=company?'Saved check-in schedule':'Contact quiet hours';intro.textContent=company?'Current Company context only.':normal?'Choose when you want fewer routine interruptions. No messages are sent from these controls.':'';
      const c=choice(),blocked=!normal||!b.visible||!b.idle||!!pending||needsFresh,match=previewed&&c&&JSON.stringify(previewed.choice)===JSON.stringify(c);
      for(const e of [mode,start,end])e.disabled=blocked;clocks.hidden=mode.value!=='window';preview.disabled=blocked||!c;apply.disabled=blocked||!match;refreshButton.disabled=!normal||!!pending;
      savedLine.textContent=normal?`Saved · ${summary(view)}`:'';currentRules.textContent=normal?rule(view)+' Current contact-rule estimate, not delivery.':'';
      candidate.hidden=!normal||!match;candidate.textContent=normal&&match?`Preview only · ${summary(previewed.view)}. ${rule(previewed.view)} Nothing saved.`:'';
      if(company){if(check.state==='off'||check.state==='unavailable'){scheduleText.textContent=check.state==='off'?'Off · No schedule enabled.':'Saved schedule unavailable.';slotText.textContent=policyText.textContent='';}
        else{const day=check.cadence==='weekly'?` on ${['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'][check.weekday]}`:'';scheduleText.textContent=`${check.state==='needs-opt-in'?'Needs fresh opt-in · ':''}${check.cadence}${day} at ${check.time} ${check.timezone}`;
          slotText.textContent=`Saved slot: ${check.slot_local}${check.slot_due?' · already due or missed; not a new prediction':''}. Analog link: ${check.link}.`;
          policyText.textContent=`Under current routine contact rules at that saved slot: ${reasons[check.routine_at_slot.reason]}.`;}}
      else scheduleText.textContent=slotText.textContent=policyText.textContent='';
    }
    function edit(){previewed=null;status.textContent='';render();}
    [mode,start,end].forEach(e=>e.addEventListener('change',edit));
    function accept(q,s){const b=sync();if(!b)return;if(b.mode==='normal'&&quiet(q,b.scope)){
        const changed=!view||!equal(expectation(view),expectation(q));if(changed){if(timer!==null)clearTimeout(timer);timer=null;pending=previewed=null;view=q;fromSaved();}else view=q;needsFresh=false;check=null;
      }else if(b.mode==='company'&&schedule(s,b.scope,b.context)){check=s;view=null;}
      else clear();render();}
    function send(operation){const b=sync(),c=choice();if(!b||b.mode!=='normal'||!b.visible||!b.idle||!view||pending||needsFresh||!c||operation==='save'&&(!previewed||JSON.stringify(previewed.choice)!==JSON.stringify(c)))return;
      const id=nonce();if(!hex(id))return;const t=Object.freeze({request:id,binding:b,operation,choice:c,expected:expectation(view)});pending=t;status.textContent=operation==='preview'?'Checking current contact rules…':'Saving quiet hours…';render();
      let accepted=false;try{accepted=request({type:'studio-quiet-hours',request:id,scope:b.scope,generation:b.generation,operation,...c,expected:t.expected})===true;}catch{}
      if(!accepted){pending=null;status.textContent='Local setting unavailable.';render();return;}
      timer=setTimeout(()=>{if(pending!==t)return;pending=previewed=null;needsFresh=true;status.textContent='Result unconfirmed. Refresh saved settings before another change. Nothing is replayed.';render();},8000);
    }
    function receive(value){const b=sync(),t=pending;if(!b||!t||!same(b,t.binding)||value.request!==t.request||value.scope!==b.scope||value.generation!==b.generation)return false;
      clearTimeout(timer);timer=null;pending=null;const r=value.result;
      if(!r||!quiet(r.view,b.scope)){previewed=null;needsFresh=true;status.textContent='Current setting could not be verified. Refresh saved settings.';render();return false;}
      if(r.status==='changed'){view=r.view;fromSaved();previewed=null;status.textContent='Saved quiet hours changed elsewhere. Review the current setting and preview again.';render();return true;}
      if(t.operation==='preview'&&r.status==='preview'&&equal(t.expected,expectation(r.view))&&quiet(r.candidate,b.scope)&&matches(r.candidate,t.choice,t.expected.timezone)){
        view=r.view;previewed={choice:t.choice,view:r.candidate};status.textContent='Preview ready. Apply only if this is what you want.';render();return true;}
      if(t.operation==='save'&&['saved','unchanged'].includes(r.status)&&matches(r.view,t.choice,t.expected.timezone)){view=r.view;previewed=null;fromSaved();status.textContent=r.status==='saved'?'Saved quiet hours. No check-in or external work was started.':'Quiet hours already match. Nothing changed.';render();return true;}
      previewed=null;needsFresh=true;status.textContent='Result could not be verified. Refresh saved settings.';render();return false;
    }
    document.addEventListener('visibilitychange',()=>{if(document.hidden)clear();sync();});window.addEventListener('pagehide',()=>{ended=true;clear();sync();});
    container?.addEventListener('toggle',()=>{if(!container.open){previewed=null;status.textContent='';render();}});
    sync();return Object.freeze({sync,accept,receive,clear(){clear();sync();},end(){ended=true;clear();sync();}});
  }
  window.VanceQuietHoursPanel=Object.freeze({mount});
})();
