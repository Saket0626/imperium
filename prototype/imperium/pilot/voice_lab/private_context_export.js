/* Explicit local file export of selected current Offline Company records. */
(()=>{
  'use strict';
  const version='studio-private-export-v1',hex=(v,n)=>typeof v==='string'&&v.length===n&&/^[a-f0-9]+$/.test(v);
  const keys=(v,s)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const instant=v=>typeof v==='string'&&v.length<=40&&Number.isFinite(Date.parse(v));
  const literal=(v,n)=>typeof v==='string'&&v.trim().length>0&&new TextEncoder().encode(v).length<=n&&!/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/.test(v);
  const record=(v,ref=true)=>v&&(v.kind==='fact'&&keys(v,ref?'content,kind,name,provenance,ref,saved_at':'content,kind,name,provenance,saved_at')&&literal(v.name,320)&&literal(v.content,8000)&&v.provenance==='explicit-owner-company-fact'||
    v.kind==='note'&&keys(v,ref?'body,kind,provenance,ref,saved_at,subject':'body,kind,provenance,saved_at,subject')&&literal(v.subject,120)&&literal(v.body,480)&&v.provenance==='owner-authored-offline-handoff')&&instant(v.saved_at)&&(!ref||hex(v.ref,64));
  const bound=v=>keys(v,'context,generation,scope')&&['personal','habitat'].includes(v.context)&&Number.isSafeInteger(v.scope)&&v.scope>=0&&Number.isSafeInteger(v.generation)&&v.generation>=0;
  const same=(a,b)=>bound(a)&&bound(b)&&a.scope===b.scope&&a.generation===b.generation&&a.context===b.context;
  const equalRecord=(a,b)=>record(a,false)&&record(b,false)&&Object.keys(a).every(k=>a[k]===b[k]);
  const withoutRef=v=>Object.fromEntries(Object.entries(v).filter(([k])=>k!=='ref'));
  function localDownload(payload,context){
    const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)+'\n'],{type:'application/json;charset=utf-8'}));const link=document.createElement('a');
    try{link.href=url;link.download=`vance-private-${context}.json`;document.body.append(link);link.click();return true;}
    finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  }
  function mount(root,{binding,request,download=localDownload,nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('')}={}){
    if(!root||typeof binding!=='function'||typeof request!=='function'||typeof download!=='function')throw Error('Invalid private export host');
    const node=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id='studio-private-export-'+id;if(text!==undefined)e.textContent=text;return e;};
    const button=(id,text,fn)=>{const e=node('button',id,text);e.type='button';e.addEventListener('click',fn);return e;};
    const heading=node('h3','title','Export selected private records');root.setAttribute('aria-labelledby',heading.id);
    const intro=node('p','intro','Your saved facts and offline handoff notes in this Company context. You choose each record. Conversation history, connected drafts and work are not included.');intro.className='note';
    const inspectButton=button('inspect','Inspect records for export',()=>send('inspect'));
    const panel=node('section','selection');panel.hidden=true;
    const coverage=node('p','coverage','');coverage.className='note';
    const list=node('div','list');list.className='private-export-list';
    const chosen=node('p','chosen','');chosen.setAttribute('role','status');chosen.className='private-export-count';
    const caveat=node('p','caveat','This creates a private JSON file on your device. Keep it secure; your file and download history are separate copies. VANCE cannot erase them for you. Nothing is uploaded, imported or sent.');caveat.className='note';
    const controls=node('div','controls');controls.className='controls';const save=button('download','Download selected JSON',()=>send('download'));save.className='primary';const close=button('close','Close export',retire);controls.append(save,close);
    panel.append(coverage,list,chosen,caveat,controls);
    const status=node('p','status','');status.className='note';status.setAttribute('role','status');root.replaceChildren(heading,intro,inspectButton,panel,status);
    const container=root.closest?.('details')||null;
    let currentBinding=null,records=[],selected=new Set(),views=[],opened=false,pending=null,timer=null,ended=false;
    function current(){if(ended||document.hidden||document.visibilityState!=='visible'||(container&&!container.open))return null;try{const b=binding();return bound(b)?{...b}:null;}catch{return null;}}
    function clear(){if(timer!==null)clearTimeout(timer);timer=null;records=[];selected=new Set();views=[];opened=false;pending=null;list.replaceChildren();coverage.textContent=status.textContent=chosen.textContent='';}
    function retire(){clear();sync();}
    function sync(){const b=current();if(!same(b,currentBinding))clear();currentBinding=b;render();return b;}
    function render(){const b=currentBinding;root.hidden=!b;inspectButton.hidden=opened;inspectButton.disabled=!b||!!pending||opened;panel.hidden=!b||!opened;save.disabled=!b||!opened||!!pending||selected.size===0;close.disabled=!b;chosen.textContent=opened?`${selected.size} selected · ${records.length} available`:'';
      for(const v of views){v.checkbox.checked=selected.has(v.ref);v.checkbox.disabled=!!pending||!b;v.text.hidden=!selected.has(v.ref);}}
    function display(items,more){records=items;selected=new Set();views=[];opened=true;list.replaceChildren();coverage.textContent=more?'Only a bounded set of up to 20 proven saved facts is shown; other facts may exist.':'Only current proven saved facts and local handoff notes are included.';
      for(const item of items){const card=node('section','');card.className='private-export-record';const label=node('label','');label.className='private-export-record-label';const check=node('input','');check.type='checkbox';const identity=node('span','',`${item.kind==='fact'?'Saved fact':'Handoff note'} · ${item.kind==='fact'?item.name:item.subject}`);label.append(check,identity);
        const stamp=node('p','',`Saved · ${item.saved_at}`);stamp.className='note';const exact=node('pre','',item.kind==='fact'?item.content:item.body);exact.className='private-export-exact';exact.hidden=true;
        check.addEventListener('change',()=>{const wanted=check.checked;if(!sync()||pending||!records.includes(item)){render();return;}if(wanted)selected.add(item.ref);else selected.delete(item.ref);render();});
        card.append(label,stamp,exact);list.append(card);views.push({ref:item.ref,checkbox:check,text:exact});}
      if(!items.length)coverage.textContent='No eligible saved records in this context.';
    }
    function send(operation){const b=sync();if(!b||pending||operation==='download'&&(!opened||!selected.size))return;const id=nonce();if(!hex(id,24))return;
      const picked=operation==='download'?records.filter(r=>selected.has(r.ref)):[];const refs=picked.map(r=>r.ref);
      const ticket=Object.freeze({binding:b,request:id,operation,refs,picked});pending=ticket;status.textContent=operation==='inspect'?'Reading current local records…':'Rechecking selected local records…';render();
      let ok=false;try{ok=request({type:'studio-private-context-export',operation,request:id,scope:b.scope,generation:b.generation,...(operation==='download'?{selected:refs}:{})})===true;}catch{}
      if(!ok){pending=null;status.textContent='Local export unavailable.';render();return;}
      timer=setTimeout(()=>{if(pending!==ticket)return;clear();status.textContent='Local result not confirmed. Inspect again; nothing was downloaded or replayed.';render();},8000);
    }
    function receive(value){const b=sync(),ticket=pending;if(!b||!ticket||!same(b,ticket.binding)||value?.request!==ticket.request||value.scope!==b.scope||value.generation!==b.generation)return false;
      clearTimeout(timer);timer=null;pending=null;const r=value.result;
      const unavailable=()=>{clear();status.textContent='Records unavailable or changed. Inspect again. Nothing was downloaded.';render();return false;};
      if(!r||r.version!==version||r.context!==b.context||!instant(r.checked_at))return unavailable();
      if(ticket.operation==='inspect'&&r.status==='inspected'&&keys(r,'checked_at,context,facts_more,records,status,version')&&Array.isArray(r.records)&&r.records.length<=36&&r.records.every(v=>record(v))&&new Set(r.records.map(v=>v.ref)).size===r.records.length&&r.records.filter(v=>v.kind==='fact').length<=20&&r.records.filter(v=>v.kind==='note').length<=16&&typeof r.facts_more==='boolean'){
        display(r.records,r.facts_more);status.textContent='Choose records individually to review the exact values.';render();return true;}
      if(ticket.operation==='download'&&r.status==='download-ready'&&keys(r,'checked_at,context,payload,selected,status,version')&&Array.isArray(r.selected)&&r.selected.length===ticket.refs.length&&r.selected.every((ref,i)=>ref===ticket.refs[i])&&keys(r.payload,'context,exported_at,records,version')&&r.payload.version===version&&r.payload.context===b.context&&r.payload.exported_at===r.checked_at&&Array.isArray(r.payload.records)&&r.payload.records.length===ticket.picked.length&&r.payload.records.every((item,i)=>equalRecord(item,withoutRef(ticket.picked[i])))){
        let ok=false;try{ok=download(r.payload,b.context)===true;}catch{}status.textContent=ok?'Local download requested. Your browser controls the saved file. Nothing was uploaded or sent.':'Download unavailable. No delivery was attempted.';render();return ok;}
      return unavailable();
    }
    document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());container?.addEventListener('toggle',()=>container.open?sync():retire());window.addEventListener('pagehide',()=>{ended=true;retire();});
    sync();return Object.freeze({sync,receive,retire,end(){ended=true;retire();}});
  }
  window.VancePrivateContextExport=Object.freeze({mount});
})();
