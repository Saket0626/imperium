/* Owner-entered local checklist, not connected work, reminders or memory. */
(() => {
  'use strict';
  const VERSION='studio-local-checklist-v1',BROWSE_VERSION='studio-local-checklist-browse-v2',BASE='studio-local-checklist-',PROVENANCE='owner-entered-local';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const bound=v=>Number.isSafeInteger(v)&&v>=0,positive=v=>bound(v)&&v>0;
  const ws='\\u0009-\\u000d\\u001c-\\u001f\\u0020\\u0085\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000';
  const edgeWS=new RegExp('^['+ws+']|['+ws+']$','u');
  function bytes(v){if(typeof v!=='string')return Infinity;let n=0;for(const c of v){const p=c.codePointAt(0);if(p>=0xd800&&p<=0xdfff)return Infinity;n+=p<128?1:p<2048?2:p<65536?3:4;}return n;}
  const title=v=>typeof v==='string'&&v.length>0&&bytes(v)<=240&&!edgeWS.test(v)&&!/[\u0000-\u001f\u007f-\u009f]/u.test(v);
  const date=v=>v===null||typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&v.slice(0,4)!=='0000'&&Number.isFinite(Date.parse(v+'T00:00:00Z'))&&new Date(v+'T00:00:00Z').toISOString().slice(0,10)===v;
  // A literal local-entry shortcut, not a chat response or action decision.
  // The full composer stays intact until a matching current browse opens the
  // editable form. Relative dates use that host-proven planning day.
  const composerPattern=/^(?:please )?add (.+?) to (?:my|the) local checklist(?: (?:for (today|tomorrow)|on ([0-9]{4}-[0-9]{2}-[0-9]{2})))?[.!]?$/i;
  function composerMatch(text){if(typeof text!=='string'||bytes(text)>1024||/[\u0000-\u001f\u007f-\u009f]/u.test(text))return null;return composerPattern.exec(text.replace(/^ +| +$/g,''));}
  function composerDraft(text){
    const match=composerMatch(text);if(!match)return null;
    const raw=match[1],literal=raw.startsWith('"')&&raw.endsWith('"')?raw.slice(1,-1):raw;
    if(literal.includes('"')||!title(literal)||match[3]&&!date(match[3]))return null;
    return {title:literal,selector:match[2]?.toLowerCase()??match[3]??null};
  }
  function resolveDraft(draft,page){
    let due=draft.selector;
    if(due==='today'||due==='tomorrow'){
      const delta=due==='tomorrow'?86400000:0;
      due=new Date(Date.parse(page.planning_day+'T00:00:00Z')+delta).toISOString().slice(0,10);
    }
    return date(due)?{title:draft.title,due_date:due}:null;
  }
  const utc=v=>typeof v==='string'&&v.length<=40&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?\+00:00$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,19)===v.slice(0,19);
  const fields=v=>keys(v,'due_date,provenance,state,title')&&v.provenance===PROVENANCE&&title(v.title)&&date(v.due_date)&&['open','completed'].includes(v.state);
  const item=v=>keys(v,'completed_at,created_at,digest,due_date,id,provenance,revision,state,title,updated_at')&&fields({title:v.title,due_date:v.due_date,state:v.state,provenance:v.provenance})&&hex(v.id,32)&&hex(v.digest,64)&&positive(v.revision)&&utc(v.created_at)&&utc(v.updated_at)&&Date.parse(v.created_at)<=Date.parse(v.updated_at)&&(v.state==='open'?v.completed_at===null:utc(v.completed_at)&&Date.parse(v.created_at)<=Date.parse(v.completed_at)&&Date.parse(v.completed_at)<=Date.parse(v.updated_at));
  const exactItem=(a,b)=>item(a)&&item(b)&&Object.keys(a).every(k=>a[k]===b[k]);
  function browseView(v){
    if(!keys(v,'as_of,completed_count,items,more,next_7_days_end,open_count,planning_day,timezone,version')||v.version!==BROWSE_VERSION||v.more!==false||!Array.isArray(v.items)||v.items.length>32||!bound(v.open_count)||!bound(v.completed_count)||!utc(v.as_of)||typeof v.timezone!=='string'||!v.timezone.length||bytes(v.timezone)>128||!/[A-Za-z]/u.test(v.timezone)||!/^[A-Za-z0-9_+./-]+$/u.test(v.timezone)||v.planning_day===null||!date(v.planning_day)||v.next_7_days_end===null||!date(v.next_7_days_end))return null;
    const day=Date.parse(v.planning_day+'T00:00:00Z'),through=Date.parse(v.next_7_days_end+'T00:00:00Z'),utcDay=Date.parse(v.as_of.slice(0,10)+'T00:00:00Z');
    // The saved host timezone is authoritative; a stale device clock or a
    // browser with different timezone tables cannot choose the planning day.
    if(through-day!==6*86400000||Math.abs(day-utcDay)>86400000)return null;
    const seen=new Set();for(const x of v.items){if(!item(x)||seen.has(x.id)||Date.parse(x.updated_at)>Date.parse(v.as_of))return null;seen.add(x.id);}
    return v.open_count===v.items.filter(x=>x.state==='open').length&&v.completed_count===v.items.length-v.open_count?v:null;
  }
  const FILTERS=Object.freeze({all:'All items',open:'Open items',today:'Due today',overdue:'Overdue',week:'Next 7 days',undated:'Undated',completed:'Marked complete'});
  const GROUPS=Object.freeze({overdue:'Overdue',today:'Today',upcoming:'Upcoming',undated:'No planning date',completed:'Marked complete locally'});
  function groupOf(x,page){return x.state==='completed'?'completed':x.due_date===null?'undated':x.due_date<page.planning_day?'overdue':x.due_date===page.planning_day?'today':'upcoming';}
  function matches(x,page,filter){
    if(filter==='all')return true;
    if(filter==='completed')return x.state==='completed';
    if(x.state!=='open')return false;
    if(filter==='open')return true;
    if(filter==='week')return x.due_date!==null&&x.due_date>=page.planning_day&&x.due_date<=page.next_7_days_end;
    return groupOf(x,page)===filter;
  }
  function filtered(page,filter,query=''){
    if(!Object.hasOwn(FILTERS,filter)||typeof query!=='string'||bytes(query)>960)return [];
    const term=query.trim().toLowerCase();
    return page.items.filter(x=>matches(x,page,filter)&&(!term||x.title.toLowerCase().includes(term)));
  }
  function reviewView(v,s){
    if(!keys(v,'after,before,expires_in,generation,operation,scope,token,version')||v.version!==VERSION||v.scope!==s.scope||v.generation!==s.generation||v.operation!==s.operation||v.expires_in!==90||!hex(v.token,32))return null;
    if(s.operation==='create')return v.before===null&&fields(v.after)&&v.after.title===s.fields.title&&v.after.due_date===s.fields.due_date&&v.after.state==='open'?v:null;
    if(!exactItem(v.before,s.item))return null;
    if(s.operation==='delete')return v.after===null?v:null;
    if(s.operation==='replace')return s.item.state==='open'&&fields(v.after)&&v.after.state==='open'&&v.after.title===s.fields.title&&v.after.due_date===s.fields.due_date&&(v.after.title!==s.item.title||v.after.due_date!==s.item.due_date)?v:null;
    if(!['complete','reopen'].includes(s.operation)||!fields(v.after))return null;
    return v.after.title===s.item.title&&v.after.due_date===s.item.due_date&&v.after.state===(s.operation==='complete'?'completed':'open')&&v.after.state!==s.item.state?v:null;
  }
  function resultView(v,s){if(keys(v,'status')&&['unavailable','changed','capacity'].includes(v.status))return v.status;if(!keys(v,'digest,id,status')||v.status!=={create:'created',replace:'replaced',complete:'completed',reopen:'reopened',delete:'deleted'}[s.operation]||!hex(v.id,32)||s.operation!=='create'&&v.id!==s.item?.id)return null;return s.operation==='delete'?v.digest===null?v.status:null:hex(v.digest,64)?v.status:null;}
  function create({document:doc,root,request,binding,nonce,openReminder=null,canOpenReminder=()=>true,openCalendar=null,canOpenCalendar=()=>false,setTimer=setTimeout,clearTimer=clearTimeout}){
    if(!root)return null;
    const node=(tag,id,cls,value)=>{const n=doc.createElement(tag);if(id)n.id=BASE+id;if(cls)n.className=cls;if(value!==undefined)n.textContent=value;return n;};
    const button=(id,label,cls,fn)=>{const n=node('button',id,cls,label);n.type='button';n.addEventListener('click',fn);return n;};
    const label=(name,field)=>{const n=node('label','','stacked-label reminder-entry-field');n.append(node('span','','',name),field);return n;};
    const header=node('h3','heading','','Local checklist'),intro=node('p','','note','A private owner-entered list for things you want to do. It is available locally, including offline. Marking an item complete records your own checklist choice, not work performed by VANCE. Dates are for planning only; no reminder or notification is scheduled.');
    const open=button('open','Open local checklist','',()=>active?retire():start()),status=node('p','status','note',''),body=node('div','body','','');
    root.setAttribute('aria-labelledby',header.id);open.setAttribute('aria-expanded','false');open.setAttribute('aria-controls',body.id);status.setAttribute('role','status');root.replaceChildren(header,intro,open,status,body);root.hidden=true;body.hidden=true;
    let active=null,timer=null;
    function current(){if(doc.hidden||doc.visibilityState==='hidden')return null;const b=binding();return b&&bound(b.scope)&&bound(b.generation)?b:null;}
    const live=(s,b=current())=>!!s&&s===active&&!!b&&s.scope===b.scope&&s.generation===b.generation&&(!s.draft||s.draft.getComposer()===s.draft.text);
    function stop(){if(timer!==null)clearTimer(timer);timer=null;}
    function wipe(s){if(s?.editor){s.editor.title.value='';s.editor.due.value='';s.editor=null;}}
    function retire({message='',notify=true}={}){const old=active;active=null;stop();body.replaceChildren();body.hidden=true;open.setAttribute('aria-expanded','false');status.textContent=message;if(old&&notify){const id=nonce();if(hex(id,24))try{request({type:BASE+'cancel',request:id,scope:old.scope,generation:old.generation});}catch{}}if(old){const draft=old.draft;old.draft=null;wipe(old);if(old.search)old.search.value='';old.query='';old.page=null;old.item=null;old.fields=null;old.review=null;old.calendarItem=null;if(draft)draft.onFailed?.(message);}}
    function sync(){const b=current();root.hidden=!b;open.disabled=!b;if(active&&!live(active,b))retire();}
    function deadline(s,ms){stop();timer=setTimer(()=>{if(active===s)retire({message:s.phase==='confirm'?'The saved checklist change could not be confirmed. Inspect the current list before trying again.':'The local checklist request or review expired. Reopen it when ready.'});},ms);}
    function send(s,kind,fields,phase,preserve=false){if(!live(s)){retire();return false;}const id=nonce();if(!hex(id,24)||id===s.request){retire();return false;}s.request=id;s.phase=phase;let sent=false;try{sent=request({type:BASE+kind,request:id,scope:s.scope,generation:s.generation,...fields})===true;}catch{}if(!sent){if(preserve&&live(s)&&s.editor){s.request=null;s.phase='editor';status.textContent='The local review request was not sent. Your draft is still here.';return false;}retire({message:phase==='confirm'?'The saved checklist change could not be confirmed. Inspect the list.':'The local checklist is unavailable in this session.'});return false;}deadline(s,8000);return true;}
    function closeButton(){return button('close','Close','text-button',()=>{retire();open.focus({preventScroll:true});});}
    function start({filter='all',query='',draft=null}={}){const b=current();if(!b){retire();sync();return false;}retire();const s={scope:b.scope,generation:b.generation,phase:'browse',request:null,page:null,item:null,fields:null,operation:null,filter,query,listVersion:0,draft};active=s;body.hidden=false;open.setAttribute('aria-expanded','true');status.textContent=draft?'Preparing your local checklist item. Nothing has changed yet.':'Reading your local checklist…';body.append(closeButton());return send(s,'browse',{},'browse');}
    function prepare(text,{getComposer,onOpened,onFailed}){
      const fields=composerDraft(text);if(!fields||!current()||getComposer()!==text)return false;
      if(active?.draft?.text===text&&live(active))return true;
      return start({draft:{text,fields,getComposer,onOpened,onFailed}});
    }
    function description(x){return `${x.state==='open'?'Open':'Marked complete locally'} · ${x.due_date===null?'No planning date':'Planning date '+x.due_date}`;}
    function itemView(x,heading){const part=node('section','','recent-dialogue-pair');if(heading)part.append(node('p','','eyebrow',heading));part.append(node('strong','','recent-dialogue-text',x.title),node('p','','task-meta',description(x)));if(x.completed_at)part.append(node('p','','note','Marked complete '+x.completed_at.replace('T',' ').replace('+00:00',' UTC')));return part;}
    function renderList(s,page){
      if(s.search)s.search.value='';s.phase='list';s.page=page;s.item=null;s.review=null;s.fields=null;status.textContent=`${page.open_count} open · ${page.completed_count} marked complete locally`;
      const controls=node('div','','controls');controls.append(button('new','New checklist item','primary',()=>{if(live(s)&&s.phase==='list')edit(s);}),button('refresh','Inspect again','',()=>{if(live(s)&&s.phase==='list')start({filter:s.filter,query:s.query});}),closeButton());
      const anchor=node('p','planning-day','note',`Planning day: ${page.planning_day} · ${page.timezone}. Saved view as of ${page.as_of.slice(0,19).replace('T',' ')} UTC. Inspect again to update.`);
      body.replaceChildren(controls,anchor);
      const filter=node('select','filter','',''),search=node('input','search','',''),result=node('p','filter-count','note',''),list=node('div','list');
      search.type='search';search.maxLength=240;search.autocomplete='off';search.spellcheck=false;search.placeholder='Find an item by title';search.value=s.query;s.search=search;
      for(const [value,name] of Object.entries(FILTERS)){const option=node('option','','',`${name} (${filtered(page,value).length})`);option.value=value;filter.append(option);}filter.value=s.filter;
      result.setAttribute('role','status');
      const stillCurrent=()=>live(s)&&s.phase==='list'&&s.page===page&&s.search===search;
      function renderRows(){
        if(!stillCurrent())return;
        const rev=++s.listVersion,visible=filtered(page,s.filter,s.query);
        result.textContent=`Showing ${visible.length} of ${page.items.length} saved items${s.filter==='week'?` · ${page.planning_day}–${page.next_7_days_end} inclusive`:''}.`;
        list.replaceChildren();
        if(!visible.length){list.append(node('p','','note',page.items.length?'No items match these filters.':'Your local checklist is empty.'));return;}
        for(const [group,name] of Object.entries(GROUPS)){
          const members=visible.filter(x=>groupOf(x,page)===group);if(!members.length)continue;
          const heading=node('h4','','eyebrow',`${name} · ${members.length}`),section=node('section'),items=node('ul','','memory-facts');
          for(const x of members){
            const entry=node('li');entry.append(itemView(x));const actions=node('div','','controls'),op=x.state==='open'?'complete':'reopen';
            const exact=()=>stillCurrent()&&s.listVersion===rev&&s.page.items.includes(x);
            const selected=which=>{if(exact()){search.value='';s.item=x;preview(s,which,{id:x.id,digest:x.digest});}};
            if(x.state==='open'){
              actions.append(button('','Edit exact item','',()=>{if(exact()){search.value='';edit(s,x);}}));
              const source={scope:s.scope,generation:s.generation,timezone:page.timezone,title:x.title,due_date:x.due_date};
              const calendarSource={...source,id:x.id,digest:x.digest};
              if(typeof openCalendar==='function'&&canOpenCalendar(calendarSource)===true)actions.append(button('','Prepare Calendar event','',()=>{
                if(!exact()||canOpenCalendar(calendarSource)!==true)return;
                // Host revalidates the exact currently open row and Calendar grant.
                // This request cannot propose, schedule, complete or mutate anything.
                s.calendarItem=calendarSource;
                status.textContent='Checking the selected checklist item and Calendar connection…';
                send(s,'calendar-draft',{id:x.id,digest:x.digest},'calendar-draft');
              }));
              if(typeof openReminder==='function'&&canOpenReminder(source)===true)actions.append(button('','Prepare local reminder','',()=>{
                if(!exact())return;
                // The displayed snapshot is a literal draft source only. No checklist mutation,
                // provider request, reminder time, action proposal or approval is implied.
                const opened=canOpenReminder(source)===true&&openReminder(source);
                if(opened===true)retire({message:'Opened a separate reminder draft from the selected displayed item. Nothing scheduled.'});
                else status.textContent='Could not open a new reminder draft. Check for an existing reminder draft or reopen the checklist. Nothing scheduled.';
              }));
            }
            actions.append(button('',op==='complete'?'Review mark complete':'Review reopen','',()=>selected(op)),button('','Review delete','',()=>selected('delete')));entry.append(actions);items.append(entry);
          }
          section.append(heading,items);list.append(section);
        }
      }
      filter.addEventListener('change',()=>{if(stillCurrent()&&Object.hasOwn(FILTERS,filter.value)){s.filter=filter.value;renderRows();}});
      search.addEventListener('input',()=>{if(stillCurrent()){s.query=search.value;renderRows();}});
      const clear=button('clear-filters','Clear filters','',()=>{if(stillCurrent()){filter.value=s.filter='all';search.value=s.query='';renderRows();}});
      body.append(label('Show from this saved checklist',filter),label('Search titles (this view only)',search),clear,result,list);renderRows();
    }
    function edit(s,existing=null,prefill=null){s.phase='editor';s.operation=existing?'replace':'create';s.item=existing;s.review=null;s.fields=null;const t=node('input','title','',''),d=node('input','due','','');t.type='text';t.maxLength=240;t.autocomplete='off';t.spellcheck=false;d.type='date';const initial=existing??prefill;if(initial){t.value=initial.title;d.value=initial.due_date??'';}s.editor={title:t,due:d};const controls=node('div','','controls');controls.append(button('preview','Preview exact item','primary',()=>{if(!live(s)||s.phase!=='editor'||!s.editor)return;const f={title:t.value,due_date:d.value===''?null:d.value};if(!title(f.title)||!date(f.due_date)||d.validity?.badInput){status.textContent='Enter a nonblank exact title (up to 240 UTF-8 bytes) and a valid optional date. No surrounding whitespace.';return;}if(existing&&existing.title===f.title&&existing.due_date===f.due_date){status.textContent='Change the title or planning date before reviewing.';return;}preview(s,s.operation,existing?{id:existing.id,digest:existing.digest,...f}:f);}),button('cancel','Cancel','',()=>{if(live(s)&&s.phase==='editor'){wipe(s);renderList(s,s.page);}}),closeButton());const form=node('section','editor','reminder-entry-panel');form.append(node('h4','','',existing?'Edit exact local checklist item':'New local checklist item'),label('Title',t),label('Planning date (optional)',d),node('p','','note','A date is only for planning: no time, alert, calendar event or automatic work is created.'),controls);body.replaceChildren(form);status.textContent=prefill?'Check your prepared item, then preview it. Nothing has been saved.':'Enter your exact local checklist item.';t.focus();}
    function preview(s,operation,fields){if(!live(s))return;s.operation=operation;s.fields=fields;s.review=null;status.textContent='Checking the exact local checklist change…';if(send(s,'preview',{operation,fields},'preview',!!s.editor)){wipe(s);body.replaceChildren(closeButton());}}
    function renderReview(s,v){s.phase='review';s.review=v;const names={create:'Review new checklist item',replace:'Review exact checklist changes',complete:'Review mark complete',reopen:'Review reopen',delete:'Review local deletion'};const region=node('section','review','reminder-entry-panel');region.append(node('h4','','',names[s.operation]));if(v.before)region.append(itemView(v.before,s.operation==='delete'?'DELETE THIS LOCAL ITEM':'BEFORE'));if(v.after)region.append(itemView(v.after,s.operation==='create'?'SAVE THIS LOCAL ITEM':'AFTER'));region.append(node('p','','note',s.operation==='delete'?'Removes only this item from the active local checklist, not backups, reminders, saved facts, provider tasks or external work.':s.operation==='complete'?'This records that you marked the checklist item complete. VANCE has not performed or verified any external work.':'Only this exact local checklist item changes. No external task, reminder or action is created.'));
      const labels={create:'Save exact item',replace:'Save exact changes',complete:'Mark complete locally',reopen:'Reopen exact item',delete:'Delete exact item'};const controls=node('div','','controls');s.confirm=button('confirm',labels[s.operation],'primary',()=>apply(s,v));s.cancel=button('cancel','Cancel','',()=>retire());controls.append(s.confirm,s.cancel);region.append(controls);body.replaceChildren(region);status.textContent='Review the exact item. Nothing has changed yet.';deadline(s,90000);s.confirm.focus();}
    function apply(s,v){if(!live(s)||s.phase!=='review'||s.review!==v||!reviewView(v,s))return;s.confirm.disabled=true;s.cancel.textContent='Close review';status.textContent='Waiting for confirmation. Closing does not undo an already committed change.';send(s,'confirm',{token:v.token,confirmed:true},'confirm');}
    function receive(frame){const s=active;if(!live(s)||!frame||frame.request!==s.request||frame.scope!==s.scope||frame.generation!==s.generation)return;if(s.phase==='browse'&&frame.type===BASE+'browse'&&keys(frame,'generation,request,scope,type,view')){const page=browseView(frame.view);stop();if(!page){retire({message:'The current local checklist could not be confirmed.'});return;}s.request=null;if(s.draft){const draft=s.draft,fields=resolveDraft(draft.fields,page);if(!fields||page.items.length>=32){retire({message:fields?'Your local checklist is full. Nothing was saved.':'The planning date could not be confirmed. Nothing was saved.'});return;}s.draft=null;s.page=page;edit(s,null,fields);if(draft.getComposer()===draft.text)draft.onOpened(draft.text);else retire();}else renderList(s,page);return;}if(s.phase==='calendar-draft'&&frame.type===BASE+'calendar-draft'&&keys(frame,'generation,request,scope,type,view')){
      stop();const selected=s.calendarItem,v=frame.view;
      if(!selected||!keys(v,'digest,due_date,id,timezone,title')||!Object.keys(v).every(k=>v[k]===selected[k])||canOpenCalendar(selected)!==true){
        retire({message:'The checklist item or Calendar connection changed. Reopen the current checklist. No event draft or action was created.'});return;
      }
      const opened=openCalendar(selected)===true;
      retire({message:opened?'Opened a separate Calendar event draft. Choose exact times; nothing has been scheduled.':'Could not open the Calendar event draft. Nothing has been scheduled.'});return;
    }if(s.phase==='preview'&&frame.type===BASE+'preview'&&keys(frame,'generation,request,review,scope,type')){const v=reviewView(frame.review,s);if(!v){retire({message:'The checklist item or exact review changed. Reopen the list.'});return;}renderReview(s,v);return;}if(s.phase==='confirm'&&frame.type===BASE+'result'&&keys(frame,'generation,request,result,scope,type')){const outcome=resultView(frame.result,s);if(!outcome)return;const messages={created:'Exact checklist item saved locally.',replaced:'Exact checklist item changed locally.',completed:'Exact checklist item marked complete locally. No external work was verified.',reopened:'Exact checklist item reopened locally.',deleted:'Exact item deleted from the active local checklist.',changed:'The checklist changed before confirmation. Inspect the latest list.',capacity:'The local checklist is full. No new item was confirmed.',unavailable:'The local checklist change could not be confirmed.'};retire({notify:false,message:messages[outcome]});}}
    function overview(){const s=active;return live(s)&&s.phase==='list'&&s.page?{scope:s.scope,generation:s.generation,open:s.page.open_count,completed:s.page.completed_count,day:s.page.planning_day,asOf:s.page.as_of}:null;}
    root.closest('details')?.addEventListener('toggle',()=>{if(!root.closest('details').open)retire();});sync();return Object.freeze({clear:retire,sync,receive,prepare,overview});
  }
  window.VanceLocalChecklist=Object.freeze({create,browseView,reviewView,resultView,bytes,date,title,filtered,groupOf,recognizeComposer:text=>!!composerMatch(text),composerDraft,resolveDraft});
})();
