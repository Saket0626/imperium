/* Persistent current-lane metadata; never changes a lane or reveals history. */
(() => {
  'use strict';
  const VERSION='studio-conversation-lane-badge-v1',names={general:'General',work:'Work',personal:'Personal'};
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const whole=v=>Number.isSafeInteger(v)&&v>=0;
  function projection(v,b){
    if(!b||!keys(v,'admitted,focus_serial,lane,lane_generation,offline,requires_reselect,scope,version')||v.version!==VERSION||!whole(v.scope)||v.scope!==b.scope||typeof v.offline!=='boolean'||v.offline!==b.offline||!whole(v.focus_serial)||!whole(v.lane_generation)||!Object.hasOwn(names,v.lane)||typeof v.admitted!=='boolean'||typeof v.requires_reselect!=='boolean')return null;
    if(v.admitted){if(v.focus_serial<1||v.lane_generation<1||v.lane_generation>v.focus_serial)return null;}
    else if(v.lane!=='general'||v.lane_generation!==0||v.requires_reselect)return null;
    return v;
  }
  function wording(v,offline,checking=false){
    if(!v)return {label:checking?'Checking lane…':'Lane not verified',description:checking?'Checking the current saved conversation lane.':'Current conversation lane could not be verified. Open lane settings to inspect.'};
    const name=names[v.lane];
    if(v.requires_reselect)return{label:`${name} · Re-select${offline?' · Offline':''}`,description:`Saved lane ${name}; account authorization changed. Review a lane selection before named recall resumes.${offline?' Offline stays in this session.':''}`};
    if(!v.admitted)return{label:offline?'General · Offline':'General · Choose lane',description:`General conversation; named lanes have not started.${offline?' Offline stays in this session.':''}`};
    return{label:offline?`${name} · Offline`:`Lane · ${name}`,description:`Current conversation lane ${name}.${offline?' Offline stays in this local session and current focus.':''} Review a different lane or inspect the current selection.`};
  }
  function create({document:doc,root,binding,canChoose,onChoose}){
    if(!root)return null;
    let currentView=null,key=null,lastSerial=-1,minimumSerial=0,checking=false;
    root.type='button';root.setAttribute('aria-controls','studio-conversation-lanes');root.hidden=true;root.disabled=true;root.textContent='';
    function current(){if(doc.hidden||doc.visibilityState==='hidden')return null;const b=binding();return b&&whole(b.scope)&&typeof b.offline==='boolean'?b:null;}
    const identity=b=>b?`${b.scope}:${b.offline?'offline':'normal'}`:null;
    function canOpen(){try{return canChoose()===true;}catch{return false;}}
    function paint(b){if(!b){root.hidden=true;root.disabled=true;root.textContent='';root.setAttribute('aria-label','Conversation lane');return;}const valid=currentView&&projection(currentView,b);const copy=wording(valid,b.offline,checking);root.hidden=false;root.textContent=copy.label;root.setAttribute('aria-label',copy.description);root.setAttribute('title',copy.description);root.disabled=!canOpen();}
    function clear({reset=false}={}){currentView=null;key=null;checking=false;if(reset){lastSerial=-1;minimumSerial=0;}root.hidden=true;root.disabled=true;root.textContent='';root.setAttribute('aria-label','Conversation lane');root.setAttribute('title','');}
    function sync(){const b=current();if(!b){clear();return;}const next=identity(b);if(key!==next){key=next;currentView=null;checking=false;}paint(b);}
    function receive(v){const b=current();if(!b){clear();return;}const next=identity(b);if(key!==next){key=next;currentView=null;checking=false;}
      // A differently scoped/mode frame is stale, not evidence of absence in
      // the present context. An explicit null/malformed current response is.
      if(v&&typeof v==='object'&&(whole(v.scope)&&v.scope!==b.scope||typeof v.offline==='boolean'&&v.offline!==b.offline)){paint(b);return;}
      const exact=projection(v,b);if(!exact){currentView=null;checking=false;paint(b);return;}
      if(exact.focus_serial<minimumSerial||exact.focus_serial<lastSerial){paint(b);return;}
      if(currentView&&exact.focus_serial===currentView.focus_serial&&Object.keys(exact).some(k=>exact[k]!==currentView[k])){currentView=null;checking=false;paint(b);return;}
      lastSerial=exact.focus_serial;currentView=exact;checking=false;paint(b);
    }
    function invalidate(){const b=current();if(!b){clear();return;}minimumSerial=Math.min(Number.MAX_SAFE_INTEGER,Math.max(lastSerial,minimumSerial)+1);currentView=null;key=identity(b);checking=true;paint(b);}
    root.addEventListener('click',()=>{const b=current();if(!b||identity(b)!==key||!canOpen()||root.hidden||root.disabled)return;try{onChoose();}catch{}});
    sync();return Object.freeze({receive,sync,clear,invalidate});
  }
  window.VanceConversationLaneBadge=Object.freeze({create,projection,wording});
})();
