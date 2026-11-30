/* Exact private saved-fact erasure review, separate from normal memory controls. */
(()=>{'use strict';
 const version='studio-company-fact-forget-v1',hex=(v,n)=>typeof v==='string'&&v.length===n&&/^[a-f0-9]+$/.test(v),serial=v=>Number.isSafeInteger(v)&&v>=0;
 const keys=(v,s)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
 const valid=v=>keys(v,'context,generation,scope')&&['personal','habitat'].includes(v.context)&&serial(v.scope)&&serial(v.generation);
 const same=(a,b)=>valid(a)&&valid(b)&&a.context===b.context&&a.generation===b.generation&&a.scope===b.scope;
 const date=v=>typeof v==='string'&&v.length<=40&&Number.isFinite(Date.parse(v));
 const fact=v=>v&&typeof v.name==='string'&&v.name.length>=1&&v.name.length<=80&&typeof v.content==='string'&&v.content.length>=1&&v.content.length<=2000&&hex(v.private_forget_digest,64)&&date(v.updated_at);
 const nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
 function mount(root,{binding,request,onForgotten}){
   const node=(tag,id,content)=>{const e=document.createElement(tag);if(id)e.id='studio-private-forget-'+id;if(content!==undefined)e.textContent=content;return e;};
   const button=(id,label,fn)=>{const e=node('button',id,label);e.type='button';e.addEventListener('click',fn);return e;};
   const heading=node('h4','heading','Review exact private fact deletion');root.setAttribute('aria-labelledby',heading.id);
   const review=node('section','review');review.hidden=true;const label=node('p','context'),name=node('strong','name'),value=node('p','value'),saved=node('p','saved');saved.className='note';value.className='private-forget-value';
   const consequence=node('p','consequence','This removes the selected saved fact and clears the saved conversation message copies in this Company context. Other facts, local notes, routines, home drafts, approved work, audit records, backups and external copies are separate.');consequence.className='note';
   const consentRow=node('label','consent-label');consentRow.className='private-forget-consent';const consent=node('input','consent');consent.type='checkbox';consent.addEventListener('change',render);consentRow.append(consent,node('span','','I understand that this private context’s saved conversation copies will also be cleared.'));
   const apply=button('confirm','Forget fact and clear this conversation',()=>{const b=sync();if(!b||pending||!offer||!consent.checked)return;send('confirm',{token:offer.token,confirmed:true});});apply.className='outline-danger';
   review.append(label,name,value,saved,consequence,consentRow,apply);
   const cancel=button('cancel','Cancel review',()=>{retire();});const status=node('p','status','');status.className='note';status.setAttribute('role','status');root.replaceChildren(heading,review,cancel,status);
   const ownerPanel=root.closest('details');let last=null,chosen=null,offer=null,pending=null,timer=null,expiryTimer=null,ended=false,active=false;
   function current(){if(ended||document.hidden||document.visibilityState!=='visible'||(ownerPanel&&!ownerPanel.open))return null;try{const b=binding();return valid(b)?{...b}:null;}catch{return null;}}
   function notifyCancel(b){if(!b)return;try{request({type:'studio-company-fact-forget',operation:'cancel',request:nonce(),scope:b.scope,generation:b.generation});}catch{}}
   function clear(notify){if(notify&&active)notifyCancel(last);if(timer!==null)clearTimeout(timer);if(expiryTimer!==null)clearTimeout(expiryTimer);timer=expiryTimer=null;chosen=offer=pending=null;active=false;consent.checked=false;label.textContent=name.textContent=value.textContent=saved.textContent=status.textContent='';}
   function render(){const b=current(),show=!!b&&active;root.hidden=!show;review.hidden=!offer||!show;cancel.disabled=!show;apply.disabled=!(show&&offer&&!pending&&consent.checked);consent.disabled=!show||!!pending;}
   function sync(){const b=current();if(!same(b,last))clear(true);last=b;render();return b;}
   function retire(){clear(true);sync();}
   function send(operation,fields={}){const b=sync();if(!b||pending)return false;const id=nonce(),t={b,id,operation,fields};pending=t;status.textContent='Checking the current private journal…';render();let ok=false;try{ok=request({type:'studio-company-fact-forget',operation,request:id,scope:b.scope,generation:b.generation,...fields})===true;}catch{}if(!ok){clear(true);render();return false;}timer=setTimeout(()=>{if(pending!==t)return;clear(true);active=true;status.textContent='Result not confirmed. Refresh saved facts before trying again. Nothing was retried.';render();},8000);return true;}
   function select(f,scope){const b=sync();if(!b||scope!==b.scope||!fact(f))return false;clear(true);last=b;active=true;chosen={name:f.name,content:f.content,digest:f.private_forget_digest,saved_at:f.updated_at};return send('preview',{name:chosen.name,digest:chosen.digest});}
   function receive(v){const b=sync(),t=pending;if(!b||!t||v.request!==t.id||v.scope!==b.scope||v.generation!==b.generation||!same(b,t.b))return false;clearTimeout(timer);timer=null;pending=null;const r=v.result;
     const fail=()=>{clear(true);active=true;status.textContent=r?.status==='changed'?'The selected fact changed. Refresh saved facts and select the current record.':r?.status==='expired'?'The exact review expired. Select the fact again.':'No confirmed deletion. Refresh saved facts before trying again.';render();return false;};
     if(t.operation==='preview'&&keys(r,'context,expires_at,fact,status,token,version')&&r.status==='review'&&r.version===version&&r.context===b.context&&hex(r.token,32)&&date(r.expires_at)&&keys(r.fact,'content,digest,name,saved_at')&&chosen&&r.fact.name===chosen.name&&r.fact.content===chosen.content&&r.fact.digest===chosen.digest&&r.fact.saved_at===chosen.saved_at){offer=r;consent.checked=false;label.textContent=`Company · ${r.context}`;name.textContent=r.fact.name;value.textContent=r.fact.content;saved.textContent=`Saved ${r.fact.saved_at}`;status.textContent='Review the exact fact and consequence before confirming.';expiryTimer=setTimeout(()=>{clear(true);active=true;status.textContent='Review expired. Select the exact fact again.';render();},90000);render();consent.focus?.();return true;}
     if(t.operation==='confirm'&&keys(r,'cleared_copies,context,digest,new_scope,status,version')&&r.status==='forgotten'&&r.version===version&&r.context===b.context&&r.digest===chosen?.digest&&serial(r.cleared_copies)&&r.new_scope===b.scope+1&&offer?.token===t.fields.token){clear(false);render();try{onForgotten(r);}catch{}return true;}
     return fail();}
   document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());ownerPanel?.addEventListener('toggle',()=>ownerPanel.open?sync():retire());window.addEventListener('pagehide',()=>{ended=true;retire();});sync();
   return Object.freeze({select,receive,sync,retire,end(){ended=true;retire();}});
 }
 globalThis.VanceCompanyForget=Object.freeze({mount});
})();
