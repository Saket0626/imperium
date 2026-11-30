/* An optional local quiet moment, not assistant speech, operational timing or a saved routine. */
(()=>{
  'use strict';
  const durations=Object.freeze({'self':null,'1':60000,'3':180000,'5':300000});
  const valid=v=>v&&Object.keys(v).sort().join(',')==='generation,scope'&&Number.isSafeInteger(v.scope)&&v.scope>=0&&Number.isSafeInteger(v.generation)&&v.generation>=0;
  const same=(a,b)=>valid(a)&&valid(b)&&a.scope===b.scope&&a.generation===b.generation;
  function mount(root,{binding,otherActivity=()=>false,now=()=>performance.now(),schedule=(fn,ms)=>setTimeout(fn,ms),cancel=id=>clearTimeout(id)}={}){
    if(!root||typeof binding!=='function'||typeof otherActivity!=='function')throw Error('Invalid quiet moment host');
    const node=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id='studio-company-quiet-'+id;if(text!==undefined)e.textContent=text;return e;};
    const heading=node('h3','title','Take a quiet moment');root.setAttribute('aria-labelledby',heading.id);
    const note=node('p','note','A little space, without questions. This optional moment stays on this page. It does not silence other work, send anything or set an alarm.');note.className='note';
    const choices=node('div','choices');choices.className='company-quiet-choices';choices.setAttribute('role','group');choices.setAttribute('aria-label','Quiet moment duration');
    let selected='self',active=null,timer=null,ended=false,lastBinding=null;
    const button=(id,text,fn)=>{const e=node('button',id,text);e.type='button';e.addEventListener('click',fn);return e;};
    const options=[['self','Your own pace'],['1','1 min'],['3','3 min'],['5','5 min']].map(([key,label])=>{
      const e=button('duration-'+key,label,()=>{if(!sync()||active||other())return;selected=key;render();});e.setAttribute('aria-pressed',String(key===selected));choices.append(e);return [key,e];});
    const start=button('start','Begin quiet moment',begin);start.className='primary';
    const card=node('section','card');card.className='company-quiet-card';card.hidden=true;
    const mark=node('span','mark','QUIET MOMENT');mark.className='eyebrow';
    const time=node('p','time','');time.setAttribute('role','timer');time.setAttribute('aria-live','off');
    const track=node('progress','progress');track.max=100;track.value=0;track.setAttribute('aria-label','Quiet moment elapsed');
    const invitation=node('p','invitation','Nothing to answer. Look away if you like, or stay here at your own pace.');invitation.className='note';
    const finish=button('finish','Finish moment',()=>complete('Finished. Nothing was saved.',true));
    card.append(mark,time,track,invitation,finish);
    const status=node('p','status','');status.className='note';status.setAttribute('role','status');
    root.replaceChildren(heading,note,choices,start,card,status);
    const container=root.closest?.('details')||null;
    function current(){if(ended||document.hidden||document.visibilityState!=='visible'||(container&&!container.open))return null;try{const b=binding();return valid(b)?{...b}:null;}catch{return null;}}
    function other(){try{return otherActivity()!==false;}catch{return true;}}
    function clear(){const old=timer;timer=null;active=null;selected='self';time.textContent='';track.value=0;status.textContent='';if(old!==null)cancel(old);}
    function render(){const b=current(),blocked=other();root.hidden=!b;card.hidden=!b||!active;choices.hidden=!!active;start.hidden=!!active;
      start.disabled=!b||!!active||blocked;finish.disabled=!b||!active||blocked;for(const [key,e] of options){e.disabled=start.disabled;e.setAttribute('aria-pressed',String(key===selected));}
      if(b&&blocked&&!active)status.textContent='Finish or clear the other local activity first.';
      else if(status.textContent==='Finish or clear the other local activity first.')status.textContent='';
    }
    function sync(){const b=current();if(!same(b,lastBinding)||active&&other())clear();lastBinding=b;render();return b;}
    function retire(){clear();sync();}
    function complete(message,returnFocus=false){const b=current(),item=active;if(!item||!same(item.binding,b)||other()){retire();return;}const focus=returnFocus||document.activeElement===finish;clear();status.textContent=message;render();if(focus)start.focus?.();}
    function tick(item){if(active!==item)return;if(!sync()||active!==item)return;
      let ts;try{ts=now();}catch{retire();return;}
      if(!Number.isFinite(ts)||ts<item.started){retire();return;}const elapsed=ts-item.started,remaining=Math.max(0,item.duration-elapsed);
      if(remaining===0){complete('Quiet moment finished. Return when you like. Nothing was saved.');return;}
      const seconds=Math.ceil(remaining/1000);time.textContent=`${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}`;track.value=100*elapsed/item.duration;
      timer=schedule(()=>{if(active!==item)return;timer=null;tick(item);},Math.min(remaining,1000));
    }
    function begin(){const b=sync();if(!b||active||other()||!Object.hasOwn(durations,selected))return;let started;try{started=now();}catch{return;}if(!Number.isFinite(started))return;
      const item=Object.freeze({binding:Object.freeze(b),duration:durations[selected],started});active=item;status.textContent='';track.hidden=item.duration===null;time.textContent=item.duration===null?'Your own pace':'';render();if(item.duration!==null)tick(item);finish.focus?.();}
    document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());
    container?.addEventListener('toggle',()=>container.open?sync():retire());
    window.addEventListener('pagehide',()=>{ended=true;retire();});
    sync();return Object.freeze({sync,retire,end(){ended=true;retire();}});
  }
  window.VanceCompanyQuietPanel=Object.freeze({mount});
})();
