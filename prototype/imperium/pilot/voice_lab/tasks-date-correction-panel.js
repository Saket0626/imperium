/* An explicit Activity-only date correction. The host owns all authority,
 * exact provider preview, protected journal, execution and reconciliation. */
(()=>{
  'use strict';
  const PREFIX='studio-tasks-date-correction-',keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^0-9a-f]/.test(v);
  const index=v=>Number.isSafeInteger(v)&&v>=0;
  const date=v=>typeof v==='string'&&v.length===10&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(v)&&v.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
  function title(v){return typeof v==='string'&&!!v.trim()&&Array.from(v).length<=200&&!Array.from(v).some(c=>c!=='\u200c'&&c!=='\u200d'&&/\p{C}/u.test(c));}
  const bound=(a,b)=>!!a&&!!b&&hex(a.action_id,32)&&hex(a.digest,64)&&index(a.scope)&&index(a.generation)&&a.action_id===b.action_id&&a.digest===b.digest&&a.scope===b.scope&&a.generation===b.generation;
  const expiry=v=>typeof v==='number'&&Number.isFinite(v)&&v>0&&v<1e12;
  function reviewProjection(value,requested,now=Date.now()){
    if(!keys(value,'expires_at,new_due_date,previous_due_date,review_digest,title,token')||!hex(value.token,32)||!hex(value.review_digest,64)||!title(value.title)||!date(value.new_due_date)||value.new_due_date!==requested||!(value.previous_due_date===null||date(value.previous_due_date))||value.previous_due_date===value.new_due_date||!expiry(value.expires_at)||!Number.isFinite(now)||value.expires_at*1000<=now)return null;
    return {...value};
  }
  function resultProjection(frame,s){
    if(!frame||frame.type!==PREFIX+'result'||!bound(frame,s)||frame.request!==s.request||!(keys(frame,'action_id,digest,generation,request,scope,status,type')||keys(frame,'action_id,correction_id,digest,generation,request,scope,status,type'))||!['verified','observed','uncertain','unavailable','changed','failed'].includes(frame.status)||Object.hasOwn(frame,'correction_id')&&!hex(frame.correction_id,32)||s.mode==='reconcile'&&Object.hasOwn(frame,'correction_id')&&frame.correction_id!==s.action_id||s.mode==='correct'&&frame.status==='observed')return null;
    return {status:frame.status,...(Object.hasOwn(frame,'correction_id')?{correction_id:frame.correction_id}:{})};
  }
  function create({document:doc,root,request,binding,nonce,onState=()=>{},onResult=()=>{},now=()=>Date.now(),setTimer=(fn,ms)=>setTimeout(fn,ms),clearTimer=id=>clearTimeout(id)}){
    let active=null,timer=null;
    const node=(tag,cls,content)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(content!==undefined)e.textContent=content;return e;};
    const btn=(label,cls,fn)=>{const b=node('button',cls,label);b.type='button';b.onclick=fn;return b;};
    const base=(s,type,id)=>({type:PREFIX+type,request:id,scope:s.scope,generation:s.generation,action_id:s.action_id,digest:s.digest});
    const stop=()=>{if(timer!==null){clearTimer(timer);timer=null;}};
    const live=s=>s===active&&!!s&&!doc.hidden&&!root.hidden&&root.isConnected&&bound(s,binding());
    function send(value){try{return request(value)===true;}catch{return false;}}
    function retireOffer(s){
      if(!s||s.mode!=='correct'||!['previewing','review'].includes(s.phase))return;
      const id=nonce();if(!hex(id,24))return;
      send({...base(s,'cancel',id),token:s.review?.token??null,review_digest:s.review?.review_digest??null});
    }
    function clear({notify=true}={}){
      const s=active;active=null;stop();if(notify)retireOffer(s);
      if(s){if(s.date)s.date.value='';s.request=null;s.review=null;s.token=null;s.newDate=null;s.phase='retired';}
      root.replaceChildren();root.hidden=true;onState(false);
    }
    function status(s,copy){if(live(s))s.status.textContent=copy;}
    function deadline(s,delay,fn){stop();timer=setTimer(()=>{if(live(s))fn();else if(s===active)clear();},Math.max(1,delay));}
    function heading(s,description){
      s.status=node('p','note','');s.status.setAttribute('role','status');
      root.replaceChildren(node('h3','',s.mode==='correct'?'Correct the scheduled date':'Check the original date correction'),node('p','note',description),s.status);
    }
    function open(selection){
      clear();if(!selection||!bound(selection,binding())||!['correct','reconcile'].includes(selection.mode)||selection.mode==='reconcile'&&!hex(selection.token,32)||doc.hidden||!root.isConnected)return false;
      const s={action_id:selection.action_id,digest:selection.digest,scope:selection.scope,generation:selection.generation,mode:selection.mode,token:selection.mode==='reconcile'?selection.token:null,phase:'entry',request:null,review:null,newDate:null,date:null,status:null};
      active=s;root.hidden=false;onState(true);
      if(s.mode==='reconcile'){
        heading(s,'A read-only check of the exact original correction. It will not repeat the change, create a task, or update any field.');
        const controls=node('div','controls');controls.append(btn('Check original correction','primary',()=>reconcile(s)),btn('Close','text-button',()=>clear()));root.append(controls);return true;
      }
      heading(s,'Change only the scheduled day of this exact previously verified VANCE-created task. The current title and previous day will be read from Google for your review. No task changes until you separately approve.');
      s.date=node('input','');s.date.type='date';s.date.min='0001-01-01';s.date.max='9999-12-31';s.date.autocomplete='off';
      const label=node('label','stacked-label');label.append(node('span','','New scheduled date'),s.date);const controls=node('div','controls');
      s.preview=btn('Read exact task for review','primary',()=>preview(s));s.preview.disabled=true;controls.append(s.preview,btn('Cancel','text-button',()=>clear()));
      const update=()=>{if(live(s)&&s.phase==='entry'){s.preview.disabled=!date(s.date.value);s.status.textContent='';}};s.date.addEventListener('input',update);s.date.addEventListener('change',update);
      root.append(label,node('p','note','Date only (YYYY-MM-DD). No time, reminder, title, notes, completion, or list change.'),controls);s.date.focus();return true;
    }
    function preview(s){
      if(!live(s)||s.phase!=='entry'||!date(s.date.value))return;
      const id=nonce();if(!hex(id,24))return;s.request=id;s.newDate=s.date.value;s.phase='previewing';
      s.date.disabled=true;s.preview.disabled=true;status(s,'Checking the exact current task for review…');
      if(!send({...base(s,'preview',id),new_due_date:s.newDate})){s.phase='entry';s.request=null;s.date.disabled=false;s.preview.disabled=false;status(s,'The preview request was not submitted. No correction was requested.');return;}
      deadline(s,45000,()=>{retireOffer(s);s.phase='terminal';s.request=null;showMessage(s,'No exact preview was confirmed. No task correction was requested.');});
    }
    function showMessage(s,copy){
      if(!live(s))return;heading(s,s.mode==='correct'?'Recorded date-correction status':'Recorded read-only recheck status');status(s,copy);root.append(btn('Close','text-button',()=>clear()));
    }
    function showReview(s,review){
      s.phase='review';s.request=null;s.review=review;
      heading(s,'Review this exact current provider task and requested change. Approving authorizes only this date correction. No new task or other field change.');
      const detail=node('dl','action-payload');
      const field=(name,content)=>{const value=node('dd','',content);value.style.overflowWrap='anywhere';value.style.whiteSpace='pre-wrap';detail.append(node('dt','',name),value);};
      field('Task title',review.title);field('Previous scheduled date',review.previous_due_date??'No scheduled date');field('New scheduled date',review.new_due_date);
      field('Review expires',new Date(review.expires_at*1000).toLocaleString());
      const controls=node('div','controls');s.confirm=btn('Approve date correction','primary',()=>confirm(s,review));controls.append(s.confirm,btn('Cancel review','text-button',()=>clear()));root.append(detail,controls);
      deadline(s,review.expires_at*1000-now(),()=>{retireOffer(s);s.phase='terminal';s.review=null;s.confirm.disabled=true;status(s,'Review expired. Close this review and request a fresh one.');});
    }
    function confirm(s,review){
      if(!live(s)||s.phase!=='review'||s.review!==review)return;
      if(!reviewProjection(review,s.newDate,now())){retireOffer(s);stop();s.phase='terminal';s.review=null;s.confirm.disabled=true;status(s,'Review expired or unavailable. Close this review and request a fresh one.');return;}
      const id=nonce();if(!hex(id,24))return;
      const outgoing={...base(s,'confirm',id),token:review.token,review_digest:review.review_digest,new_due_date:review.new_due_date,confirmed:true};
      s.request=id;s.phase='dispatching';stop();s.confirm.disabled=true;
      heading(s,'Approval was requested for this exact date correction. Closing this view will not cancel any work that may be dispatched.');
      status(s,'Waiting for a verified outcome…');root.append(btn('Close view','text-button',()=>clear()));
      if(!send(outgoing)){s.phase='terminal';s.review=null;s.request=null;showMessage(s,'Submission could not be confirmed. Check Activity before requesting anything else.');return;}
      deadline(s,60000,()=>{s.phase='terminal';s.request=null;s.review=null;showMessage(s,'No final outcome arrived in this view. Check saved Activity; do not repeat the correction.');});
    }
    function reconcile(s){
      if(!live(s)||s.mode!=='reconcile'||s.phase!=='entry'||!hex(s.token,32))return;
      const id=nonce();if(!hex(id,24))return;const token=s.token;s.token=null;s.request=id;s.phase='dispatching';
      heading(s,'Checking the exact original task by a read-only request. No change is being retried.');status(s,'Checking saved correction…');root.append(btn('Close view','text-button',()=>clear()));
      if(!send({...base(s,'reconcile',id),token})){s.phase='terminal';s.request=null;showMessage(s,'Read-only check could not be submitted. Refresh saved Activity.');return;}
      deadline(s,60000,()=>{s.phase='terminal';s.request=null;showMessage(s,'Read-only check did not return a confirmed result. Refresh saved Activity; no correction was retried.');});
    }
    function receive(frame){
      const s=active;if(!s)return;if(!live(s)){clear();return;}
      if(!frame||!bound(frame,s)||frame.request!==s.request)return;
      if(s.phase==='previewing'&&frame.type===PREFIX+'preview-result'){
        if(!keys(frame,'action_id,digest,generation,request,review,scope,status,type')||!['review','unavailable','changed','failed'].includes(frame.status))return;
        if(frame.status==='review'){
          const review=reviewProjection(frame.review,s.newDate,now());if(!review){retireOffer(s);stop();s.phase='terminal';s.request=null;showMessage(s,'Exact review could not be confirmed. No correction was requested.');return;}
          stop();showReview(s,review);return;
        }
        if(frame.review!==null)return;stop();s.phase='terminal';s.request=null;showMessage(s,frame.status==='changed'?'The saved task has changed; no correction was requested.':'Exact provider preview unavailable. No correction was requested.');return;
      }
      if(s.phase!=='dispatching')return;
      const value=resultProjection(frame,s);if(!value)return;
      stop();s.phase='terminal';s.request=null;s.review=null;
      const copy={verified:s.mode==='reconcile'?'The original date correction was verified by the read-only check.':'The date correction was verified by independent readback.',observed:'The requested date was observed. This does not prove the original change caused it.',uncertain:'The outcome could not be verified. Do not repeat the correction. Check saved Activity for an available read-only recheck.',unavailable:'The exact outcome could not be established in this view. Check saved Activity before taking further action.',changed:'The task changed or the exact review was no longer current. Check saved Activity before taking further action.',failed:'The correction could not be verified. Check saved Activity before taking further action.'}[value.status];
      showMessage(s,copy);onResult({mode:s.mode,action_id:s.action_id,digest:s.digest,scope:s.scope,generation:s.generation,...value});
    }
    function sync(){if(active&&!live(active))clear();}
    return Object.freeze({open,receive,clear,sync,active:()=>!!active});
  }
  window.VanceTasksDateCorrection=Object.freeze({create,reviewProjection,resultProjection,date});
})();
