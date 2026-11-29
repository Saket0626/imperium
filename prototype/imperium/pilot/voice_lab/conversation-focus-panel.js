/* Explicit owner conversation focus: no deletion, model, or work authority. */
(() => {
  'use strict';
  const VERSION='studio-conversation-focus-v1';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const bound=v=>Number.isSafeInteger(v)&&v>=0;
  const preserved=v=>v.previous_dialogue_retained===true&&v.saved_facts_retained===true&&v.work_unchanged===true;
  function stamp(v){return typeof v==='string'&&v.length<=40&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(v)&&v.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,19)===v.slice(0,19);}
  function review(value,b){
    return keys(value,'expires_in,generation,previous_dialogue_retained,saved_facts_retained,scope,token,version,work_unchanged')&&value.version===VERSION&&bound(value.scope)&&bound(value.generation)&&b&&value.scope===b.scope&&value.generation===b.generation&&hex(value.token,32)&&value.expires_in===90&&preserved(value)?value:null;
  }
  function result(value){
    if(keys(value,'status')&&value.status==='unavailable')return 'unavailable';
    return keys(value,'previous_dialogue_retained,saved_facts_retained,started_at,status,work_unchanged')&&value.status==='started'&&stamp(value.started_at)&&preserved(value)?'started':null;
  }
  function create({document:doc,root,send,binding,nonce,onStarted,setTimer=setTimeout,clearTimer=clearTimeout}){
    if(!root)return null;
    const node=(tag,id,cls,text)=>{const n=doc.createElement(tag);if(id)n.id='studio-conversation-focus-'+id;if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;};
    const button=(id,text,cls,fn)=>{const n=node('button',id,cls,text);n.type='button';n.addEventListener('click',fn);return n;};
    const heading=node('h3','heading','','Start a fresh conversation');
    const note=node('p','','note','Choose a new focus within your selected lane (if named lanes are enabled), while keeping the previous saved dialogue, independent saved facts and reviewed work. This is not deletion.');
    const feedback=node('p','status','note','');feedback.setAttribute('role','status');feedback.setAttribute('aria-live','polite');
    const body=node('div','body','',''),copy=node('p','','note','Starting restricts ordinary conversational recall in the selected lane to a new focus. Other named lanes stay intact. Previously eligible dialogue remains in the local journal for inspection. Saved facts and pending work are not changed, cancelled or approved. A fresh focus is not a private Company session.');
    const controls=node('div','','controls'),open=button('open','Review fresh start','',toggle),confirm=button('confirm','Start fresh conversation','primary',apply),cancel=button('cancel','Cancel','',()=>{retire();open.focus({preventScroll:true});});
    open.setAttribute('aria-expanded','false');open.setAttribute('aria-controls',body.id);confirm.disabled=true;body.hidden=true;controls.append(confirm,cancel);body.append(copy,controls);root.setAttribute('aria-labelledby',heading.id);root.replaceChildren(heading,note,open,feedback,body);root.hidden=true;
    let slot=null,timer=null;
    function current(){if(doc.hidden||doc.visibilityState==='hidden')return null;const v=binding();return v&&bound(v.scope)&&bound(v.generation)?v:null;}
    function same(s,b=current()){return !!s&&!!b&&s.scope===b.scope&&s.generation===b.generation;}
    function retire({notify=true,message=''}={}){
      const old=slot;slot=null;if(timer!==null)clearTimer(timer);timer=null;body.hidden=true;confirm.disabled=true;cancel.textContent='Cancel';open.setAttribute('aria-expanded','false');feedback.textContent=message;
      if(old&&notify){const request=nonce();if(hex(request,24))try{send({type:'studio-conversation-focus-cancel',request,scope:old.scope,generation:old.generation});}catch{}}
    }
    function sync(){const b=current();root.hidden=!b;open.disabled=!b;if(slot&&!same(slot,b))retire();}
    function deadline(s,ms){if(timer!==null)clearTimer(timer);timer=setTimer(()=>{if(slot===s)retire({message:s.phase==='confirm'?'The fresh start could not be confirmed. Inspect the current session before trying again.':'Review expired. Open a fresh review if the session is still eligible.'});},ms);}
    function request(){
      const b=current();if(!b){retire();sync();return;}retire();const id=nonce();if(!hex(id,24))return;
      const s={scope:b.scope,generation:b.generation,request:id,phase:'preview',review:null};slot=s;body.hidden=false;open.setAttribute('aria-expanded','true');feedback.textContent='Checking whether this session can start a fresh conversation…';
      let sent=false;try{sent=send({type:'studio-conversation-focus-preview',request:id,scope:s.scope,generation:s.generation})===true;}catch{}
      if(!sent){retire({message:'A fresh conversation review is unavailable in this session.'});return;}deadline(s,8000);
    }
    function toggle(){if(slot)retire();else request();}
    function apply(){
      const s=slot;if(!s||s.phase!=='review'||!same(s)||!review(s.review,s)){retire({message:'This review is no longer current.'});return;}
      const request=nonce();if(!hex(request,24)||request===s.request){retire();return;}
      s.request=request;s.phase='confirm';confirm.disabled=true;cancel.textContent='Close review';feedback.textContent='Waiting for the fresh start to be confirmed. Closing this review cannot undo an already confirmed focus change.';
      let sent=false;try{sent=send({type:'studio-conversation-focus-confirm',request,scope:s.scope,generation:s.generation,token:s.review.token,confirmed:true})===true;}catch{}
      if(!sent){retire({message:'The fresh start could not be confirmed.'});return;}deadline(s,8000);
    }
    function receive(frame){
      const s=slot;if(!s||!same(s)||!frame||frame.request!==s.request||frame.scope!==s.scope||frame.generation!==s.generation)return;
      if(s.phase==='preview'&&frame.type==='studio-conversation-focus-preview'&&keys(frame,'generation,request,review,scope,type')){
        const v=review(frame.review,s);if(!v){retire({message:'A fresh conversation is unavailable now. Finish the current reply or work review, or close other active owner sessions, then try again.'});return;}
        s.review=v;s.phase='review';confirm.disabled=false;feedback.textContent='Ready to start a new conversational focus. Nothing has changed yet.';deadline(s,90000);return;
      }
      if(s.phase==='confirm'&&frame.type==='studio-conversation-focus-result'&&keys(frame,'generation,request,result,scope,type')){
        const outcome=result(frame.result);if(!outcome)return;
        if(outcome==='unavailable'){retire({notify:false,message:'The fresh start was not confirmed. Open a fresh review when the session is idle.'});return;}
        // The host may have advanced the durable focus even if the UI cannot
        // update. Never clear unrelated visible messages or an unsent draft.
        let changed=false;try{changed=onStarted({scope:s.scope,generation:s.generation,started_at:frame.result.started_at})===true;}catch{}
        retire({notify:false,message:changed?'Fresh conversation started. Your saved dialogue, facts and work remain available.':'The fresh focus was confirmed. Reopen Studio to refresh the visible conversation. Saved dialogue, facts and work remain available.'});
      }
    }
    root.closest('details')?.addEventListener('toggle',()=>{if(!root.closest('details').open)retire();});
    sync();return Object.freeze({clear:retire,sync,receive});
  }
  window.VanceConversationFocus=Object.freeze({create,review,result});
})();
