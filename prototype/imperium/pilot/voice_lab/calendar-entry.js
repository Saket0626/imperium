/* Exact owner-selected personal Calendar event; no provider or review authority. */
(() => {
  'use strict';
  const PREFIX='Create Google calendar event from exact form ',VERSION='studio-calendar-entry-v1',DURATION=7*24*60*60*1000;
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const bound=v=>Number.isSafeInteger(v)&&v>=0;
  const nonceValue=v=>typeof v==='string'&&v.length===24&&!/[^a-f0-9]/.test(v);
  const zone=v=>typeof v==='string'&&v.length>=1&&v.length<=80&&!/[^A-Za-z0-9_+/-]/.test(v);
  const date=v=>typeof v==='string'&&v.length===10&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&v.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
  const clock=v=>typeof v==='string'&&v.length===5&&/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(v);
  function summary(v){
    if(typeof v!=='string'||!v.trim()||Array.from(v).length>200)return false;
    for(const c of v)if(c!=='\u200c'&&c!=='\u200d'&&/\p{C}/u.test(c))return false;
    return true;
  }
  const validPrefill=v=>keys(v,'due_date,title')&&summary(v.title)&&(v.due_date===null||date(v.due_date));
  const choiceEqual=(a,b)=>!!a&&!!b&&a.choice===b.choice&&a.instant===b.instant&&a.utc===b.utc;
  function candidate(v,d,t){
    return keys(v,'choice,instant,utc')&&['only','first','second'].includes(v.choice)&&typeof v.instant==='string'&&v.instant.length===25&&v.instant.startsWith(d+'T'+t+':00')&&/^[+-](?:[01]\d|2[0-3]):[0-5]\d$/.test(v.instant.slice(19))&&typeof v.utc==='string'&&v.utc.length===25&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:00\+00:00$/.test(v.utc)&&date(v.utc.slice(0,10))&&Number.isFinite(Date.parse(v.instant))&&Date.parse(v.utc)===Date.parse(v.instant);
  }
  function wall(v,zoneName,d,t,choice){
    if(!keys(v,'choices,date,selected,status,time,timezone,version')||v.version!==VERSION||v.timezone!==zoneName||v.date!==d||v.time!==t||!Array.isArray(v.choices)||v.choices.length>2||v.choices.some(x=>!candidate(x,d,t)))return null;
    const c=v.choices;if(c.length===1&&c[0].choice!=='only'||c.length===2&&(c[0].choice!=='first'||c[1].choice!=='second'||Date.parse(c[0].utc)>=Date.parse(c[1].utc)))return null;
    if(v.status==='nonexistent')return c.length===0&&v.selected===null?v:null;
    if(v.status==='ambiguous')return c.length===2&&choice===null&&v.selected===null?v:null;
    if(v.status!=='ready'||!candidate(v.selected,d,t)||!c.some(x=>choiceEqual(x,v.selected)))return null;
    return (choice===null?c.length===1&&v.selected.choice==='only':v.selected.choice===choice)?v:null;
  }
  function projection(v,zoneName,checked){
    if(!keys(v,'end,ready,reason,start,timezone')||v.timezone!==zoneName||typeof v.ready!=='boolean')return null;
    const start=wall(v.start,zoneName,checked.start_date,checked.start_clock,checked.start_choice),end=wall(v.end,zoneName,checked.end_date,checked.end_clock,checked.end_choice);if(!start||!end)return null;
    const both=start.selected!==null&&end.selected!==null,elapsed=both?Date.parse(end.selected.utc)-Date.parse(start.selected.utc):null,ready=both&&elapsed>0&&elapsed<=DURATION;
    const reason=both&&!ready?'End must be after start, with a duration of at most seven days.':null;
    return v.ready===ready&&v.reason===reason?{start,end,ready,reason}:null;
  }
  function create({document:doc,root,check,submit,nonce,notice=()=>{},onState=()=>{},current,setTimer=setTimeout,clearTimer=clearTimeout}){
    let active=null,timer=null;
    const node=(tag,cls,content)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(content!==undefined)e.textContent=content;return e;};
    const button=(label,cls,fn)=>{const e=node('button',cls,label);e.type='button';e.onclick=fn;return e;};
    const field=(label,input)=>{const e=node('label','reminder-entry-field stacked-label');e.append(node('span','',label),input);return e;};
    function live(s){return !!s&&s===active&&root.isConnected&&!root.hidden&&!doc.hidden&&doc.visibilityState!=='hidden'&&!root.closest('[hidden],[aria-hidden="true"]')&&current(s)===true;}
    function stopTimer(){clearTimer(timer);timer=null;}
    function retire(message=''){
      const s=active;active=null;stopTimer();
      if(s){for(const input of [s.title,s.startDate,s.startClock,s.endDate,s.endClock])input.value='';s.checked=null;s.view=null;s.request=null;s.phase='retired';}
      root.replaceChildren();root.hidden=true;onState(false);if(message)notice(message);
    }
    function entries(s){return {summary:s.title.value,start_date:s.startDate.value,start_clock:s.startClock.value,end_date:s.endDate.value,end_clock:s.endClock.value};}
    function unchanged(s){const actual=entries(s);return !!s.checked&&Object.entries(actual).every(([k,v])=>s.checked[k]===v);}
    function reset(s){
      if(!live(s)){if(s===active)retire();return;}if(s.phase==='submitting')return;
      stopTimer();s.request=null;s.checked=null;s.view=null;s.phase='entry';s.entry.hidden=false;s.check.disabled=false;s.result.replaceChildren();
    }
    function message(s,value){s.result.replaceChildren(node('p','note',value));}
    function checkTimes(s,startChoice=null,endChoice=null){
      if(!live(s))return;
      const v=entries(s);if(!summary(v.summary)||!date(v.start_date)||!clock(v.start_clock)||!date(v.end_date)||!clock(v.end_clock)){reset(s);message(s,'Enter a nonblank literal event title, valid start and end dates, and local times.');return;}
      stopTimer();s.checked={...v,start_choice:startChoice,end_choice:endChoice};s.view=null;s.request=nonce();s.phase='checking';s.entry.hidden=false;s.check.disabled=true;
      message(s,'Checking both exact local times…');
      const {summary:_,...times}=s.checked;
      let sent=false;try{sent=nonceValue(s.request)&&check({request:s.request,scope:s.scope,generation:s.generation,...times})===true;}catch{}
      if(!sent){reset(s);message(s,'Time check is unavailable in this session. No event was submitted.');return;}
      const request=s.request;timer=setTimer(()=>{if(s===active&&s.phase==='checking'&&s.request===request){if(!live(s)){retire();return;}reset(s);message(s,'Could not confirm the local times. Check them again. Nothing was submitted.');}},8000);
    }
    function open(binding,prefill=null){
      if(prefill!==null&&(!validPrefill(prefill)||active))return false;
      retire();if(!binding||!bound(binding.scope)||!bound(binding.generation)||!zone(binding.zone)||!root.isConnected||doc.hidden||doc.visibilityState==='hidden')return false;
      const title=node('textarea'),startDate=node('input'),startClock=node('input'),endDate=node('input'),endClock=node('input');
      title.rows=2;title.maxLength=400;title.spellcheck=false;title.autocomplete='off';
      for(const x of [startDate,endDate]){x.type='date';x.min='0001-01-01';x.max='9999-12-31';x.autocomplete='off';}
      for(const x of [startClock,endClock]){x.type='time';x.step=60;x.autocomplete='off';}
      if(prefill!==null){title.value=prefill.title;startDate.value=prefill.due_date??'';endDate.value=prefill.due_date??'';}
      const entry=node('div','calendar-entry-fields'),result=node('div','reminder-entry-result'),s={scope:binding.scope,generation:binding.generation,zone:binding.zone,title,startDate,startClock,endDate,endClock,entry,result,phase:'entry',checked:null,request:null,view:null};
      result.setAttribute('aria-live','polite');active=s;root.hidden=false;
      const timeGroup=(name,d,t)=>{const group=node('fieldset','calendar-entry-time');group.append(node('legend','',name),field('Date',d),field('Local time',t));return group;};
      const controls=node('div','controls');s.check=button('Check times','primary',()=>checkTimes(s));controls.append(s.check,button('Cancel','text-button',()=>retire()));
      entry.append(field('Event title (up to 200 characters)',title),timeGroup('Start',startDate,startClock),timeGroup('End',endDate,endClock),controls);
      root.append(node('h3','','New Calendar event'),node('p','task-meta','Saved time zone: '+s.zone),node('p','note','Personal event on your primary Google Calendar. Choose exact local times. No attendees, invitations or notifications are added. Creation requires a separate exact review and approval.'));
      if(prefill!==null)root.append(node('p','note','Draft from the verified current checklist item. The title and optional date are editable; choose both actual local times. No duration or available slot was inferred. Creating this separate event will not change the checklist.'));
      root.append(entry,result);
      for(const input of [title,startDate,startClock,endDate,endClock]){input.addEventListener('input',()=>reset(s));input.addEventListener('change',()=>reset(s));}
      if(!live(s)){retire();return false;}onState(true);title.focus();return true;
    }
    function showChoice(s,view){
      s.phase='choice';s.view=view;
      s.result.replaceChildren(node('p','note',`Choose the exact occurrence of each repeated local time in ${s.zone}. No offset is assumed.`));
      for(const [key,wall] of [['start',view.start],['end',view.end]]){
        if(wall.status!=='ambiguous')continue;
        const group=node('div','reminder-entry-choices');group.append(node('h4','',key==='start'?'Start occurs twice':'End occurs twice'));
        for(const option of wall.choices)group.append(button(`${option.choice==='first'?'First':'Second'} ${key} · UTC${option.instant.slice(19)} · ${option.utc.slice(11,16)} UTC`,'',()=>{
          if(!live(s)||s.phase!=='choice'||s.view!==view||!unchanged(s))return;
          checkTimes(s,key==='start'?option.choice:s.checked.start_choice,key==='end'?option.choice:s.checked.end_choice);
        }));
        s.result.append(group);
      }
    }
    function preview(s,view){
      s.phase='review';s.view=view;s.entry.hidden=true;s.check.disabled=true;
      const controls=node('div','controls'),request=button('Request exact review','primary',()=>requestReview(s,view));
      controls.append(request,button('Edit','',()=>{if(live(s)&&s.phase==='review'&&s.view===view){reset(s);s.title.focus();}}),button('Cancel','text-button',()=>{if(live(s)&&s.phase==='review'&&s.view===view)retire();}));
      const selected=(label,value)=>node('p','calendar-entry-exact-time',`${label}: ${value.date} · ${value.time} · UTC${value.selected.instant.slice(19)}\nExact UTC: ${value.selected.utc}`);
      s.feedback=node('p','note','');s.feedback.setAttribute('role','status');
      s.result.replaceChildren(node('h4','','Exact event for review'),node('p','task-meta','Literal title'),node('p','reminder-entry-text',s.checked.summary),selected('Start',view.start),selected('End',view.end),node('p','note','Request exact review submits this as your real local chat turn. You must still approve the exact event before anything is created in Google Calendar.'),controls,s.feedback);request.focus();
    }
    function requestReview(s,expected){
      if(s.view!==expected)return;
      if(!live(s)||s.phase!=='review'||!unchanged(s)||!expected.ready){if(live(s))reset(s);return;}
      const command=PREFIX+JSON.stringify({summary:s.checked.summary,start:expected.start.selected.instant,end:expected.end.selected.instant,timezone:s.zone});
      if(command.length>1800){s.feedback.textContent='The exact event request is too long. Shorten the title.';return;}
      s.phase='submitting';let submitted;try{submitted=submit(command)===true;}catch{return retire('Exact review submission could not be confirmed. Check the conversation before trying again.');}
      if(!submitted){s.phase='review';s.feedback.textContent='The request was not submitted. Keep any unsent chat draft intact; submit the exact review only when the composer is empty and your session is ready.';return;}retire();
    }
    function receive(frame){
      const s=active;if(!s||s.phase!=='checking')return;if(!live(s)){retire();return;}
      if(!frame||frame.type!=='studio-calendar-entry-check'||frame.scope!==s.scope||frame.generation!==s.generation||frame.request!==s.request)return;
      stopTimer();s.request=null;s.check.disabled=false;
      if(!unchanged(s)){reset(s);return;}
      const view=keys(frame,'generation,request,scope,type,view')?projection(frame.view,s.zone,s.checked):null;
      if(!view){reset(s);message(s,'The exact local times could not be confirmed. Check the saved time zone and dates. Nothing was submitted.');return;}
      if(view.start.status==='nonexistent'||view.end.status==='nonexistent'){
        const missing=[view.start.status==='nonexistent'?'Start':null,view.end.status==='nonexistent'?'End':null].filter(Boolean).join(' and ');reset(s);message(s,`${missing} local time does not exist in ${s.zone} because the clocks change. Choose another time.`);return;
      }
      if(view.start.status==='ambiguous'||view.end.status==='ambiguous'){showChoice(s,view);return;}
      if(!view.ready){reset(s);message(s,view.reason);return;}
      preview(s,view);
    }
    return Object.freeze({open,receive,retire,sync(){if(active&&!live(active))retire();},active(){return !!active;}});
  }
  window.VanceCalendarEntryPanel=Object.freeze({create,validPrefill});
})();
