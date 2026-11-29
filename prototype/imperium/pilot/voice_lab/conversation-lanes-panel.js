/* Explicit named ordinary recall lanes; no work authority or deletion. */
(() => {
  'use strict';
  const VERSION='studio-conversation-lanes-v1',BASE='studio-conversation-lanes-',LANES=['general','work','personal'],names={general:'General',work:'Work',personal:'Personal'};
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v),whole=v=>Number.isSafeInteger(v)&&v>=0;
  const stamp=v=>typeof v==='string'&&v.length<=40&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?\+00:00$/.test(v)&&v.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,19)===v.slice(0,19);
  const preserved=v=>v.previous_dialogue_retained===true&&v.saved_facts_retained===true&&v.work_unchanged===true;
  function view(v,offline){
    if(!keys(v,'active_lane,admitted,lane_generation,lanes,offline_current_session_only,requires_reselect,version')||v.version!==VERSION||!LANES.includes(v.active_lane)||typeof v.admitted!=='boolean'||typeof v.requires_reselect!=='boolean'||!whole(v.lane_generation)||typeof offline!=='boolean'||v.offline_current_session_only!==offline||!Array.isArray(v.lanes)||v.lanes.length!==3)return null;
    for(let i=0;i<3;i++){const row=v.lanes[i];if(!keys(row,'generation,lane')||row.lane!==LANES[i]||!whole(row.generation))return null;}
    if(v.admitted){if(v.lane_generation<1||v.lanes.find(x=>x.lane===v.active_lane).generation!==v.lane_generation)return null;}
    else if(v.active_lane!=='general'||v.lane_generation!==0||v.requires_reselect||v.lanes.some(x=>x.generation!==0))return null;
    return v;
  }
  function review(v,s){
    if(!keys(v,'expires_in,from_generation,from_lane,generation,offline_current_session_only,previous_dialogue_retained,prior_serial_ordinary_studio_only,saved_facts_retained,scope,to_generation,to_lane,token,version,work_unchanged')||v.version!==VERSION||v.scope!==s.scope||v.generation!==s.generation||v.expires_in!==90||!hex(v.token,32)||!preserved(v)||v.prior_serial_ordinary_studio_only!==true||v.offline_current_session_only!==s.offline||!view(s.view,s.offline)||!LANES.includes(s.target))return null;
    const current=s.view,target=current.lanes.find(x=>x.lane===s.target);
    if(current.admitted&&!current.requires_reselect&&s.target===current.active_lane)return null;
    return v.from_lane===current.active_lane&&v.from_generation===current.lane_generation&&v.to_lane===s.target&&v.to_generation===(target.generation||1)?v:null;
  }
  function result(v,s){
    if(keys(v,'status')&&v.status==='unavailable')return 'unavailable';
    if(!keys(v,'previous_dialogue_retained,saved_facts_retained,status,switched_at,view,work_unchanged')||v.status!=='switched'||!preserved(v)||!stamp(v.switched_at)||!review(s.review,s))return null;
    const exact=view(v.view,s.offline);if(!exact||!exact.admitted||exact.requires_reselect||exact.active_lane!==s.target||exact.lane_generation!==s.review.to_generation)return null;
    return exact.lanes.every((row,i)=>row.generation===(row.lane===s.target?s.review.to_generation:s.view.lanes[i].generation))?'switched':null;
  }
  function create({document:doc,root,send,binding,nonce,onSwitched,setTimer=setTimeout,clearTimer=clearTimeout}){
    if(!root)return null;
    const node=(tag,id,cls,value)=>{const n=doc.createElement(tag);if(id)n.id=BASE+id;if(cls)n.className=cls;if(value!==undefined)n.textContent=value;return n;};
    const button=(id,label,cls,fn)=>{const n=node('button',id,cls,label);n.type='button';n.addEventListener('click',fn);return n;};
    const heading=node('h3','heading','','Conversation lanes'),intro=node('p','','note','Keep everyday conversation topics apart with General, Work and Personal. A lane is not a separate assistant, private Company session, or work authorization.');
    const open=button('open','Choose conversation lane','',()=>active?retire():start()),status=node('p','status','note',''),body=node('div','body','','');
    open.setAttribute('aria-expanded','false');open.setAttribute('aria-controls',body.id);status.setAttribute('role','status');status.setAttribute('aria-live','polite');root.setAttribute('aria-labelledby',heading.id);root.replaceChildren(heading,intro,open,status,body);root.hidden=true;body.hidden=true;
    let active=null,timer=null,sequence=0;
    function current(){if(doc.hidden||doc.visibilityState==='hidden')return null;const b=binding();return b&&whole(b.scope)&&whole(b.generation)&&typeof b.offline==='boolean'?b:null;}
    const live=(s,b=current())=>!!s&&active===s&&!!b&&s.scope===b.scope&&s.generation===b.generation&&s.offline===b.offline;
    function stop(){if(timer!==null)clearTimer(timer);timer=null;}
    function retire({message='',notify=true}={}){const old=active;active=null;sequence++;stop();body.replaceChildren();body.hidden=true;open.setAttribute('aria-expanded','false');status.textContent=message;if(old&&notify){const id=nonce();if(hex(id,24))try{send({type:BASE+'cancel',request:id,scope:old.scope,generation:old.generation});}catch{}}if(old){old.view=null;old.review=null;old.target=null;}}
    function sync(){const b=current();root.hidden=!b;open.disabled=!b;if(active&&!live(active,b))retire();}
    function deadline(s,ms){stop();timer=setTimer(()=>{if(active===s)retire({message:s.phase==='confirm'?'The lane switch could not be confirmed. Inspect the current lane before trying again.':'The lane request or review expired. Reopen when ready.'});},ms);}
    function request(s,operation,fields,phase){if(!live(s)){retire();return false;}const id=nonce();if(!hex(id,24)||id===s.request){retire();return false;}s.phase=phase;s.request=id;let sent=false;try{sent=send({type:BASE+operation,request:id,scope:s.scope,generation:s.generation,...fields})===true;}catch{}if(!sent){retire({message:phase==='confirm'?'The lane switch could not be confirmed. Inspect the current lane.':'Conversation lanes are unavailable in this session.'});return false;}deadline(s,8000);return true;}
    function closeButton(){return button('close','Close','text-button',()=>{retire();open.focus({preventScroll:true});});}
    function start(){const b=current();if(!b){retire();sync();return;}retire();const s={...b,phase:'read',request:null,view:null,target:null,review:null};active=s;body.hidden=false;open.setAttribute('aria-expanded','true');status.textContent='Checking the current conversation lane…';body.append(closeButton());request(s,'read',{},'read');}
    const recallCopy=offline=>offline?'Offline stays within this Studio session and current focus. Switching lanes does not recall earlier conversations across the switch.':'Returning to a lane may recall earlier fully presented, ordinary Studio dialogue in its current lane generation. Past work instructions, status replies, partial playback and prior-serial phone or text conversations are not added from another focus.';
    const retainedCopy='Saved dialogue remains available under Recent dialogue according to its existing privacy rules. Explicit saved facts are separate and still available. Existing work is not changed, cancelled or approved.';
    function render(s,v){
      s.phase='list';s.view=v;s.target=null;s.review=null;status.textContent=v.admitted?`Current lane: ${names[v.active_lane]}`:'Current conversation: General (named lanes not yet started)';
      const pane=node('section','list','reminder-entry-panel');pane.append(node('p','','note',recallCopy(v.offline_current_session_only)));
      if(!v.admitted)pane.append(node('p','','note','Your first named-lane selection starts a new recall boundary. Earlier unnamed dialogue is retained for inspection, not automatically imported into a lane.'));
      else if(v.requires_reselect)pane.append(node('p','','note','Your account authorization changed. Re-select a lane to start a new current boundary before named-lane recall resumes.'));
      for(const entry of v.lanes){const row=node('div','','controls'),selected=v.admitted&&v.active_lane===entry.lane&&!v.requires_reselect;const choose=button(entry.lane,selected?names[entry.lane]+' · Selected':`Review ${names[entry.lane]}`,selected?'primary':'',()=>pick(s,entry.lane));choose.disabled=selected;choose.setAttribute('aria-label',selected?names[entry.lane]+' selected':`Review switch to ${names[entry.lane]}`);row.append(choose);const note=node('p','','task-meta',entry.generation===0?'Not started':v.offline_current_session_only?'Named lane; Offline current focus only':`Recall generation ${entry.generation}`);pane.append(row,note);}
      pane.append(node('p','','note','Use Start a fresh conversation to start a new recall generation within the selected lane. It does not clear other named lanes or delete saved history.'),node('p','','note',retainedCopy));const actions=node('div','','controls');actions.append(button('refresh','Inspect again','',start),closeButton());pane.append(actions);body.replaceChildren(pane);
    }
    function pick(s,target){if(!live(s)||s.phase!=='list'||!LANES.includes(target)||(s.view.admitted&&!s.view.requires_reselect&&s.view.active_lane===target))return;s.target=target;status.textContent=`Checking switch to ${names[target]}…`;if(request(s,'preview',{lane:target},'preview'))body.replaceChildren(closeButton());}
    function renderReview(s,v){s.phase='review';s.review=v;const pane=node('section','review','reminder-entry-panel');pane.append(node('h4','','',`Review ${names[v.to_lane]} lane`),node('p','','task-meta',`${names[v.from_lane]} → ${names[v.to_lane]} · Recall generation ${v.to_generation}`),node('p','','note',recallCopy(v.offline_current_session_only)),node('p','','note','This starts a new conversation boundary. It does not inherit implicit dates, contacts, approvals or unfinished work references from the previous boundary.'),node('p','','note',retainedCopy),node('p','','note','After confirmation, the visible conversation clears without deleting it; any unsent composer draft remains. Use Start a fresh conversation to retire only this lane’s existing recall generation.'));
      if(s.view.lanes.find(x=>x.lane===v.to_lane).generation===0)pane.append(node('p','','note','This lane has not been started. Older unnamed conversation is not imported.'));
      if(s.view.requires_reselect)pane.append(node('p','','note','The new current account boundary does not import dialogue from an earlier authorization epoch.'));
      const controls=node('div','','controls');s.confirm=button('confirm',`Switch to ${names[v.to_lane]}`,'primary',()=>apply(s,v));s.cancel=button('cancel','Cancel','',()=>{retire();open.focus({preventScroll:true});});controls.append(s.confirm,s.cancel);pane.append(controls);body.replaceChildren(pane);status.textContent='Review the lane switch. Nothing has changed yet.';deadline(s,90000);s.confirm.focus();}
    function apply(s,v){if(!live(s)||s.phase!=='review'||s.review!==v||!review(v,s))return;s.confirm.disabled=true;s.cancel.textContent='Close review';status.textContent='Waiting for the saved switch. Closing does not undo an already committed change.';request(s,'confirm',{token:v.token,confirmed:true},'confirm');}
    function receive(frame){const s=active;if(!live(s)||!frame||frame.request!==s.request||frame.scope!==s.scope||frame.generation!==s.generation)return;
      if(s.phase==='read'&&frame.type===BASE+'read'&&keys(frame,'generation,request,scope,type,view')){const v=view(frame.view,s.offline);stop();if(!v){retire({message:'The current conversation lane could not be verified.'});return;}s.request=null;render(s,v);return;}
      if(s.phase==='preview'&&frame.type===BASE+'preview'&&keys(frame,'generation,request,review,scope,type')){const v=review(frame.review,s);if(!v){retire({message:'The exact lane switch is no longer available. Inspect the current lane.'});return;}renderReview(s,v);return;}
      if(s.phase==='confirm'&&frame.type===BASE+'result'&&keys(frame,'generation,request,result,scope,type')){const outcome=result(frame.result,s);if(!outcome)return;if(outcome==='unavailable'){retire({notify:false,message:'The lane switch was not confirmed. Inspect current settings when ready.'});return;}const v=frame.result.view,details={scope:s.scope,generation:s.generation,switched_at:frame.result.switched_at,view:v};const serial=sequence;let changed=false;try{changed=onSwitched(details)===true;}catch{}if(sequence!==serial||!live(s))return;retire({notify:false,message:changed?`${names[v.active_lane]} is now selected. Saved dialogue, facts and work remain unchanged.`:`The switch to ${names[v.active_lane]} was confirmed. Rejoin Studio to refresh the visible conversation. Saved dialogue, facts and work remain unchanged.`});}
    }
    root.closest('details')?.addEventListener('toggle',()=>{if(!root.closest('details').open)retire();});sync();return Object.freeze({clear:retire,sync,receive});
  }
  window.VanceConversationLanes=Object.freeze({create,view,review,result});
})();
