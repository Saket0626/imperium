/* Metadata-only projection of existing current Studio views. No request transport. */
(()=>{
  'use strict';
  const count=(value,max=512)=>Number.isSafeInteger(value)&&value>=0&&value<=max;
  const actions=Object.freeze(['local-plan','checklist','reminders','activity','connections','company']);
  const binding=v=>v&&count(v.scope,Number.MAX_SAFE_INTEGER)&&['normal','offline','company'].includes(v.mode);
  const same=(a,b)=>binding(a)&&binding(b)&&a.scope===b.scope&&a.mode===b.mode;
  function projection(raw){
    if(!binding(raw))return null;
    const out={scope:raw.scope,mode:raw.mode,planAvailable:raw.planAvailable===true,actions:actions.filter(key=>Array.isArray(raw.actions)&&raw.actions.includes(key))};
    if(raw.mode==='company')return {...out,planAvailable:false,actions:out.actions.filter(x=>x==='company'),reminders:null,checklist:null,activity:null,connections:null};
    out.reminders=count(raw.reminders,25)?raw.reminders:null;
    const check=raw.checklist;
    out.checklist=check&&count(check.open,32)&&count(check.completed,32)&&check.open+check.completed<=32&&/^\d{4}-\d{2}-\d{2}$/.test(check.day)&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(check.asOf)?{open:check.open,completed:check.completed,day:check.day,asOf:check.asOf}:null;
    const work=raw.activity;
    out.activity=work&&count(work.total,15)&&[work.verified,work.review,work.exceptions].every(v=>count(v,work.total))&&work.verified+work.review+work.exceptions<=work.total?{total:work.total,verified:work.verified,review:work.review,exceptions:work.exceptions}:null;
    const connections=raw.connections;
    out.connections=raw.mode==='normal'&&connections&&['saved','setup','blocked','unverified'].every(k=>count(connections[k]))?{saved:connections.saved,setup:connections.setup,blocked:connections.blocked,unverified:connections.unverified}:null;
    if(raw.mode==='offline')out.actions=out.actions.filter(x=>x!=='connections');
    return out;
  }
  function create({document:doc,root,snapshot,select}){
    if(!root||typeof snapshot!=='function'||typeof select!=='function')throw Error('Invalid workspace overview host');
    const node=(tag,cls,text)=>{const n=doc.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;};
    const head=node('div','overview-head'),heading=node('div'),title=node('h2','','At a glance'),badge=node('span','overview-badge');title.id='studio-overview-title';
    heading.append(node('p','eyebrow','YOUR WORKSPACE'),title);head.append(heading,badge);root.setAttribute('aria-labelledby',title.id);
    const section=(id,name)=>{const part=node('section','overview-section'),h=node('h3','',name);part.id='studio-overview-'+id;part.append(h);return part;};
    const plan=section('plan','Today, locally'),planNote=node('p','overview-note','Prepare a question about the saved checklist and reminders. No Calendar lookup.'),planFacts=node('p','overview-facts'),planActions=node('div','overview-actions');
    const work=section('work','Recent work'),workFact=node('p','overview-facts'),metrics=node('dl','overview-metrics');
    const metric=(label)=>{const group=node('div'),dt=node('dt','',label),dd=node('dd');group.append(dt,dd);metrics.append(group);return dd;};
    const verified=metric('Verified'),review=metric('Review'),exceptions=metric('Failed / uncertain');
    const connection=section('connections','Connections'),connectionFacts=node('p','overview-facts'),connectionNote=node('p','overview-note');
    const company=section('company','Private Company');company.append(node('p','overview-note','Work, checklist, reminders and connection summaries are hidden in this private context. Your Company and memory controls are available here.'));
    const buttons=new Map();let rendered=null,ended=false;
    function button(key,label,primary=false){const control=node('button',primary?'overview-primary':'overview-link',label);control.type='button';control.dataset.overviewAction=key;buttons.set(key,control);
      control.addEventListener('click',()=>{const before=rendered,now=current();if(!same(before,now)||!now.actions.includes(key)){sync();return;}select(key,{scope:now.scope,mode:now.mode});});return control;}
    planActions.append(button('local-plan','Prepare today’s plan ↗',true),button('checklist','Checklist ↗'),button('reminders','Reminders ↗'));
    plan.append(planNote,planFacts,planActions);work.append(workFact,metrics,button('activity','Activity ↗'));
    connection.append(connectionFacts,connectionNote,button('connections','Connections ↗'));
    company.append(button('company','Company & memory ↗'));
    root.replaceChildren(head,plan,work,connection,company);
    const current=()=>{try{return ended?null:projection(snapshot());}catch{return null;}};
    function clearNumbers(){for(const n of [planFacts,workFact,verified,review,exceptions,connectionFacts,connectionNote])n.textContent='';}
    function sync(){
      const next=current();rendered=next;root.hidden=next===null;
      const privateMode=next?.mode==='company';plan.hidden=work.hidden=connection.hidden=!next||privateMode;company.hidden=!privateMode;
      for(const [key,control] of buttons){control.disabled=!next?.actions.includes(key);control.hidden=key==='company'?!privateMode:key==='connections'?(!next||privateMode||next.mode!=='normal'):(!next||privateMode);}
      if(!next||privateMode){clearNumbers();badge.textContent=privateMode?'Private':' ';return;}
      badge.textContent=next.mode==='offline'?'Offline owner':'Owner session';
      planNote.textContent=next.planAvailable?'Prepare a question about the saved checklist and reminders. No Calendar lookup.':'A current local plan is unavailable here.';
      const reminderText=next.reminders===null?'One-time due notices unavailable.':`${next.reminders===25?'25+':next.reminders} visible one-time due ${next.reminders===1?'notice':'notices'}. Quiet hours or snooze may hold others.`;
      const checklistText=next.checklist?`${next.checklist.open} open · ${next.checklist.completed} marked complete locally. Inspected ${next.checklist.asOf.slice(0,16).replace('T',' ')} UTC.`:'Checklist not currently inspected.';
      planFacts.textContent=`${checklistText} ${reminderText}`;
      metrics.hidden=!next.activity;
      workFact.textContent=next.activity?`${next.activity.total} recent current-scope journal ${next.activity.total===1?'record':'records'}. Not full history.`:'Recent work snapshot unavailable.';
      verified.textContent=next.activity?String(next.activity.verified):'';review.textContent=next.activity?String(next.activity.review):'';exceptions.textContent=next.activity?String(next.activity.exceptions):'';
      if(next.mode==='offline'){connectionFacts.textContent='No connected work available.';connectionNote.textContent='Provider credentials are not loaded in this offline session.';}
      else if(next.connections){const c=next.connections;connectionFacts.textContent=`${c.saved} saved · ${c.setup} need setup · ${c.blocked} setup unavailable · ${c.unverified} verification unavailable`;connectionNote.textContent='Saved authorization, not live provider reachability.';}
      else{connectionFacts.textContent='Connection snapshot unavailable.';connectionNote.textContent='No live check was made.';}
    }
    doc.addEventListener('visibilitychange',sync);window.addEventListener('pagehide',()=>{ended=true;sync();});
    sync();return Object.freeze({sync});
  }
  window.VanceWorkspaceOverview=Object.freeze({create,projection});
})();
