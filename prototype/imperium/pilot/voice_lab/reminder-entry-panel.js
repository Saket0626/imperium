/* Explicit owner-local reminder time check and actual text-turn request. */
(() => {
  'use strict';
  const DATE=/^\d{4}-\d{2}-\d{2}$/,CLOCK=/^(?:[01]\d|2[0-3]):[0-5]\d$/,ZONE=/^[A-Za-z0-9_+/-]{1,128}$/;
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const validDate=v=>typeof v==='string'&&v.length===10&&DATE.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
  const validClock=v=>typeof v==='string'&&v.length===5&&CLOCK.test(v);
  const validZone=v=>typeof v==='string'&&ZONE.test(v)&&!/[\r\n]/.test(v);
  const validText=v=>typeof v==='string'&&v.trim().length>0&&Array.from(v).length<=1200&&!/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(v);
  const nonceValue=v=>typeof v==='string'&&v.length===24&&/^[a-f0-9]{24}$/.test(v);
  const choiceEqual=(a,b)=>!!a&&!!b&&['choice','instant','utc','available'].every(k=>a[k]===b[k]);
  function candidate(v,date,clock){
    return keys(v,'available,choice,instant,utc')&&typeof v.available==='boolean'&&['only','first','second'].includes(v.choice)&&typeof v.instant==='string'&&v.instant.startsWith(date+'T'+clock+':00')&&/^[+-]\d{2}:\d{2}$/.test(v.instant.slice(19))&&v.instant.length===25&&typeof v.utc==='string'&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:00\+00:00$/.test(v.utc)&&Number.isFinite(Date.parse(v.utc))&&Date.parse(v.utc)===Date.parse(v.instant);
  }
  function projection(v,s){
    if(!keys(v,'choices,date,selected,status,time,timezone,version')||v.version!=='studio-reminder-time-v1'||v.timezone!==s.zone||v.date!==s.checkedDate||v.time!==s.checkedClock||!Array.isArray(v.choices)||v.choices.length>2||v.choices.some(x=>!candidate(x,v.date,v.time)))return null;
    const choices=v.choices;if(choices.length===1&&choices[0].choice!=='only'||choices.length===2&&(choices[0].choice!=='first'||choices[1].choice!=='second'||Date.parse(choices[0].utc)>=Date.parse(choices[1].utc)))return null;
    if(v.status==='nonexistent')return choices.length===0&&v.selected===null?v:null;
    if(v.status==='ambiguous')return choices.length===2&&v.selected===null&&s.checkedChoice===null?v:null;
    if(v.status==='outside-window')return choices.length>0&&v.selected===null&&!(s.checkedChoice===null&&choices.length===2)?v:null;
    if(v.status!=='ready'||!candidate(v.selected,v.date,v.time)||v.selected.available!==true||!choices.some(x=>choiceEqual(x,v.selected)))return null;
    return (s.checkedChoice===null?choices.length===1&&v.selected.choice==='only':v.selected.choice===s.checkedChoice)?v:null;
  }
  function create({document:doc,root,checkTime,submit,current,nonce,notice,onState=()=>{},setTimer=setTimeout,clearTimer=clearTimeout}){
    let active=null,timer=null;
    const node=(tag,cls,text)=>{const n=doc.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;};
    const button=(label,cls,fn)=>{const n=node('button',cls,label);n.type='button';n.onclick=fn;return n;};
    const label=(title,input)=>{const n=node('label','reminder-entry-field');n.append(node('span','',title),input);return n;};
    function live(s){return !!s&&s===active&&root.isConnected&&!root.hidden&&!doc.hidden&&doc.visibilityState!=='hidden'&&!root.closest('[hidden],[aria-hidden="true"]')&&current(s)===true;}
    function retire(){const s=active;active=null;clearTimer(timer);timer=null;if(s){for(const input of [s.date,s.clock,s.text])input.value='';s.selected=null;s.request=null;}root.replaceChildren();root.hidden=true;onState(false);}
    function resetPreview(s){if(s!==active)return;clearTimer(timer);timer=null;s.request=null;s.selected=null;s.phase='entry';s.result.replaceChildren();s.check.disabled=false;}
    function sendCheck(s,choice=null){
      if(!live(s))return;const date=s.date.value,clock=s.clock.value,literal=s.text.value;
      if(!validDate(date)||!validClock(clock)||!validText(literal)){resetPreview(s);s.result.append(node('p','note','Enter a valid date, 24-hour time and reminder text.'));return;}
      clearTimer(timer);s.checkedDate=date;s.checkedClock=clock;s.checkedChoice=choice;s.checkedText=literal;s.selected=null;s.phase='checking';s.request=nonce();s.check.disabled=true;s.result.replaceChildren(node('p','note','Checking the exact local time…'));
      if(!nonceValue(s.request)||checkTime({request:s.request,scope:s.scope,generation:s.generation,date,clock,choice})!==true){resetPreview(s);s.result.append(node('p','note','Time check is unavailable in the current session.'));return;}
      const request=s.request;timer=setTimer(()=>{if(s===active&&s.phase==='checking'&&s.request===request){if(!live(s)){retire();return;}resetPreview(s);s.result.append(node('p','note','Could not confirm the time. Check it again.'));}},8000);
    }
    function open(zone,binding,prefill=null){
      // The checklist handoff is an explicitly selected, editable *draft*, never
      // a review or schedule. It cannot replace another in-progress reminder.
      if(prefill!==null&&(active||!keys(prefill,'date,text')||!(prefill.date===null||validDate(prefill.date))||!validText(prefill.text)))return false;
      retire();if(!validZone(zone)||!binding||!Number.isSafeInteger(binding.scope)||binding.scope<0||!Number.isSafeInteger(binding.generation)||binding.generation<0)return false;
      const date=node('input'),clock=node('input'),text=node('textarea');date.type='date';clock.type='time';clock.step=60;text.maxLength=1200;text.rows=3;text.autocomplete='off';date.autocomplete=clock.autocomplete='off';
      if(prefill!==null){date.value=prefill.date??'';text.value=prefill.text;}
      const result=node('div','reminder-entry-result'),s={zone,scope:binding.scope,generation:binding.generation,date,clock,text,result,phase:'entry',request:null,selected:null};active=s;root.hidden=false;
      const actions=node('div','controls');s.check=button('Check time','primary',()=>sendCheck(s));actions.append(s.check,button('Cancel','text-button',()=>retire()));
      root.append(node('h3','','New local reminder'),node('p','task-meta','Saved time zone: '+zone),node('p','note','Choose a date and local time. The exact review below shows the time and offset. This is a local visual notice; quiet hours still apply. No text or call is scheduled.'));
      if(prefill!==null)root.append(node('p','note','Draft copied from the selected displayed checklist item. Choose the time and check or edit the date and text. This is a separate reminder; changing or completing the checklist item later will not change or cancel it. Nothing scheduled.'));
      root.append(label('Date',date),label('Local time',clock),label('Reminder text',text),actions,result);
      for(const input of [date,clock,text])input.addEventListener('input',()=>resetPreview(s));
      if(!live(s)){retire();return false;}onState(true);if(prefill!==null&&prefill.date!==null)clock.focus();else date.focus();return true;
    }
    function requestReview(s){
      if(!live(s)||s.phase!=='review'||!s.selected||s.date.value!==s.checkedDate||s.clock.value!==s.checkedClock||s.text.value!==s.checkedText){resetPreview(s);return;}
      const command=`Create local reminder at ${s.selected.instant} in ${s.zone} with exact text ${JSON.stringify(s.checkedText)}`;
      if(command.length>2000){s.result.append(node('p','note','This exact reminder request is too long. Shorten the reminder text and check again.'));return;}
      s.phase='submitting';
      if(submit(command)!==true){s.phase='review';s.result.append(node('p','note','The request was not submitted. Keep the chat message field empty and try again when ready.'));return;}
      retire();
    }
    function receive(frame){
      const s=active;if(!live(s)||s.phase!=='checking'||!frame||!keys(frame,'generation,request,scope,type,view')||frame.type!=='studio-reminder-time-check'||frame.scope!==s.scope||frame.generation!==s.generation||frame.request!==s.request)return;
      clearTimer(timer);timer=null;s.request=null;s.check.disabled=false;
      if(s.date.value!==s.checkedDate||s.clock.value!==s.checkedClock||s.text.value!==s.checkedText){resetPreview(s);return;}
      const view=projection(frame.view,s);s.result.replaceChildren();
      if(!view){resetPreview(s);s.result.append(node('p','note','The time could not be confirmed. Check your current saved time zone, date and time.'));return;}
      if(view.status==='nonexistent'){s.phase='entry';s.result.append(node('p','note',`That local time does not exist in ${s.zone} because the clocks change. Choose another time.`));return;}
      if(view.status==='outside-window'){s.phase='entry';s.result.append(node('p','note','Choose a future time within the next year.'));return;}
      if(view.status==='ambiguous'){
        s.phase='choice';s.result.append(node('p','note',`That local time occurs twice in ${s.zone}. Choose the exact occurrence; no time is assumed.`));
        const options=node('div','reminder-entry-choices');for(const option of view.choices){const b=button(`${option.choice==='first'?'First':'Second'} occurrence · UTC${option.instant.slice(19)} · ${option.utc.slice(11,16)} UTC`,'',()=>{if(live(s)&&s.phase==='choice')sendCheck(s,option.choice);});b.disabled=!option.available;options.append(b);}s.result.append(options);return;
      }
      s.phase='review';s.selected=view.selected;
      s.result.append(node('h4','','Exact time for review'),node('p','task-meta',`${view.date} · ${view.time} · ${view.timezone} · UTC${view.selected.instant.slice(19)}`),node('p','task-meta','Exact UTC: '+view.selected.utc),node('p','reminder-entry-text',s.checkedText),node('p','note','Request exact review submits this as your real local chat turn. You must still approve the exact reminder before it is scheduled.'),button('Request exact review','primary',()=>requestReview(s)));
    }
    return Object.freeze({open,receive,retire,sync(){if(active&&!live(active))retire();},active(){return !!active;}});
  }
  window.VanceReminderEntryPanel=Object.freeze({create});
})();
