/* Exact selected-event removal preparation, separate from the durable approval. */
(()=>{
  'use strict';
  const PREFIX='Cancel selected Calendar event from exact form ';
  const CHECK='Check Calendar cancellation outcome ';
  const same=(a,b)=>!!a&&!!b&&a.scope===b.scope&&a.generation===b.generation&&JSON.stringify(a.view)===JSON.stringify(b.view);
  function create({document:doc,root,current,submit}){
    let active=null;
    const node=(tag,cls,text)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
    function live(s){const binding=current();return s===active&&!!s&&root.isConnected&&!root.hidden&&!doc.hidden&&same(s,binding)&&binding.view.events.some(e=>JSON.stringify(e)===JSON.stringify(s.event))&&Date.now()<s.view.expires_at*1000;}
    function clear(){active=null;root.replaceChildren();root.hidden=true;}
    function open(selection){
      if(active||!selection||!same(selection,current())||!window.VanceCalendarEntryPanel?.rescheduleView(selection.view)||!selection.view.events.some(e=>JSON.stringify(e)===JSON.stringify(selection.event)))return false;
      const s={...selection};active=s;root.hidden=false;
      const e=s.event;
      root.append(node('h3','','Remove selected Calendar event'),node('p','task-meta','Exact verified VANCE-created personal event'),node('strong','',e.summary),node('p','task-meta','Start: '+e.old_start+' · end: '+e.old_end),node('p','note','This removes this one event from Calendar. No guest or recurrence is eligible. Nothing changes until you separately approve the exact removal; no undo is promised.'));
      const ack=node('input');ack.type='checkbox';const label=node('label','stacked-label');label.append(ack,node('span','','I understand this is an event removal, not a pause or voice interruption.'));
      const status=node('p','note','');status.setAttribute('role','status');
      const controls=node('div','controls'),request=node('button','primary','Request removal review'),cancel=node('button','text-button','Cancel');request.type=cancel.type='button';request.disabled=true;
      ack.addEventListener('change',()=>{request.disabled=!live(s)||!ack.checked;});cancel.onclick=clear;
      request.onclick=()=>{
        if(!live(s)||!ack.checked)return;
        const v=s.view,command=PREFIX+JSON.stringify({source_action_id:v.source_action_id,source_digest:v.source_digest,event_id:e.event_id,event_digest:e.event_digest,confirmed_removal:true});
        request.disabled=true;
        if(command.length>1800||submit(command,s)!==true){request.disabled=false;status.textContent='The exact request was not submitted. Check your current selection and keep the chat field empty.';return;}
        clear();
      };
      controls.append(request,cancel);root.append(label,controls,status);if(!live(s)){clear();return false;}return true;
    }
    return Object.freeze({open,clear,sync(){if(active&&!live(active))clear();},active(){return !!active;}});
  }
  function ownerLabel(text){
    if(typeof text!=='string')return null;
    if(text.startsWith(CHECK)&&/^[a-f0-9]{32}$/.test(text.slice(CHECK.length)))return 'Check the recorded Calendar cancellation outcome.';
    if(!text.startsWith(PREFIX))return null;
    try{const value=JSON.parse(text.slice(PREFIX.length));return value?.confirmed_removal===true?'Review removal of the exact selected Calendar event.':null;}catch{return null;}
  }
  window.VanceCalendarCancel=Object.freeze({create,ownerLabel});
})();
