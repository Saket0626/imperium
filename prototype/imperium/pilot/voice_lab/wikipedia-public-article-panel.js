/* Explicit exact public title, attributed literal intro, no model or durable copy. */
(() => {
  'use strict';
  const PREFIX='wikipedia-public-article-';
  const SOURCE='English Wikipedia (Wikimedia Foundation; community-edited, not independently verified)';
  const LICENSE='https://creativecommons.org/licenses/by-sa/4.0/';
  const LICENSE_LABEL='CC BY-SA 4.0 (general site text license; see article for exceptions and attribution)';
  const COVERAGE='limited-provider-plain-text-intro-not-full-article';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const counter=v=>Number.isSafeInteger(v)&&v>=0;
  const argsEqual=(a,b)=>keys(a,'title')&&keys(b,'title')&&a.title===b.title;

  function utf8Bytes(value){
    let bytes=0;
    for(const c of value){const n=c.codePointAt(0); if(n>=0xd800&&n<=0xdfff)return Infinity;
      bytes+=n<=0x7f?1:n<=0x7ff?2:n<=0xffff?3:4;}
    return bytes;
  }
  function argumentsFor(value){
    if(typeof value!=='string'||!value||value!==value.trim()||value.includes('  ')||value.normalize('NFC')!==value||
      /[:|#\[\]{}<>/%?&=\\_"]/.test(value)||/\p{C}/u.test(value)||!/[\p{L}\p{N}]/u.test(value)||
      Array.from(value).some(c=>c!==' '&&/\p{White_Space}/u.test(c))||utf8Bytes(value)>200)return null;
    return {title:value};
  }
  function instant(v){
    if(typeof v!=='string'||v.length>40)return null;
    const m=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{6})?\+00:00$/.exec(v);
    if(!m||m[0]!==v)return null;
    const ms=Date.parse(v);if(!Number.isFinite(ms)||ms<0)return null;
    const d=new Date(ms);
    if(d.getUTCFullYear()!==Number(m[1])||d.getUTCMonth()+1!==Number(m[2])||d.getUTCDate()!==Number(m[3])||
      d.getUTCHours()!==Number(m[4])||d.getUTCMinutes()!==Number(m[5])||d.getUTCSeconds()!==Number(m[6]))return null;
    return ms;
  }
  function sourceLink(title){
    return 'https://en.wikipedia.org/wiki/'+encodeURIComponent(title.replace(/ /g,'_')).replace(/[!'()*]/g,c=>'%'+c.charCodeAt(0).toString(16).toUpperCase());
  }
  function revisionLink(id){return 'https://en.wikipedia.org/w/index.php?oldid='+id;}
  function validRevision(id){return typeof id==='string'&&/^[1-9][0-9]{0,18}$/.test(id)&&
    (id.length<19||id<='9223372036854775807');}
  function projection(v,selected,now,displayMs){
    if(!keys(v,'display_until,metadata_retention,record,retrieved_at,source,title')||v.source!==SOURCE||
      v.metadata_retention!=='transient-only'||!argsEqual({title:v.title},selected)||!argumentsFor(v.title)||
      !Number.isInteger(displayMs)||displayMs<1||displayMs>60000)return null;
    const retrieved=instant(v.retrieved_at),expiry=instant(v.display_until),r=v.record;
    if(retrieved===null||expiry===null||!Number.isFinite(now)||retrieved>now+5000||expiry<=Math.max(now,retrieved)||
      expiry-retrieved>120001||displayMs>expiry-retrieved+1)return null;
    if(!keys(r,'coverage,display_truncated,intro,license_label,license_url,observed_revision_id,observed_revision_url,source_url,title')||
      r.title!==selected.title||typeof r.intro!=='string'||!r.intro.trim()||
      /\p{C}/u.test(r.intro.replace(/[\n\t]/g,''))||Array.from(r.intro).length>600||utf8Bytes(r.intro)>8192||
      typeof r.display_truncated!=='boolean'||r.display_truncated&&Array.from(r.intro).length!==600||
      !validRevision(r.observed_revision_id)||r.source_url!==sourceLink(selected.title)||
      r.observed_revision_url!==revisionLink(r.observed_revision_id)||r.license_url!==LICENSE||
      r.license_label!==LICENSE_LABEL||r.coverage!==COVERAGE)return null;
    return {view:v,ttl:Math.min(displayMs,expiry-now)};
  }

  function create({document:doc,send,binding,nonce,notice=()=>{},onState=()=>{},setTimer=setTimeout,clearTimer=clearTimeout,clock=()=>Date.now()}){
    const root=doc.getElementById('studio-wikipedia-public-article-panel');if(!root)return null;
    let active=null,timer=null;
    const node=(tag,cls,text)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
    const button=(text,cls,fn)=>{const b=node('button',cls,text);b.type='button';b.addEventListener('click',fn);return b;};
    const label=(text,input)=>{const l=node('label','stacked-label',text);l.append(input);return l;};
    const link=(text,url)=>{const a=node('a','',text);a.setAttribute('href',url);a.setAttribute('target','_blank');a.setAttribute('rel','noopener noreferrer');return a;};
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
      if(!live(s))return retire();
      if(s.phase==='dispatching')return retire('Article request retired. The reviewed title may already have reached Wikimedia. No verified result.');
      retireHost(s);stopTimer();s.expiresAt=null;s.phase='entry';s.args=null;s.reviewId=null;s.digest=null;s.confirmRequest=null;
      s.result.replaceChildren();s.input.disabled=false;s.preview.disabled=false;
    }
    function open(initial){
      if(initial!==undefined&&(!keys(initial,'title')||!argsEqual(initial,argumentsFor(initial.title))))return false;
      if(active)retire();const b=current();if(!b)return false;
      const input=node('input');input.type='text';input.autocomplete='off';input.spellcheck=false;
      if(initial!==undefined)input.value=initial.title;
      const result=node('div','reminder-entry-panel');result.setAttribute('role','status');
      const s={scope:b.scope,generation:b.generation,phase:'entry',input,result,args:null,previewRequest:null,reviewId:null,digest:null,confirmRequest:null,expiresAt:null};active=s;
      s.preview=button('Review exact article title','',()=>preview(s));
      const controls=node('div','controls');controls.append(s.preview,button('Close','',()=>retire()));
      root.replaceChildren(node('h4','','Public Wikipedia introduction'),node('p','note','No account connection. Enter an exact public English Wikipedia article title, not a URL, search or private name. The local review sends nothing until you confirm.'),label('Exact public article title',input),controls,result);
      input.addEventListener('input',()=>reset(s));root.hidden=false;onState(true);input.focus();return true;
    }
    function preview(s){
      if(!live(s)||s.phase!=='entry')return;
      const args=exactFields(s),request=nonce();if(!args||!hex(request,24)){s.result.replaceChildren(node('p','note','Enter a supported exact article title, for example Earth. Do not paste a URL or search terms.'));return;}
      s.previewRequest=request;s.args=args;s.phase='checking';s.preview.disabled=true;
      s.result.replaceChildren(node('p','note','Checking the exact title locally...'));
      if(send({type:PREFIX+'preview',request,scope:s.scope,generation:s.generation,args:{...args}})!==true)return retire('The local article review was not requested. Nothing transmitted.');
      arm(s,8000,'Local review unavailable. No article lookup requested.');
    }
    function showReview(s,frame){
      stopTimer();const r=frame.review;
      if(!keys(r,'args,expires_in_ms,review_digest,review_id')||!hex(r.review_id,32)||!hex(r.review_digest,64)||!argsEqual(r.args,s.args)||!argsEqual(s.args,exactFields(s))||!Number.isInteger(r.expires_in_ms)||r.expires_in_ms<1||r.expires_in_ms>120000)return retire('The exact article review could not be confirmed. No article lookup requested.');
      s.reviewId=r.review_id;s.digest=r.review_digest;s.phase='review';s.result.replaceChildren();
      const consent=node('input');consent.type='checkbox';consent.checked=false;
      const confirm=button('Confirm public article read','primary',()=>dispatch(s,consent,confirm));confirm.disabled=true;
      consent.addEventListener('change',()=>{confirm.disabled=!(live(s)&&s.phase==='review'&&consent.checked===true);});
      s.result.append(node('h4','','Review exact article title'),node('p','task-meta',s.args.title),
        node('p','note','Confirming sends this exact public title to English Wikipedia at https://en.wikipedia.org/w/api.php. Wikimedia may log the title, app contact header and network IP address. No connected account or inferred owner contact is sent. Only the bounded plain-text introduction and source metadata are requested.'),
        label('This is a public article title I intend to send to Wikimedia',consent),confirm);
      arm(s,r.expires_in_ms,'Public article review expired. No article lookup requested.');
    }
    function dispatch(s,consent,confirm){
      if(!live(s)||s.phase!=='review'||consent.checked!==true||!argsEqual(s.args,exactFields(s))||!hex(s.reviewId,32)||!hex(s.digest,64)||clock()>=s.expiresAt)return;
      const request=nonce();if(!hex(request,24)||request===s.previewRequest)return retire('The public article read was not confirmed.');
      stopTimer();s.confirmRequest=request;s.phase='dispatching';confirm.disabled=true;consent.disabled=true;s.input.disabled=true;s.preview.disabled=true;
      s.result.replaceChildren(node('p','note','Requesting the reviewed public article introduction. Waiting for the exact result...'));
      if(send({type:PREFIX+'confirm',request,scope:s.scope,generation:s.generation,preview_request:s.previewRequest,review_id:s.reviewId,review_digest:s.digest,args:{...s.args},public_title_reviewed:true})!==true)return retire('The public article read could not be confirmed. No automatic retry.');
      arm(s,25000,'The article request could not be verified in time. The title may already have reached Wikimedia. No automatic retry.');
    }
    function showResult(s,frame){
      stopTimer();const status=frame.status;
      if(status!=='verified'){
        const messages={unavailable:'No verified article introduction was returned. The title may already have reached Wikimedia. No automatic retry.',
          'not-found':'English Wikipedia reported no exact matching article for this title.',
          redirect:'The requested title is a redirect. No other title was followed.',
          disambiguation:'The requested title is a disambiguation page. No other title was selected.',
          throttled:'The public article request was throttled. No automatic retry.',
          cancelled:'The article request was retired. The title may already have reached Wikimedia. No verified result.'};
        if(!Object.hasOwn(messages,status)||frame.view!==null||frame.display_ms!==0)return retire('The article response could not be verified. No automatic retry.');
        return retire(messages[status]);
      }
      const checked=projection(frame.view,s.args,clock(),frame.display_ms);if(!checked)return retire('The article response was stale or could not be verified. No automatic retry.');
      s.phase='result';const v=checked.view,r=v.record;
      const citation=node('div','recent-dialogue-pair');citation.append(node('p','eyebrow','Source and attribution'),
        link('Open source article and contributor history',r.source_url),node('p','task-meta','Retrieved (UTC): '+v.retrieved_at),
        link('Observed revision '+r.observed_revision_id,r.observed_revision_url),
        node('p','note','Observed revision metadata does not prove the excerpt was generated from precisely that revision.'),
        link('CC BY-SA 4.0 license',r.license_url),node('p','note',r.license_label),
        node('p','note','Source article may include additional credit or licensing notices. See the article for those notices. Opening a link uses your regular browser and its ordinary site and network privacy behavior.'));
      s.result.replaceChildren(node('h4','','Exact English Wikipedia article introduction'),node('p','task-meta',r.title),node('p','note',SOURCE),
        node('p','eyebrow','Limited plain-text excerpt'),node('p','reminder-entry-text',r.intro),
        node('p','note',r.display_truncated?'The displayed excerpt was additionally shortened here.':'The provider supplies a limited introductory extract, not the whole article.'),citation,
        node('p','note','The provider may omit formatting, notes or citations. This is not a fact-check, complete article or independent guidance. Temporary display; nothing is saved here or automatically refreshed.'));
      arm(s,checked.ttl,'The temporary article display expired. Request a fresh reviewed read if needed.');
    }
    function receive(frame){
      const s=active;if(!live(s)){if(s)retire();return;}if(s.expiresAt!==null&&clock()>=s.expiresAt)return retire('The temporary article request or display expired.');
      if(!frame||frame.scope!==s.scope||frame.generation!==s.generation)return;
      if(s.phase==='checking'&&frame.type===PREFIX+'preview'&&frame.request===s.previewRequest){if(!keys(frame,'generation,request,review,scope,type'))return retire('The exact article review could not be confirmed.');showReview(s,frame);return;}
      if(s.phase==='dispatching'&&frame.type===PREFIX+'result'&&frame.request===s.confirmRequest&&frame.review_id===s.reviewId&&frame.review_digest===s.digest){if(!keys(frame,'display_ms,generation,request,review_digest,review_id,scope,status,type,view'))return retire('The article response could not be verified.');showResult(s,frame);}
    }
    return Object.freeze({open,retire,receive,sync(){if(active&&(!live(active)||active.expiresAt!==null&&clock()>=active.expiresAt))retire();},active(){return !!active;}});
  }
  window.VanceWikipediaPublicArticlePanel=Object.freeze({create,argumentsFor,projection});
})();
