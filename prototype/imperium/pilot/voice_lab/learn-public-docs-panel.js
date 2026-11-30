/* Exact reviewed public question metadata, temporary literal display only. */
(() => {
  'use strict';
  const PREFIX='learn-public-docs-',SOURCE='Microsoft Learn public documentation search (source references, not independently verified answers)';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const counter=v=>Number.isSafeInteger(v)&&v>=0;
  const argsEqual=(a,b)=>keys(a,'query')&&keys(b,'query')&&a.query===b.query;
  function argumentsFor(value){
    if(typeof value!=='string'||value.length<8||value.length>240||value!==value.trim()||!/^[A-Za-z0-9 .?()#+'_,:-]+$/.test(value)||!/[a-z]/i.test(value)||/(?:password|secret|api[ _-]?key|access[ _-]?token|bearer|private[ _-]?key|https?:|www\.|[0-9a-f]{32,})/i.test(value))return null;
    return {query:value};
  }
  function instant(v){
    if(typeof v!=='string'||v.length>40)return null;
    const m=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{6})?\+00:00$/.exec(v);if(!m||m[0]!==v)return null;
    const ms=Date.parse(v);if(!Number.isFinite(ms)||ms<0)return null;
    const d=new Date(ms);if(d.getUTCFullYear()!==Number(m[1])||d.getUTCMonth()+1!==Number(m[2])||d.getUTCDate()!==Number(m[3])||d.getUTCHours()!==Number(m[4])||d.getUTCMinutes()!==Number(m[5])||d.getUTCSeconds()!==Number(m[6]))return null;
    return ms;
  }
  function literal(v,max){
    if(v===null)return true;
    if(typeof v!=='string'||!v.trim()||/[\x00-\x1f\x7f-\x9f]/.test(v))return false;
    let bytes=0;for(const c of v){const n=c.codePointAt(0);if(n>=0xd800&&n<=0xdfff)return false;bytes+=n<=0x7f?1:n<=0x7ff?2:n<=0xffff?3:4;if(bytes>max)return false;}
    return true;
  }
  function sourceUrl(v){if(typeof v!=='string'||v.length<21||v.length>600||/[\x00-\x20\x7f-\x9f]/.test(v)||!/^https:\/\/learn\.microsoft\.com(?::443)?\//.test(v))return false;try{const u=new URL(v);return u.protocol==='https:'&&u.hostname==='learn.microsoft.com'&&!u.username&&!u.password&&!u.port;}catch{return false;}}
  function projection(v,selected,now,displayMs){
    if(!keys(v,'answer_requested,display_until,metadata_retention,query,retrieved_at,source,sources')||v.source!==SOURCE||v.metadata_retention!=='transient-only'||!argsEqual({query:v.query},selected)||v.answer_requested!==false||!Number.isInteger(displayMs)||displayMs<1||displayMs>60000)return null;
    const retrieved=instant(v.retrieved_at),expiry=instant(v.display_until);
    if(retrieved===null||expiry===null||!Number.isFinite(now)||retrieved>now+5000||expiry<=Math.max(now,retrieved)||expiry-retrieved>120001||displayMs>expiry-retrieved+1)return null;
    if(!Array.isArray(v.sources)||v.sources.length<1||v.sources.length>8||new Set(v.sources.map(x=>x?.url)).size!==v.sources.length||v.sources.some(x=>!keys(x,'title,url')||!sourceUrl(x.url)||!literal(x.title,480)))return null;
    return {view:v,ttl:Math.min(displayMs,expiry-now)};
  }

  function create({document:doc,send,binding,nonce,notice=()=>{},onState=()=>{},setTimer=setTimeout,clearTimer=clearTimeout,clock=()=>Date.now()}){
    const root=doc.getElementById('studio-learn-public-docs-panel');if(!root)return null;
    let active=null,timer=null;
    const node=(tag,cls,text)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
    const button=(text,cls,fn)=>{const b=node('button',cls,text);b.type='button';b.addEventListener('click',fn);return b;};
    const label=(text,input)=>{const l=node('label','stacked-label',text);l.append(input);return l;};
    function current(){const b=doc.hidden?null:binding();return b&&counter(b.scope)&&counter(b.generation)&&b.offline===false?b:null;}
    function live(s){const b=current();return !!s&&s===active&&!!b&&b.scope===s.scope&&b.generation===s.generation;}
    function stopTimer(){if(timer!==null)clearTimer(timer);timer=null;}
    function retireHost(s){if(s?.previewRequest){try{send({type:PREFIX+'retire',scope:s.scope,generation:s.generation,preview_request:s.previewRequest});}catch{}s.previewRequest=null;}}
    function retire(message=''){
      const s=active;active=null;stopTimer();retireHost(s);root.replaceChildren();root.hidden=true;onState(false);if(message)notice(message);
    }
    function arm(s,ms,message){stopTimer();s.expiresAt=clock()+ms;timer=setTimer(()=>{if(active===s)retire(message);},ms);}
    function exactFields(s){return argumentsFor(s.input.value);}
    function reset(s){
      if(!live(s))return retire();if(s.phase==='dispatching')return retire('question request retired. The reviewed question may already have reached Microsoft Learn. No verified result.');
      retireHost(s);stopTimer();s.expiresAt=null;s.phase='entry';s.args=null;s.reviewId=null;s.digest=null;s.confirmRequest=null;s.result.replaceChildren();s.input.disabled=false;s.preview.disabled=false;
    }
    function open(initial){
      if(initial!==undefined&&(!keys(initial,'query')||!argsEqual(initial,argumentsFor(initial.query))))return false;
      if(active)retire();const b=current();if(!b)return false;
      const input=node('input');input.type='text';input.maxLength=240;input.autocomplete='off';input.spellcheck=false;
      if(initial!==undefined)input.value=initial.query;
      const result=node('div','reminder-entry-panel');result.setAttribute('role','status');
      const s={scope:b.scope,generation:b.generation,phase:'entry',input,result,args:null,previewRequest:null,reviewId:null,digest:null,confirmRequest:null,expiresAt:null};active=s;
      s.preview=button('Review exact public question','',()=>preview(s));
      const actions=node('div','controls');actions.append(s.preview,button('Close','',()=>retire()));
      root.replaceChildren(node('h4','','Public documentation search'),node('p','note','No account connection. Enter a short public technical question, not a private topic, link, or credential. Exact question reviewed locally before retrieval.'),label('Public question',input),actions,result);
      input.addEventListener('input',()=>reset(s));root.hidden=false;onState(true);input.focus();return true;
    }
    function preview(s){
      if(!live(s)||s.phase!=='entry')return;
      const args=exactFields(s),request=nonce();if(!args||!hex(request,24)){s.result.replaceChildren(node('p','note','Enter a public technical question of 8–240 ASCII characters, without links, credentials or personal data.'));return;}
      s.previewRequest=request;s.args=args;s.phase='checking';s.preview.disabled=true;s.result.replaceChildren(node('p','note','Checking the exact question locally…'));
      if(send({type:PREFIX+'preview',request,scope:s.scope,generation:s.generation,args:{...args}})!==true)return retire('The local question review was not requested. Nothing transmitted.');
      arm(s,8000,'Local review unavailable. No question lookup requested.');
    }
    function showReview(s,frame){
      stopTimer();const r=frame.review;
      if(!keys(r,'args,expires_in_ms,review_digest,review_id')||!hex(r.review_id,32)||!hex(r.review_digest,64)||!argsEqual(r.args,s.args)||!argsEqual(s.args,exactFields(s))||!Number.isInteger(r.expires_in_ms)||r.expires_in_ms<1||r.expires_in_ms>120000)return retire('The exact public question review could not be confirmed. No question lookup requested.');
      s.reviewId=r.review_id;s.digest=r.review_digest;s.phase='review';s.result.replaceChildren();
      const consent=node('input');consent.type='checkbox';consent.checked=false;
      const confirm=button('Confirm public docs search','primary',()=>dispatch(s,consent,confirm));confirm.disabled=true;
      consent.addEventListener('change',()=>{confirm.disabled=!(live(s)&&s.phase==='review'&&consent.checked===true);});
      s.result.append(node('h4','','Review exact public question'),node('p','task-meta',s.args.query),node('p','note','Confirming sends only this exact public question to https://learn.microsoft.com/api/mcp after tool discovery. The public service may log the question and network IP. No account credentials, conversation context, or model output is sent. No answer synthesis or external action.'),label('This is a public technical question without personal data, credentials or private information; I intend to send it to Microsoft Learn',consent),confirm);
      arm(s,r.expires_in_ms,'Public question review expired. No question lookup requested.');
    }
    function dispatch(s,consent,confirm){
      if(!live(s)||s.phase!=='review'||consent.checked!==true||!argsEqual(s.args,exactFields(s))||!hex(s.reviewId,32)||!hex(s.digest,64)||clock()>=s.expiresAt)return;
      const request=nonce();if(!hex(request,24)||request===s.previewRequest)return retire('The public question read was not confirmed.');
      stopTimer();s.confirmRequest=request;s.phase='dispatching';confirm.disabled=true;consent.disabled=true;s.input.disabled=true;s.preview.disabled=true;
      s.result.replaceChildren(node('p','note','Requesting the reviewed public question documentation references. Waiting for the exact result…'));
      if(send({type:PREFIX+'confirm',request,scope:s.scope,generation:s.generation,preview_request:s.previewRequest,review_id:s.reviewId,review_digest:s.digest,args:{...s.args},public_learn_reviewed:true})!==true)return retire('The public question read could not be confirmed. No automatic retry.');
      arm(s,65000,'The question request could not be verified in time. The question may already have reached Microsoft Learn. No automatic retry.');
    }
    function showResult(s,frame){
      stopTimer();const status=frame.status;
      if(status!=='verified'){
        const messages={'unavailable':'No verified documentation references were returned. The question may already have reached Microsoft Learn. No automatic retry.','throttled':'The public question request was throttled. No automatic retry.','cancelled':'The question request was retired. The question may already have reached Microsoft Learn. No verified result.'};
        if(!Object.hasOwn(messages,status)||frame.view!==null||frame.display_ms!==0)return retire('The question response could not be verified. No automatic retry.');
        return retire(messages[status]);
      }
      const checked=projection(frame.view,s.args,clock(),frame.display_ms);if(!checked)return retire('The public documentation response was stale or could not be verified.');
      s.phase='result';const v=checked.view;
      const sources=node('ul','memory-facts');for(const entry of v.sources){const li=node('li');li.append(node('p','reminder-entry-text',entry.title||'Title not supplied'),node('p','reminder-entry-text',entry.url));sources.append(li);}
      s.result.replaceChildren(node('h4','','Microsoft Learn documentation references'),node('p','task-meta',v.query),node('p','note',SOURCE),node('p','task-meta',`Retrieved (UTC): ${v.retrieved_at}`),sources,node('p','note','Provider-returned official-source references only, not an independently verified answer. No link followed, source body retained, automatic refresh or saved record.'));
      arm(s,checked.ttl,'The temporary public documentation references expired. Request a fresh reviewed search if needed.');
    }
    function receive(frame){
      const s=active;if(!live(s)){if(s)retire();return;}if(s.expiresAt!==null&&clock()>=s.expiresAt)return retire('The temporary question request or display expired.');
      if(!frame||frame.scope!==s.scope||frame.generation!==s.generation)return;
      if(s.phase==='checking'&&frame.type===PREFIX+'preview'&&frame.request===s.previewRequest){if(!keys(frame,'generation,request,review,scope,type'))return retire('The exact public question review could not be confirmed.');showReview(s,frame);return;}
      if(s.phase==='dispatching'&&frame.type===PREFIX+'result'&&frame.request===s.confirmRequest&&frame.review_id===s.reviewId&&frame.review_digest===s.digest){if(!keys(frame,'display_ms,generation,request,review_digest,review_id,scope,status,type,view'))return retire('The question response could not be verified.');showResult(s,frame);}
    }
    return Object.freeze({open,retire,receive,sync(){if(active&&(!live(active)||active.expiresAt!==null&&clock()>=active.expiresAt))retire();},active(){return !!active;}});
  }
  window.VanceLearnPublicDocsPanel=Object.freeze({create,argumentsFor,projection});
})();
