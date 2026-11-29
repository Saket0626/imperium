'use strict';

// An explicit, bounded owner inspection of already-recorded dialogue. Never
// an auto history import, new turn, provider request, or action authority.
(() => {
  const channels=Object.freeze({studio:'Studio',sms:'SMS',telegram:'Telegram',imessage:'iMessage',rcs:'RCS'});
  const origins=Object.freeze({'current-studio':'This Studio session','earlier-studio':'Earlier Studio session','authenticated-text':'Authenticated text route'});
  const presentations=Object.freeze({displayed:'Text display acknowledged · not proof it was read','playback-acknowledged':'Speech playback acknowledged · not proof it was heard','interrupted-prefix':'Interrupted reply · saved prefix only','delivery-verified':'Provider delivery verified · not proof it was read','reply-recorded-delivery-unverified':'Reply recorded · delivery not verified'});
  const local=new Set(['displayed','playback-acknowledged','interrupted-prefix']),carrier=new Set(['delivery-verified','reply-recorded-delivery-unverified']);
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const nonceValue=v=>typeof v==='string'&&v.length===24&&!/[^a-f0-9]/.test(v);
  const boundValue=v=>Number.isSafeInteger(v)&&v>=0;
  function timestamp(v){return typeof v==='string'&&v.length<=40&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,19)===v.slice(0,19);}
  function literal(v){
    if(typeof v!=='string'||!v.trim()||Array.from(v).length>2000)return false;
    return !v.includes('\u0000')&&!/\p{Cs}/u.test(v);
  }
  function validPage(page,offline){
    if(!keys(page,'complete,coverage,entries,version')||page.version!=='studio-recent-dialogue-v1'||page.complete!==false||page.coverage!==(offline?'current-offline-session':'recent-confirmed-scope')||!Array.isArray(page.entries)||page.entries.length>8)return null;
    let total=0,prior=Infinity;
    for(const row of page.entries){
      if(!keys(row,'channel,origin,owner_text,presentation,received_at,reply_at,reply_text')||!Object.hasOwn(channels,row.channel)||!Object.hasOwn(origins,row.origin)||!Object.hasOwn(presentations,row.presentation)||!timestamp(row.received_at)||!timestamp(row.reply_at)||!literal(row.owner_text)||!literal(row.reply_text))return null;
      if(row.channel==='studio'){
        if(!['current-studio','earlier-studio'].includes(row.origin)||!local.has(row.presentation)||offline&&row.origin!=='current-studio')return null;
      }else if(offline||row.origin!=='authenticated-text'||!carrier.has(row.presentation))return null;
      const received=Date.parse(row.received_at),reply=Date.parse(row.reply_at);if(received>prior||reply<received)return null;prior=received;
      total+=Array.from(row.owner_text).length+Array.from(row.reply_text).length;if(total>12000)return null;
    }
    return page;
  }
  function create({document:doc,send,binding,nonce,setTimer=setTimeout,clearTimer=clearTimeout}){
    const root=doc.getElementById('studio-recent-dialogue');if(!root)return null;
    const by=id=>doc.getElementById('studio-recent-dialogue-'+id),open=by('open'),body=by('body'),rows=by('rows'),status=by('status'),refresh=by('refresh'),close=by('close'),coverage=by('coverage');
    let selection=null,timer=null;
    const node=(tag,cls,text)=>{const n=doc.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;};
    function current(){if(doc.hidden||doc.visibilityState==='hidden')return null;const b=binding();return b&&boundValue(b.scope)&&boundValue(b.generation)&&typeof b.offline==='boolean'?b:null;}
    function matches(s,b=current()){return !!s&&!!b&&s.scope===b.scope&&s.generation===b.generation&&s.offline===b.offline;}
    function stopTimer(){if(timer!==null)clearTimer(timer);timer=null;}
    function clear(){stopTimer();selection=null;rows.replaceChildren();status.textContent='';coverage.textContent='';body.hidden=true;open.setAttribute('aria-expanded','false');}
    function sync(){const b=current();root.hidden=!b;open.disabled=!b;refresh.disabled=!b;if(selection&&!matches(selection,b))clear();}
    function request(){
      const b=current();if(!b){clear();sync();return;}
      clear();const id=nonce();if(!nonceValue(id)){sync();return;}
      const s={scope:b.scope,generation:b.generation,offline:b.offline,request:id,pending:true};selection=s;body.hidden=false;open.setAttribute('aria-expanded','true');
      coverage.textContent=b.offline?'Only eligible exchanges from this active offline Studio session. Earlier sessions and other channels are not shown.':'A partial view of recent eligible dialogue in this normal owner scope. Earlier unmarked exchanges, phone calls, work and private conversations are not included.';
      status.textContent='Reading saved dialogue…';let sent=false;try{sent=send({request:id,scope:s.scope,generation:s.generation})===true;}catch{}
      if(!sent){s.pending=false;status.textContent='Saved dialogue is unavailable in this session. Refresh to try again.';return;}
      timer=setTimer(()=>{if(selection===s&&s.pending){if(!matches(s)){clear();sync();return;}s.pending=false;status.textContent='Saved dialogue could not be confirmed. Refresh to try again.';}},8000);
    }
    function exactTime(label,value){const n=node('time','',label+' '+value.slice(0,19).replace('T',' ')+' UTC');n.dateTime=value;return n;}
    function render(page){
      status.textContent=page.entries.length?`${page.entries.length} recent ${page.entries.length===1?'exchange':'exchanges'} · partial view`:'No eligible recent dialogue in this view.';
      for(const row of page.entries){
        const item=node('li','recent-dialogue-row'),head=node('div','recent-dialogue-heading');head.append(node('strong','',channels[row.channel]),node('span','task-meta',origins[row.origin]));
        const timestamps=node('div','recent-dialogue-times');timestamps.append(exactTime('Received',row.received_at),exactTime('Reply',row.reply_at));
        const owner=node('div','recent-dialogue-pair');owner.append(node('p','eyebrow','YOU'),node('p','recent-dialogue-text',row.owner_text));
        const reply=node('div','recent-dialogue-pair recent-dialogue-reply');reply.append(node('p','eyebrow',row.presentation==='interrupted-prefix'?'VANCE · SAVED PREFIX':'VANCE · SAVED REPLY'),node('p','recent-dialogue-text',row.reply_text));
        item.append(head,timestamps,node('p','note',presentations[row.presentation]),owner,reply);rows.append(item);
      }
    }
    function receive(frame){
      const s=selection;if(!s||!s.pending||!matches(s)){if(s&&!matches(s)){clear();sync();}return;}
      if(!keys(frame,'generation,request,scope,type,view')||frame.type!=='studio-recent-dialogue'||frame.request!==s.request||frame.scope!==s.scope||frame.generation!==s.generation)return;
      stopTimer();s.pending=false;rows.replaceChildren();const page=validPage(frame.view,s.offline);if(!page){status.textContent='Saved dialogue could not be confirmed.';return;}render(page);
    }
    open.addEventListener('click',()=>{if(selection){clear();return;}request();});refresh.addEventListener('click',request);close.addEventListener('click',()=>{clear();open.focus({preventScroll:true});});
    root.closest('details')?.addEventListener('toggle',()=>{if(!root.closest('details').open)clear();});
    return Object.freeze({clear,sync,receive});
  }
  window.VanceRecentDialogue=Object.freeze({create,validPage});
})();
