/* Owner-selected exact Google Tasks create request. No provider action here. */
(() => {
  'use strict';
  const PREFIX='Create Google task from exact form ',CALENDAR_PREFIX='Create Google task for selected Calendar event from exact form ';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const id=v=>typeof v==='string'&&v.length<=256&&!/[\r\n]/.test(v)&&/^[A-Za-z0-9_-]{1,254}={0,2}$/.test(v);
  const nonceValue=v=>typeof v==='string'&&v.length===24&&!/[^a-f0-9]/.test(v);
  const bound=v=>Number.isSafeInteger(v)&&v>=0;
  function title(v){
    if(typeof v!=='string'||!v.trim()||Array.from(v).length>200)return false;
    for(const character of v)if(character!=='\u200c'&&character!=='\u200d'&&/\p{C}/u.test(character))return false;
    return true;
  }
  function due(v){
    return typeof v==='string'&&v.length===10&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&v.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
  }
  function listProjection(view){
    if(!keys(view,'list_ids')||!Array.isArray(view.list_ids)||view.list_ids.length<1||view.list_ids.length>20||!Array.from(view.list_ids).every(id)||new Set(view.list_ids).size!==view.list_ids.length)return null;
    return [...view.list_ids];
  }
  function exactArgs(ids,list,content,date){
    if(!Array.isArray(ids)||!ids.includes(list)||!id(list)||!title(content)||(date!==''&&!due(date)))return null;
    return {tasklist_id:list,title:content,...(date!==''?{due_date:date}:{})};
  }
  function same(a,b){return !!a&&!!b&&a.tasklist_id===b.tasklist_id&&a.title===b.title&&a.due_date===b.due_date;}
  function suggestion(value,binding){
    if(!keys(value,'due_date,generation,scope,title')||!binding||!bound(value.scope)||!bound(value.generation)||value.scope!==binding.scope||value.generation!==binding.generation||!title(value.title)||(value.due_date!==null&&!due(value.due_date)))return null;
    return {title:value.title,due_date:value.due_date,scope:value.scope,generation:value.generation};
  }

  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  function calendarSource(v){
    if(!keys(v,'event_digest,event_id,expires_at,old_end,old_start,source_action_id,source_digest,summary')||!hex(v.source_action_id,32)||!hex(v.source_digest,64)||!hex(v.event_digest,64)||typeof v.event_id!=='string'||! /^[A-Za-z0-9_-]{1,1024}$/.test(v.event_id)||!title(v.summary)||typeof v.old_start!=='string'||typeof v.old_end!=='string'||!Number.isFinite(v.expires_at)||Date.now()>=v.expires_at*1000)return null;
    return {...v};
  }
  function ownerLabel(text){if(typeof text!=='string'||!text.startsWith(CALENDAR_PREFIX))return null;return 'Review a Google task for the selected Calendar event.';}
  function create({document:doc,root,requestLists,submit,nonce,notice=()=>{},onState=()=>{},current,setTimer=setTimeout,clearTimer=clearTimeout}){
    let active=null,timer=null;
    const node=(tag,cls,content)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(content!==undefined)e.textContent=content;return e;};
    const button=(label,cls,fn)=>{const e=node('button',cls,label);e.type='button';e.onclick=fn;return e;};
    const label=(text,field)=>{const e=node('label','reminder-entry-field stacked-label');e.append(node('span','',text),field);return e;};
    function live(s){return !!s&&s===active&&root.isConnected&&!root.hidden&&!doc.hidden&&doc.visibilityState!=='hidden'&&!root.closest('[hidden],[aria-hidden="true"]')&&current(s)===true;}
    function stopTimer(){clearTimer(timer);timer=null;}
    function retire(message=''){
      const s=active;active=null;stopTimer();
      if(s){s.request=null;s.ids=[];s.reviewed=null;s.suggested=null;s.calendar=null;if(s.list){s.list.value='';s.list.replaceChildren();}if(s.title)s.title.value='';if(s.date)s.date.value='';}
      root.replaceChildren();root.hidden=true;onState(false);if(message)notice(message);
    }
    function unavailable(s){
      if(!live(s)){retire();return;}stopTimer();s.request=null;s.phase='unavailable';s.status.textContent='No exact write-admitted task list could be confirmed in this session. Nothing was submitted.';
    }
    function open(binding,draft=null,calendar=null){
      retire();if(!binding||!bound(binding.scope)||!bound(binding.generation)||!root.isConnected||doc.hidden||doc.visibilityState==='hidden')return false;
      const source=calendar===null?null:calendarSource(calendar);if(calendar!==null&&!source)return false;
      const suggested=draft===null?null:suggestion(draft,binding);if(draft!==null&&!suggested)return false;
      const request=nonce();if(!nonceValue(request))return false;
      const status=node('p','note','Reading saved, separately write-admitted list IDs…'),s={scope:binding.scope,generation:binding.generation,phase:'loading',request,ids:[],reviewed:null,suggested,calendar:source,status,list:null,title:null,date:null};
      status.setAttribute('role','status');active=s;root.hidden=false;root.append(node('h3','','New Google task'),node('p','note','Choose an exact saved write-admitted list ID. This does not discover lists from Google. Title and optional date stay literal; creating a task requires a separate exact review and approval.'),status,button('Close','text-button',()=>retire()));
      if(!live(s)){retire();return false;}
      onState(true);
      let sent=false;try{sent=requestLists({scope:s.scope,generation:s.generation,request})===true;}catch{}
      if(!sent){unavailable(s);return true;}
      timer=setTimer(()=>{if(s===active&&s.phase==='loading'&&s.request===request)retire('Saved task lists could not be confirmed. Nothing was submitted.');},8000);
      return true;
    }
    function args(s){return exactArgs(s.ids,s.list.value,s.title.value,s.date.value);}
    function reset(s){
      if(!live(s)){retire();return;}if(s.phase==='submitting')return;
      s.phase='entry';s.reviewed=null;s.result.replaceChildren();s.entry.hidden=false;s.preview.disabled=false;
    }
    function showEntry(s,ids){
      s.phase='entry';s.ids=ids;
      const list=node('select'),name=node('textarea'),date=node('input'),choose=node('option','','Choose an exact list ID');
      choose.value='';choose.disabled=true;choose.selected=true;list.append(choose);list.value='';
      for(const listId of ids){const option=node('option','',listId);option.value=listId;list.append(option);}
      list.value='';name.rows=3;name.maxLength=400;name.autocomplete='off';name.spellcheck=false;date.type='date';date.min='0001-01-01';date.max='9999-12-31';date.autocomplete='off';
      if(s.suggested){name.value=s.suggested.title;date.value=s.suggested.due_date??'';s.suggested=null;}
      s.list=list;s.title=name;s.date=date;s.entry=node('div','tasks-create-entry-fields');s.result=node('div','reminder-entry-result');s.result.setAttribute('aria-live','polite');
      const controls=node('div','controls');s.preview=button('Preview exact task','primary',()=>preview(s));controls.append(s.preview,button('Cancel','text-button',()=>retire()));
      const detail=node('p','note','Due date is optional and date-only. No time, notes, parent task, reminder or notification is added.');
      s.entry.append(label('Exact task list ID',list),label('Task title (up to 200 characters)',name),label('Due date (optional)',date),detail,controls);
      root.replaceChildren(node('h3','',s.calendar?'New Google task for selected event':'New Google task'),node('p','task-meta',`${ids.length} separately write-admitted ${ids.length===1?'list ID':'list IDs'} · saved locally, not a live Google read`),s.entry,s.result);
      if(s.calendar)root.insertBefore(node('p','note','From verified Calendar event: '+s.calendar.summary+' · '+s.calendar.old_start+' to '+s.calendar.old_end+'. The title is editable; choose any optional due date yourself. Calendar is unchanged.'),s.entry);
      for(const field of [list,name,date])field.addEventListener('input',()=>reset(s));list.addEventListener('change',()=>reset(s));date.addEventListener('change',()=>reset(s));
      list.focus();
    }
    function preview(s){
      if(!live(s)||s.phase!=='entry')return;
      const value=args(s);if(!value){s.result.replaceChildren(node('p','note','Select a saved list ID, enter a nonblank literal title of up to 200 characters without control characters or line breaks, and choose a valid optional date.'));return;}
      s.reviewed=value;s.phase='review';s.preview.disabled=true;s.entry.hidden=true;
      const listText=node('p','reminder-entry-text',value.tasklist_id),titleText=node('p','reminder-entry-text',value.title);
      s.feedback=node('p','note','');s.feedback.setAttribute('role','status');
      const actions=node('div','controls'),request=button('Request exact review','primary',()=>requestReview(s,value));
      actions.append(request,button('Edit','',()=>{if(live(s)&&s.phase==='review'&&s.reviewed===value){reset(s);s.title.focus();}}),button('Cancel','text-button',()=>{if(live(s)&&s.phase==='review'&&s.reviewed===value)retire();}));
      s.result.replaceChildren(node('h4','','Exact task for review'),node('p','task-meta','Task list ID'),listText,node('p','task-meta','Literal title'),titleText,node('p','task-meta',value.due_date===undefined?'No due date':`Due date: ${value.due_date} (date only)`),node('p','note','Request exact review submits this as your real local chat turn. You must still approve the exact action before anything is created in Google Tasks.'),actions,s.feedback);
      request.focus();
    }
    function requestReview(s,expected){
      if(s.reviewed!==expected)return;
      if(!live(s)||s.phase!=='review'||!same(s.reviewed,args(s))){if(live(s))reset(s);return;}
      const command=s.calendar?CALENDAR_PREFIX+JSON.stringify({source_action_id:s.calendar.source_action_id,source_digest:s.calendar.source_digest,event_id:s.calendar.event_id,event_digest:s.calendar.event_digest,task:s.reviewed}):PREFIX+JSON.stringify(s.reviewed);s.phase='submitting';
      let submitted;try{submitted=submit(command)===true;}catch{return retire('Exact review submission could not be confirmed. Check the current conversation before trying again.');}
      if(!submitted){s.phase='review';s.feedback.textContent='The request was not submitted. Keep any unsent chat draft intact; submit the exact review only when the composer is empty and your session is ready.';return;}
      retire();
    }
    function receive(frame){
      const s=active;if(!s||s.phase!=='loading')return;if(!live(s)){retire();return;}
      if(!frame||frame.type!=='studio-tasks-create-lists'||frame.scope!==s.scope||frame.generation!==s.generation||frame.request!==s.request)return;
      stopTimer();s.request=null;
      const ids=keys(frame,'generation,request,scope,type,view')?listProjection(frame.view):null;
      if(!ids){unavailable(s);return;}showEntry(s,ids);
    }
    return Object.freeze({open,openCalendar(binding,source){return open(binding,{title:source.summary,due_date:null,scope:binding.scope,generation:binding.generation},source);},retireCalendar(){if(active?.calendar)retire();},receive,retire,sync(){if(active&&!live(active))retire();},active(){return !!active;}});
  }
  window.VanceTasksCreateEntryPanel=Object.freeze({create,suggestion,calendarSource,ownerLabel});
})();
