/* Explicit owner-local reminder time check and actual text-turn request. */
(() => {
  'use strict';
  const DATE=/^\d{4}-\d{2}-\d{2}$/,CLOCK=/^(?:[01]\d|2[0-3]):[0-5]\d$/,ZONE=/^[A-Za-z0-9_+/-]{1,128}$/;
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const validDate=v=>typeof v==='string'&&v.length===10&&DATE.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
  const validClock=v=>typeof v==='string'&&v.length===5&&CLOCK.test(v);
  const validZone=v=>typeof v==='string'&&ZONE.test(v)&&!/[\r\n]/.test(v);
  const validText=v=>typeof v==='string'&&v.trim().length>0&&Array.from(v).length<=1200&&!/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(v);
  const CALENDAR_PREFIX='Create local reminder for selected Calendar event from exact form ',TASK_PREFIX='Create local reminder for selected Google task from exact form ',REPLACE_PREFIX='Replace scheduled local reminder from exact form ';
  function replacement(v){return keys(v,'action_id,clock,date,digest,due_at,text,timezone')&&typeof v.action_id==='string'&&/^[a-f0-9]{32}$/.test(v.action_id)&&typeof v.digest==='string'&&/^[a-f0-9]{64}$/.test(v.digest)&&Number.isFinite(v.due_at)&&v.due_at*1000>Date.now()&&validZone(v.timezone)&&validDate(v.date)&&validClock(v.clock)&&validText(v.text)?v:null;}
  const OFFSETS=[5,10,15,30,60,120,1440];
  function offsetWall(event,zone,minutes){
    try{const time=Date.parse(event.old_start)-minutes*60000;if(!Number.isFinite(time)||time%60000!==0)return null;const parts=new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(time)),f=Object.fromEntries(parts.map(x=>[x.type,x.value]));const date=f.year+'-'+f.month+'-'+f.day,clock=f.hour+':'+f.minute;return validDate(date)&&validClock(clock)?{date,clock,time}:null;}catch{return null;}
  }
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
    function retire(){const s=active;active=null;clearTimer(timer);timer=null;if(s){for(const input of [s.date,s.clock,s.text])input.value='';s.selected=null;s.request=null;s.selectedReplacement=null;s.selectedTask=null;}root.replaceChildren();root.hidden=true;onState(false);}
    function resetPreview(s){if(s!==active)return;clearTimer(timer);timer=null;s.request=null;s.selected=null;s.phase='entry';s.result.replaceChildren();s.check.disabled=false;}
    function sendCheck(s,choice=null){
      if(!live(s))return;const date=s.date.value,clock=s.clock.value,literal=s.text.value;
      if(!validDate(date)||!validClock(clock)||!validText(literal)){resetPreview(s);s.result.append(node('p','note','Enter a valid date, 24-hour time and reminder text.'));return;}
      clearTimer(timer);s.checkedDate=date;s.checkedClock=clock;s.checkedChoice=choice;s.checkedText=literal;s.selected=null;s.phase='checking';s.request=nonce();s.check.disabled=true;s.result.replaceChildren(node('p','note','Checking the exact local time…'));
      if(!nonceValue(s.request)||checkTime({request:s.request,scope:s.scope,generation:s.generation,date,clock,choice})!==true){resetPreview(s);s.result.append(node('p','note','Time check is unavailable in the current session.'));return;}
      const request=s.request;timer=setTimer(()=>{if(s===active&&s.phase==='checking'&&s.request===request){if(!live(s)){retire();return;}resetPreview(s);s.result.append(node('p','note','Could not confirm the time. Check it again.'));}},8000);
    }
    function open(zone,binding,prefill=null,selectedCalendar=null,selectedReplacement=null,selectedTask=null){
      // The checklist handoff is an explicitly selected, editable *draft*, never
      // a review or schedule. It cannot replace another in-progress reminder.
      if(selectedReplacement!==null&&(!replacement(selectedReplacement)||!prefill||selectedReplacement.timezone!==zone||selectedCalendar!==null))return false;
      if(selectedCalendar!==null&&(!prefill||!window.VanceCalendarEntryPanel?.rescheduleView(selectedCalendar.view)||!selectedCalendar.view.events.some(x=>JSON.stringify(x)===JSON.stringify(selectedCalendar.event))||selectedCalendar.view.timezone!==zone||Date.now()>=selectedCalendar.view.expires_at*1000))return false;
      if(selectedTask!==null&&(!prefill||selectedCalendar!==null||selectedReplacement!==null||!window.VanceCalendarEntryPanel?.taskReminderView(selectedTask.view)||!selectedTask.view.tasks.some(x=>JSON.stringify(x)===JSON.stringify(selectedTask.task))||selectedTask.view.timezone!==zone||Date.now()>=selectedTask.view.expires_at*1000))return false;
      if(prefill!==null&&(active||!keys(prefill,'date,text')||!(prefill.date===null||validDate(prefill.date))||!validText(prefill.text)))return false;
      retire();if(!validZone(zone)||!binding||!Number.isSafeInteger(binding.scope)||binding.scope<0||!Number.isSafeInteger(binding.generation)||binding.generation<0)return false;
      const date=node('input'),clock=node('input'),text=node('textarea');date.type='date';clock.type='time';clock.step=60;text.maxLength=1200;text.rows=3;text.autocomplete='off';date.autocomplete=clock.autocomplete='off';
      if(prefill!==null){date.value=prefill.date??'';text.value=prefill.text;}if(selectedReplacement)clock.value=selectedReplacement.clock;
      const result=node('div','reminder-entry-result'),s={zone,scope:binding.scope,generation:binding.generation,date,clock,text,result,phase:'entry',request:null,selected:null,selectedCalendar,selectedReplacement,selectedTask,offset:null,offsetTime:null,offsetButtons:[]};active=s;root.hidden=false;
      const actions=node('div','controls');s.check=button('Check time','primary',()=>sendCheck(s));actions.append(s.check,button('Cancel','text-button',()=>retire()));
      root.append(node('h3','',selectedReplacement?'Edit scheduled reminder':'New local reminder'),node('p','task-meta','Saved time zone: '+zone),node('p','note','Choose a date and local time. The exact review below shows the time and offset. This is a local visual notice; quiet hours still apply. No text or call is scheduled.'));
      if(selectedCalendar!==null){
        const event=selectedCalendar.event;root.append(node('p','note','Selected event: '+event.summary),node('p','task-meta','Verified start: '+event.old_start+' · end: '+event.old_end),node('p','note','Choose a time or an offset before this saved start, then independently review your local reminder. It will not change the Calendar event or follow future event changes.'));
        const shortcuts=node('div','controls');for(const minutes of OFFSETS){const expected=offsetWall(event,zone,minutes);if(!expected)continue;const b=button(minutes===1440?'1 day before':minutes>=60?(minutes/60)+'h before':minutes+' min before','secondary',()=>{if(!live(s)||Date.now()>=expected.time)return;s.date.value=expected.date;s.clock.value=expected.clock;s.offset=minutes;s.offsetTime=expected.time;for(const other of s.offsetButtons)other.setAttribute('aria-pressed',String(other===b));resetPreview(s);s.result.append(node('p','task-meta',expected.date+' · '+expected.clock+' · '+zone+' · check exact time next.'));});b.setAttribute('aria-pressed','false');b.disabled=Date.now()>=expected.time;if(b.disabled)b.title='That offset is already past';s.offsetButtons.push(b);shortcuts.append(b);}root.append(shortcuts);
      }else if(selectedTask)root.append(node('p','note','Selected Google task: '+selectedTask.task.title),node('p','task-meta',selectedTask.task.due_date?'Due date '+selectedTask.task.due_date+' (date only)':'No saved task due date'),node('p','note','Choose and check the exact future date and clock yourself. The suggested title/date are editable; no due time is inferred. This local notice does not update Google Tasks or follow later changes.'));else if(selectedReplacement)root.append(node('p','note','Current reminder: '+selectedReplacement.text+' · '+selectedReplacement.date+' '+selectedReplacement.clock+' '+zone+'. The old reminder stays scheduled until you separately approve the exact replacement.'));else if(prefill!==null)root.append(node('p','note','Draft copied from the selected displayed checklist item. Choose the time and check or edit the date and text. This is a separate reminder; changing or completing the checklist item later will not change or cancel it. Nothing scheduled.'));
      root.append(label('Date',date),label('Local time',clock),label('Reminder text',text),actions,result);
      for(const input of [date,clock,text])input.addEventListener('input',()=>{if(input!==text){s.offset=null;s.offsetTime=null;for(const b of s.offsetButtons)b.setAttribute('aria-pressed','false');}resetPreview(s);});
      if(!live(s)){retire();return false;}onState(true);if(prefill!==null&&prefill.date!==null)clock.focus();else date.focus();return true;
    }
    function requestReview(s){
      if(!live(s)||s.phase!=='review'||!s.selected||s.date.value!==s.checkedDate||s.clock.value!==s.checkedClock||s.text.value!==s.checkedText){resetPreview(s);return;}
      let command=`Create local reminder at ${s.selected.instant} in ${s.zone} with exact text ${JSON.stringify(s.checkedText)}`;
      if(s.selectedCalendar){if(s.offset!==null&&Date.parse(s.selected.instant)!==s.offsetTime){s.result.append(node('p','note','That occurrence is not the selected offset. Choose the exact occurrence or edit the clock.'));return;}const v=s.selectedCalendar.view,e=s.selectedCalendar.event;command=CALENDAR_PREFIX+JSON.stringify({source_action_id:v.source_action_id,source_digest:v.source_digest,event_id:e.event_id,event_digest:e.event_digest,timezone:s.zone,at:s.selected.instant,text:s.checkedText,offset_minutes:s.offset});}
      if(s.selectedTask){const v=s.selectedTask.view,t=s.selectedTask.task;command=TASK_PREFIX+JSON.stringify({source_action_id:v.source_action_id,source_digest:v.source_digest,task_id:t.task_id,task_digest:t.task_digest,timezone:s.zone,at:s.selected.instant,text:s.checkedText});}
      if(s.selectedReplacement){const old=s.selectedReplacement;if(Date.parse(s.selected.instant)===old.due_at*1000&&s.checkedText===old.text){s.result.append(node('p','note','Change the reminder text or exact future time first.'));return;}command=REPLACE_PREFIX+JSON.stringify({source_action_id:old.action_id,source_digest:old.digest,at:s.selected.instant,timezone:s.zone,text:s.checkedText});}
      if(command.length>(s.selectedCalendar||s.selectedReplacement||s.selectedTask?1800:2000)){s.result.append(node('p','note','This exact reminder request is too long. Shorten the reminder text and check again.'));return;}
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
    return Object.freeze({open,openTask(zone,binding,selection){const t=selection?.task;if(!t||!validText(t.title)||!(t.due_date===null||validDate(t.due_date)))return false;return open(zone,binding,{date:t.due_date,text:t.title},null,null,selection);},openReplacement(zone,binding,selected){return replacement(selected)?open(zone,binding,{date:selected.date,text:selected.text},null,selected):false;},openCalendarEvent(zone,binding,selection){const e=selection?.event;if(!e||typeof e.summary!=='string'||typeof e.old_start!=='string')return false;return open(zone,binding,{date:e.old_start.slice(0,10),text:e.summary},selection);},receive,retire,retireCalendar(){if(active?.selectedCalendar||active?.selectedTask)retire();},sync(){if(active&&!live(active))retire();},active(){return !!active;}});
  }
  window.VanceReminderEntryPanel=Object.freeze({create,replacement,ownerLabel(text){if(typeof text==='string'&&text.startsWith(REPLACE_PREFIX))return 'Review a replacement for the exact scheduled local reminder.';if(typeof text!=='string'||!(text.startsWith(CALENDAR_PREFIX)||text.startsWith(TASK_PREFIX)))return null;const task=text.startsWith(TASK_PREFIX),prefix=task?TASK_PREFIX:CALENDAR_PREFIX;let f;try{f=JSON.parse(text.slice(prefix.length));}catch{return null;}if(!f||typeof f.at!=='string'||!validText(f.text))return null;return 'Review a local reminder for the selected '+(task?'Google task':'Calendar event')+' at '+f.at+': '+f.text;}});
})();
