/* Exact reviewed public DOI metadata, temporary literal display only. */
(() => {
  'use strict';
  const PREFIX='crossref-public-doi-',SOURCE='Crossref public deposited bibliographic metadata (not independently verified)';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const counter=v=>Number.isSafeInteger(v)&&v>=0;
  const argsEqual=(a,b)=>keys(a,'doi')&&keys(b,'doi')&&a.doi===b.doi;
  function argumentsFor(value){
    if(typeof value!=='string'||value.length>213)return null;
    const match=/^10\.[0-9]{4,9}\/([A-Za-z0-9._;()/\-]{1,200})$/.exec(value);
    if(!match||match[0]!==value||!/[A-Za-z0-9]/.test(match[1])||match[1].split('/').some(p=>p===''||p==='.'||p==='..'))return null;
    return {doi:value.toLowerCase()};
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
  function titleField(title,count){return literal(title,768)&&(count===null||counter(count)&&count<=32)&&(title===null||count!==null&&count>0);}
  function projection(v,selected,now,displayMs){
    if(!keys(v,'display_until,doi,metadata_retention,paper_content_retrieved,record,retrieved_at,source')||v.source!==SOURCE||v.metadata_retention!=='transient-only'||!argsEqual({doi:v.doi},selected)||v.paper_content_retrieved!==false||!Number.isInteger(displayMs)||displayMs<1||displayMs>60000)return null;
    const retrieved=instant(v.retrieved_at),expiry=instant(v.display_until),r=v.record;
    if(retrieved===null||expiry===null||!Number.isFinite(now)||retrieved>now+5000||expiry<=Math.max(now,retrieved)||expiry-retrieved>120001||displayMs>expiry-retrieved+1)return null;
    if(!keys(r,'authors,authors_omitted,authors_reported,container_title,container_titles_reported,issued_year,publisher,title,titles_reported')||!titleField(r.title,r.titles_reported)||!titleField(r.container_title,r.container_titles_reported)||!literal(r.publisher,512)||!(r.issued_year===null||Number.isInteger(r.issued_year)&&r.issued_year>=1&&r.issued_year<=9999)||!Array.isArray(r.authors)||r.authors.length>8)return null;
    if(r.authors_reported===null){if(r.authors.length||r.authors_omitted!==null)return null;}
    else if(!counter(r.authors_reported)||r.authors_reported>5000||r.authors.length!==Math.min(8,r.authors_reported)||!counter(r.authors_omitted)||r.authors_omitted!==r.authors_reported-r.authors.length)return null;
    if(r.authors.some(a=>!keys(a,'family,given,name')||!literal(a.family,256)||!literal(a.given,256)||!literal(a.name,256)))return null;
    return {view:v,ttl:Math.min(displayMs,expiry-now)};
  }

  function create({document:doc,send,binding,nonce,notice=()=>{},onState=()=>{},setTimer=setTimeout,clearTimer=clearTimeout,clock=()=>Date.now()}){
    const root=doc.getElementById('studio-crossref-public-doi-panel');if(!root)return null;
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
      if(!live(s))return retire();if(s.phase==='dispatching')return retire('DOI request retired. The reviewed DOI may already have reached Crossref. No verified result.');
      retireHost(s);stopTimer();s.expiresAt=null;s.phase='entry';s.args=null;s.reviewId=null;s.digest=null;s.confirmRequest=null;s.result.replaceChildren();s.input.disabled=false;s.preview.disabled=false;
    }
    function open(initial){
      if(initial!==undefined&&(!keys(initial,'doi')||!argsEqual(initial,argumentsFor(initial.doi))))return false;
      if(active)retire();const b=current();if(!b)return false;
      const input=node('input');input.type='text';input.maxLength=213;input.autocomplete='off';input.spellcheck=false;
      if(initial!==undefined)input.value=initial.doi;
      const result=node('div','reminder-entry-panel');result.setAttribute('role','status');
      const s={scope:b.scope,generation:b.generation,phase:'entry',input,result,args:null,previewRequest:null,reviewId:null,digest:null,confirmRequest:null,expiresAt:null};active=s;
      s.preview=button('Review exact DOI','',()=>preview(s));
      const actions=node('div','controls');actions.append(s.preview,button('Close','',()=>retire()));
      root.replaceChildren(node('h4','','Public DOI metadata'),node('p','note','No account connection. Enter an exact public DOI, not a link, title, or private identifier. The review is local; nothing is transmitted until you confirm.'),label('Public DOI',input),actions,result);
      input.addEventListener('input',()=>reset(s));root.hidden=false;onState(true);input.focus();return true;
    }
    function preview(s){
      if(!live(s)||s.phase!=='entry')return;
      const args=exactFields(s),request=nonce();if(!args||!hex(request,24)){s.result.replaceChildren(node('p','note','Enter a supported exact bare DOI, for example 10.5555/example. Do not paste a URL or search terms.'));return;}
      s.previewRequest=request;s.args=args;s.phase='checking';s.preview.disabled=true;s.result.replaceChildren(node('p','note','Checking the exact DOI locally…'));
      if(send({type:PREFIX+'preview',request,scope:s.scope,generation:s.generation,args:{...args}})!==true)return retire('The local DOI review was not requested. Nothing transmitted.');
      arm(s,8000,'Local review unavailable. No DOI lookup requested.');
    }
    function showReview(s,frame){
      stopTimer();const r=frame.review;
      if(!keys(r,'args,expires_in_ms,review_digest,review_id')||!hex(r.review_id,32)||!hex(r.review_digest,64)||!argsEqual(r.args,s.args)||!argsEqual(s.args,exactFields(s))||!Number.isInteger(r.expires_in_ms)||r.expires_in_ms<1||r.expires_in_ms>120000)return retire('The exact public DOI review could not be confirmed. No DOI lookup requested.');
      s.reviewId=r.review_id;s.digest=r.review_digest;s.phase='review';s.result.replaceChildren();
      const consent=node('input');consent.type='checkbox';consent.checked=false;
      const confirm=button('Confirm public DOI read','primary',()=>dispatch(s,consent,confirm));confirm.disabled=true;
      consent.addEventListener('change',()=>{confirm.disabled=!(live(s)&&s.phase==='review'&&consent.checked===true);});
      s.result.append(node('h4','','Review exact public DOI'),node('p','task-meta',s.args.doi),node('p','note','Confirming sends this exact public DOI to the fixed Crossref API at https://api.crossref.org. Crossref may log the DOI and network IP address. No account or owner contact identifier is sent. Only bibliographic metadata is requested; no paper, abstract, or full-text link.'),label('This is a public DOI I intend to send to Crossref',consent),confirm);
      arm(s,r.expires_in_ms,'Public DOI review expired. No DOI lookup requested.');
    }
    function dispatch(s,consent,confirm){
      if(!live(s)||s.phase!=='review'||consent.checked!==true||!argsEqual(s.args,exactFields(s))||!hex(s.reviewId,32)||!hex(s.digest,64)||clock()>=s.expiresAt)return;
      const request=nonce();if(!hex(request,24)||request===s.previewRequest)return retire('The public DOI read was not confirmed.');
      stopTimer();s.confirmRequest=request;s.phase='dispatching';confirm.disabled=true;consent.disabled=true;s.input.disabled=true;s.preview.disabled=true;
      s.result.replaceChildren(node('p','note','Requesting the reviewed public DOI metadata. Waiting for the exact result…'));
      if(send({type:PREFIX+'confirm',request,scope:s.scope,generation:s.generation,preview_request:s.previewRequest,review_id:s.reviewId,review_digest:s.digest,args:{...s.args},public_doi_reviewed:true})!==true)return retire('The public DOI read could not be confirmed. No automatic retry.');
      arm(s,25000,'The DOI request could not be verified in time. The DOI may already have reached Crossref. No automatic retry.');
    }
    function showResult(s,frame){
      stopTimer();const status=frame.status;
      if(status!=='verified'){
        const messages={'unavailable':'No verified bibliographic metadata was returned. The DOI may already have reached Crossref. No automatic retry.','not-found':'Crossref reported no exact matching record for this DOI. This does not establish whether it is valid elsewhere.','throttled':'The public DOI request was throttled. No automatic retry.','cancelled':'The DOI request was retired. The DOI may already have reached Crossref. No verified result.'};
        if(!Object.hasOwn(messages,status)||frame.view!==null||frame.display_ms!==0)return retire('The DOI response could not be verified. No automatic retry.');
        return retire(messages[status]);
      }
      const checked=projection(frame.view,s.args,clock(),frame.display_ms);if(!checked)return retire('The DOI response was stale or could not be verified. No automatic retry.');
      s.phase='result';const v=checked.view,r=v.record,authors=node('ul','memory-facts');
      const reported=x=>x===null?'Not reported':String(x);
      const titleCoverage=(name,count)=>count===null?`${name} count not reported.`:`${count} deposited ${name.toLowerCase()}${count===1?'':'s'}; at most the first shown.`;
      for(const entry of r.authors){const li=node('li');const terms=[];if(entry.given!==null)terms.push('Given: '+entry.given);if(entry.family!==null)terms.push('Family: '+entry.family);if(entry.name!==null)terms.push('Group/name: '+entry.name);li.append(node('p','reminder-entry-text',terms.length?terms.join(' · '):'Name not reported'));authors.append(li);}
      const metadata=node('div','recent-dialogue-pair');metadata.append(node('p','eyebrow','Title'),node('p','reminder-entry-text',reported(r.title)),node('p','task-meta',titleCoverage('Title',r.titles_reported)),node('p','eyebrow','Publication source'),node('p','reminder-entry-text',reported(r.container_title)),node('p','task-meta',titleCoverage('Container title',r.container_titles_reported)),node('p','eyebrow','Publisher'),node('p','reminder-entry-text',reported(r.publisher)),node('p','eyebrow','Issued year'),node('p','reminder-entry-text',reported(r.issued_year)),node('p','eyebrow','Authors'),node('p','note',r.authors_reported===null?'Author count not reported.':`${r.authors.length} of ${r.authors_reported} deposited author entries shown; ${r.authors_omitted} omitted.`),authors);
      s.result.replaceChildren(node('h4','','Exact Crossref bibliographic metadata'),node('p','task-meta',`DOI: ${v.doi}`),node('p','note',SOURCE),node('p','task-meta',`Retrieved (UTC): ${v.retrieved_at}`),metadata,node('p','note','No paper or abstract retrieved. Metadata is supplied by depositors; this is not a fact-check, citation-quality review, access-status or retraction check. Temporary display; nothing is saved here or automatically refreshed.'));
      arm(s,checked.ttl,'The temporary DOI display expired. Request a fresh reviewed read if needed.');
    }
    function receive(frame){
      const s=active;if(!live(s)){if(s)retire();return;}if(s.expiresAt!==null&&clock()>=s.expiresAt)return retire('The temporary DOI request or display expired.');
      if(!frame||frame.scope!==s.scope||frame.generation!==s.generation)return;
      if(s.phase==='checking'&&frame.type===PREFIX+'preview'&&frame.request===s.previewRequest){if(!keys(frame,'generation,request,review,scope,type'))return retire('The exact public DOI review could not be confirmed.');showReview(s,frame);return;}
      if(s.phase==='dispatching'&&frame.type===PREFIX+'result'&&frame.request===s.confirmRequest&&frame.review_id===s.reviewId&&frame.review_digest===s.digest){if(!keys(frame,'display_ms,generation,request,review_digest,review_id,scope,status,type,view'))return retire('The DOI response could not be verified.');showResult(s,frame);}
    }
    return Object.freeze({open,retire,receive,sync(){if(active&&(!live(active)||active.expiresAt!==null&&clock()>=active.expiresAt))retire();},active(){return !!active;}});
  }
  window.VanceCrossrefPublicDoiPanel=Object.freeze({create,argumentsFor,projection});
})();
