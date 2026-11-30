/* Exact selected local home draft discard; no send or work cancellation. */
(()=>{'use strict';
 const version='studio-home-discard-v1',hex=(v,n)=>typeof v==='string'&&v.length===n&&/^[0-9a-f]+$/.test(v),serial=v=>Number.isSafeInteger(v)&&v>=0;
 const keys=(v,s)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
 const payload=v=>keys(v,'body,subject,to')&&Object.values(v).every(x=>typeof x==='string'&&x.length>0&&x.length<=900);
 const valid=v=>keys(v,'context,draft,generation,scope')&&typeof v.context==='string'&&v.context.length>0&&v.context.length<=32&&serial(v.scope)&&serial(v.generation)&&keys(v.draft,'id,payload,version')&&hex(v.draft.id,32)&&hex(v.draft.version,32)&&payload(v.draft.payload);
 const samePayload=(a,b)=>payload(a)&&payload(b)&&['to','subject','body'].every(k=>a[k]===b[k]);
 const same=(a,b)=>valid(a)&&valid(b)&&a.context===b.context&&a.generation===b.generation&&a.scope===b.scope&&a.draft.id===b.draft.id&&a.draft.version===b.draft.version&&samePayload(a.draft.payload,b.draft.payload);
 const date=v=>typeof v==='string'&&v.length<=40&&Number.isFinite(Date.parse(v));
 const nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
 function mount(root,{binding,request,onDiscarded}){
   const node=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id='home-discard-'+id;if(text!==undefined)e.textContent=text;return e;};
   const button=(id,text,fn)=>{const e=node('button',id,text);e.type='button';e.addEventListener('click',fn);return e;};
   const start=button('start','Review local discard',()=>{const b=sync();if(!b||pending||active)return;active=true;send('preview',{id:b.draft.id,version:b.draft.version});});
   const review=node('section','review');review.className='home-discard-review';review.hidden=true;
   const title=node('h4','heading','Discard this exact saved draft?'),context=node('p','context');context.className='note';
   const fields=node('dl','fields');const to=node('dd','to'),subject=node('dd','subject'),body=node('dd','body');fields.append(node('dt','','Recipient'),to,node('dt','','Subject'),subject,node('dt','','Message'),body);
   const saved=node('p','saved');saved.className='note';const consequence=node('p','consequence','This removes the selected independent saved draft record from this device. Any original conversation copies, other drafts, reviewed work, sent messages and backups remain separate. A minimal non-content marker blocks revival of this old saved draft.');consequence.className='note';
   const consentRow=node('label','consent-label');consentRow.className='home-discard-consent';const consent=node('input','consent');consent.type='checkbox';consent.addEventListener('change',render);consentRow.append(consent,node('span','','I understand that this exact saved local draft will be removed.'));
   const apply=button('confirm','Discard saved draft',()=>{const b=sync();if(!b||pending||!offer||!consent.checked)return;send('confirm',{token:offer.token,confirmed:true});});apply.className='outline-danger';
   const cancel=button('cancel','Keep draft',()=>retire());review.append(title,context,fields,saved,consequence,consentRow,apply,cancel);
   const status=node('p','status','');status.className='note';status.setAttribute('role','status');root.replaceChildren(start,review,status);
   let last=null,active=false,pending=null,offer=null,timer=null,expiry=null,ended=false;
   function current(){if(ended||document.hidden||document.visibilityState!=='visible')return null;try{const b=binding();return valid(b)?{...b,draft:{...b.draft,payload:{...b.draft.payload}}}:null;}catch{return null;}}
   function notifyCancel(b){if(!b)return;try{request({type:'studio-home-discard',operation:'cancel',request:nonce(),scope:b.scope,generation:b.generation});}catch{}}
   function clear(notify){if(notify&&active)notifyCancel(last);if(timer!==null)clearTimeout(timer);if(expiry!==null)clearTimeout(expiry);timer=expiry=null;active=false;pending=offer=null;consent.checked=false;context.textContent=to.textContent=subject.textContent=body.textContent=saved.textContent=status.textContent='';}
   function render(){const b=current(),show=!!b;root.hidden=!show;start.hidden=active;start.disabled=!show||active||!!pending;review.hidden=!offer||!show;apply.disabled=!(show&&offer&&!pending&&consent.checked);consent.disabled=!offer||!!pending;cancel.disabled=!!pending;}
   function sync(){const b=current();if(!same(b,last))clear(true);last=b;render();return b;}
   function retire(){clear(true);sync();}
   function send(operation,fields={}){const b=sync();if(!b||pending)return false;const id=nonce(),t={b,id,operation,fields};pending=t;status.textContent='Checking exact local draft…';render();let ok=false;try{ok=request({type:'studio-home-discard',operation,request:id,scope:b.scope,generation:b.generation,...fields})===true;}catch{}if(!ok){clear(true);render();return false;}timer=setTimeout(()=>{if(pending!==t)return;clear(true);status.textContent='Result not confirmed. Reopen draft to check. Nothing was retried.';render();},8000);return true;}
   function receive(v){const b=sync(),t=pending;if(!b||!t||v.request!==t.id||v.scope!==b.scope||v.generation!==b.generation||!same(b,t.b))return false;clearTimeout(timer);timer=null;pending=null;const r=v.result;
     const fail=()=>{clear(true);status.textContent=r?.status==='not-discardable'?'This draft is linked, frozen, reviewed or changed; it cannot be discarded here.':r?.status==='changed'?'This saved draft changed. Reopen the current version before reviewing discard.':r?.status==='expired'?'Review expired. Reopen the current draft.':'No confirmed discard. Reopen the saved draft before trying again.';render();return false;};
     if(t.operation==='preview'&&keys(r,'context,draft,expires_at,status,token,version')&&r.status==='review'&&r.version===version&&r.context===b.context&&hex(r.token,32)&&date(r.expires_at)&&keys(r.draft,'digest,id,payload,saved_at,version')&&r.draft.id===b.draft.id&&r.draft.version===b.draft.version&&hex(r.draft.digest,64)&&date(r.draft.saved_at)&&samePayload(r.draft.payload,b.draft.payload)){offer=r;context.textContent=`Company · ${r.context}`;to.textContent=r.draft.payload.to;subject.textContent=r.draft.payload.subject;body.textContent=r.draft.payload.body;saved.textContent=`Original saved time ${r.draft.saved_at}`;consent.checked=false;status.textContent='Review the exact saved payload and consequence.';expiry=setTimeout(()=>{clear(true);status.textContent='Review expired. Reopen the current draft.';render();},90000);render();consent.focus?.();return true;}
     if(t.operation==='confirm'&&keys(r,'context,digest,draft_version,id,status,version')&&r.status==='discarded'&&r.version===version&&r.context===b.context&&r.id===b.draft.id&&r.draft_version===b.draft.version&&r.digest===offer?.draft.digest&&offer?.token===t.fields.token){clear(false);render();try{onDiscarded(r);}catch{}return true;}
     return fail();}
   document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());window.addEventListener('pagehide',()=>{ended=true;retire();});sync();
   return Object.freeze({sync,receive,retire,end(){ended=true;retire();}});
 }
 globalThis.VanceHomeDiscard=Object.freeze({mount});
})();
