/* One explicit page-local visual session timer. No socket, storage, audio or work. */
(()=>{
  'use strict';
  const MAX_SECONDS=7200;
  const valid=b=>b&&Object.keys(b).join(',')==='scope'&&Number.isSafeInteger(b.scope)&&b.scope>=0;
  const same=(a,b)=>valid(a)&&valid(b)&&a.scope===b.scope;
  const stamp=n=>Number.isFinite(n)&&n>=0&&n<=Number.MAX_SAFE_INTEGER-MAX_SECONDS*1000;
  const duration=(m,s)=>{
    if(typeof m!=='string'||typeof s!=='string'||(!m&&!s)||!/^[0-9]{0,3}$/.test(m)||!/^[0-9]{0,2}$/.test(s))return null;
    const minutes=Number(m||'0'),seconds=Number(s||'0'),total=minutes*60+seconds;
    return minutes<=120&&seconds<=59&&total>=1&&total<=MAX_SECONDS?total:null;
  };
  function mount(root,{binding,now=()=>performance.now(),schedule=(fn,ms)=>setTimeout(fn,ms),cancel=id=>clearTimeout(id)}={}){
    if(!root||typeof binding!=='function')throw Error('Invalid session timer host');
    const node=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id='session-timer-'+id;if(text!==undefined)e.textContent=text;return e;};
    const summary=node('summary','summary','Session timer');
    const panel=node('div','panel');panel.className='session-timer-panel';
    const note=node('p','note','An everyday visual countdown for this private session only. No alarm or notification; closing the timer or hiding this page cancels it. Not for medical, mission, flight or dive timing.');note.className='note';
    const form=node('form','form');form.setAttribute('autocomplete','off');
    const fields=node('div','fields');fields.className='session-timer-fields';
    const field=(name,label,placeholder)=>{
      const wrap=node('label','');wrap.append(node('span','',label));const input=node('input',name);input.type='text';input.inputMode='numeric';input.maxLength=name==='minutes'?3:2;input.placeholder=placeholder;input.setAttribute('aria-describedby','session-timer-bound');input.setAttribute('autocomplete','off');input.addEventListener('input',()=>{if(!active){finished=false;status.textContent='';clock.textContent='';progress.value=0;result.hidden=true;}render();});wrap.append(input);return [wrap,input];
    };
    const [minuteWrap,minutes]=field('minutes','Minutes','0'),[secondWrap,seconds]=field('seconds','Seconds','00');
    fields.append(minuteWrap,secondWrap);
    const bound=node('p','bound','Enter 1 second to 120 minutes; seconds 0–59.');bound.className='note';
    const start=node('button','start','Start timer');start.type='submit';start.className='primary';
    form.addEventListener('submit',e=>{e.preventDefault();begin();});form.append(fields,bound,start);
    const result=node('section','result');result.hidden=true;result.className='session-timer-result';
    const clock=node('p','clock','');clock.setAttribute('role','timer');clock.setAttribute('aria-live','off');clock.setAttribute('aria-label','Time remaining');
    const progress=node('progress','progress');progress.max=100;progress.value=0;progress.setAttribute('aria-label','Timer elapsed');
    const stop=node('button','cancel','Cancel timer');stop.type='button';stop.addEventListener('click',()=>complete(false,true));
    result.append(clock,progress,stop);
    const status=node('p','status','');status.className='note';status.setAttribute('role','status');
    panel.append(note,form,result,status);root.replaceChildren(summary,panel);
    let active=null,handle=null,last=null,ended=false,finished=false;
    function current(){if(ended||document.hidden||document.visibilityState!=='visible')return null;try{const b=binding();return valid(b)?{scope:b.scope}:null;}catch{return null;}}
    function clear(reset=true){const old=handle;handle=null;active=null;finished=false;if(old!==null){try{cancel(old);}catch{}}clock.textContent='';progress.value=0;status.textContent='';result.hidden=true;if(reset){minutes.value='';seconds.value='';}}
    function render(){
      const b=current(),show=!!b,opened=show&&root.open===true;
      root.hidden=!show;if(!show&&root.open)root.open=false;
      const total=duration(minutes.value,seconds.value);
      start.disabled=!opened||!!active||total===null;form.hidden=!!active;
      minutes.disabled=seconds.disabled=!opened||!!active;
      result.hidden=!opened||(!active&&!finished);stop.hidden=!active;stop.disabled=!opened||!active;
    }
    function sync(){
      const b=current();
      if(!same(b,last)||!root.open&&(active||finished||minutes.value||seconds.value))clear();
      last=b;render();return b;
    }
    function retire(){clear();sync();}
    function complete(expired,focus=false){
      const item=active,b=current();
      if(!item||!root.open||!same(item.binding,b)){retire();return;}
      const returnFocus=focus||document.activeElement===stop;
      clear(false);finished=expired;
      if(expired){clock.textContent='0:00';progress.value=100;status.textContent='Timer complete. Nothing was saved.';}
      else status.textContent='Timer cancelled. Nothing was saved.';
      render();if(returnFocus&&root.open)start.focus?.();
    }
    function tick(item){
      if(active!==item)return;
      const b=sync();if(!b||active!==item||!same(item.binding,b))return;
      let ts;try{ts=now();}catch{retire();return;}
      if(!stamp(ts)||ts<item.started||ts<item.lastSeen){retire();return;}
      item.lastSeen=ts;
      const remaining=Math.max(0,item.deadline-ts);
      if(!remaining){complete(true);return;}
      const sec=Math.ceil(remaining/1000);clock.textContent=Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0');
      progress.value=100*(item.duration-remaining)/item.duration;
      try{handle=schedule(()=>{if(active!==item)return;handle=null;tick(item);},Math.min(remaining,1000));}catch{retire();}
    }
    function begin(){
      const b=sync(),total=duration(minutes.value,seconds.value);
      if(!b||!root.open||active||total===null)return;
      let started;try{started=now();}catch{return;}
      if(!stamp(started))return;
      const item={binding:b,started,lastSeen:started,deadline:started+total*1000,duration:total*1000};
      finished=false;active=item;status.textContent='Timer running. Visual only.';
      render();tick(item);if(active===item)stop.focus?.();
    }
    summary.addEventListener('click',()=>{if(root.open)retire();});
    root.addEventListener('toggle',()=>root.open?sync():retire());
    root.addEventListener('keydown',e=>{if(e.key==='Escape'&&active){e.preventDefault();complete(false,true);}});
    document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());
    document.addEventListener('freeze',retire);
    document.addEventListener('resume',sync);
    window.addEventListener('pagehide',()=>{ended=true;retire();});
    sync();return Object.freeze({sync,retire,end(){ended=true;retire();}});
  }
  window.VanceSessionTimer=Object.freeze({mount});
})();
