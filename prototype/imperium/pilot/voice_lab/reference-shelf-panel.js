/* Explicit owner-provided local reference notes. Not model memory or a provider. */
(() => {
  'use strict';
  const VERSION='studio-reference-shelf-v1',BASE='studio-reference-shelf-';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const bound=v=>Number.isSafeInteger(v)&&v>=0;
  const positive=v=>bound(v)&&v>0;
  function bytes(v){if(typeof v!=='string')return Infinity;let n=0;for(const c of v){const p=c.codePointAt(0);if(p>=0xd800&&p<=0xdfff)return Infinity;n+=p<0x80?1:p<0x800?2:p<0x10000?3:4;}return n;}
  // Python's Unicode strip semantics for owner-provided fields. Never silently
  // trim a title, source label, search phrase or body before the exact review.
  const ws='\\u0009-\\u000d\\u001c-\\u001f\\u0020\\u0085\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000';
  const allWS=new RegExp('^['+ws+']*$','u'),edgeWS=new RegExp('^['+ws+']|['+ws+']$','u');
  function literal(v,max,{multiline=false,nonblank=false,trimmed=false}={}){return typeof v==='string'&&bytes(v)<=max&&!(multiline?/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/u:/[\u0000-\u001f\u007f-\u009f]/u).test(v)&&(!nonblank||!allWS.test(v))&&(!trimmed||!edgeWS.test(v));}
  const title=v=>literal(v,120,{nonblank:true,trimmed:true}),source=v=>literal(v,160,{nonblank:true,trimmed:true}),text=v=>literal(v,12000,{multiline:true,nonblank:true}),query=v=>literal(v,160);
  function utc(v){return typeof v==='string'&&v.length<=40&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(v)&&v.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,19)===v.slice(0,19);}
  const meta=v=>hex(v.id,32)&&hex(v.digest,64)&&positive(v.revision)&&title(v.title)&&utc(v.updated_at);
  const ownerFields=v=>keys(v,'provenance,source_label,text,title')&&v.provenance==='owner-provided-unverified'&&title(v.title)&&source(v.source_label)&&text(v.text);
  const fullNote=v=>keys(v,'digest,id,provenance,revision,source_label,text,title,updated_at')&&meta(v)&&v.provenance==='owner-provided-unverified'&&source(v.source_label)&&text(v.text);
  function browseView(v,q){
    if(!keys(v,'more,notes,query,version')||v.version!==VERSION||v.query!==q||!query(q)||v.more!==false||!Array.isArray(v.notes)||v.notes.length>32)return null;
    const seen=new Set();for(const row of v.notes){if(!keys(row,q!==''?'digest,id,revision,snippet,source_label,title,updated_at':'digest,id,revision,title,updated_at')||!meta(row)||seen.has(row.id)||q!==''&&(!source(row.source_label)||!literal(row.snippet,160,{multiline:true})))return null;seen.add(row.id);}return v.notes;
  }
  function getView(v,row){return keys(v,'note,version')&&v.version===VERSION&&fullNote(v.note)&&v.note.id===row.id&&v.note.digest===row.digest&&v.note.revision===row.revision&&v.note.title===row.title&&v.note.updated_at===row.updated_at&&(!Object.hasOwn(row,'source_label')||row.source_label===v.note.source_label)?v.note:null;}
  const equalNote=(a,b)=>fullNote(a)&&fullNote(b)&&['id','digest','revision','title','source_label','text','provenance','updated_at'].every(k=>a[k]===b[k]);
  const equalFields=(a,b)=>ownerFields(a)&&!!b&&['title','source_label','text'].every(k=>a[k]===b[k]);
  function reviewView(v,s){
    if(!keys(v,'after,before,expires_in,generation,operation,scope,token,version')||v.version!==VERSION||v.scope!==s.scope||v.generation!==s.generation||v.operation!==s.operation||v.expires_in!==90||!hex(v.token,32))return null;
    if(s.operation==='create')return v.before===null&&equalFields(v.after,s.fields)?v:null;
    if(s.operation==='replace')return equalNote(v.before,s.note)&&equalFields(v.after,s.fields)?v:null;
    if(s.operation==='delete')return equalNote(v.before,s.note)&&v.after===null?v:null;
    return null;
  }
  function resultView(v,s){
    if(keys(v,'status')&&['unavailable','changed','capacity'].includes(v.status))return v.status;
    if(!keys(v,'digest,id,status')||v.status!=={create:'created',replace:'replaced',delete:'deleted'}[s.operation]||!hex(v.id,32))return null;
    if(s.operation!=='create'&&v.id!==s.note?.id)return null;
    return s.operation==='delete'?v.digest===null?v.status:null:hex(v.digest,64)?v.status:null;
  }
  const passageQuestion=v=>literal(v,500,{nonblank:true});
  function extractView(v,n){
    if(keys(v,'status')&&['not-found','unavailable'].includes(v.status))return v;
    return fullNote(n)&&bytes(n.text)<=6000&&keys(v,'digest,id,quote,status')&&v.status==='found'&&v.id===n.id&&v.digest===n.digest&&literal(v.quote,600,{multiline:true,nonblank:true})&&n.text.includes(v.quote)?v:null;
  }
  function create({document:doc,root,request,binding,nonce,setTimer=setTimeout,clearTimer=clearTimeout}){
    if(!root)return null;
    const node=(tag,id,cls,value)=>{const n=doc.createElement(tag);if(id)n.id=BASE+id;if(cls)n.className=cls;if(value!==undefined)n.textContent=value;return n;};
    const button=(id,label,cls,fn)=>{const n=node('button',id,cls,label);n.type='button';n.addEventListener('click',fn);return n;};
    const label=(name,field)=>{const n=node('label','','stacked-label reminder-entry-field');n.append(node('span','','',name),field);return n;};
    const header=node('h3','heading','','Reference shelf'),intro=node('p','','note','Save notes you provide yourself for explicit later reading. Nothing here is automatically recalled, sent, or added to assistant memory. Optional Find a passage uses only the exact open note and your question with the local assistant.');
    const open=button('open','Open reference shelf','',toggle),status=node('p','status','note',''),body=node('div','body','','');
    status.setAttribute('role','status');status.setAttribute('aria-live','polite');open.setAttribute('aria-expanded','false');open.setAttribute('aria-controls',body.id);root.setAttribute('aria-labelledby',header.id);root.replaceChildren(header,intro,open,status,body);body.hidden=true;root.hidden=true;
    let active=null,timer=null;
    function current(){if(doc.hidden||doc.visibilityState==='hidden')return null;const b=binding();return b&&bound(b.scope)&&bound(b.generation)?b:null;}
    const live=(s,b=current())=>!!s&&s===active&&!!b&&s.scope===b.scope&&s.generation===b.generation;
    function stopTimer(){if(timer!==null)clearTimer(timer);timer=null;}
    function wipeEditor(s){if(s?.editor){for(const field of [s.editor.title,s.editor.source,s.editor.text])field.value='';s.editor=null;}}
    function retire({notify=true,message=''}={}){
      const old=active;active=null;stopTimer();body.replaceChildren();body.hidden=true;open.setAttribute('aria-expanded','false');status.textContent=message;
      if(old&&notify){const id=nonce();if(hex(id,24))try{request({type:BASE+'cancel',request:id,scope:old.scope,generation:old.generation});}catch{}}
      if(old){wipeEditor(old);old.rows=null;old.row=null;old.note=null;old.fields=null;old.review=null;old.query='';}
    }
    function sync(){const b=current();root.hidden=!b;open.disabled=!b;if(active&&!live(active,b))retire();else if(active?.phase==='ask'&&b?.canAsk!==true)retire({message:'Local passage selection is unavailable.'});else if(active?.phase==='detail'&&active.canAsk!==(b?.canAsk===true))renderDetail(active,active.note);}
    function deadline(s,ms){stopTimer();timer=setTimer(()=>{if(active===s)retire({message:s.phase==='confirm'?'The saved change could not be confirmed. Reopen the shelf to inspect the current note.':s.phase==='ask'?'The local passage request expired. No exact passage was confirmed.':'The local request or review expired. Reopen the shelf when ready.'});},ms);}
    function send(s,kind,fields,phase,{preserveEditor=false}={}){
      if(!live(s)){retire();return false;}const id=nonce();if(!hex(id,24)||id===s.request){retire();return false;}
      s.request=id;s.phase=phase;let sent=false;try{sent=request({type:BASE+kind,request:id,scope:s.scope,generation:s.generation,...fields})===true;}catch{}
      if(!sent){if(preserveEditor&&live(s)&&s.editor){s.phase='editor';s.request=null;s.fields=null;status.textContent='The exact review request was not sent. Your draft is still here; try again when ready.';return false;}retire({message:phase==='confirm'?'The saved change could not be confirmed. Inspect the current shelf.':'The local shelf is unavailable in this session.'});return false;}deadline(s,8000);return true;
    }
    function closeButton(){return button('close','Close shelf','text-button',()=>{retire();open.focus({preventScroll:true});});}
    function start(q=''){
      const b=current();if(!b||!query(q)){retire();sync();return;}retire();const s={scope:b.scope,generation:b.generation,query:q,request:null,phase:'browse',rows:null,note:null,fields:null,operation:null,review:null};active=s;body.hidden=false;open.setAttribute('aria-expanded','true');status.textContent='Reading local note titles…';body.append(closeButton());send(s,'browse',{query:q},'browse');
    }
    function toggle(){if(active){retire();return;}start();}
    function toolbar(s){
      const search=node('input','query','','');search.type='search';search.maxLength=160;search.autocomplete='off';search.spellcheck=false;search.value=s.query;search.placeholder='Literal title, source or note text';
      const controls=node('div','','controls');const find=button('search','Search notes','',()=>{if(!live(s)||s.phase!=='list')return;if(!query(search.value)){status.textContent='Search is limited to 160 UTF-8 bytes without control characters.';return;}start(search.value);});
      search.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();find.click();}});
      controls.append(find,button('new','New note','primary',()=>{if(live(s)&&s.phase==='list')edit(s,'create');}),closeButton());return [label('Search saved notes',search),controls];
    }
    function timestamp(n){return node('p','','task-meta',`Version ${n.revision} · Updated ${n.updated_at.replace('T',' ').replace(/(?:Z|\+00:00)$/,' UTC')}`);}
    function renderList(s,rows){
      s.phase='list';s.rows=rows;s.note=null;s.fields=null;s.operation=null;s.review=null;body.replaceChildren(...toolbar(s));status.textContent=rows.length?`${rows.length} ${rows.length===1?'note':'notes'}${s.query!==''?' matching your literal search':''}.`:(s.query!==''?'No notes match that literal search.':'No local reference notes saved yet.');
      const ul=node('ul','list','memory-facts');
      for(const row of rows){const li=node('li','','');li.append(node('strong','','',row.title),timestamp(row));if(s.query!=='')li.append(node('p','','note','Owner-provided source: '+row.source_label),node('p','','recent-dialogue-text',row.snippet));const act=node('div','','controls');const get=button('','Open note','',()=>{if(!live(s)||s.phase!=='list'||!s.rows.includes(row))return;s.row=row;s.rows=null;body.replaceChildren(closeButton());status.textContent='Opening the exact saved version…';send(s,'get',{id:row.id,digest:row.digest},'get');});get.setAttribute('aria-label','Open note: '+row.title);act.append(get);li.append(act);ul.append(li);}body.append(ul);
    }
    function noteView(n,{versioned=false,heading=null}={}){
      const part=node('section','','recent-dialogue-pair');if(heading)part.append(node('p','','eyebrow',heading));part.append(node('strong','','',n.title),node('p','','note','Owner-provided source: '+n.source_label));if(versioned)part.append(timestamp(n));part.append(node('p','','recent-dialogue-text',n.text),node('p','','note','Source label supplied by the owner; not independently verified.'));return part;
    }
    function browseBack(s){if(live(s))start(s.query);}
    function renderDetail(s,n,extraction=null){
      wipeEditor(s);s.phase='detail';s.note=n;s.row=null;s.fields=null;s.operation=null;s.review=null;s.canAsk=current()?.canAsk===true;status.textContent='Exact saved note · no independent source verification.';
      const actions=node('div','','controls');actions.append(button('replace','Edit note','',()=>{if(live(s)&&s.phase==='detail')edit(s,'replace');}),button('delete','Review delete','',()=>{if(live(s)&&s.phase==='detail')preview(s,'delete',{id:n.id,digest:n.digest});}),button('back','Back to notes','',()=>browseBack(s)),closeButton());body.replaceChildren(noteView(n,{versioned:true}),actions);
      const section=node('section','passage','reminder-entry-panel');section.append(node('h4','','','Find a passage with VANCE'),node('p','','note','Ask a question about this exact saved note. The local assistant selects literal text only; it does not verify the source or answer from outside the note.'));
      if(bytes(n.text)>6000){section.append(node('p','','note','This note exceeds the 6,000 UTF-8 byte limit for passage selection. You can still read or edit the full note; none of it will be truncated or submitted.'));}
      else if(!s.canAsk){section.append(node('p','','note','Passage selection requires a supported local assistant model. You can still read and edit this note.'));}
      else{
        const q=node('input','question','','');q.type='text';q.maxLength=500;q.autocomplete='off';q.spellcheck=false;q.placeholder='What does this note say about…';
        const find=button('ask','Find exact passage','',()=>ask(s,n,q));section.append(label('Question (up to 500 UTF-8 bytes)',q),find);
        if(extraction?.status==='found')section.append(node('p','','eyebrow','EXACT PASSAGE FROM THIS NOTE'),node('p','','recent-dialogue-text',extraction.quote),node('p','','note','From your owner-provided note: '+n.title+' · Version '+n.revision+'. Not independently verified.'));
        else if(extraction?.status==='not-found')section.append(node('p','','note','No exact passage returned. This does not prove the note has no relevant information.'));
        else if(extraction?.status==='unavailable')section.append(node('p','','note','Local passage selection is unavailable. The exact saved note is still open.'));
      }
      body.append(section);
    }
    function ask(s,n,q){
      if(!live(s)||s.phase!=='detail'||s.note!==n||current()?.canAsk!==true||bytes(n.text)>6000)return;
      if(!passageQuestion(q.value)){status.textContent='Enter a nonblank question within 500 UTF-8 bytes, without control characters.';return;}
      const id=nonce();if(!hex(id,24)||id===s.request){retire();return;}
      const frame={type:BASE+'ask',request:id,scope:s.scope,generation:s.generation,id:n.id,digest:n.digest,question:q.value};
      s.phase='ask';s.request=id;let sent=false;try{sent=request(frame)===true;}catch{}
      if(!sent){if(live(s)){s.phase='detail';s.request=null;status.textContent='Local passage selection is unavailable. Your question is still here.';}return;}
      q.value='';body.replaceChildren(node('p','','note','Looking for an exact passage in your selected note…'),button('ask-cancel','Cancel passage request','',()=>retire()),closeButton());status.textContent='Waiting for the local assistant. No passage has been confirmed.';deadline(s,60000);
    }
    function edit(s,operation){
      s.phase='editor';s.operation=operation;s.review=null;s.fields=null;
      const t=node('input','title','',''),l=node('input','source','',''),v=node('textarea','text','','');t.type=l.type='text';t.maxLength=120;l.maxLength=160;v.maxLength=12000;v.rows=7;for(const field of [t,l,v]){field.autocomplete='off';field.spellcheck=false;}
      if(operation==='replace'){t.value=s.note.title;l.value=s.note.source_label;v.value=s.note.text;}s.editor={title:t,source:l,text:v,initialText:v.value};
      const actions=node('div','','controls');actions.append(button('preview','Preview exact note','primary',()=>{if(!live(s)||s.phase!=='editor'||!s.editor)return;const fields=editorFields(s);if(!fields){status.textContent='Enter a nonblank exact title (120 UTF-8 bytes), source label (160), and note (12,000). No unsupported control characters.';return;}preview(s,operation,fields);}),button('cancel','Cancel','',()=>{if(!live(s)||s.phase!=='editor')return;if(operation==='replace')renderDetail(s,s.note);else browseBack(s);}),closeButton());
      const form=node('section','editor','reminder-entry-panel');form.append(node('h4','','',operation==='replace'?'Edit exact note':'New local note'),label('Title',t),label('Source label (provided by you)',l),label('Note text',v),node('p','','note','Limits: title 120 bytes, source 160 bytes, note 12,000 UTF-8 bytes; title and source must not have surrounding whitespace. Unchanged original text is retained when editing.'),actions);body.replaceChildren(form);status.textContent='Enter literal reference material. It will not be added to assistant recall.';t.focus();
    }
    function editorFields(s){const e=s.editor;if(!e)return null;const value=s.operation==='replace'&&e.text.value===e.initialText?s.note.text:e.text.value;const f={title:e.title.value,source_label:e.source.value,text:value};if(!title(f.title)||!source(f.source_label)||!text(f.text))return null;return s.operation==='replace'?{id:s.note.id,digest:s.note.digest,...f}:f;}
    function preview(s,operation,fields){
      if(!live(s))return;
      // JSON escapes can enlarge a 12k-byte literal note beyond the existing
      // 16k local frame limit. Refuse before clearing the owner's draft.
      const frame={type:BASE+'preview',request:'0'.repeat(24),scope:s.scope,generation:s.generation,operation,fields};
      if(bytes(JSON.stringify(frame))>16000){status.textContent='This exact request exceeds the local 16,000-byte frame limit after JSON escaping. Shorten the note; your draft is still here.';return;}
      s.operation=operation;s.fields=fields;s.review=null;status.textContent='Checking the exact saved change…';
      if(send(s,'preview',{operation,fields},'preview',{preserveEditor:!!s.editor})){wipeEditor(s);body.replaceChildren(closeButton());}
    }
    function renderReview(s,v){
      s.phase='review';s.review=v;body.replaceChildren();const region=node('section','review','reminder-entry-panel');region.append(node('h4','','',s.operation==='delete'?'Review local deletion':s.operation==='replace'?'Review exact replacement':'Review exact new note'));
      if(v.before)region.append(noteView(v.before,{versioned:true,heading:s.operation==='delete'?'DELETE THIS NOTE':'BEFORE'}));if(v.after)region.append(noteView(v.after,{heading:s.operation==='replace'?'AFTER':'SAVE THIS NOTE'}));
      region.append(node('p','','note',s.operation==='delete'?'This removes this exact note from VANCE’s active local reference shelf. It does not delete backups, external copies or independent saved facts.':'Only this exact owner-provided note will be saved. No assistant memory, provider or external transfer is enabled.'));
      const controls=node('div','','controls'),confirm=button('confirm',s.operation==='delete'?'Delete exact note':s.operation==='replace'?'Replace exact note':'Save exact note','primary',()=>apply(s,v)),cancel=button('cancel','Cancel','',()=>retire());controls.append(confirm,cancel);region.append(controls);body.append(region);s.confirm=confirm;s.cancel=cancel;status.textContent='Review the exact note. Nothing has changed yet.';deadline(s,90000);confirm.focus();
    }
    function apply(s,v){if(!live(s)||s.phase!=='review'||s.review!==v||!reviewView(v,s)){return;}s.confirm.disabled=true;s.cancel.textContent='Close review';status.textContent='Waiting for the saved change to be confirmed. Closing does not undo an already committed change.';send(s,'confirm',{token:v.token,confirmed:true},'confirm');}
    function receive(frame){
      const s=active;if(!live(s)||!frame||frame.request!==s.request||frame.scope!==s.scope||frame.generation!==s.generation)return;
      if(s.phase==='browse'&&frame.type===BASE+'browse'&&keys(frame,'generation,request,scope,type,view')){const rows=browseView(frame.view,s.query);stopTimer();if(!rows){retire({message:'Local note titles could not be confirmed.'});return;}s.request=null;renderList(s,rows);return;}
      if(s.phase==='get'&&frame.type===BASE+'get'&&keys(frame,'generation,request,scope,type,view')){const n=getView(frame.view,s.row);stopTimer();if(!n){retire({message:'The exact saved version is no longer available. Reopen the shelf.'});return;}s.request=null;renderDetail(s,n);return;}
      if(s.phase==='ask'&&frame.type===BASE+'extract'&&keys(frame,'generation,request,result,scope,type')){if(current()?.canAsk!==true){retire();return;}const v=extractView(frame.result,s.note);if(!v)return;stopTimer();s.request=null;renderDetail(s,s.note,v);return;}
      if(s.phase==='preview'&&frame.type===BASE+'preview'&&keys(frame,'generation,request,review,scope,type')){const v=reviewView(frame.review,s);if(!v){retire({message:'The exact note review is unavailable or changed. Reopen the shelf.'});return;}renderReview(s,v);return;}
      if(s.phase==='confirm'&&frame.type===BASE+'result'&&keys(frame,'generation,request,result,scope,type')){const outcome=resultView(frame.result,s);if(!outcome)return;
        const messages={created:'Reference note saved locally.',replaced:'Exact reference note replaced locally.',deleted:'Exact reference note deleted from the active local shelf.',changed:'The note changed before confirmation. No saved change was confirmed.',capacity:'The local reference shelf has reached its capacity. No saved change was confirmed.',unavailable:'The local saved change was not confirmed.'};retire({notify:false,message:messages[outcome]});}
    }
    root.closest('details')?.addEventListener('toggle',()=>{if(!root.closest('details').open)retire();});sync();return Object.freeze({clear:retire,sync,receive});
  }
  window.VanceReferenceShelf=Object.freeze({create,browseView,getView,reviewView,resultView,extractView,bytes,literal});
})();
