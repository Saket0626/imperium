/* The selected receipt binds the exact reply recipient and subject. The owner supplies the body. */
(function(){
  'use strict';
  const PREFIX='Reply to saved Gmail message from exact form ';
  function project(v){
    if(!v||typeof v!=='object'||Object.keys(v).sort().join(',')!=='expires_at,generation,observed_at,recipient,source_action_id,source_digest,subject,version'||v.version!=='studio-gmail-reply-v1'||!/^[a-f0-9]{32}$/.test(v.source_action_id)||!/^[a-f0-9]{64}$/.test(v.source_digest)||typeof v.recipient!=='string'||v.recipient.length>254||typeof v.subject!=='string'||!v.subject.trim()||v.subject.length>200||/[\r\n]/.test(v.subject)||!Number.isFinite(Date.parse(v.observed_at))||!Number.isFinite(v.expires_at)||!Number.isSafeInteger(v.generation))return null;
    return {...v};
  }
  function create({document,root,binding,submit}){
    let selection=null,timer=null;
    function clear(){selection=null;clearTimeout(timer);timer=null;root.hidden=true;root.replaceChildren();}
    function sync(){if(selection&&JSON.stringify(binding())!==JSON.stringify(selection))clear();}
    function element(tag,text){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;}
    function open(value){
      const view=project(value?.view);
      if(!view||JSON.stringify(binding())!==JSON.stringify(value))return false;
      clear();selection=value;root.hidden=false;
      const heading=element('h3','Reply to verified email');
      const context=element('dl');context.className='action-payload';
      context.append(element('dt','Recipient'),element('dd',view.recipient),element('dt','Original subject'),element('dd',view.subject));
      const note=element('p','Your wording is the message body. Nothing will be sent until you review and approve it separately.');note.className='note';
      const label=element('label','Your reply');
      const body=element('textarea');body.id='studio-gmail-reply-body';body.rows=5;body.maxLength=750;body.autocomplete='off';label.htmlFor=body.id;
      const review=element('button','Review exact reply');review.type='button';review.className='primary';review.disabled=true;
      const cancel=element('button','Discard');cancel.type='button';cancel.className='secondary';cancel.onclick=clear;
      const error=element('p');error.className='note';error.setAttribute('role','status');error.hidden=true;
      const actions=element('div');actions.className='controls';actions.append(review,cancel);
      function valid(){return body.value.trim()&&new TextEncoder().encode(body.value).length<=750&&!/[\x00-\x08\x0b-\x1f]/.test(body.value);}
      body.oninput=()=>{review.disabled=!valid();error.hidden=true;error.textContent='';};
      review.onclick=()=>{sync();if(!selection||!valid())return;const form={source_action_id:view.source_action_id,source_digest:view.source_digest,body:body.value};if(submit(PREFIX+JSON.stringify(form),value))clear();else {error.hidden=false;error.textContent='Clear the chat composer or reopen the selected email before preparing the review.';}};
      root.append(heading,context,note,label,body,actions,error);body.focus();timer=setTimeout(clear,Math.max(0,view.expires_at*1000-Date.now()));return true;
    }
    return {open,clear,sync};
  }
  function ownerLabel(text){
    if(typeof text!=='string'||!text.startsWith(PREFIX))return null;
    let form;try{form=JSON.parse(text.slice(PREFIX.length));}catch{return null;}
    if(!form||Object.keys(form).sort().join(',')!=='body,source_action_id,source_digest'||typeof form.body!=='string')return null;
    return 'Review my reply to this email:\n'+form.body;
  }
  window.VanceGmailReply={project,create,ownerLabel};
})();
