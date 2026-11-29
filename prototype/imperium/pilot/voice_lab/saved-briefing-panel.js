/* Explicit inspection of current saved owner briefing evidence, not delivery. */
(() => {
  'use strict';
  const TYPE='studio-saved-briefing',VERSION=TYPE+'-v1';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const whole=v=>Number.isSafeInteger(v)&&v>=0;
  const hex=v=>typeof v==='string'&&v.length===24&&!/[^a-f0-9]/.test(v);
  const utc=v=>typeof v==='string'&&v.length<=40&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?\+00:00$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,19)===v.slice(0,19);
  function bytes(v){if(typeof v!=='string')return Infinity;let n=0;for(const c of v){const p=c.codePointAt(0);if(p>=0xd800&&p<=0xdfff)return Infinity;n+=p<128?1:p<2048?2:p<65536?3:4;}return n;}
  const literal=(v,max,multi=false)=>typeof v==='string'&&!!v.trim()&&bytes(v)<=max&&!(multi?/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/u:/[\u0000-\u001f\u007f-\u009f]/u).test(v);
  const categories={meetings:'Meetings',business:'Business',news:'News',markets:'Markets',completed:'Completed work'};
  const displayStatus={retrieved:'Source retrieved',unavailable:'Source unavailable','not-retrieved':'No source retrieved',journal:'Saved local journal'};
  function projection(v){
    if(!keys(v,'as_of,content,coverage,display_ms,generated_at,version')||v.version!==VERSION||!utc(v.as_of)||!utc(v.generated_at)||Date.parse(v.generated_at)>Date.parse(v.as_of)||!literal(v.content,12000,true)||!Number.isSafeInteger(v.display_ms)||v.display_ms<=0||v.display_ms>30000||!Array.isArray(v.coverage)||v.coverage.length<1||v.coverage.length>5)return null;
    const seen=new Set();for(const row of v.coverage){
      if(!keys(row,'category,coverage,retrieved_at,status')||!Object.hasOwn(categories,row.category)||seen.has(row.category)||!Object.hasOwn(displayStatus,row.status))return null;seen.add(row.category);
      if(row.category==='completed'){if(row.status!=='journal'||row.retrieved_at!==v.generated_at||row.coverage!==null)return null;}
      else if(row.status==='not-retrieved'){if(row.retrieved_at!==null||row.coverage!==null)return null;}
      else if(!['retrieved','unavailable'].includes(row.status)||!utc(row.retrieved_at)||Date.parse(row.retrieved_at)>Date.parse(v.as_of)||(row.coverage!==null&&!literal(row.coverage,256)))return null;
    }return v;
  }
  function create({document:doc,root,request,binding,nonce,setTimer=setTimeout,clearTimer=clearTimeout}){
    if(!root)return null;
    const node=(tag,id,cls,value)=>{const n=doc.createElement(tag);if(id)n.id=TYPE+'-'+id;if(cls)n.className=cls;if(value!==undefined)n.textContent=value;return n;};
    const button=(id,label,fn)=>{const n=node('button',id,'',label);n.type='button';n.addEventListener('click',fn);return n;};
    const header=node('h3','heading','','Latest saved briefing'),intro=node('p','','note','Inspect the latest saved briefing evidence and source coverage. This does not refresh any source or prove a briefing was delivered.');
    const open=button('open','Inspect saved briefing',()=>active?clear():start()),status=node('p','status','note',''),body=node('div','body','','');
    open.setAttribute('aria-controls',body.id);open.setAttribute('aria-expanded','false');status.setAttribute('role','status');root.setAttribute('aria-labelledby',header.id);root.replaceChildren(header,intro,open,status,body);body.hidden=true;root.hidden=true;
    let active=null,timer=null;
    function current(){if(doc.hidden||doc.visibilityState==='hidden')return null;const b=binding();return b&&whole(b.scope)&&whole(b.generation)?b:null;}
    const live=(s,b=current())=>!!s&&s===active&&!!b&&s.scope===b.scope&&s.generation===b.generation;
    function stop(){if(timer!==null)clearTimer(timer);timer=null;}
    function clear(message=''){active=null;stop();body.replaceChildren();body.hidden=true;open.setAttribute('aria-expanded','false');status.textContent=message;}
    function sync(){const b=current();root.hidden=!b;open.disabled=!b;if(active&&!live(active,b))clear();}
    function arm(s,ms,message){stop();timer=setTimer(()=>{if(active===s)clear(message);},ms);}
    function start(){const b=current();if(!b){clear();sync();return;}const id=nonce();if(!hex(id)||id===active?.request){clear();return;}clear();const s={scope:b.scope,generation:b.generation,request:id,pending:true};active=s;body.hidden=false;open.setAttribute('aria-expanded','true');status.textContent='Checking the saved briefing journal…';let sent=false;try{sent=request({type:TYPE,request:id,scope:s.scope,generation:s.generation})===true;}catch{}if(!sent){clear('Saved briefing inspection is unavailable.');return;}arm(s,8000,'No saved briefing could be confirmed.');}
    function receive(frame){const s=active;if(!live(s)||!s.pending||!keys(frame,'generation,request,scope,type,view')||frame.type!==TYPE||frame.request!==s.request||frame.scope!==s.scope||frame.generation!==s.generation)return;
      const v=projection(frame.view);if(!v){clear('No current saved briefing could be verified. No source was refreshed.');return;}s.pending=false;stop();status.textContent='Saved snapshot verified against current journal evidence.';
      const controls=node('div','','controls');controls.append(button('refresh','Inspect again',start),button('close','Close',()=>{clear();open.focus({preventScroll:true});}));
      const list=node('ul','coverage','memory-facts');for(const row of v.coverage){const item=node('li');item.append(node('strong','','',categories[row.category]),node('p','','task-meta',displayStatus[row.status]+(row.retrieved_at?' · '+row.retrieved_at.replace('T',' ').replace('+00:00',' UTC'):'')));if(row.coverage!==null)item.append(node('p','','note',row.coverage));list.append(item);}
      const section=node('section','content','recent-dialogue-pair');section.append(node('p','','eyebrow','EXACT SAVED BRIEFING'),node('p','','recent-dialogue-text',v.content));
      body.replaceChildren(node('p','','task-meta','Generated '+v.generated_at.replace('T',' ').replace('+00:00',' UTC')),node('p','','task-meta','Evidence checked '+v.as_of.replace('T',' ').replace('+00:00',' UTC')),list,section,node('p','','note','As saved. No live refresh, provider query or delivery confirmation. Temporary display; inspect again for a new evidence check.'),controls);
      arm(s,v.display_ms,'Temporary saved briefing display expired. Inspect again when ready.');
    }
    root.closest('details')?.addEventListener('toggle',()=>{if(!root.closest('details').open)clear();});sync();return Object.freeze({clear,sync,receive});
  }
  window.VanceSavedBriefing=Object.freeze({create,projection});
})();
