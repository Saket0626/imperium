/* An optional local writing space. No socket, model, draft store, or sender. */
(()=>{
  'use strict';
  const fields=Object.freeze([
    ['greeting','Greeting (optional)','Hi …'],
    ['update','What you would like to share','Something you want to tell them, in your own words'],
    ['question','A question, if you want one','Something you would like to hear about'],
    ['closing','Closing (optional)','What you want to say before signing off'],
  ]);
  const bound=v=>v!==null&&typeof v==='object'&&Object.keys(v).sort().join(',')==='generation,scope'&&
    Number.isSafeInteger(v.scope)&&v.scope>=0&&Number.isSafeInteger(v.generation)&&v.generation>=0;
  const same=(a,b)=>bound(a)&&bound(b)&&a.scope===b.scope&&a.generation===b.generation;
  const literal=v=>typeof v==='string'&&v.length<=400&&!/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(v);

  function mount(root,{binding,copy=typeof navigator!=='undefined'&&navigator.clipboard?.writeText?
      value=>navigator.clipboard.writeText(value):null}={}){
    if(!root||typeof root.replaceChildren!=='function'||typeof binding!=='function')throw Error('Invalid temporary letter host');
    const node=(tag,id,label)=>{const e=document.createElement(tag);if(id)e.id='studio-company-letter-'+id;if(label!==undefined)e.textContent=label;return e;};
    const heading=node('h3','title','Write to someone');
    root.setAttribute('aria-labelledby',heading.id);
    const note=node('p','note','Optional private writing space · Local to this page · Nothing is queued or sent');note.className='note';
    const hint=node('p','hint','Write any parts you want. Your words are joined in order with blank lines; nothing is inferred or generated. Leaving this space clears it.');hint.className='note';
    const start=node('button','start','Start a local note');start.type='button';
    const editor=node('section','editor');editor.hidden=true;
    const inputs=fields.map(([id,label,placeholder])=>{
      const field=node('textarea',id);field.rows=2;field.maxLength=400;field.autocomplete='off';field.spellcheck=false;
      field.placeholder=placeholder;field.setAttribute('aria-describedby',hint.id);
      const wrapper=node('label',id+'-label',label);wrapper.className='stacked-label';wrapper.htmlFor=field.id;wrapper.append(field);editor.append(wrapper);return field;
    });
    const output=node('textarea','output');output.rows=5;output.readOnly=true;output.autocomplete='off';output.spellcheck=false;
    const outputLabel=node('label','output-label','Your exact note');outputLabel.className='stacked-label';outputLabel.htmlFor=output.id;outputLabel.append(output);editor.append(outputLabel);
    const caution=node('p','clipboard-note','Copy only if you want to take your note elsewhere. The device clipboard may keep it after this writing space clears.');caution.className='note';
    const controls=node('div','controls');controls.className='controls';
    const copyButton=node('button','copy','Copy exact note');copyButton.type='button';copyButton.className='primary';
    const select=node('button','select','Select note');select.type='button';
    const close=node('button','clear','Clear writing space');close.type='button';controls.append(copyButton,select,close);
    const status=node('p','status');status.className='note';status.setAttribute('role','status');
    editor.append(caution,controls,status);root.replaceChildren(heading,note,hint,start,editor);
    const container=root.closest?.('details')||null;
    let selected=null,revision=0,pending=false,ended=false;
    function current(){
      if(ended||document.hidden||document.visibilityState!=='visible'||(container&&!container.open))return null;
      try{const b=binding();return bound(b)?{...b}:null;}catch{return null;}
    }
    function clear(){selected=null;revision++;pending=false;for(const input of inputs)input.value='';output.value='';status.textContent='';}
    function sync(){
      const now=current();if(selected&&!same(now,selected))clear();
      root.hidden=now===null;start.disabled=now===null||selected!==null;editor.hidden=selected===null||now===null;
      for(const input of inputs)input.disabled=editor.hidden;
      copyButton.disabled=editor.hidden||!output.value||pending||typeof copy!=='function';select.disabled=editor.hidden||!output.value;close.disabled=editor.hidden;
      return now;
    }
    function retire(){clear();sync();}
    function edited(){
      const now=sync();if(!selected||!same(now,selected))return;
      revision++;pending=false;status.textContent='';
      const pieces=inputs.map(input=>input.value);
      if(!pieces.every(literal)){output.value='';status.textContent='Keep each part to 400 characters of ordinary text.';}
      else output.value=pieces.filter(v=>v!=='').join('\n\n');
      sync();
    }
    start.addEventListener('click',()=>{const now=sync();if(!now||selected!==null)return;clear();selected=now;sync();inputs[0].focus?.();});
    for(const input of inputs)input.addEventListener('input',edited);
    close.addEventListener('click',retire);
    select.addEventListener('click',()=>{if(!sync()||select.disabled)return;output.focus?.();output.select?.();status.textContent='Selected. Use your device copy command if you want.';});
    copyButton.addEventListener('click',()=>{
      const now=sync();if(!now||copyButton.disabled||!same(now,selected))return;
      const exact=inputs.map(input=>input.value);
      if(!exact.every(literal)||exact.filter(v=>v!=='').join('\n\n')!==output.value||!output.value)return;
      const ticket=++revision;pending=true;status.textContent='Copying only the visible note…';sync();
      const settle=ok=>{if(ticket!==revision||!same(current(),selected))return;pending=false;status.textContent=ok?'Copied locally. Nothing was sent.':'Copy was unavailable. Select the note to copy it manually.';sync();};
      try{Promise.resolve(copy(output.value)).then(()=>settle(true),()=>settle(false));}catch{settle(false);}
    });
    document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());
    container?.addEventListener('toggle',()=>container.open?sync():retire());
    window.addEventListener('pagehide',()=>{ended=true;retire();});
    sync();return Object.freeze({sync,retire,end(){ended=true;retire();}});
  }
  window.VanceCompanyLetterPanel=Object.freeze({mount});
})();
