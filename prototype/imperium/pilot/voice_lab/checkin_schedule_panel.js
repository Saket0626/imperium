/* Read-only schedule planning; exact consent only with injected route admission. */
(()=>{
  'use strict';
  const version='studio-checkin-plan-v1',clock=v=>typeof v==='string'&&/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(v),zone=v=>typeof v==='string'&&/^[A-Za-z0-9_+/-]{1,64}$/.test(v),hex=(v,n)=>typeof v==='string'&&v.length===n&&/^[0-9a-f]+$/.test(v),instant=v=>typeof v==='string'&&v.length<=40&&Number.isFinite(Date.parse(v));
  const keys=(v,s)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const weekdays=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'];
  const reasons={'fixture-admitted':'An exact synthetic route admission is available in this fixture. No live carrier was checked.','no-studio-admission':'Preview only. No independently admitted SMS scheduling route is available in this Studio. Use your existing authenticated text or local account controls to opt in.','native-route':'The current schedule belongs to a native text route. Edit it through that authenticated thread; this plan cannot switch it to SMS.','unconfirmed-existing-route':'The current schedule’s route is unconfirmed. This plan cannot replace it.','link-offline':'The analog link is offline. This plan cannot enable check-ins here.'};
  const policy={'allowed':'Allowed by current contact rules','quiet-hours':'Blocked by quiet hours','channel-not-preferred':'Channel not preferred','temporary-restriction':'Paused by temporary restriction','invalid-policy':'Contact rule unavailable','urgent-exception':'Existing exception'};
  const bound=v=>keys(v,'context,generation,scope,zone')&&['personal','habitat'].includes(v.context)&&Number.isSafeInteger(v.scope)&&v.scope>=0&&Number.isSafeInteger(v.generation)&&v.generation>=0&&zone(v.zone);
  const same=(a,b)=>bound(a)&&bound(b)&&a.scope===b.scope&&a.generation===b.generation&&a.context===b.context&&a.zone===b.zone;
  const choiceOK=v=>v&&['daily','weekly'].includes(v.cadence)&&clock(v.time)&&zone(v.timezone)&&(v.cadence==='daily'?v.weekday===null:Number.isSafeInteger(v.weekday)&&v.weekday>=0&&v.weekday<=6);
  const sameChoice=(a,b)=>choiceOK(a)&&choiceOK(b)&&a.cadence===b.cadence&&a.time===b.time&&a.timezone===b.timezone&&a.weekday===b.weekday;
  const validPlan=v=>keys(v,'analog_link,cadence,context,eligible,owner_suffix,provider,reason,routine_at_slot,sample,slot_at,slot_local,time,timezone,version,weekday')&&v.version===version&&['personal','habitat'].includes(v.context)&&choiceOK(v)&&instant(v.slot_at)&&typeof v.slot_local==='string'&&v.slot_local.length<=48&&typeof v.owner_suffix==='string'&&/^\d{4}$/.test(v.owner_suffix)&&['twilio','bandwidth'].includes(v.provider)&&['online','offline','unknown'].includes(v.analog_link)&&typeof v.sample==='string'&&v.sample.length>0&&v.sample.length<=200&&keys(v.routine_at_slot,'allowed,reason')&&typeof v.routine_at_slot.allowed==='boolean'&&Object.hasOwn(policy,v.routine_at_slot.reason)&&typeof v.eligible==='boolean'&&Object.hasOwn(reasons,v.reason)&&v.eligible===(v.reason==='fixture-admitted');
  const samePlan=(a,b)=>validPlan(a)&&validPlan(b)&&JSON.stringify(a)===JSON.stringify(b);
  function mount(root,{binding,request,nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('')}={}){
    if(!root||typeof binding!=='function'||typeof request!=='function')throw Error('Invalid check-in plan host');
    const node=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id='studio-checkin-plan-'+id;if(text!==undefined)e.textContent=text;return e;},button=(id,text,fn)=>{const e=node('button',id,text);e.type='button';e.addEventListener('click',fn);return e;};
    const heading=node('h3','title','Plan a check-in schedule');root.setAttribute('aria-labelledby',heading.id);
    const intro=node('p','intro','Optional preview only until you separately choose an admitted route and confirm. Check-ins are not required for Company.');intro.className='note';
    const form=node('section','form');form.className='checkin-plan-form';
    const field=(tag,id,label)=>{const wrapper=node('label',id+'-label',label);wrapper.className='stacked-label';const e=node(tag,id);wrapper.htmlFor=e.id;wrapper.append(e);form.append(wrapper);return {wrapper,e};};
    const cadence=field('select','cadence','Frequency').e;for(const k of ['daily','weekly']){const o=node('option','',k==='daily'?'Daily':'Weekly');o.value=k;cadence.append(o);}
    const day=field('select','day','Day of week');for(let i=0;i<weekdays.length;i++){const o=node('option','',weekdays[i]);o.value=String(i);day.e.append(o);}
    const time=field('input','time','Local time').e;time.type='time';time.step='60';
    const timezone=field('input','timezone','Explicit time zone').e;timezone.maxLength=64;timezone.autocomplete='off';timezone.spellcheck=false;
    const preview=button('preview','Preview schedule',()=>send('preview'));form.append(preview);
    const review=node('section','review');review.className='checkin-plan-review';review.hidden=true;
    const planText=node('p','summary'),slot=node('p','slot'),route=node('p','route'),rule=node('p','rule');const sample=node('p','sample');sample.className='checkin-plan-sample';const notice=node('p','notice');notice.className='note';
    const consentRow=node('label','consent-label');consentRow.className='checkin-plan-consent';const consent=node('input','consent');consent.type='checkbox';consentRow.append(consent,node('span','','I choose this future schedule for the shown saved owner SMS route. Earlier undispatched check-ins may be cancelled; already-issued messages are separate. Existing contact rules, carrier access and budget still apply.'));
    const apply=button('apply','Save check-in consent',()=>send('confirm'));apply.className='primary';
    const cancel=button('cancel','Clear preview',()=>{invalidate(true);status.textContent='Preview cleared. No schedule was changed.';render();});review.append(planText,slot,route,rule,sample,notice,consentRow,apply,cancel);
    const status=node('p','status','');status.className='note';status.setAttribute('role','status');root.replaceChildren(heading,intro,form,review,status);
    const container=root.closest?.('details')||null;
    let currentBinding=null,pending=null,previewed=null,timer=null,reviewTimer=null,ended=false,receipt=null;
    function current(){if(ended||document.hidden||document.visibilityState!=='visible'||(container&&!container.open))return null;try{const b=binding();return bound(b)?{...b}:null;}catch{return null;}}
    function invalidate(notify=false){const old=previewed;if(reviewTimer!==null)clearTimeout(reviewTimer);reviewTimer=null;previewed=null;consent.checked=false;if(notify&&old?.token&&currentBinding){const id=nonce();if(hex(id,24)){try{request({type:'studio-checkin-schedule',operation:'cancel',request:id,scope:currentBinding.scope,generation:currentBinding.generation,token:old.token});}catch{}}}}
    function clear(){if(timer!==null)clearTimeout(timer);timer=null;pending=null;invalidate();cadence.value='daily';day.e.value='0';time.value='';timezone.value='';status.textContent='';}
    function sync(){const b=current();if(!same(b,currentBinding)){const priorReceipt=receipt;clear();if(b){timezone.value=b.zone;if(priorReceipt&&priorReceipt.scope===b.scope&&priorReceipt.context===b.context)status.textContent='Saved this check-in schedule. No message was sent now.';}if(!b||!priorReceipt||priorReceipt.scope!==b.scope||priorReceipt.context!==b.context)receipt=null;}currentBinding=b;render();return b;}
    function choice(){const c={cadence:cadence.value,time:time.value,timezone:timezone.value,weekday:cadence.value==='weekly'?Number(day.e.value):null};return choiceOK(c)?c:null;}
    function render(){const b=currentBinding,disabled=!b||!!pending,c=choice(),p=previewed?.plan;root.hidden=!b;day.wrapper.hidden=cadence.value!=='weekly';for(const e of [cadence,day.e,time,timezone])e.disabled=disabled;preview.disabled=disabled||!c;review.hidden=!b||!p;
      if(p){planText.textContent=`${p.cadence==='weekly'?`Weekly on ${weekdays[p.weekday]}`:'Daily'} at ${p.time} ${p.timezone}`;slot.textContent=`Next planned slot: ${p.slot_local}. Analog link: ${p.analog_link}.`;route.textContent=`Saved ${p.provider} SMS route · owner ending ${p.owner_suffix}.`;rule.textContent=`At that slot: ${policy[p.routine_at_slot.reason]}. Not a delivery promise.`;sample.textContent=`Current wording preview: ${p.sample}`;notice.textContent=reasons[p.reason];}
      else planText.textContent=slot.textContent=route.textContent=rule.textContent=sample.textContent=notice.textContent='';
      consentRow.hidden=!p?.eligible;consent.disabled=disabled||!p?.eligible;apply.hidden=!p?.eligible;apply.disabled=disabled||!p?.eligible||!consent.checked||!previewed?.token||!sameChoice(c,p);cancel.disabled=disabled||!p;
    }
    function edit(){invalidate(true);receipt=null;status.textContent='';render();}
    for(const e of [cadence,day.e,time,timezone])e.addEventListener('change',edit);consent.addEventListener('change',render);
    function send(operation){const b=sync(),c=choice();if(!b||pending||!c||operation==='confirm'&&(!previewed?.token||!consent.checked||!sameChoice(c,previewed.plan)))return;
      const id=nonce();if(!hex(id,24))return;const ticket=Object.freeze({binding:b,request:id,operation,choice:c,review:previewed});pending=ticket;status.textContent=operation==='preview'?'Checking local schedule and contact rules…':'Saving exact check-in consent…';render();
      const frame={type:'studio-checkin-schedule',request:id,scope:b.scope,generation:b.generation,operation,...(operation==='preview'?c:{token:previewed.token,confirmed:true})};
      let ok=false;try{ok=request(frame)===true;}catch{}if(!ok){pending=null;invalidate();status.textContent='Local plan unavailable.';render();return;}
      timer=setTimeout(()=>{if(pending!==ticket)return;pending=null;invalidate();status.textContent='Result unconfirmed. Refresh the saved schedule; no automatic retry.';render();},8000);
    }
    function receive(value){const b=sync(),t=pending;if(!b||!t||!same(b,t.binding)||value?.request!==t.request||value.scope!==b.scope||value.generation!==b.generation)return false;clearTimeout(timer);timer=null;pending=null;const r=value.result;
      if(t.operation==='preview'&&r?.status==='preview'&&validPlan(r.plan)&&r.plan.context===b.context&&sameChoice(t.choice,r.plan)&&(r.plan.eligible?hex(r.token,32)&&instant(r.expires_at):r.token===null&&r.expires_at===null)){
        invalidate();previewed={plan:r.plan,token:r.token};status.textContent='Preview ready. No schedule was changed.';if(r.token)reviewTimer=setTimeout(()=>{if(previewed?.token!==r.token)return;invalidate();status.textContent='Preview expired. Check again before saving.';render();},90000);render();return true;}
      if(t.operation==='confirm'&&r?.status==='saved'&&r.new_scope===b.scope+1&&samePlan(r.plan,t.review?.plan)){
        invalidate();receipt={scope:r.new_scope,context:b.context};status.textContent='Saved this check-in schedule. No message was sent now.';render();return 'saved';}
      invalidate();status.textContent='Schedule or route changed, expired or was unavailable. Preview again; no confirmed change.';render();return false;
    }
    function retire(){invalidate(true);receipt=null;clear();sync();}
    document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());container?.addEventListener('toggle',()=>container.open?sync():retire());window.addEventListener('pagehide',()=>{ended=true;retire();});
    sync();return Object.freeze({sync,receive,retire,end(){ended=true;retire();}});
  }
  window.VanceCheckinSchedule=Object.freeze({mount});
})();
