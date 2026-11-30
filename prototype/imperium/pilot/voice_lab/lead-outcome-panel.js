/* Exact saved lead follow-up local stage review, no mail authority. */
(() => {
  'use strict';
  const VERSION='studio-lead-verified-stage-v1';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&/^[a-f0-9]+$/.test(v);
  const stamp=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(v)&&Number.isFinite(Date.parse(v));
  function create({document:doc,send,current,nonce,notice,recorded,setTimer=setTimeout,clearTimer=clearTimeout}){
    let active=null,timer=null;
    function node(tag,cl,value){const el=doc.createElement(tag);if(cl)el.className=cl;if(value!==undefined)el.textContent=value;return el;}
    function button(label,cl,action){const b=node('button',cl,label);b.type='button';b.onclick=action;return b;}
    function live(s){return !!s&&active===s&&doc.hidden!==true&&s.panel.isConnected&&!s.panel.closest('[hidden],[aria-hidden="true"]')&&current(s)===true;}
    function retire(notify=true){const s=active;active=null;clearTimer(timer);timer=null;if(!s)return;s.proof=null;s.panel.replaceChildren();s.panel.remove();if(notify)send({operation:'retire'});}
    function fail(s,message){if(active!==s)return;const shown=live(s);retire();if(shown)notice(message);}
    function arm(s,phase,message,ms=8000){clearTimer(timer);timer=setTimer(()=>{if(s===active&&s.phase===phase)fail(s,message);},ms);}
    function request(s,operation,fields){if(!live(s))return false;const id=nonce();if(!hex(id,24))return false;s.request=id;return send({operation,request:id,scope:s.scope,generation:s.generation,...fields})===true;}
    function open(row,item,queue,b){
      if(active?.phase==='confirming')return false;
      retire();
      const linked=item?.linked_action;
      if(!b||item.saved_stage!=='followup_proposed'||item.saved_qualification!=='qualified'||linked?.kind!=='followup'||linked.state!=='verified'||linked.phase!=='issuing'||linked.current_workflow_revision!==true)return false;
      const panel=node('section','lead-intake-form lead-outcome-form');panel.setAttribute('aria-label','Record verified follow-up');row.append(panel);
      const s={panel,item,queue,scope:b.scope,generation:b.generation,phase:'opening',request:null,proof:null};active=s;
      panel.append(node('p','note','Checking the exact saved Gmail receipt…'),button('Cancel','text-button',()=>retire()));
      if(!request(s,'preview',{workflow_id:item.workflow_id,lead_label:item.lead_label,updated_at:item.updated_at,task_label:linked.task_label})){retire();return false;}
      arm(s,'opening','The saved receipt could not be confirmed. No stage changed.');return true;
    }
    function proof(v,s){
      return keys(v,'digest,expires_at,generation,lead_label,new_stage,old_stage,receipt,recipient,recipient_delivery,scope,subject,task_label,updated_at,verified_at,version,workflow_id')&&v.version===VERSION&&v.scope===s.scope&&v.generation===s.generation&&v.workflow_id===s.item.workflow_id&&v.lead_label===s.item.lead_label&&v.task_label===s.item.linked_action.task_label&&v.updated_at===s.item.updated_at&&v.old_stage==='followup_proposed'&&v.new_stage==='followup_verified'&&v.receipt==='verified-in-sent-mailbox'&&v.recipient_delivery==='unknown'&&hex(v.digest,64)&&Number.isFinite(v.expires_at)&&stamp(v.verified_at)&&typeof v.recipient==='string'&&v.recipient.length<=254&&v.recipient.includes('@')&&!/[\r\n]/.test(v.recipient)&&typeof v.subject==='string'&&v.subject.length<=200&&v.subject.trim().length>0&&!/[\u0000-\u001f]/.test(v.subject);
    }
    function review(s,v){
      s.phase='review';s.proof=v;s.previewRequest=s.request;
      const save=button('Record verified follow-up','primary',()=>{
        if(!live(s)||s.phase!=='review')return;
        s.phase='confirming';s.panel.replaceChildren(node('p','note','Recording the exact local stage…'));
        if(!request(s,'confirm',{preview_request:s.previewRequest,digest:s.proof.digest})){fail(s,'The change was not requested. Inspect the journal again.');return;}
        arm(s,'confirming','The result was not confirmed. Inspect the saved journal before trying again.');
      });
      const actions=node('div','controls');actions.append(save,button('Keep current stage','text-button',()=>retire()));
      s.panel.replaceChildren(node('h4','','Verified sent-mailbox receipt'),node('p','task-meta',`${v.workflow_id} · Lead ${v.lead_label} · Task ${v.task_label}`),node('p','task-meta',`Verified in Gmail at ${v.verified_at} (UTC)`),node('p','note','Recipient: '+v.recipient),node('p','note','Subject: '+v.subject),node('p','note','Change the local lead stage from Follow-up proposed to Follow-up verified. Gmail recorded the sent message; delivery to the recipient is unknown. This does not send another message, contact a provider, or change the original receipt.'),actions);
      arm(s,'review','The receipt review expired. No stage was changed.',120000);
    }
    function receive(v){
      const s=active;if(!live(s)||!v||v.scope!==s.scope||v.generation!==s.generation||v.request!==s.request)return;
      if(v.type==='studio-lead-outcome-preview'&&s.phase==='opening'){
        if(!keys(v,'generation,request,scope,type,view')||!proof(v.view,s)){fail(s,'This exact linked sent-mailbox receipt is unavailable or changed. No stage changed.');return;}
        review(s,v.view);
      }else if(v.type==='studio-lead-outcome-retired'&&s.phase!=='confirming'){
        if(keys(v,'generation,request,scope,type'))fail(s,'The saved review changed or expired. Inspect the journal again.');
      }else if(v.type==='studio-lead-outcome-result'&&s.phase==='confirming'){
        if(!keys(v,'generation,request,scope,status,type')||!['recorded','changed','uncertain','unavailable'].includes(v.status)){fail(s,'Outcome not confirmed. Inspect the saved journal.');return;}
        retire(false);
        if(v.status==='recorded'){recorded();return;}
        notice(v.status==='uncertain'?'Outcome not confirmed. Inspect the saved journal before retrying.':'Saved receipt changed or unavailable. No stage update was confirmed.');
      }
    }
    return{open,receive,retire,sync(){if(active&&!live(active))retire();},busy(){return active?.phase==='confirming';}};
  }
  window.VanceLeadOutcome=Object.freeze({create});
})();
