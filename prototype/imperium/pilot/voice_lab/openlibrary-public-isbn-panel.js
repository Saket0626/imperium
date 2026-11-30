/* Exact reviewed public ISBN metadata, temporary literal display only. */
(() => {
  'use strict';
  const PREFIX='openlibrary-public-isbn-',SOURCE='Open Library public catalog record for reviewed ISBN (not independently verified)';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const counter=v=>Number.isSafeInteger(v)&&v>=0;
  const argsEqual=(a,b)=>keys(a,'isbn')&&keys(b,'isbn')&&a.isbn===b.isbn;
  function argumentsFor(value){
    if(typeof value!=='string'||value.length>25||/[^0-9Xx -]/.test(value)||!/^[0-9Xx]+(?:[- ][0-9Xx]+)*$/.test(value))return null;
    const isbn=value.replace(/[- ]/g,'').toUpperCase();if(!/^(?:[0-9]{9}[0-9X]|97[89][0-9]{10})$/.test(isbn))return null;
    const sum=[...isbn].reduce((a,c,i)=>a+(c==='X'?10:Number(c))*(isbn.length===10?10-i:i%2===0?1:3),0);
    return sum%(isbn.length===10?11:10)===0?{isbn}:null;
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
  function names(values,count,omitted,max,bytes){
    if(!Array.isArray(values)||values.length>max||values.some(v=>!literal(v,bytes)))return false;
    if(count===null)return values.length===0&&omitted===null;
    return counter(count)&&count<=128&&values.length===Math.min(max,count)&&counter(omitted)&&omitted===count-values.length;
  }
  function projection(v,selected,now,displayMs){
    if(!keys(v,'book_content_requested,display_until,isbn,metadata_retention,record,retrieved_at,source')||v.source!==SOURCE||v.metadata_retention!=='transient-only'||!argsEqual({isbn:v.isbn},selected)||v.book_content_requested!==false||!Number.isInteger(displayMs)||displayMs<1||displayMs>60000)return null;
    const retrieved=instant(v.retrieved_at),expiry=instant(v.display_until),r=v.record;
    if(retrieved===null||expiry===null||!Number.isFinite(now)||retrieved>now+5000||expiry<=Math.max(now,retrieved)||expiry-retrieved>120001||displayMs>expiry-retrieved+1)return null;
    if(!keys(r,'authors,authors_omitted,authors_reported,edition_id,number_of_pages,publication_date,publishers,publishers_omitted,publishers_reported,subtitle,title')||typeof r.edition_id!=='string'||!/^OL[0-9]{1,12}M$/.test(r.edition_id)||!/^[A-Z0-9]+$/.test(r.edition_id)||/[^A-Z0-9]/.test(r.edition_id)||!literal(r.title,768)||r.title===null||!literal(r.subtitle,768)||!literal(r.publication_date,256)||!(r.number_of_pages===null||Number.isInteger(r.number_of_pages)&&r.number_of_pages>=1&&r.number_of_pages<=1000000)||!names(r.authors,r.authors_reported,r.authors_omitted,8,256)||!names(r.publishers,r.publishers_reported,r.publishers_omitted,4,512))return null;
    return {view:v,ttl:Math.min(displayMs,expiry-now)};
  }

  function create({document:doc,send,binding,nonce,notice=()=>{},onState=()=>{},setTimer=setTimeout,clearTimer=clearTimeout,clock=()=>Date.now()}){
    const root=doc.getElementById('studio-openlibrary-public-isbn-panel');if(!root)return null;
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
      if(!live(s))return retire();if(s.phase==='dispatching')return retire('ISBN request retired. The reviewed ISBN may already have reached Open Library. No verified result.');
      retireHost(s);stopTimer();s.expiresAt=null;s.phase='entry';s.args=null;s.reviewId=null;s.digest=null;s.confirmRequest=null;s.result.replaceChildren();s.input.disabled=false;s.preview.disabled=false;
    }
    function open(initial){
      if(initial!==undefined&&(!keys(initial,'isbn')||!argsEqual(initial,argumentsFor(initial.isbn))))return false;
      if(active)retire();const b=current();if(!b)return false;
      const input=node('input');input.type='text';input.maxLength=25;input.autocomplete='off';input.spellcheck=false;
      if(initial!==undefined)input.value=initial.isbn;
      const result=node('div','reminder-entry-panel');result.setAttribute('role','status');
      const s={scope:b.scope,generation:b.generation,phase:'entry',input,result,args:null,previewRequest:null,reviewId:null,digest:null,confirmRequest:null,expiresAt:null};active=s;
      s.preview=button('Review exact ISBN','',()=>preview(s));
      const actions=node('div','controls');actions.append(s.preview,button('Close','',()=>retire()));
      root.replaceChildren(node('h4','','Public ISBN catalog'),node('p','note','No account connection. Enter a checksum-valid ISBN-10 or ISBN-13, not a general title or a link. The normalized number is reviewed locally before any request.'),label('Public ISBN',input),actions,result);
      input.addEventListener('input',()=>reset(s));root.hidden=false;onState(true);input.focus();return true;
    }
    function preview(s){
      if(!live(s)||s.phase!=='entry')return;
      const args=exactFields(s),request=nonce();if(!args||!hex(request,24)){s.result.replaceChildren(node('p','note','Enter a valid ISBN-10 or ISBN-13, for example 9780140328721. Hyphens/spaces allowed; no URL or search terms.'));return;}
      s.previewRequest=request;s.args=args;s.phase='checking';s.preview.disabled=true;s.result.replaceChildren(node('p','note','Checking the exact ISBN locallyâ€¦'));
      if(send({type:PREFIX+'preview',request,scope:s.scope,generation:s.generation,args:{...args}})!==true)return retire('The local ISBN review was not requested. Nothing transmitted.');
      arm(s,8000,'Local review unavailable. No ISBN lookup requested.');
    }
    function showReview(s,frame){
      stopTimer();const r=frame.review;
      if(!keys(r,'args,expires_in_ms,review_digest,review_id')||!hex(r.review_id,32)||!hex(r.review_digest,64)||!argsEqual(r.args,s.args)||!argsEqual(s.args,exactFields(s))||!Number.isInteger(r.expires_in_ms)||r.expires_in_ms<1||r.expires_in_ms>120000)return retire('The exact public ISBN review could not be confirmed. No ISBN lookup requested.');
      s.reviewId=r.review_id;s.digest=r.review_digest;s.phase='review';s.result.replaceChildren();
      const consent=node('input');consent.type='checkbox';consent.checked=false;
      const confirm=button('Confirm public ISBN read','primary',()=>dispatch(s,consent,confirm));confirm.disabled=true;
      consent.addEventListener('change',()=>{confirm.disabled=!(live(s)&&s.phase==='review'&&consent.checked===true);});
      s.result.append(node('h4','','Review exact public ISBN'),node('p','task-meta',s.args.isbn),node('p','note','Confirming sends this exact public ISBN to the fixed catalog API at https://openlibrary.org. Open Library may log the ISBN and network IP. No account or owner contact identifier is sent. Catalog metadata only; no cover, borrow or book-content request.'),label('This is a public ISBN I intend to send to Open Library',consent),confirm);
      arm(s,r.expires_in_ms,'Public ISBN review expired. No ISBN lookup requested.');
    }
    function dispatch(s,consent,confirm){
      if(!live(s)||s.phase!=='review'||consent.checked!==true||!argsEqual(s.args,exactFields(s))||!hex(s.reviewId,32)||!hex(s.digest,64)||clock()>=s.expiresAt)return;
      const request=nonce();if(!hex(request,24)||request===s.previewRequest)return retire('The public ISBN read was not confirmed.');
      stopTimer();s.confirmRequest=request;s.phase='dispatching';confirm.disabled=true;consent.disabled=true;s.input.disabled=true;s.preview.disabled=true;
      s.result.replaceChildren(node('p','note','Requesting the reviewed public ISBN metadata. Waiting for the exact resultâ€¦'));
      if(send({type:PREFIX+'confirm',request,scope:s.scope,generation:s.generation,preview_request:s.previewRequest,review_id:s.reviewId,review_digest:s.digest,args:{...s.args},public_isbn_reviewed:true})!==true)return retire('The public ISBN read could not be confirmed. No automatic retry.');
      arm(s,25000,'The ISBN request could not be verified in time. The ISBN may already have reached Open Library. No automatic retry.');
    }
    function showResult(s,frame){
      stopTimer();const status=frame.status;
      if(status!=='verified'){
        const messages={'unavailable':'No verified bibliographic metadata was returned. The ISBN may already have reached Open Library. No automatic retry.','not-found':'Open Library reported no exact matching record for this ISBN. This does not establish whether it is valid elsewhere.','throttled':'The public ISBN request was throttled. No automatic retry.','cancelled':'The ISBN request was retired. The ISBN may already have reached Open Library. No verified result.'};
        if(!Object.hasOwn(messages,status)||frame.view!==null||frame.display_ms!==0)return retire('The ISBN response could not be verified. No automatic retry.');
        return retire(messages[status]);
      }
      const checked=projection(frame.view,s.args,clock(),frame.display_ms);if(!checked)return retire('The ISBN response was stale or could not be verified. No automatic retry.');
      s.phase='result';const v=checked.view,r=v.record;
      const reported=x=>x===null?'Not reported':String(x);
      const metadata=node('div','recent-dialogue-pair');
      metadata.append(node('p','eyebrow','Selected edition ID'),node('p','task-meta',r.edition_id),node('p','eyebrow','Title'),node('p','reminder-entry-text',r.title),node('p','eyebrow','Subtitle'),node('p','reminder-entry-text',reported(r.subtitle)),node('p','eyebrow','Publication date (catalog label)'),node('p','reminder-entry-text',reported(r.publication_date)),node('p','eyebrow','Page count'),node('p','reminder-entry-text',reported(r.number_of_pages)));
      for(const [key,labelName] of [['authors','Authors'],['publishers','Publishers']]){
        metadata.append(node('p','eyebrow',labelName),node('p','note',r[key+'_reported']===null?labelName+' count not reported.':`${r[key].length} of ${r[key+'_reported']} catalog entries shown; ${r[key+'_omitted']} omitted.`));
        const list=node('ul','memory-facts');for(const entry of r[key]){const li=node('li');li.append(node('p','reminder-entry-text',reported(entry)));list.append(li);}metadata.append(list);
      }
      s.result.replaceChildren(node('h4','','Open Library ISBN catalog record'),node('p','task-meta',`ISBN: ${v.isbn}`),node('p','note',SOURCE),node('p','task-meta',`Retrieved (UTC): ${v.retrieved_at}`),metadata,node('p','note','A single catalog record was returned for this ISBN. This does not prove a unique edition, current availability, ownership, or price. No book text or cover requested or displayed. Temporary display; no saved record or automatic refresh.'));
      arm(s,checked.ttl,'The temporary ISBN display expired. Request a fresh reviewed read if needed.');
    }
    function receive(frame){
      const s=active;if(!live(s)){if(s)retire();return;}if(s.expiresAt!==null&&clock()>=s.expiresAt)return retire('The temporary ISBN request or display expired.');
      if(!frame||frame.scope!==s.scope||frame.generation!==s.generation)return;
      if(s.phase==='checking'&&frame.type===PREFIX+'preview'&&frame.request===s.previewRequest){if(!keys(frame,'generation,request,review,scope,type'))return retire('The exact public ISBN review could not be confirmed.');showReview(s,frame);return;}
      if(s.phase==='dispatching'&&frame.type===PREFIX+'result'&&frame.request===s.confirmRequest&&frame.review_id===s.reviewId&&frame.review_digest===s.digest){if(!keys(frame,'display_ms,generation,request,review_digest,review_id,scope,status,type,view'))return retire('The ISBN response could not be verified.');showResult(s,frame);}
    }
    return Object.freeze({open,retire,receive,sync(){if(active&&(!live(active)||active.expiresAt!==null&&clock()>=active.expiresAt))retire();},active(){return !!active;}});
  }
  window.VanceOpenLibraryPublicIsbnPanel=Object.freeze({create,argumentsFor,projection});
})();
