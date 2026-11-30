/* Explicit inspection of saved local home status, never a live check or send. */
(()=>{'use strict';
 const hex=(v,n)=>typeof v==='string'&&v.length===n&&/^[0-9a-f]+$/.test(v);
 const serial=v=>Number.isSafeInteger(v)&&v>=0;
 const keys=(v,s)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
 const date=v=>typeof v==='string'&&v.length<=40&&Number.isFinite(Date.parse(v));
 const valid=b=>keys(b,'context,draft_id,draft_version,generation,scope')&&typeof b.context==='string'&&b.context.length>0&&b.context.length<=32&&hex(b.draft_id,32)&&hex(b.draft_version,32)&&serial(b.scope)&&serial(b.generation);
 const same=(a,b)=>valid(a)&&valid(b)&&Object.keys(a).every(k=>a[k]===b[k]);
 const nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
 const states=['proposed','waiting','running','verified','failed','uncertain','cancelled'];
 const stages=['ready','issuing','submitted','reconciled','verified'];
 const outcome={'local-only':'Local draft','verified-saved':'Saved provider verification','review-required':'Fresh review needed','not-dispatched':'Not dispatched','uncertain':'Outcome uncertain','in-progress':'Last recorded in progress','queued':'Last recorded queued','pending-review':'Pending review','unconfirmed':'Outcome unconfirmed'};
 const route={'local-profile-no-send':'Crew profile • no sending route','configured-not-checked':'Sending route configured • not checked','not-configured':'Sending route not configured locally'};
 const marker={'this-session':'Confirmed analog marker this session','prior-session':'Prior-session analog marker • not fresh','unconfirmed':'Analog link not confirmed'};
 function mount(root,{binding,request}){
   const node=(tag,id,txt)=>{const e=document.createElement(tag);if(id)e.id='home-reconnect-'+id;if(txt!==undefined)e.textContent=txt;return e;};
   const button=(id,txt,fn)=>{const e=node('button',id,txt);e.type='button';e.addEventListener('click',fn);return e;};
   const start=button('start','Inspect reconnect status',()=>send());
   const card=node('section','card');card.hidden=true;card.className='home-reconnect-card';
   const heading=node('h4','heading','Saved reconnect status'),badge=node('p','outcome'),message=node('p','message'),fields=node('dl','fields');
   const values={};for(const [key,title] of [['as-of','Journal read (UTC)'],['link','Simulated link'],['observed','Marker recorded (UTC)'],['route','Sending route'],['task','Linked task'],['receipt','Saved receipt (UTC)']]){values[key]=node('dd',key);fields.append(node('dt','',title),values[key]);}
   const note=node('p','note','Saved journal only. No provider check, approval or send requested. An online analog marker is not network evidence. Recipient delivery is not confirmed by this view.');note.className='note';
   const close=button('close','Close status',()=>retire());const refresh=button('refresh','Refresh saved status',()=>send());
   card.append(heading,badge,message,fields,note,refresh,close);
   const status=node('p','status','');status.className='note';status.setAttribute('role','status');root.replaceChildren(start,card,status);
   let last=null,pending=null,timer=null,ended=false,opened=false;
   function current(){if(ended||document.hidden||document.visibilityState!=='visible')return null;try{const b=binding();return valid(b)?{...b}:null;}catch{return null;}}
   function clear(){if(timer!==null)clearTimeout(timer);timer=null;pending=null;opened=false;badge.textContent=message.textContent=status.textContent='';for(const e of Object.values(values))e.textContent='';}
   function render(){const b=current();root.hidden=!b;start.hidden=opened;start.disabled=!b||!!pending;card.hidden=!b||!opened;refresh.disabled=!b||!!pending;close.disabled=false;}
   function sync(){const b=current();if(!same(b,last))clear();last=b;render();return b;}
   function retire(){clear();sync();}
   function send(){const b=sync();if(!b||pending)return false;const id=nonce(),t={b,id};clear();pending=t;status.textContent='Reading selected local journal…';render();let ok=false;try{ok=request({type:'studio-home-reconnect',request:id,scope:b.scope,generation:b.generation,id:b.draft_id,version:b.draft_version})===true;}catch{}if(!ok){clear();render();return false;}timer=setTimeout(()=>{if(pending!==t)return;clear();status.textContent='No saved status was received. Nothing was retried.';render();},8000);return true;}
   function receive(v){const b=sync(),t=pending;if(!b||!t||v.request!==t.id||v.scope!==b.scope||v.generation!==b.generation||!same(b,t.b))return false;clearTimeout(timer);timer=null;pending=null;const r=v.result;
     const task=v=>v===null||(keys(v,'id,stage,state')&&hex(v.id,32)&&states.includes(v.state)&&stages.includes(v.stage));
     if(!keys(r,'as_of,context,draft_epoch_current,draft_id,draft_version,link,link_marker,link_observed_at,message,outcome,receipt_at,route,status,task,version')||r.status!=='inspected'||r.version!=='studio-home-reconnect-v1'||r.context!==b.context||r.draft_id!==b.draft_id||r.draft_version!==b.draft_version||!date(r.as_of)||typeof r.draft_epoch_current!=='boolean'||!['online','offline','unknown'].includes(r.link)||!Object.hasOwn(marker,r.link_marker)||!(r.link_observed_at===null||date(r.link_observed_at))||!Object.hasOwn(route,r.route)||!Object.hasOwn(outcome,r.outcome)||typeof r.message!=='string'||r.message.length>1500||!task(r.task)||!(r.receipt_at===null||date(r.receipt_at))||(r.outcome==='verified-saved'&&(!r.receipt_at||r.task?.state!=='verified'))){clear();status.textContent=r?.status==='changed'?'The saved draft changed. Reopen the current version.':'Saved reconnect status unavailable for this draft.';render();return false;}
     opened=true;badge.textContent=outcome[r.outcome];message.textContent=r.message;values['as-of'].textContent=r.as_of;values.link.textContent=r.link+' · '+marker[r.link_marker];values.observed.textContent=r.link_observed_at||'No trustworthy marker time';values.route.textContent=route[r.route];values.task.textContent=r.task?r.task.id+' · '+r.task.state+' / '+r.task.stage:'No exact linked task confirmed';values.receipt.textContent=r.receipt_at||'No verified saved receipt shown';status.textContent='Current selected draft inspected.';render();return true;}
   document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());window.addEventListener('pagehide',()=>{ended=true;retire();});sync();
   return Object.freeze({sync,receive,retire,end(){ended=true;retire();}});
 }
 globalThis.VanceHomeReconnect=Object.freeze({mount});
})();
