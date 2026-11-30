/* Separate explicitly saved offline notes. No send, address or work approval. */
(()=>{
  'use strict';
  const version='studio-offline-handoff-v1',hex=(v,n)=>typeof v==='string'&&v.length===n&&/^[0-9a-f]+$/.test(v);
  const keys=(v,expected)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===expected;
  const literal=(v,n)=>typeof v==='string'&&v.trim().length>0&&new TextEncoder().encode(v).length<=n&&!/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/.test(v);
  const note=(v,full=false)=>keys(v,full?'body,digest,id,saved_at,subject':'digest,id,saved_at,subject')&&hex(v.id,32)&&hex(v.digest,64)&&literal(v.subject,120)&&!/[\r\n\t]/.test(v.subject)&&typeof v.saved_at==='string'&&v.saved_at.length<=40&&Number.isFinite(Date.parse(v.saved_at))&&(!full||literal(v.body,480));
  const bound=v=>keys(v,'context,generation,offline,online,scope')&&Number.isSafeInteger(v.scope)&&v.scope>=0&&Number.isSafeInteger(v.generation)&&v.generation>=0&&['personal','habitat'].includes(v.context)&&typeof v.offline==='boolean'&&typeof v.online==='boolean'&&!(v.offline&&v.online);
  const same=(a,b)=>bound(a)&&bound(b)&&a.scope===b.scope&&a.generation===b.generation&&a.context===b.context&&a.offline===b.offline&&a.online===b.online;
  function mount(root,{binding,request,copyToEditor,nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('')}={}){
    if(!root||typeof binding!=='function'||typeof request!=='function'||typeof copyToEditor!=='function')throw Error('Invalid offline handoff host');
    const node=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id='studio-offline-handoff-'+id;if(text!==undefined)e.textContent=text;return e;};
    const button=(id,text,fn)=>{const e=node('button',id,text);e.type='button';e.addEventListener('click',fn);return e;};
    const heading=node('h3','title','Notes for reconnect');root.setAttribute('aria-labelledby',heading.id);
    const description=node('p','description','');description.className='note';
    const launch=button('inspect','Inspect local notes',()=>{if(sync())send('list');});launch.setAttribute('aria-expanded','false');
    const panel=node('section','body');panel.hidden=true;
    const listLabel=node('label','list-label','Saved local notes');listLabel.className='stacked-label';const select=node('select','list');listLabel.htmlFor=select.id;listLabel.append(select);
    const menu=node('div','menu');menu.className='controls';const open=button('open','Open note',()=>{const n=notes.find(x=>x.id===select.value);if(n)send('get',{id:n.id,digest:n.digest});});
    const add=button('new','New offline note',()=>{if(!sync()||pending||!currentBinding?.offline)return;selected=null;editorOpen=true;subject.value=body.value='';confirm=false;status.textContent='Write a literal note. No address or send action.';render();subject.focus?.();});
    const close=button('close','Close',retire);menu.append(open,add,close);
    const editor=node('section','editor');editor.hidden=true;
    const subject=node('input','subject');subject.maxLength=120;subject.autocomplete='off';subject.spellcheck=false;const subjectLabel=node('label','subject-label','Subject');subjectLabel.className='stacked-label';subjectLabel.htmlFor=subject.id;subjectLabel.append(subject);
    const body=node('textarea','text');body.maxLength=480;body.rows=5;body.autocomplete='off';body.spellcheck=false;const bodyLabel=node('label','text-label','Your exact message');bodyLabel.className='stacked-label';bodyLabel.htmlFor=body.id;bodyLabel.append(body);
    const saved=node('p','saved');saved.className='note';
    const actions=node('div','actions');actions.className='controls';
    const save=button('save','Save locally',()=>{if(!sync()||!editorOpen||pending||!currentBinding?.offline||!literal(subject.value,120)||!literal(body.value,480)||/[\r\n\t]/.test(subject.value))return;const fields={subject:subject.value,body:body.value};send(selected?'update':'save',selected?{...fields,id:selected.id,digest:selected.digest}:fields);});save.className='primary';
    const copy=button('transfer','Copy into blank home editor ↗',()=>{if(selected&&currentBinding?.online)send('transfer',{id:selected.id,digest:selected.digest});});
    const deleteButton=button('delete','Review delete',()=>{if(sync()&&exactSelected()&&!pending){confirm=true;render();}});
    const deletePanel=node('div','delete-panel');deletePanel.hidden=true;deletePanel.append(node('p','','Delete this exact local note? This does not cancel or remove any separate home draft, sent message or backup.'));
    const deleteConfirm=button('delete-confirm','Delete exact note',()=>{if(confirm&&exactSelected())send('delete',{id:selected.id,digest:selected.digest});});deleteConfirm.className='outline-danger';
    const cancelDelete=button('delete-cancel','Cancel',()=>{confirm=false;render();});deletePanel.append(deleteConfirm,cancelDelete);
    actions.append(save,copy,deleteButton);editor.append(saved,subjectLabel,bodyLabel,actions,deletePanel);
    panel.append(listLabel,menu,editor);const status=node('p','status','');status.className='note';status.setAttribute('role','status');root.replaceChildren(heading,description,launch,panel,status);
    const container=root.closest?.('details')||null;
    let currentBinding=null,pending=null,timer=null,notes=[],selected=null,editorOpen=false,opened=false,confirm=false,ended=false;
    function current(){if(ended||document.hidden||document.visibilityState!=='visible'||(container&&!container.open))return null;try{const b=binding();return bound(b)?b:null;}catch{return null;}}
    function clear(){if(timer!==null)clearTimeout(timer);timer=null;pending=null;notes=[];selected=null;editorOpen=opened=confirm=false;subject.value=body.value='';saved.textContent=status.textContent='';select.replaceChildren();}
    function retire(){clear();sync();}
    function exactSelected(){return !!selected&&subject.value===selected.subject&&body.value===selected.body;}
    function sync(){const b=current();if(!same(b,currentBinding))clear();currentBinding=b;render();return b;}
    function render(){const b=currentBinding,blocked=!b||!!pending;root.hidden=!b;launch.disabled=blocked||opened;launch.hidden=opened;launch.setAttribute('aria-expanded',String(opened));panel.hidden=!b||!opened;editor.hidden=!opened||!editorOpen;
      description.textContent=b?.offline?'Local subject and message only. Saved for this Company context; nothing is queued for automatic sending.':'Inspect notes explicitly saved offline in this same Company context. Copying never saves, reviews or sends a home draft.';
      select.disabled=blocked||!notes.length;open.disabled=blocked||!notes.some(x=>x.id===select.value);add.disabled=blocked||!b?.offline;add.hidden=!b?.offline;close.disabled=!b;subject.readOnly=body.readOnly=!b?.offline;subject.disabled=body.disabled=blocked;
      save.hidden=!b?.offline;save.disabled=blocked||!editorOpen||!b?.offline;copy.hidden=b?.offline||!selected;copy.disabled=blocked||!exactSelected()||!b?.online;deleteButton.disabled=blocked||!exactSelected();deleteButton.hidden=!selected;deletePanel.hidden=!confirm||!exactSelected();deleteConfirm.disabled=blocked||!confirm||!exactSelected();cancelDelete.disabled=blocked;
      saved.textContent=selected?`Saved locally · ${selected.saved_at}`:'';
    }
    function fill(items){notes=items;select.replaceChildren();for(const n of notes){const option=node('option','',n.subject);option.value=n.id;select.append(option);}if(selected)select.value=selected.id;}
    function send(operation,fields={}){const b=sync();if(!b||pending)return;const id=nonce();if(!hex(id,24))return;
      const ticket=Object.freeze({binding:b,request:id,operation,fields:Object.freeze({...fields})});pending=ticket;status.textContent='Checking local journal…';render();
      let accepted=false;try{accepted=request({type:'studio-offline-handoff',operation,request:id,scope:b.scope,generation:b.generation,...fields})===true;}catch{}
      if(!accepted){pending=null;status.textContent='Local request unavailable.';render();return;}
      timer=setTimeout(()=>{if(pending!==ticket)return;clear();status.textContent='Local result was not confirmed. Inspect again; nothing is replayed.';render();},8000);
    }
    function receive(v){const b=sync(),ticket=pending;if(!ticket||!b||!same(b,ticket.binding)||v?.request!==ticket.request||v.scope!==b.scope||v.generation!==b.generation)return false;
      clearTimeout(timer);timer=null;pending=null;const r=v.result,op=ticket.operation;
      const unavailable=()=>{clear();status.textContent='The local note is unavailable or changed. Inspect again.';render();return false;};
      if(!r||!['listed','opened','saved','deleted','transfer-ready'].includes(r.status)||r.version!==version||r.context!==b.context||r.offline!==b.offline||typeof r.transfer!=='boolean')return unavailable();
      if(op==='list'&&r.status==='listed'&&Array.isArray(r.notes)&&r.notes.length<=16&&r.notes.every(n=>note(n))&&new Set(r.notes.map(n=>n.id)).size===r.notes.length){opened=true;fill(r.notes);status.textContent=notes.length?'Choose a saved note.':'No notes saved in this context.';render();return true;}
      if(['get','save','update','transfer'].includes(op)&&r.status===({get:'opened',save:'saved',update:'saved',transfer:'transfer-ready'})[op]&&note(r.note,true)){
        const n=r.note,f=ticket.fields;if(op!=='save'&&n.id!==f.id||['get','transfer'].includes(op)&&n.digest!==f.digest||['save','update'].includes(op)&&(n.subject!==f.subject||n.body!==f.body))return unavailable();
        if(op==='transfer'){let ok=false;try{ok=r.transfer===true&&b.online&&copyToEditor(n,b)===true;}catch{}status.textContent=ok?'Exact text copied into the unsaved home editor. Recipient is blank. Nothing was saved or sent.':'Home editor is not blank or link/context changed. Nothing was copied.';render();return ok;}
        selected=n;editorOpen=true;confirm=false;subject.value=n.subject;body.value=n.body;opened=true;const {body:_body,...summary}=n;fill([summary,...notes.filter(x=>x.id!==n.id)]);status.textContent=op==='get'?'Opened exact local note.':'Saved locally. Nothing is queued or sent.';render();return true;
      }
      if(op==='delete'&&r.status==='deleted'&&r.id===ticket.fields.id&&r.digest===ticket.fields.digest){fill(notes.filter(x=>x.id!==r.id));selected=null;editorOpen=confirm=false;subject.value=body.value='';status.textContent='Local note deleted. Other drafts and work unchanged.';render();return true;}
      return unavailable();
    }
    select.addEventListener('change',()=>render());for(const input of [subject,body])input.addEventListener('input',()=>{confirm=false;render();});document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());container?.addEventListener('toggle',()=>container.open?sync():retire());window.addEventListener('pagehide',()=>{ended=true;retire();});
    sync();return Object.freeze({sync,retire,receive,end(){ended=true;retire();}});
  }
  window.VanceOfflineHandoffPanel=Object.freeze({mount});
})();
