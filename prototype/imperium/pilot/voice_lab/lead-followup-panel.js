/* Owner-entered follow-up draft and separate exact Gmail review handoff. */
(() => {
  'use strict';
  const VERSION='studio-lead-followup-draft-v1',EFFECT='local-draft-only';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const nonceValue=v=>typeof v==='string'&&/^[a-f0-9]{24}$/.test(v)&&v.length===24;
  const digestValue=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v)&&v.length===64;
  const masked=v=>typeof v==='string'&&/^…[a-f0-9]{6}$/.test(v)&&v.length===7;
  const recipient=v=>typeof v==='string'&&v.length<=254&&v===v.toLowerCase()&&/^[A-Za-z0-9.!#$%&'*+/=?^_{}|~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$/.test(v)&&!/[\r\n]/.test(v);
  const subject=v=>typeof v==='string'&&v.trim().length>0&&Array.from(v).length<=200&&!/[\u0000-\u001f]/.test(v);
  const body=v=>typeof v==='string'&&v.trim().length>0&&Array.from(v).length<=16000&&!/[\u0000-\u0008\u000b-\u001f]/.test(v);

  function create({document:doc,send,current,nonce,clipboard,propose,notice,setTimer=setTimeout,clearTimer=clearTimeout}){
    let active=null,timer=null;
    function node(tag,className,text){const item=doc.createElement(tag);if(className)item.className=className;if(text!==undefined)item.textContent=text;return item;}
    function button(label,className,fn){const b=node('button',className,label);b.type='button';b.onclick=fn;return b;}
    function live(s){return !!s&&s===active&&doc.hidden!==true&&doc.visibilityState!=='hidden'&&s.panel.isConnected&&!s.panel.closest('[hidden],[aria-hidden="true"]')&&current(s)===true;}
    function clear(notify=true){
      const old=active;active=null;clearTimer(timer);timer=null;
      if(!old)return;
      for(const input of old.inputs||[])input.value='';old.inputs=null;old.recipient=old.subject=old.body=null;
      old.panel.replaceChildren();old.panel.remove();
      if(notify)send({operation:'retire'});
    }
    function fail(s,message){if(s!==active)return;const show=live(s);clear();if(show)notice(message);}
    function arm(s,phase,message,ms=8000){clearTimer(timer);timer=setTimer(()=>{if(s!==active)return;if(!live(s)){clear();return;}if(s.phase===phase)fail(s,message);},ms);}
    function request(s,operation,extra={}){
      if(!live(s))return false;const request=nonce();if(!nonceValue(request))return false;s.request=request;
      return send({operation,request,scope:s.scope,generation:s.generation,...extra})===true;
    }
    function open(row,item,workflow,queue,binding){
      if(active?.phase==='writing')return false;
      clear();
      if(!item||item.followup_eligible!==true||item.linked_action!==null||!masked(item.lead_label)||!workflow||workflow.workflow_id!==item.workflow_id||!Number.isSafeInteger(workflow.revision)||workflow.revision<1||!binding||!Number.isSafeInteger(binding.scope)||binding.scope<0||!Number.isSafeInteger(binding.generation)||binding.generation<0)return false;
      const panel=node('section','lead-intake-form lead-followup-form');panel.setAttribute('aria-label','Prepare local follow-up draft');row.append(panel);
      const s={queue,panel,workflow_id:item.workflow_id,lead_label:item.lead_label,updated_at:item.updated_at,revision:workflow.revision,scope:binding.scope,generation:binding.generation,phase:'opening',request:null,recipient:null,subject:null,body:null};active=s;
      // Prior to a matched one-use host release this is review-only. The
      // ordinary explicit manual-copy fallback is enabled only after release.
      for(const event of ['copy','cut','dragstart'])panel.addEventListener(event,e=>{if(active===s&&s.phase!=='released')e.preventDefault();});
      panel.append(node('p','note','Opening the exact local follow-up recipient…'),button('Cancel','text-button',()=>clear()));
      if(!request(s,'inspect',{workflow_id:s.workflow_id,lead_label:s.lead_label,updated_at:s.updated_at})){clear();return false;}
      arm(s,'opening','The exact local recipient could not be confirmed. No draft was released.');return true;
    }
    function proof(v,s,phase){
      if(!keys(v,'body,digest,effect,expires_at,generation,lead_label,phase,recipient,revision,scope,subject,updated_at,version,workflow_id')||v.version!==VERSION||v.effect!==EFFECT||v.phase!==phase||v.scope!==s.scope||v.generation!==s.generation||v.workflow_id!==s.workflow_id||v.lead_label!==s.lead_label||v.updated_at!==s.updated_at||v.revision!==s.revision||!Number.isFinite(v.expires_at)||!digestValue(v.digest)||!recipient(v.recipient))return null;
      if(phase==='entry')return v.subject===null&&v.body===null?v:null;
      return v.recipient===s.recipient&&v.subject===s.subject&&v.body===s.body&&subject(v.subject)&&body(v.body)?v:null;
    }
    function field(label,control){const wrap=node('label','lead-intake-field');wrap.append(node('span','',label),control);return wrap;}
    function entry(s,v){
      s.phase='entry';s.inspectRequest=s.request;s.digest=v.digest;s.recipient=v.recipient;
      const input=node('input'),message=node('textarea');input.type='text';input.maxLength=200;input.autocomplete='off';input.spellcheck=false;message.maxLength=16000;message.rows=6;message.autocomplete='off';message.spellcheck=false;s.inputs=[input,message];
      const feedback=node('p','note');feedback.setAttribute('role','status');
      const cancel=button('Cancel','text-button',()=>clear()),review=button('Review draft','primary',()=>{
        if(!live(s)||s.phase!=='entry')return;
        if(!subject(input.value)||!body(message.value)){feedback.textContent='Enter a valid subject and message.';return;}
        s.subject=input.value;s.body=message.value;s.phase='reviewing';for(const control of s.inputs)control.value='';s.inputs=null;
        s.panel.replaceChildren(node('p','note','Checking the exact draft…'),cancel);
        if(!request(s,'review',{inspect_request:s.inspectRequest,digest:s.digest,subject:s.subject,body:s.body})){fail(s,'Draft review could not be requested.');return;}
        arm(s,'reviewing','The exact review could not be confirmed. No draft was released.');
      });const actions=node('div','controls');actions.append(review,cancel);
      s.panel.replaceChildren(node('h4','','Prepare follow-up draft'),node('p','task-meta',`${s.workflow_id} · Lead ${s.lead_label}`),node('p','task-meta','To: '+s.recipient),node('p','note','Write the exact message yourself. This is a literal local draft. You can copy it or prepare a separate exact Gmail review. No message will be sent or saved to a provider here.'),field('Subject',input),field('Message',message),feedback,actions);
      arm(s,'entry','Draft entry expired. No draft was released.',120000);input.focus();
    }
    function draftText(s){return `To: ${s.recipient}\nSubject: ${s.subject}\n\n${s.body}`;}
    function literal(s){const item=node('div','lead-followup-literal',draftText(s));item.setAttribute('aria-label','Exact local draft text');return item;}
    function review(s,v){
      s.phase='review';s.reviewRequest=s.request;s.digest=v.digest;
      const cancel=button('Cancel','text-button',()=>clear()),copy=button('Copy draft','primary',()=>{
        if(!live(s)||s.phase!=='review')return;s.phase='releasing';s.panel.replaceChildren(node('p','note','Checking the current draft before copying…'),cancel);
        if(!request(s,'release',{review_request:s.reviewRequest,digest:s.digest})){fail(s,'Draft release could not be requested. Nothing was copied by VANCE.');return;}
        arm(s,'releasing','Draft release could not be confirmed. Nothing was copied by VANCE.');
      });const actions=node('div','controls');actions.append(copy);
      if(typeof propose==='function')actions.append(button('Prepare Gmail review','secondary',()=>{
        if(!live(s)||s.phase!=='review')return;
        if(!propose({scope:s.scope,generation:s.generation,review_request:s.reviewRequest,digest:s.digest},()=>clear(false)))notice('The exact Gmail review could not be opened. Check current Gmail access and finish any existing review first.');
      }));
      actions.append(cancel);
      s.panel.replaceChildren(node('h4','','Review local follow-up draft'),node('p','task-meta',`${s.workflow_id} · Lead ${s.lead_label} · revision ${s.revision}`),literal(s),node('p','note','Copy includes the To and Subject lines and exact message body. Manual copying does not save or send a draft. Preparing a separate Gmail review requires current Gmail access and saves one proposed action for your exact approval. Your clipboard may retain copied text after this panel clears.'),actions);
      arm(s,'review','Draft review expired. Nothing was copied by VANCE.',120000);copy.focus();
    }
    function manual(s,message){
      if(!live(s))return;s.phase='released';
      s.panel.replaceChildren(node('h4','','Local draft ready'),node('p','note',message),literal(s),node('p','note','VANCE did not send or save this draft. The panel clears when context changes, but your clipboard may retain manually copied text.'),button('Close','text-button',()=>clear(false)));
      arm(s,'released','The temporary local draft expired.',120000);
    }
    async function released(s,result){
      if(!live(s)||s.phase!=='releasing')return;
      if(!keys(result,'body,effect,recipient,status,subject')||result.status!=='draft-ready'||result.effect!==EFFECT||result.recipient!==s.recipient||result.subject!==s.subject||result.body!==s.body){fail(s,'The draft changed or is no longer available. Nothing was copied by VANCE.');return;}
      clearTimer(timer);timer=null;
      // Host release is one-use. No retry or alternate send path, even if
      // the browser clipboard API is absent or denied.
      let write;try{write=clipboard();}catch{manual(s,'Clipboard access was blocked. Select the released text and copy it manually.');return;}
      if(typeof write!=='function'){manual(s,'Clipboard access is unavailable. Select the released text and copy it manually.');return;}
      s.phase='writing';s.panel.replaceChildren(node('p','note','Writing the released draft to the clipboard…'),button('Close','text-button',()=>clear(false)));
      try{
        await write(draftText(s));
        if(live(s)&&s.phase==='writing'){clear(false);notice('Copied local draft. Nothing was sent or saved in VANCE.');}
      }catch{
        if(live(s)&&s.phase==='writing')manual(s,'Clipboard access was blocked. Select the released text and copy it manually.');
      }
      // A write already invoked in a valid context may complete after a
      // context change. Never resurrect the panel or report a stale outcome.
    }
    function receive(v){
      const s=active;if(!live(s)||!v||v.scope!==s.scope||v.generation!==s.generation)return;
      if(v.type==='studio-lead-followup-retired'){
        if(keys(v,'generation,request,scope,type')&&[s.request,s.inspectRequest,s.reviewRequest].includes(v.request)&&!['writing','released'].includes(s.phase)){const show=live(s);clear(false);if(show)notice('The draft review changed or expired. Nothing was copied by VANCE.');}return;
      }
      if(v.request!==s.request||!nonceValue(v.request))return;
      if(v.type==='studio-lead-followup-inspect'&&s.phase==='opening'){
        const p=keys(v,'generation,request,scope,type,view')&&proof(v.view,s,'entry');if(!p){fail(s,'The selected recipient could not be confirmed.');return;}entry(s,p);
      }else if(v.type==='studio-lead-followup-review'&&s.phase==='reviewing'){
        const p=keys(v,'generation,request,scope,type,view')&&proof(v.view,s,'review');if(!p){fail(s,'The exact draft could not be confirmed. Nothing was copied by VANCE.');return;}review(s,p);
      }else if(v.type==='studio-lead-followup-result'&&s.phase==='releasing'){
        if(!keys(v,'generation,request,result,scope,type')){fail(s,'The draft release could not be confirmed. Nothing was copied by VANCE.');return;}return released(s,v.result);
      }
    }
    return Object.freeze({open,receive,retire:clear,sync(){if(active&&!live(active))clear();},busy(){return active?.phase==='releasing'||active?.phase==='writing';},active(){return !!active;}});
  }
  window.VanceLeadFollowupPanel=Object.freeze({create});
})();
