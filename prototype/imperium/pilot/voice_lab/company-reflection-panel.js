/* Private literal reflection editor. No chat, model, transfer or work request. */
(()=>{'use strict';
 const keys=(v,s)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
 const hex=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
 const serial=v=>Number.isSafeInteger(v)&&v>=0;
 const valid=b=>keys(b,'context,generation,scope')&&['personal','habitat','drycrew'].includes(b.context)&&serial(b.generation)&&serial(b.scope);
 const same=(a,b)=>valid(a)&&valid(b)&&a.context===b.context&&a.generation===b.generation&&a.scope===b.scope;
 const nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
 const size=v=>new TextEncoder().encode(v).length,body=v=>typeof v==='string'&&v.trim()!==''&&size(v)<=2400&&!/[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/.test(v);
 const date=v=>typeof v==='string'&&v.length<=40&&Number.isFinite(Date.parse(v));
 const record=v=>v===null||(keys(v,'body,saved_at')&&body(v.body)&&date(v.saved_at));
 function mount(root,{binding,request}){
   const node=(tag,id,txt)=>{const e=document.createElement(tag);if(id)e.id='company-reflection-'+id;if(txt!==undefined)e.textContent=txt;return e;};
   const button=(id,txt,fn)=>{const e=node('button',id,txt);e.type='button';e.addEventListener('click',fn);return e;};
   const title=node('h3','heading','My private reflection page');
   const intro=node('p','intro','A place for your own words, separate from chat and messages home. Nothing is read until you open it.');intro.className='note';
   const open=button('open','Open my page',()=>send('inspect'));
   const editor=node('section','editor');editor.hidden=true;editor.className='company-reflection-editor';
   const context=node('p','context');context.className='note';
   const prompts=node('details','prompts');prompts.append(node('summary','','Optional writing prompts'),node('p','','What would you like to remember? What can wait until later? What would you like to make space for? These are only prompts, not questions you need to answer.'));
   const label=node('label','','Your words');label.htmlFor='company-reflection-body';
   const input=node('textarea','body');input.rows=8;input.maxLength=2400;input.placeholder='Write freely, if you want.';input.setAttribute('autocomplete','off');input.setAttribute('spellcheck','false');input.addEventListener('input',()=>{closeAsk.hidden=true;render();});
   const count=node('p','count');count.className='note';
   const saved=node('p','saved');saved.className='note';
   const save=button('save','Save page locally',()=>{if(sync()&&dirty()&&body(input.value)&&revision&&!pending)send('save',{expected:revision,body:input.value});});save.className='primary';
   const discard=button('delete','Review page deletion',()=>{if(sync()&&page&&!dirty()&&!pending){deleting=true;checked.checked=false;render();checked.focus?.();}});
   const close=button('close','Close page',()=>{if(dirty()){closeAsk.hidden=false;closeKeep.focus?.();}else retire();});
   const closeAsk=node('section','close-ask');closeAsk.hidden=true;closeAsk.className='company-reflection-notice';
   const closeKeep=button('close-keep','Keep editing',()=>{closeAsk.hidden=true;input.focus();});
   const closeDrop=button('close-drop','Discard unsaved text and close',()=>retire());
   closeAsk.append(node('p','','Unsaved text exists only in this editor. Close without saving?'),closeKeep,closeDrop);
   const review=node('section','review');review.hidden=true;review.className='company-reflection-notice';
   const consequence=node('p','','This removes your selected saved page from the active local journal. A minimal non-content edit marker prevents replay; other copies and backups are separate.');
   const checkLabel=node('label','delete-label');checkLabel.className='company-reflection-consent';const checked=node('input','delete-check');checked.type='checkbox';checked.addEventListener('change',render);checkLabel.append(checked,node('span','','Delete this exact saved page.'));
   const del=button('confirm','Delete saved page',()=>{if(sync()&&deleting&&checked.checked&&page&&!dirty()&&!pending)send('delete',{expected:revision,confirmed:true});});del.className='outline-danger';
   const keep=button('keep','Keep page',()=>{deleting=false;checked.checked=false;render();});
   review.append(consequence,checkLabel,del,keep);
   const note=node('p','note','Saved only on this device, separate from the assistant’s recall, messages, and work. No check-in, activity or completion tracking. Closing, muting, changing context or losing the private session clears this editor; the saved page remains until deleted.');note.className='note';
   const actions=node('div','actions');actions.append(save,discard,close);
   editor.append(context,prompts,label,input,count,saved,actions,review,closeAsk,note);
   const status=node('p','status','');status.className='note';status.setAttribute('role','status');root.replaceChildren(title,intro,open,editor,status);
   const wrapper=root.closest('details');
   let last=null,pending=null,timer=null,ended=false,active=false,page=null,revision=null,deleting=false;
   function current(){if(ended||document.hidden||document.visibilityState!=='visible'||(wrapper&&!wrapper.open))return null;try{const b=binding();return valid(b)?{...b}:null;}catch{return null;}}
   function dirty(){return active&&input.value!==(page?.body||'');}
   function clear(){if(timer!==null)clearTimeout(timer);timer=null;pending=null;active=deleting=false;page=revision=null;input.value='';context.textContent=saved.textContent=count.textContent=status.textContent='';checked.checked=false;closeAsk.hidden=true;prompts.open=false;}
   function render(){const b=current(),show=!!b,edit=show&&active;root.hidden=!show;open.hidden=edit;open.disabled=!show||!!pending;editor.hidden=!edit;input.disabled=!edit||!!pending||deleting;save.disabled=!edit||!revision||!dirty()||!body(input.value)||!!pending||deleting;discard.disabled=!edit||!page||dirty()||!!pending||deleting;close.disabled=!edit||!!pending;review.hidden=!edit||!deleting;del.disabled=!edit||!checked.checked||!page||dirty()||!!pending;checked.disabled=!!pending;keep.disabled=!!pending;count.textContent=edit?size(input.value).toLocaleString()+' / 2,400 UTF-8 bytes':'';}
   function sync(){const b=current();if(!same(b,last))clear();last=b;render();return b;}
   function retire(){clear();sync();}
   function send(operation,fields={}){const b=sync();if(!b||pending)return false;const id=nonce(),t={b,id,operation,fields};pending=t;status.textContent=operation==='inspect'?'Opening the local page…':'Checking the current local page…';render();let ok=false;try{ok=request({type:'studio-company-reflection',operation,request:id,scope:b.scope,generation:b.generation,...fields})===true;}catch{}if(!ok){clear();render();return false;}timer=setTimeout(()=>{if(pending!==t)return;clear();status.textContent='Result not confirmed. Reopen the page before editing. Nothing was retried.';render();},8000);return true;}
   function receive(v){const b=sync(),t=pending;if(!b||!t||v.request!==t.id||v.scope!==b.scope||v.generation!==b.generation||!same(b,t.b))return false;clearTimeout(timer);timer=null;pending=null;const r=v.result;
     const statuses={inspect:'inspected',save:'saved',delete:'deleted'};
     if(!keys(r,'context,page,revision,status,version')||r.version!=='studio-company-reflection-v1'||r.context!==b.context||r.status!==statuses[t.operation]||!hex(r.revision)||!record(r.page)||(t.operation==='save'&&(!r.page||r.page.body!==t.fields.body))||(t.operation==='delete'&&r.page!==null)){clear();status.textContent=r?.status==='changed'?'The page changed. Reopen to inspect the current copy.':'The private page was not confirmed. Reopen to check before trying again.';render();return false;}
     page=r.page;revision=r.revision;active=true;deleting=false;checked.checked=false;closeAsk.hidden=true;input.value=page?.body||'';context.textContent='Private '+b.context+' · local page';saved.textContent=page?'Last saved '+page.saved_at:'No saved text on this page.';status.textContent=t.operation==='save'?'Saved locally.':t.operation==='delete'?'Saved page deleted locally.':'Current page opened.';render();if(t.operation==='inspect')input.focus?.();return true;}
   wrapper?.addEventListener('toggle',()=>wrapper.open?sync():retire());
   document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());window.addEventListener('pagehide',()=>{ended=true;retire();});sync();
   return Object.freeze({sync,receive,retire,end(){ended=true;retire();}});
 }
 globalThis.VanceCompanyReflection=Object.freeze({mount});
})();
