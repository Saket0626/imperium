'use strict';

// Explicit local metadata inspection, not a transcript or new model turn.
(() => {
  const statuses = Object.freeze({
    displayed:'Text display acknowledged',
    'playback-acknowledged':'Speech playback acknowledged',
    interrupted:'Reply interrupted',
    'delivery-verified':'Delivery verified',
    'reply-recorded-delivery-unverified':'Reply recorded · delivery not verified',
  });
  const channels = Object.freeze({studio:'This Studio session',sms:'SMS',rcs:'RCS',imessage:'iMessage',telegram:'Telegram'});
  const studioStatuses = new Set(['displayed','playback-acknowledged','interrupted']);
  const exact=(x,keys)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).sort().join(',')===keys;
  function validPage(page, offline) {
    if(!exact(page,'complete,coverage,entries,version')||page.version!=='studio-conversation-activity-v1'||page.complete!==false||page.coverage!==(offline?'current-offline-session':'recent-confirmed-routes')||!Array.isArray(page.entries)||page.entries.length>16)return null;
    for(const row of page.entries){
      if(!exact(row,'channel,received_at,status')||typeof row.channel!=='string'||!Object.hasOwn(channels,row.channel)||typeof row.status!=='string'||!Object.hasOwn(statuses,row.status)||studioStatuses.has(row.status)!==(row.channel==='studio')||(offline&&row.channel!=='studio')||typeof row.received_at!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(row.received_at)||!Number.isFinite(Date.parse(row.received_at)))return null;
    }
    return page;
  }
  function create({document,send,binding,nonce}) {
    const root=document.getElementById('studio-conversation-activity');
    if(!root)return null;
    const open=document.getElementById('studio-conversation-activity-open'), body=document.getElementById('studio-conversation-activity-body'), rows=document.getElementById('studio-conversation-activity-rows'), status=document.getElementById('studio-conversation-activity-status'), refresh=document.getElementById('studio-conversation-activity-refresh'), close=document.getElementById('studio-conversation-activity-close'), coverage=document.getElementById('studio-conversation-activity-coverage');
    let selection=null,timer=null;
    function current(){return document.hidden?null:binding();}
    function bound(s,b=current()){return !!s&&!!b&&s.scope===b.scope&&s.generation===b.generation&&s.offline===b.offline;}
    function clear(){if(timer!==null)clearTimeout(timer);timer=null;selection=null;rows.replaceChildren();status.textContent='';body.hidden=true;open.setAttribute('aria-expanded','false');}
    function sync(){const b=current();root.hidden=!b;open.disabled=!b;refresh.disabled=!b;if(selection&&!bound(selection,b))clear();}
    function request(){
      const b=current();if(!b){clear();sync();return;}
      clear();const s={...b,request:nonce(),pending:true};selection=s;body.hidden=false;open.setAttribute('aria-expanded','true');
      coverage.textContent=b.offline?'Only settled entries from this active offline session. Earlier connected or offline sessions are not shown.':'Recent entries in this normal conversation scope, up to seven days. Earlier Studio joins, historical phone calls and unknown routes are not shown.';
      status.textContent='Reading recent local activity…';
      if(send({scope:s.scope,generation:s.generation,request:s.request})!==true){clear();sync();return;}
      timer=setTimeout(()=>{if(selection===s&&bound(s)&&s.pending){s.pending=false;status.textContent='Activity unavailable. Refresh to try again.';}},8000);
    }
    function receive(frame){
      const s=selection;if(!s||!s.pending||!bound(s)){if(s&&!bound(s))clear();return;}
      if(!exact(frame,'generation,page,request,scope,type')||frame.type!=='studio-conversation-activity'||frame.request!==s.request||frame.scope!==s.scope||frame.generation!==s.generation)return;
      s.pending=false;if(timer!==null)clearTimeout(timer);timer=null;
      const page=validPage(frame.page,s.offline);rows.replaceChildren();
      if(!page){status.textContent='Activity could not be confirmed.';return;}
      status.textContent=page.entries.length?`${page.entries.length} recent ${page.entries.length===1?'entry':'entries'} · partial view`:'No eligible recent entries in this view.';
      for(const row of page.entries){
        const li=document.createElement('li'), top=document.createElement('div'), channel=document.createElement('strong'), time=document.createElement('time'), label=document.createElement('p');
        channel.textContent=channels[row.channel];time.dateTime=row.received_at;time.textContent=row.received_at.slice(0,16).replace('T',' ')+' UTC';label.textContent=statuses[row.status];label.className='note';top.append(channel,time);li.append(top,label);rows.append(li);
      }
    }
    open.addEventListener('click',()=>{if(selection){clear();return;}request();});refresh.addEventListener('click',request);close.addEventListener('click',()=>{clear();open.focus({preventScroll:true});});
    // Closing the containing settings drawer removes its transient view.
    root.closest('details')?.addEventListener('toggle',()=>{if(!root.closest('details').open)clear();});
    return Object.freeze({clear,sync,receive});
  }
  window.VanceConversationActivity=Object.freeze({create,validPage});
})();
