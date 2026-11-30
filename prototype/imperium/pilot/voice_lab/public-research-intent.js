/* Exact composer-to-public-review suggestion. Not a model or provider turn. */
(() => {
  'use strict';
  const VERSION='studio-public-research-suggestion-v1',BASE='studio-public-research-';
  const DOI='(?:please )?(?:read|show|check|look up) (?:the )?(?:crossref metadata for doi|public doi metadata for)';
  const ISBN='(?:please )?(?:read|show|check|look up) (?:the )?(?:open library metadata for isbn|public isbn metadata for)';
  const LEARN='(?:please )?(?:search|find) Microsoft Learn public docs for';
  const WIKI='(?:please )?(?:read|show|check|look up) (?:the )?(?:english wikipedia introduction for title|public wikipedia introduction for)';
  const NWS='(?:read|check|show) +(?:the +)?nws +forecast +for +public +coordinates';
  const P={ 'crossref-doi':new RegExp('^'+DOI+'(?: |$)','i'),'openlibrary-isbn':new RegExp('^'+ISBN+'(?: |$)','i'),'learn-docs':new RegExp('^'+LEARN+'(?: |$)','i'),'wikipedia-article':new RegExp('^'+WIKI+'(?: |$)','i'),'nws-forecast':new RegExp('^'+NWS+'(?: |$)','i')};
  const doiLiteral=new RegExp('^'+DOI+' "([^"\\r\\n]+)"\\.?$','i'),isbnLiteral=new RegExp('^'+ISBN+' "([^"\\r\\n]+)"\\.?$','i'),learnLiteral=new RegExp('^'+LEARN+' "([^"\\r\\n]+)"\\.?$','i'),wikiLiteral=new RegExp('^'+WIKI+' "([^"\\r\\n]+)"\\.?$','i');
  const point='-?(?:0|[1-9][0-9]{0,2})(?:\\.[0-9]{1,4})?',nwsLiteral=new RegExp('^'+NWS+' +('+point+') *, *('+point+') +for +([1-4]) +periods?\\.?$','i');
  const labels={'crossref-doi':'DOI metadata','openlibrary-isbn':'Open Library ISBN metadata','learn-docs':'Microsoft Learn public docs','wikipedia-article':'Wikipedia introduction','nws-forecast':'Public forecast'};
  const examples={'openlibrary-isbn':'Read Open Library metadata for ISBN "9780140328721"','learn-docs':'Search Microsoft Learn public docs for "How does .NET garbage collection work?"','crossref-doi':'Read Crossref metadata for DOI "10.5555/example"','wikipedia-article':'Read English Wikipedia introduction for title "Ada Lovelace"','nws-forecast':'Read NWS forecast for public coordinates 39.7456, -97.0892 for 2 periods'};
  const whole=v=>Number.isSafeInteger(v)&&v>=0,hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const strip=t=>t.replace(/^ +| +$/g,'');
  function bytes(v){if(typeof v!=='string')return Infinity;let n=0;for(const c of v){const p=c.codePointAt(0);if(p>=0xd800&&p<=0xdfff)return Infinity;n+=p<128?1:p<2048?2:p<65536?3:4;}return n;}
  function recognize(text){if(typeof text!=='string')return null;const t=strip(text);return Object.keys(P).find(k=>P[k].test(t))||null;}
  function standardValidators(){return {'crossref-doi':window.VanceCrossrefPublicDoiPanel?.argumentsFor,'openlibrary-isbn':window.VanceOpenLibraryPublicIsbnPanel?.argumentsFor,'learn-docs':window.VanceLearnPublicDocsPanel?.argumentsFor,'wikipedia-article':window.VanceWikipediaPublicArticlePanel?.argumentsFor,'nws-forecast':window.VanceNwsPublicForecastPanel?.argumentsFor};}
  function argsFor(text,kind,validators=standardValidators()){
    if(recognize(text)!==kind||bytes(text)>1024||/[\u0000-\u001f\u007f-\u009f]/u.test(text)||typeof validators[kind]!=='function')return null;
    const t=strip(text),match=(kind==='crossref-doi'?doiLiteral:kind==='openlibrary-isbn'?isbnLiteral:kind==='learn-docs'?learnLiteral:kind==='wikipedia-article'?wikiLiteral:nwsLiteral).exec(t);if(!match||match[0]!==t)return null;
    try{return kind==='nws-forecast'?validators[kind](match[1],match[2],Number(match[3])):validators[kind](match[1]);}catch{return null;}
  }
  function equal(a,b){return !!a&&!!b&&typeof a==='object'&&typeof b==='object'&&!Array.isArray(a)&&!Array.isArray(b)&&Object.keys(a).sort().join(',')===Object.keys(b).sort().join(',')&&Object.keys(a).every(k=>a[k]===b[k]);}
  function projection(v,s,validators){if(!keys(v,'args,kind,status,version')||v.version!==VERSION||v.kind!==s.kind||!['ready','invalid','unavailable'].includes(v.status))return null;if(v.status!=='ready')return v.args===null?v:null;return equal(v.args,argsFor(s.text,s.kind,validators))?v:null;}
  function create({document:doc,root,request,binding,nonce,getComposer,onOpen,consumeComposer,validators=standardValidators(),setTimer=setTimeout,clearTimer=clearTimeout}){
    if(!root)return null;
    const node=(tag,id,cls,value)=>{const n=doc.createElement(tag);if(id)n.id=BASE+id;if(cls)n.className=cls;if(value!==undefined)n.textContent=value;return n;};
    const button=(id,label,cls,fn)=>{const n=node('button',id,cls,label);n.type='button';n.addEventListener('click',fn);return n;};
    let active=null,timer=null,sequence=0,terminalText=null;
    root.hidden=true;root.setAttribute('aria-label','Public research review');
    function current(){if(doc.hidden||doc.visibilityState==='hidden')return null;const b=binding();return b&&whole(b.scope)&&whole(b.generation)&&b.offline===false?b:null;}
    const live=(s,b=current())=>!!s&&active===s&&!!b&&s.scope===b.scope&&s.generation===b.generation&&getComposer()===s.text;
    function stop(){if(timer!==null)clearTimer(timer);timer=null;}
    function clear(){const old=active;active=null;terminalText=null;sequence++;stop();root.replaceChildren();root.hidden=true;if(old){old.text='';old.suggestion=null;}}
    function status(message,text=null,kind=null){clear();if(doc.hidden||doc.visibilityState==='hidden')return;terminalText=text;const p=node('p','status','note',message);p.setAttribute('role','status');const controls=node('div','','controls');controls.append(button('cancel','Close','',clear));root.replaceChildren(node('h3','','','Public research review'),p);if(kind)root.append(node('p','','task-meta','Use an exact, separate request: '+examples[kind]));root.append(controls);root.hidden=false;}
    function sync(){if(doc.hidden||doc.visibilityState==='hidden'){clear();return;}if(active&&!live(active))clear();else if(terminalText!==null&&getComposer()!==terminalText)clear();}
    function target(v){if(v.kind==='crossref-doi')return 'Public DOI: '+v.args.doi;if(v.kind==='openlibrary-isbn')return 'Public ISBN: '+v.args.isbn;if(v.kind==='learn-docs')return 'Public Microsoft Learn question: '+v.args.query;if(v.kind==='wikipedia-article')return 'Exact English Wikipedia title: '+v.args.title;return `Public coordinates: ${v.args.latitude}, ${v.args.longitude} · ${v.args.periods} ${v.args.periods===1?'period':'periods'}`;}
    function prepare(text){
      const kind=recognize(text);if(!kind)return false;
      // This hook is called only on an explicit owner composer submission.
      // Never accept another surface's text, a model reply or a stale draft.
      if(getComposer()!==text){clear();return true;}
      if(doc.hidden||doc.visibilityState==='hidden'){clear();return true;}
      const b=current();if(!b){status('Public research reviews are unavailable in this session. Nothing was sent. Your text remains in the composer.',text);return true;}
      if(active&&live(active,b)&&active.kind===kind&&active.text===text)return true;
      const expected=argsFor(text,kind,validators);if(!expected){status('This is not a supported exact public research request. Nothing was sent. Edit your text or make a separate request.',text,kind);return true;}
      clear();const id=nonce();if(!hex(id,24)){status('The local review could not be prepared. Nothing was sent.',text);return true;}
      const s={scope:b.scope,generation:b.generation,kind,text,request:id,phase:'pending',suggestion:null};active=s;
      const p=node('p','status','note','Checking the exact request locally. No public service has been contacted.');p.setAttribute('role','status');root.replaceChildren(node('h3','','','Public research review'),p,button('cancel','Cancel','',clear));root.hidden=false;
      let sent=false;try{sent=request({type:BASE+'prepare',request:id,scope:s.scope,generation:s.generation,text:s.text})===true;}catch{}
      if(!sent){status('The local review could not be prepared. No public service was contacted. Your text remains.',text);return true;}
      timer=setTimer(()=>{if(active===s)status('The local review could not be confirmed. No public service was contacted. Your text remains.',text);},8000);return true;
    }
    function open(s,v){if(!live(s)||s.phase!=='prepared'||s.suggestion!==v||!projection(v,s,validators))return;const serial=sequence;s.phase='opening';let opened=false;try{opened=onOpen({kind:v.kind,args:{...v.args},scope:s.scope,generation:s.generation})===true;}catch{}
      if(sequence!==serial||!live(s))return;
      if(!opened){status('The exact review could not be opened. No public service was contacted. Your text remains.',s.text);return;}
      const original=s.text;clear();try{consumeComposer(original);}catch{} // callback must compare exact unchanged text before clearing
    }
    function receive(frame){const s=active;if(!live(s)||s.phase!=='pending'||!keys(frame,'generation,request,scope,suggestion,type')||frame.type!==BASE+'prepared'||frame.request!==s.request||frame.scope!==s.scope||frame.generation!==s.generation)return;
      const v=projection(frame.suggestion,s,validators);stop();if(!v){status('The exact local review could not be verified. No public service was contacted. Your text remains.',s.text);return;}
      if(v.status==='invalid'){status('This is not a supported exact public research request. Nothing was sent. Edit your text or make a separate request.',s.text,s.kind);return;}
      if(v.status==='unavailable'){status(`${labels[s.kind]} review is unavailable in this session. No public service was contacted. Your text remains.`,s.text);return;}
      s.phase='prepared';s.suggestion=v;const p=node('p','status','note','Ready to open the exact local review. Nothing has been retrieved or sent.');p.setAttribute('role','status');const controls=node('div','','controls'),choose=button('open',`Open ${labels[s.kind]} review`,'primary',()=>open(s,v));controls.append(choose,button('cancel','Cancel','',clear));root.replaceChildren(node('h3','','','Public research review'),node('p','','reminder-entry-text',target(v)),p,node('p','','note','Opening only fills the existing review form. You still need to review, check public consent, and confirm before any internet request.'),controls);
      timer=setTimer(()=>{if(active===s)status('The exact local suggestion expired. Your text remains.',s.text);},90000);
    }
    return Object.freeze({prepare,receive,sync,clear});
  }
  window.VancePublicResearchIntent=Object.freeze({create,recognize,arguments:argsFor,projection});
})();
