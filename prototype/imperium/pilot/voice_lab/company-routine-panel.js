/* One private literal routine; progress is voluntary page RAM, never a log. */
(()=>{'use strict';
  const version='studio-company-routine-v1',hex=(v,n)=>typeof v==='string'&&v.length===n&&/^[0-9a-f]+$/.test(v),serial=v=>Number.isSafeInteger(v)&&v>=0;
  const literal=(v,n)=>typeof v==='string'&&v.trim()===v&&v.length>0&&!/[\u0000-\u001f\u007f-\u009f]/.test(v)&&new TextEncoder().encode(v).length<=n;
  const keys=(v,s)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const bound=v=>keys(v,'context,generation,scope')&&['personal','habitat'].includes(v.context)&&serial(v.generation)&&serial(v.scope);
  const same=(a,b)=>bound(a)&&bound(b)&&a.context===b.context&&a.generation===b.generation&&a.scope===b.scope;
  const valid=(title,steps)=>literal(title,100)&&Array.isArray(steps)&&steps.length>=2&&steps.length<=8&&steps.every(x=>literal(x,180))&&new TextEncoder().encode(JSON.stringify(steps)).length<=1800;
  const record=v=>keys(v,'digest,saved_at,steps,title')&&hex(v.digest,64)&&valid(v.title,v.steps)&&typeof v.saved_at==='string'&&v.saved_at.length<=40&&Number.isFinite(Date.parse(v.saved_at));
  const nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
  function mount(root,{binding,request,otherActivity=()=>false}){
    const node=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id='studio-company-routine-'+id;if(text!==undefined)e.textContent=text;return e;};
    const button=(id,label,fn)=>{const e=node('button',id,label);e.type='button';e.addEventListener('click',fn);return e;};
    const title=node('h3','heading','My quiet routine');root.setAttribute('aria-labelledby',title.id);
    const intro=node('p','intro','Create a reusable personal ritual in this Company context, such as reading or writing home. No schedule, notifications, tracking or operational instructions.');intro.className='note';
    const open=button('open','Open my routine',()=>send('inspect'));
    const body=node('div','body');body.hidden=true;
    const saved=node('section','saved');saved.hidden=true;
    const savedTitle=node('h4','title'),savedTime=node('p','updated');savedTime.className='note';
    const list=node('ol','steps');list.className='routine-steps';
    const start=button('start','Walk through routine',()=>{if(!sync()||other()||pending||!routine||editorOpen||active!==null)return;active=0;status.textContent='';render();next.focus?.();});start.className='primary';
    const edit=button('edit','Edit routine',()=>{if(!sync()||pending||active!==null)return;setupEditor(routine);render();name.focus?.();});
    const erase=button('erase','Delete routine',()=>{if(!sync()||pending||!routine||active!==null)return;confirm=true;render();});
    const actions=node('div','actions');actions.className='routine-actions';actions.append(start,edit,erase);
    const deletion=node('section','deletion');deletion.hidden=true;deletion.append(node('p','','Delete this exact saved ritual from the current Company context?'),button('delete-confirm','Delete saved routine',()=>{if(confirm&&routine)send('delete',{expected:routine.digest});}),button('delete-cancel','Keep routine',()=>{confirm=false;render();}));
    saved.append(savedTitle,savedTime,list,actions,deletion);
    const empty=node('p','empty','No routine saved in this context.');empty.className='note';const create=button('create','Create my routine',()=>{if(!sync()||pending||routine)return;setupEditor(null);render();name.focus?.();});
    const editor=node('section','editor');editor.hidden=true;
    const label=node('label','name-label','Routine name');label.className='stacked-label';const name=node('input','name');name.maxLength=100;name.autocomplete='off';label.htmlFor=name.id;label.append(name);
    const fields=node('div','fields');fields.className='routine-field-list';
    const editorActions=node('div','editor-actions');editorActions.className='routine-actions';
    const add=button('add','Add a step',()=>{if(!sync()||!editorOpen||pending||inputs.length>=8)return;addInput('');render();inputs.at(-1)?.focus?.();});
    const remove=button('remove','Remove last step',()=>{if(!sync()||!editorOpen||pending||inputs.length<=2)return;inputs.pop().parentElement.remove();render();});
    const save=button('save','Save routine locally',()=>{if(!sync()||!editorOpen||pending||!valid(name.value,inputs.map(e=>e.value)))return;send('save',{expected:routine?.digest??null,title:name.value,steps:inputs.map(e=>e.value)});});save.className='primary';
    const discard=button('discard','Cancel edit',()=>{editorOpen=false;clearEditor();render();});editorActions.append(add,remove,save,discard);editor.append(label,fields,editorActions);
    const walk=node('section','walk');walk.className='routine-walk';walk.hidden=true;
    const count=node('p','count');count.className='eyebrow';const step=node('p','step');step.className='routine-current-step';
    const advance=(done)=>{if(!sync()||active===null||!routine||other())return;active++;if(active>=routine.steps.length){active=null;status.textContent='Routine ended. Your walkthrough progress was not logged.';render();start.focus?.();return;}status.textContent=done?'Moved to the next step.':'Skipped this step.';render();};
    const next=button('next','Done · next',()=>advance(true));next.className='primary';const skip=button('skip','Skip step',()=>advance(false));const finish=button('finish','End routine',()=>{active=null;status.textContent='Routine ended. No progress was saved.';render();start.focus?.();});const walkActions=node('div','walk-actions');walkActions.className='routine-actions';walkActions.append(next,skip,finish);walk.append(count,step,walkActions);
    const close=button('close','Close routine',()=>{retire();});body.append(empty,create,saved,editor,walk,close);
    const status=node('p','status','');status.className='note';status.setAttribute('role','status');root.replaceChildren(title,intro,open,body,status);
    const container=root.closest('details');let last=null,pending=null,timer=null,routine=null,opened=false,editorOpen=false,confirm=false,active=null,ended=false,inputs=[];
    function current(){if(ended||document.hidden||document.visibilityState!=='visible'||(container&&!container.open))return null;try{const b=binding();return bound(b)?{...b}:null;}catch{return null;}}
    function other(){try{return otherActivity()!==false;}catch{return true;}}
    function clearEditor(){name.value='';fields.replaceChildren();inputs=[];}
    function addInput(value){const i=inputs.length+1,lab=node('label','step-label-'+i,`Step ${i}`);lab.className='stacked-label';const input=node('input','step-'+i);input.maxLength=180;input.autocomplete='off';input.value=value;lab.htmlFor=input.id;lab.append(input);fields.append(lab);inputs.push(input);input.addEventListener('input',render);}
    function setupEditor(value){clearEditor();editorOpen=true;confirm=false;name.value=value?.title??'';for(const part of value?.steps??['',''])addInput(part);}
    name.addEventListener('input',render);
    function clear(){if(timer!==null)clearTimeout(timer);timer=null;pending=null;routine=null;opened=editorOpen=confirm=false;active=null;clearEditor();savedTitle.textContent=savedTime.textContent=count.textContent=step.textContent=status.textContent='';list.replaceChildren();}
    function render(){const b=current(),blocked=!b||!!pending||other();root.hidden=!b;open.hidden=opened;open.disabled=blocked||opened;body.hidden=!b||!opened;
      empty.hidden=!opened||!!routine||editorOpen;create.hidden=empty.hidden;create.disabled=blocked;
      saved.hidden=!opened||!routine||editorOpen||active!==null;editor.hidden=!opened||!editorOpen;const hideWalk=!opened||active===null;if(walk.hidden!==hideWalk)walk.hidden=hideWalk;deletion.hidden=!confirm||!routine||saved.hidden;
      start.disabled=edit.disabled=erase.disabled=blocked||confirm;save.disabled=blocked||!editorOpen||!valid(name.value,inputs.map(e=>e.value));add.disabled=blocked||inputs.length>=8;remove.disabled=blocked||inputs.length<=2;
      for(const e of [name,...inputs])e.disabled=blocked;discard.disabled=!!pending;next.disabled=skip.disabled=finish.disabled=blocked||active===null;
      if(routine&&active!==null){count.textContent=`Step ${active+1} of ${routine.steps.length}`;step.textContent=routine.steps[active];}else{count.textContent='';step.textContent='';}
      if(b&&other()&&!opened)status.textContent='Finish the other local activity first.';
    }
    function sync(){const b=current();if(!same(b,last)||opened&&other())clear();last=b;render();return b;}
    function retire(){clear();sync();}
    function display(v){routine=v;savedTitle.textContent=v?.title??'';savedTime.textContent=v?`Saved locally · ${v.saved_at}`:'';list.replaceChildren(...(v?.steps??[]).map(x=>node('li','',x)));}
    function send(operation,fields={}){const b=sync();if(!b||pending||other())return;const id=nonce(),ticket={b,id,operation,fields};pending=ticket;status.textContent='Checking local journal…';render();let ok=false;try{ok=request({type:'studio-company-routine',operation,scope:b.scope,generation:b.generation,request:id,...fields})===true;}catch{}if(!ok){clear();render();return;}timer=setTimeout(()=>{if(pending!==ticket)return;clear();status.textContent='Result not confirmed. Open the routine again to check; nothing was retried.';render();},8000);}
    function receive(v){const b=sync(),t=pending;if(!b||!t||v.request!==t.id||v.scope!==b.scope||v.generation!==b.generation||!same(b,t.b))return false;
      clearTimeout(timer);timer=null;pending=null;const r=v.result;const failed=()=>{clear();status.textContent=r?.status==='changed'?'Saved routine changed. Open it again to review.':'Routine unavailable. Open it again to check.';render();return false;};
      if(!r||r.version!==version||r.context!==b.context)return failed();
      if(t.operation==='inspect'&&r.status==='inspected'&&(r.routine===null||record(r.routine))){opened=true;display(r.routine);status.textContent='Current exact local routine.';render();return true;}
      if(t.operation==='save'&&r.status==='saved'&&record(r.routine)&&r.routine.title===t.fields.title&&JSON.stringify(r.routine.steps)===JSON.stringify(t.fields.steps)){opened=true;editorOpen=confirm=false;clearEditor();display(r.routine);status.textContent='Saved locally. No reminder or activity tracking.';render();return true;}
      if(t.operation==='delete'&&r.status==='deleted'&&r.digest===t.fields.expected){opened=true;editorOpen=confirm=false;clearEditor();display(null);status.textContent='Saved routine removed from this context.';render();return true;}
      return failed();}
    document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());container?.addEventListener('toggle',()=>container.open?sync():retire());window.addEventListener('pagehide',()=>{ended=true;retire();});sync();
    return Object.freeze({sync,receive,retire,end(){ended=true;retire();}});
  }
  globalThis.VanceCompanyRoutine=Object.freeze({mount});
})();
