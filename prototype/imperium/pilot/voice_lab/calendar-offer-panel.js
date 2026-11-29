/* Owner-selected availability email draft. Host validates all receipt evidence
 * and creates the ordinary exact Gmail approval; this panel never sends email. */
(()=>{
  'use strict';
  const PREFIX='Offer saved Calendar times by email from exact form ';
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const index=v=>Number.isSafeInteger(v)&&v>=0;
  const exact=(v,keys)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===keys;
  const instant=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{6})?[+-]\d{2}:\d{2}$/.test(v)&&Number.isFinite(Date.parse(v));
  function project(v){
    if(!exact(v,'expires_at,generation,more_windows,observed_at,source_action_id,source_digest,timezone,version,windows')||v.version!=='studio-calendar-offer-v1'||!hex(v.source_action_id,32)||!hex(v.source_digest,64)||!index(v.generation)||!instant(v.observed_at)||typeof v.expires_at!=='number'||!Number.isFinite(v.expires_at)||v.expires_at<=0||typeof v.more_windows!=='boolean'||typeof v.timezone!=='string'||!v.timezone||v.timezone.length>80||!Array.isArray(v.windows)||v.windows.length>24)return null;
    try{new Intl.DateTimeFormat('en-US',{timeZone:v.timezone});}catch{return null;}
    let prior=-Infinity;const windows=[];for(const w of v.windows){if(!exact(w,'end,start')||!instant(w.start)||!instant(w.end)||Date.parse(w.start)<prior||Date.parse(w.start)>=Date.parse(w.end))return null;prior=Date.parse(w.end);windows.push({start:w.start,end:w.end});}
    return {...v,windows};
  }
  function label(value,zone,{minuteOnly=false}={}){
    const date=new Date(value),dateText=new Intl.DateTimeFormat('en-US',{timeZone:zone,weekday:'short',month:'short',day:'numeric',year:'numeric'}).format(date);
    const time=new Intl.DateTimeFormat('en-US',{timeZone:zone,hour:'numeric',minute:'2-digit',...(!minuteOnly&&(value.slice(17,19)!=='00'||value.includes('.'))?{second:'2-digit'}:{})}).format(date);
    const micros=!minuteOnly&&value.includes('.')?value.slice(value.indexOf('.')+1,-6):'';
    return `${dateText}, ${time}${micros?' (fractional seconds '+micros+')':''} (UTC${value.slice(-6)})`;
  }
  const canNarrow=w=>w.start.slice(0,10)===w.end.slice(0,10)&&w.start.slice(-6)===w.end.slice(-6)&&w.start.slice(17)==='00'+w.start.slice(-6)&&w.end.slice(17)==='00'+w.end.slice(-6);
  function selectedWindow(w,start,end){
    if(!canNarrow(w))return start===undefined&&end===undefined?{...w}:null;
    if(typeof start!=='string'||typeof end!=='string'||!/^\d{2}:\d{2}$/.test(start)||!/^\d{2}:\d{2}$/.test(end)||start<w.start.slice(11,16)||end>w.end.slice(11,16)||start>=end)return null;
    const day=w.start.slice(0,10),offset=w.start.slice(-6);return {start:`${day}T${start}:00${offset}`,end:`${day}T${end}:00${offset}`};
  }
  function makeCommand(view,to,windows){
    if(!view||typeof to!=='string'||!to||to.length>254||/[\s<>;,\r\n]/.test(to)||!to.includes('@')||!Array.isArray(windows)||windows.length<1||windows.length>3)return null;
    let prior=-Infinity;for(const w of windows){if(!exact(w,'end,start')||!instant(w.start)||!instant(w.end)||Date.parse(w.start)<prior||Date.parse(w.start)>=Date.parse(w.end)||!view.windows.some(x=>Date.parse(x.start)<=Date.parse(w.start)&&Date.parse(x.end)>=Date.parse(w.end)))return null;prior=Date.parse(w.end);}
    const command=PREFIX+JSON.stringify({source_action_id:view.source_action_id,source_digest:view.source_digest,to,windows:windows.map(w=>({start:w.start,end:w.end})),timezone:view.timezone});
    return command.length<=1800?command:null;
  }
  function ownerLabel(text){
    if(typeof text!=='string'||!text.startsWith(PREFIX)||text.length>1800)return null;
    let form;try{form=JSON.parse(text.slice(PREFIX.length));}catch{return null;}
    if(!exact(form,'source_action_id,source_digest,timezone,to,windows')||!hex(form.source_action_id,32)||!hex(form.source_digest,64)||typeof form.to!=='string'||form.to.length>254||/[\s<>;,\r\n]/.test(form.to)||!form.to.includes('@')||!Array.isArray(form.windows)||form.windows.length<1||form.windows.length>3||!form.windows.every(w=>exact(w,'end,start')&&instant(w.start)&&instant(w.end)))return null;
    return `Prepare an email to ${form.to} offering ${form.windows.length===1?'this meeting window':form.windows.length+' meeting windows'} from my saved Calendar check.`;
  }
  function create({document,root,binding,submit,now=()=>Date.now()}){
    let active=null,timer=null;
    const node=(tag,cls='',text='')=>{const n=document.createElement(tag);n.className=cls;if(text)n.textContent=text;return n;};
    const button=(text,cls,fn)=>{const b=node('button',cls,text);b.type='button';b.onclick=fn;return b;};
    const same=(a,b)=>!!a&&!!b&&a.source_action_id===b.source_action_id&&a.source_digest===b.source_digest&&a.generation===b.generation&&a.scope===b.scope;
    const live=s=>active===s&&same(s,binding())&&s.view.expires_at*1000>now();
    function clear(){if(timer!==null)clearTimeout(timer);timer=null;active=null;root.replaceChildren();root.hidden=true;}
    function open(selection){clear();const view=project(selection?.view);if(!view||!view.windows.length||view.expires_at*1000<=now()||!same(selection,binding()))return false;
      const s=active={...selection,view};root.hidden=false;
      const heading=node('h3','','Offer meeting times');root.append(node('p','eyebrow','SAVED CALENDAR CHECK'),heading,node('p','note','Choose up to three exact open windows. A separate email review follows; nothing is sent yet.'),node('p','offer-observed',`Checked at about ${label(view.observed_at,view.timezone,{minuteOnly:true})} · ${view.timezone}. Availability may have changed.`));
      if(view.more_windows)root.append(node('p','note','Showing the first 24 eligible windows. Run a narrower check for other times.'));
      const recipient=node('label','offer-recipient','Recipient email');const address=node('input');address.type='email';address.required=true;address.maxLength=254;address.placeholder='name@example.com';address.autocomplete='off';recipient.append(address);root.append(recipient);
      const list=node('div','offer-window-list');list.setAttribute('role','group');list.setAttribute('aria-label','Verified open windows');root.append(list);
      const states=[];
      const actions=node('div','controls'),status=node('p','note');status.setAttribute('role','status');status.setAttribute('aria-live','polite');
      const next=button('Prepare email for review','primary',()=>{
        if(!live(s)){clear();return;}
        const windows=states.filter(x=>x.check.checked).map(x=>selectedWindow(x.w,x.start?.value,x.end?.value));
        const command=windows.every(Boolean)&&address.validity.valid?makeCommand(view,address.value,windows):null;
        if(!command){status.textContent='Choose 1–3 valid windows and enter one exact email address.';return;}
        next.disabled=true;
        if(submit(command,s)!==true){next.disabled=false;status.textContent='The review could not open. Finish or clear any unsent draft and try again. Nothing was sent.';return;}
        clear();
      });next.disabled=true;
      function sync(){if(!live(s)){clear();return;}const chosen=states.filter(x=>x.check.checked);next.disabled=!(chosen.length>0&&chosen.length<=3&&address.validity.valid&&chosen.every(x=>selectedWindow(x.w,x.start?.value,x.end?.value)));status.textContent=chosen.length>3?'Select no more than three windows.':`${chosen.length} of 3 selected`;}
      for(const w of view.windows){const row=node('div','offer-window'),labelRow=node('label','offer-window-label');const check=node('input');check.type='checkbox';labelRow.append(check,node('span','',`${label(w.start,view.timezone)} – ${label(w.end,view.timezone)}`));row.append(labelRow);const data={w,check};states.push(data);
        if(canNarrow(w)){const range=node('div','offer-time-range');range.hidden=true;for(const [key,caption,initial] of [['start','From',w.start],['end','Until',w.end]]){const l=node('label','',caption),input=node('input');input.type='time';input.required=true;input.min=w.start.slice(11,16);input.max=w.end.slice(11,16);input.value=initial.slice(11,16);input.oninput=sync;data[key]=input;l.append(input);range.append(l);}row.append(range);check.onchange=()=>{range.hidden=!check.checked;sync();};}
        else check.onchange=sync;
        list.append(row);
      }
      address.oninput=sync;actions.append(next,button('Close','text-button',clear));root.append(status,actions);sync();
      timer=setTimeout(()=>{if(active!==s)return;next.disabled=true;for(const x of states){x.check.disabled=true;if(x.start)x.start.disabled=true;if(x.end)x.end.disabled=true;}address.disabled=true;status.textContent='This saved check is too old for a new offer. Run a fresh Calendar check.';},Math.max(0,Math.min(2147483647,view.expires_at*1000-now())));
      return true;
    }
    return {open,clear,sync(){if(active&&!live(active))clear();}};
  }
  const api=Object.freeze({project,selectedWindow,makeCommand,ownerLabel,create});if(typeof module!=='undefined'&&module.exports)module.exports=api;else window.VanceCalendarOffer=api;
})();
