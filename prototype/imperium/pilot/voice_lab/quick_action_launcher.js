/* Navigation and editable examples only; no workflow, execution or persistence. */
(()=>{
  'use strict';
  function create({document:doc,trigger,region,search,list,empty,status,close,binding,entries}){
    let opened=null,previousFocus=null,paintRevision=0,signature='',rendered=[];
    const same=(a,b)=>!!a&&!!b&&a.scope===b.scope&&a.mode===b.mode;
    const current=()=>{try{const b=binding();return b&&Number.isSafeInteger(b.scope)&&b.scope>=0&&['normal','offline','company'].includes(b.mode)?{scope:b.scope,mode:b.mode}:null;}catch{return null;}};
    const available=b=>{try{return b?entries(b).filter(x=>x&&typeof x.id==='string'&&typeof x.title==='string'&&typeof x.note==='string'&&typeof x.go==='function'):[];}catch{return [];}};
    function dismiss(restore=false){
      const focus=previousFocus;opened=null;previousFocus=null;paintRevision++;signature='';rendered=[];
      search.value='';list.replaceChildren();status.textContent='';empty.hidden=true;region.hidden=true;trigger.setAttribute('aria-expanded','false');
      if(restore&&focus?.isConnected&&!focus.closest('[hidden]')&&!focus.disabled)focus.focus({preventScroll:true});
    }
    function activate(id,revision,ticket){
      if(opened!==ticket||revision!==paintRevision)return;
      const now=current();if(!same(opened,now)){sync();return;}
      const entry=available(now).find(x=>x.id===id);if(!entry){paint();return;}
      dismiss(false);entry.go();
    }
    function paint(){
      if(!opened)return;
      const now=current();if(!same(now,opened)){dismiss();return;}
      const query=search.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
      const rows=available(now).filter(x=>query.every(term=>`${x.title} ${x.note} ${x.keywords||''}`.toLocaleLowerCase().includes(term)));
      signature=available(now).map(x=>x.id).join('|');
      const revision=++paintRevision,ticket=opened;rendered=[];list.replaceChildren();
      for(const entry of rows){
        const button=doc.createElement('button');button.type='button';button.className='quick-action-item';button.dataset.quickAction=entry.id;
        const title=doc.createElement('strong'),note=doc.createElement('small'),mark=doc.createElement('span');
        title.textContent=entry.title;note.textContent=entry.note;mark.textContent=entry.kind==='draft'?'↳':'↗';mark.className='quick-action-mark';mark.setAttribute('aria-hidden','true');
        button.append(title,note,mark);button.addEventListener('click',()=>activate(entry.id,revision,ticket));list.append(button);rendered.push(button);
      }
      empty.hidden=rows.length>0;status.textContent=`${rows.length} ${rows.length===1?'action':'actions'}`;
    }
    function sync(){
      const now=current();trigger.disabled=!now||!available(now).length;
      if(opened&&!same(now,opened)){dismiss();return;}
      if(opened&&available(now).map(x=>x.id).join('|')!==signature)paint();
    }
    function show(){
      sync();const now=current();if(trigger.disabled||!now)return false;
      if(opened){dismiss(true);return true;}
      previousFocus=doc.activeElement||trigger;opened=Object.freeze({...now});region.hidden=false;trigger.setAttribute('aria-expanded','true');
      search.value='';paint();region.scrollIntoView({block:'nearest',behavior:'instant'});search.focus({preventScroll:true});return true;
    }
    trigger.addEventListener('click',show);close.addEventListener('click',()=>dismiss(true));search.addEventListener('input',paint);
    doc.addEventListener('keydown',event=>{
      if((event.ctrlKey||event.metaKey)&&!event.altKey&&!event.shiftKey&&event.key.toLowerCase()==='k'){
        if(show())event.preventDefault();return;
      }
      if(!opened)return;
      if(event.key==='Escape'&&(region.contains(event.target)||event.target===trigger)){event.preventDefault();dismiss(true);return;}
      if(!region.contains(event.target))return;
      if(event.key==='Enter'&&event.target===search&&rendered.length){event.preventDefault();rendered[0].click();return;}
      const index=rendered.indexOf(event.target);
      if(event.key==='ArrowDown'&&(event.target===search||index>=0)&&rendered.length){event.preventDefault();rendered[Math.min(rendered.length-1,index+1)].focus();}
      if(event.key==='ArrowUp'&&index>=0){event.preventDefault();(index===0?search:rendered[index-1]).focus();}
    });
    doc.addEventListener('visibilitychange',()=>{if(doc.hidden)dismiss();sync();});
    window.addEventListener('pagehide',()=>dismiss());
    dismiss();sync();return Object.freeze({sync,dismiss});
  }
  window.VanceQuickActionLauncher=Object.freeze({create});
})();
