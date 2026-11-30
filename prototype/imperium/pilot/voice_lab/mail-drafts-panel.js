/* Owner-local plaintext Email drafts, never a Gmail provider draft or send authority. */
(()=>{
  'use strict';
  const PREFIX='Review saved local email draft from exact form ';
  const keys=(v,k)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===k;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const scopes=(a,b)=>!!a&&!!b&&a.scope===b.scope&&a.generation===b.generation;
  const states=new Set(['draft','review-pending','sent','uncertain']);
  const labels={'draft':'Local draft','review-pending':'Review pending','sent':'Sent · verified','uncertain':'Outcome uncertain'};
  const text=(v,n)=>typeof v==='string'&&v.length>0&&v.length<=n&&!!v.trim();
  function payload(v){return keys(v,'body,subject,to')&&text(v.to,254)&&text(v.subject,200)&&text(v.body,1000)&&!/[\r\n\u0000-\u001f]/.test(v.to+v.subject)?{to:v.to,subject:v.subject,body:v.body}:null;}
  function item(v){if(!keys(v,'created_at,digest,id,payload,review_action_id,revision,status,updated_at')||!hex(v.id,32)||!hex(v.digest,64)||!Number.isSafeInteger(v.revision)||v.revision<=0||!states.has(v.status)||!(v.review_action_id===null||hex(v.review_action_id,32))||typeof v.created_at!=='string'||typeof v.updated_at!=='string'||!Number.isFinite(Date.parse(v.created_at))||!Number.isFinite(Date.parse(v.updated_at))||!payload(v.payload))return null;return {...v,payload:payload(v.payload)};}
  function projection(v){if(!keys(v,'drafts,gmail_review_available')||typeof v.gmail_review_available!=='boolean'||!Array.isArray(v.drafts)||v.drafts.length>50||v.drafts.some(x=>!item(x))||new Set(v.drafts.map(x=>x.id)).size!==v.drafts.length)return null;return {drafts:v.drafts.map(item),gmail_review_available:v.gmail_review_available};}
  function command(row){return PREFIX+JSON.stringify({draft_id:row.id,draft_digest:row.digest});}
  function ownerLabel(v){return typeof v==='string'&&v.startsWith(PREFIX)?'Review the selected saved local email draft.':null;}
  function create({document:doc,root,binding,request,submit,nonce,onState=()=>{},onSaved=()=>{}}){
    let active=null,pending=null,timer=null;
    const node=(tag,cls,value)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(value!==undefined)e.textContent=value;return e;};
    const button=(label,cls,fn)=>{const b=node('button',cls,label);b.type='button';b.onclick=fn;return b;};
    const clearTimer=()=>{if(timer!==null)clearTimeout(timer);timer=null;};
    function close(){clearTimer();active=null;pending=null;root.replaceChildren();root.hidden=true;onState(false);}
    const live=s=>!!s&&active===s&&scopes(s,binding())&&!doc.hidden&&root.isConnected&&!root.hidden&&!root.closest('[hidden],[aria-hidden="true"]');
    function send(type,fields={},saving=false){
      const b=binding();if(!b||pending||(!saving&&!live(active)))return false;
      const requestId=nonce();if(!hex(requestId,24))return false;
      const p={type,request:requestId,scope:b.scope,generation:b.generation,...fields,saving};
      const frame={...p};delete frame.saving;pending=p;
      if(!request(frame)){pending=null;return false;}
      clearTimer();timer=setTimeout(()=>{if(pending!==p)return;pending=null;if(p.saving){onSaved(false);return;}if(live(active)){active.notice='The saved draft request was not confirmed. Refresh before retrying.';render(active);}},8000);
      return true;
    }
    function open(){const b=binding();if(!b)return false;close();active={...b,view:null,selected:null,editing:null,notice:'Reading local drafts…'};root.hidden=false;onState(true);if(!send('studio-mail-drafts-browse')){active.notice='Local drafts are unavailable in this session.';render(active);}return true;}
    function refresh(s){if(!live(s)||pending)return false;s.selected=null;s.editing=null;s.notice='Reading local drafts…';render(s);return send('studio-mail-drafts-browse');}
    function save(action,digest){return hex(action,32)&&hex(digest,64)&&send('studio-mail-drafts-save',{action_id:action,digest},true);}
    function statusLine(s){const n=node('p','note',s.notice||'');n.setAttribute('role','status');return n;}
    function render(s){
      if(!live(s)){close();return;}
      root.replaceChildren(node('h3','','Email drafts'),node('p','note','Local plaintext only on this device. Nothing is saved to Gmail, sent or queued. Deleting a local copy does not erase separate action history.'),statusLine(s));
      const controls=node('div','controls');const refreshBtn=button('Refresh','secondary',()=>refresh(s));refreshBtn.disabled=!!pending;controls.append(refreshBtn,button('Close','text-button',close));root.append(controls);
      if(!s.view)return;
      if(!s.view.gmail_review_available)root.append(node('p','note','Gmail review unavailable. Your owner-authored draft stays local; no send can be requested.'));
      for(const row of s.view.drafts){
        const card=node('section','task-detail');card.dataset.draftId=row.id;
        card.append(node('h4','',row.payload.subject),node('p','task-meta','To: '+row.payload.to),node('p','task-meta',labels[row.status]+' · '+row.updated_at));
        const select=button(s.selected===row.id?'Close draft':'Open draft','secondary',()=>{if(live(s)&&!pending){s.selected=s.selected===row.id?null:row.id;s.editing=null;s.notice='';render(s);}});select.disabled=!!pending;card.append(select);
        if(s.selected===row.id){
          if(s.editing===row.id){
            const form=node('div','mail-draft-fields'),to=node('input'),subject=node('input'),body=node('textarea');to.type='email';to.maxLength=254;to.value=row.payload.to;subject.maxLength=200;subject.value=row.payload.subject;body.rows=4;body.maxLength=1000;body.value=row.payload.body;
            for(const [label,field] of [['Recipient',to],['Subject',subject],['Message',body]]){field.autocomplete='off';const l=node('label','reminder-entry-field stacked-label');l.append(node('span','',label),field);form.append(l);}
            const saveBtn=button('Save exact changes','primary',()=>{if(!live(s)||pending)return;const value=payload({to:to.value,subject:subject.value,body:body.value});if(!value){s.notice='Enter a literal recipient, subject and message.';render(s);return;}if(send('studio-mail-drafts-edit',{id:row.id,digest:row.digest,payload:value})){for(const e of form.querySelectorAll('input,textarea,button'))e.disabled=true;}else{s.notice='The change could not be requested. Refresh before retrying.';render(s);}});form.append(saveBtn,button('Cancel edit','text-button',()=>{s.editing=null;render(s);}));card.append(form);
          }else{
            const msg=node('div','source-body',row.payload.body);msg.tabIndex=0;card.append(msg);
            const actions=node('div','controls');if(row.status==='draft'){
              const edit=button('Edit draft','secondary',()=>{if(live(s)&&!pending){s.editing=row.id;render(s);}});const review=button('Request exact Gmail review','primary',()=>{if(!live(s)||pending||!s.view.gmail_review_available)return;if(submit(command(row))===true){close();}else{s.notice='No review requested. Finish the current action and keep the composer empty.';render(s);}});review.disabled=!!pending||!s.view.gmail_review_available;edit.disabled=!!pending;actions.append(edit,review);
            }else if(row.status==='review-pending')card.append(node('p','note','An exact review exists. Cancel or settle it before changing the draft.'));
            else card.append(node('p','note','This draft has a send outcome. The same copy cannot submit another email. Check saved Activity.'));
            if(row.status!=='review-pending'){
              const remove=button('Delete local copy','text-button',()=>{if(!live(s)||pending)return;remove.disabled=true;const confirm=node('div','controls');confirm.append(node('p','note','Delete this local plaintext copy? Existing action history and any external message are unchanged.'),button('Confirm delete','primary',()=>{if(live(s)&&!pending&&send('studio-mail-drafts-delete',{id:row.id,digest:row.digest})){for(const e of confirm.querySelectorAll('button'))e.disabled=true;}}),button('Keep draft','text-button',()=>{confirm.remove();remove.disabled=false;}));card.append(confirm);});remove.disabled=!!pending;actions.append(remove);
            }
            card.append(actions);
          }
        }
        root.append(card);
      }
      if(!s.view.drafts.length)root.append(node('p','note','No saved local email drafts. A literal unsent email review can be saved for later.'));
    }
    function receive(frame){
      const p=pending,b=binding();if(!p||!b||frame.type!==p.type||frame.request!==p.request||frame.scope!==p.scope||frame.generation!==p.generation||!scopes(p,b))return;
      pending=null;clearTimer();
      if(p.saving){const row=item(frame.result);onSaved(!!row,row);if(row&&active){active.notice='Saved locally. The original unsent proposal was retired.';refresh(active);}return;}
      const s=active;if(!live(s)){close();return;}
      if(frame.type==='studio-mail-drafts-browse'){const view=projection(frame.result);s.view=view;s.notice=view?'':'Local drafts could not be verified.';render(s);return;}
      if(frame.type==='studio-mail-drafts-edit'&&item(frame.result)){const saved=item(frame.result);s.view={...s.view,drafts:s.view.drafts.map(r=>r.id===saved.id?saved:r)};s.editing=null;s.notice='Local draft changes saved.';render(s);return;}
      if(frame.type==='studio-mail-drafts-delete'&&keys(frame.result,'deleted,id')&&frame.result.deleted===true&&frame.result.id===p.id){s.view={...s.view,drafts:s.view.drafts.filter(r=>r.id!==p.id)};s.selected=null;s.notice='Local copy deleted. Separate action history is unchanged.';render(s);return;}
      s.notice='The local draft changed or is unavailable. Refresh before trying again.';s.editing=null;render(s);
    }
    return Object.freeze({open,close,save,receive,sync(){if(active&&!live(active))close();},active(){return !!active;}});
  }
  window.VanceMailDrafts=Object.freeze({create,ownerLabel,projection,item});
})();
