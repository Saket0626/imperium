import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const check=(condition,message)=>{if(!condition)throw Error(message);};
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const selected={title:'Caf\u00e9 (planet)'};
const reviewId='a'.repeat(32),reviewDigest='b'.repeat(64);
const now=Date.parse('2026-11-28T12:00:00+00:00');
const sourceLabel='English Wikipedia (Wikimedia Foundation; community-edited, not independently verified)';
const license='https://creativecommons.org/licenses/by-sa/4.0/';
const record={title:selected.title,intro:'A literal introduction. <img src=x onerror=ignored>\nDo not run.',display_truncated:false,
  source_url:'https://en.wikipedia.org/wiki/Caf%C3%A9_%28planet%29',observed_revision_id:'9007199254740999',
  observed_revision_url:'https://en.wikipedia.org/w/index.php?oldid=9007199254740999',license_url:license,
  license_label:'CC BY-SA 4.0 (general site text license; see article for exceptions and attribution)',
  coverage:'limited-provider-plain-text-intro-not-full-article'};
const view={source:sourceLabel,metadata_retention:'transient-only',title:selected.title,retrieved_at:'2026-11-28T12:00:00+00:00',display_until:'2026-11-28T12:02:00+00:00',record};

function fixture(source){
  class E{
    constructor(tag){this.tagName=tag;this.children=[];this.listeners={};this.attributes={};this.textContent='';this.value='';this.disabled=false;this.hidden=false;}
    setAttribute(k,v){this.attributes[k]=v;}
    addEventListener(k,fn){this.listeners[k]=fn;}
    fire(k){this.listeners[k]?.();}
    click(){if(!this.disabled)this.fire('click');}
    append(...items){this.children.push(...items);}
    replaceChildren(...items){this.children=[...items];}
    focus(){this.focused=true;}
  }
  const root=new E('section'),document={hidden:false,getElementById:id=>id==='studio-wikipedia-public-article-panel'?root:null,createElement:tag=>new E(tag)};
  const window={},sent=[],notices=[],states=[];
  let b={scope:2,generation:3,offline:false},count=1,timer=null,clock=now,available=true;
  new Function('window',source)(window);const api=window.VanceWikipediaPublicArticlePanel;
  const panel=api.create({document,binding:()=>b,nonce:()=>String(count++).padStart(24,'0'),send:x=>{sent.push(x);return available;},notice:x=>notices.push(x),onState:x=>states.push(x),clock:()=>clock,
    setTimer:(fn,ms)=>{timer={fn,at:clock+ms};return 1;},clearTimer:()=>{timer=null;}});
  const nodes=()=>{const all=[];function walk(e){all.push(e);for(const child of e.children)walk(child);}walk(root);return all;};
  const find=text=>nodes().find(x=>x.tagName==='button'&&x.textContent===text);
  const allText=()=>nodes().map(x=>x.textContent).join(' ');
  function open(title=selected.title){check(panel.open(),'panel did not open');const input=nodes().find(x=>x.tagName==='input'&&x.type==='text');input.value=title;return input;}
  function preview(){find('Review exact article title').click();return sent.at(-1);}
  function review(request=sent.at(-1),over={}){panel.receive({type:'wikipedia-public-article-preview',request:request.request,scope:request.scope,generation:request.generation,review:{review_id:reviewId,review_digest:reviewDigest,args:request.args,expires_in_ms:120000},...over});}
  function confirm(){const consent=nodes().find(x=>x.type==='checkbox');consent.checked=true;consent.fire('change');find('Confirm public article read').click();return sent.at(-1);}
  function result(request=sent.at(-1),over={}){panel.receive({type:'wikipedia-public-article-result',request:request.request,scope:request.scope,generation:request.generation,review_id:request.review_id,review_digest:request.review_digest,status:'verified',view,display_ms:60000,...over});}
  function advance(ms){clock+=ms;if(timer&&clock>=timer.at){const old=timer;timer=null;old.fn();}}
  return {api,panel,root,document,sent,notices,states,nodes,find,allText,open,preview,review,confirm,result,advance,set:x=>{b=x;},available:x=>{available=x;}};
}

export function run(source){
  const cases=[],f=fixture(source);
  check(equal(f.api.argumentsFor(selected.title),selected),'exact title');
  for(const bad of ['https://en.wikipedia.org/wiki/Earth','Template:Earth','Earth|Moon','Earth#Moon','Earth_2',' Earth','Earth  Moon','Earth\nMoon','Earth\u200b','a'.repeat(201),'Cafe\u0301','Earth?x=2','\ud800','\u00e9'.repeat(101)])check(f.api.argumentsFor(bad)===null,'invalid title accepted '+JSON.stringify(bad));
  cases.push('exact-title-utf8-grammar-no-url-alias-or-batch');
  f.open();check(!f.sent.length,'automatic lookup');const p=f.preview();check(equal(p,{type:'wikipedia-public-article-preview',request:'1'.padStart(24,'0'),scope:2,generation:3,args:selected}),'exact preview frame');
  f.review(p);const button=f.find('Confirm public article read');check(button.disabled&&!f.sent.some(x=>x.type.endsWith('confirm')),'implied consent');button.fire('click');check(f.sent.length===1,'unchecked consent dispatched');
  check(f.allText().includes('https://en.wikipedia.org/w/api.php')&&f.allText().includes('network IP address')&&f.allText().includes('app contact header')&&f.allText().includes('This is a public article title I intend to send to Wikimedia')&&f.allText().includes('No account connection'),'transmission disclosure missing');
  const confirm=f.confirm();check(equal(confirm,{type:'wikipedia-public-article-confirm',request:'2'.padStart(24,'0'),scope:2,generation:3,preview_request:p.request,review_id:reviewId,review_digest:reviewDigest,args:selected,public_title_reviewed:true}),'exact bound confirmation');button.fire('click');check(f.sent.length===2,'duplicate confirm');cases.push('preview-explicit-consent-digest-one-use');
  f.result(confirm);check(f.allText().includes('Exact English Wikipedia article introduction')&&f.allText().includes(record.intro)&&!f.nodes().some(x=>['img','script','iframe'].includes(x.tagName)),'literal introduction');
  const links=f.nodes().filter(x=>x.tagName==='a');check(links.length===3&&equal(links.map(x=>x.attributes.href),[record.source_url,record.observed_revision_url,license])&&links.every(x=>x.attributes.rel==='noopener noreferrer'&&x.attributes.target==='_blank'),'exact inert attribution links');
  check(f.allText().includes('not the whole article')&&f.allText().includes('Observed revision metadata does not prove')&&f.allText().includes('Retrieved (UTC)')&&f.allText().includes('may omit formatting, notes or citations')&&f.allText().includes('additional credit or licensing notices'),'coverage/attribution explanation');
  f.advance(59999);check(f.panel.active(),'premature clear');f.advance(1);check(!f.panel.active()&&!f.root.children.length&&f.sent.at(-1).type.endsWith('retire'),'temporary display retention');cases.push('literal-attribution-trusted-links-expiry');
  const cut=fixture(source);cut.open();cut.preview();cut.review();cut.confirm();cut.result(undefined,{view:{...view,record:{...record,intro:'\u00e9'.repeat(600),display_truncated:true}}});check(cut.allText().includes('additionally shortened here'),'truncation not disclosed');cases.push('explicit-local-truncation');
  const changed=fixture(source),input=changed.open(),old=changed.preview();input.value='Other';input.fire('input');changed.review(old);check(!changed.find('Confirm public article read')&&changed.sent.at(-1).type.endsWith('retire'),'edited old preview accepted');const newer=changed.preview();changed.review(newer,{review:{review_id:reviewId,review_digest:reviewDigest,args:selected,expires_in_ms:120000}});check(!changed.panel.active(),'mismatched title accepted');cases.push('edited-and-wrong-preview-material');
  const tampered=fixture(source);tampered.open();tampered.preview();tampered.review(undefined,{review:{review_id:reviewId,review_digest:'wrong',args:selected,expires_in_ms:120000}});check(!tampered.panel.active()&&!tampered.sent.some(x=>x.type.endsWith('confirm')),'invalid digest');cases.push('exact-review-digest');
  for(const mode of ['hidden','scope','generation','offline','private','stop','timeout']){const x=fixture(source);x.open();x.preview();x.review();const r=x.confirm();if(mode==='hidden'){x.document.hidden=true;x.panel.sync();x.document.hidden=false;}else if(mode==='scope'){x.set({scope:4,generation:3,offline:false});x.panel.sync();}else if(mode==='generation'){x.set({scope:2,generation:4,offline:false});x.panel.sync();}else if(mode==='offline'){x.set({scope:2,generation:3,offline:true});x.panel.sync();}else if(mode==='private'){x.set(null);x.panel.sync();}else if(mode==='stop')x.panel.retire();else x.advance(25000);x.result(r);check(!x.panel.active()&&!x.root.children.length&&x.sent.at(-1).type.endsWith('retire'),'late result after '+mode);cases.push('retired-'+mode);}
  const stale=fixture(source);stale.open();stale.preview();stale.review();const r=stale.confirm();stale.result(r,{request:'f'.repeat(24)});stale.result(r,{review_id:'f'.repeat(32)});stale.result(r,{review_digest:'f'.repeat(64)});check(!stale.allText().includes('Exact English Wikipedia article introduction'),'wrong result binding published');stale.result(r);check(stale.allText().includes('Exact English Wikipedia article introduction'),'exact later result denied');stale.result(r,{view:{...view,title:'Other'}});check(stale.allText().includes('Exact English Wikipedia article introduction'),'duplicate replaced result');cases.push('nonce-review-digest-and-duplicate-result');
  const invalidRecords=[{title:'Other'},{intro:'a'.repeat(601)},{intro:'\ud800'},{intro:'a\u0085b'},{intro:'\u200b Hidden'},{intro:'   '},{display_truncated:true},{intro:'a'.repeat(600),display_truncated:'true'},{source_url:'https://evil.test'},{observed_revision_url:'https://evil.test'},{observed_revision_id:9007199254740999},{observed_revision_id:'9223372036854775808'},{license_url:'https://evil.test'},{license_label:'Other license'},{coverage:'full-article'},{raw:'unprojected'}];
  for(const bad of [{...view,title:'Other'},{...view,source:'Fake'},{...view,display_until:view.retrieved_at},{...view,retrieved_at:'2026-11-28T12:01:00+00:00'},{...view,raw:'not projected'},...invalidRecords.map(r=>({...view,record:{...record,...r}}))]){const x=fixture(source);x.open();x.preview();x.review();x.confirm();x.result(undefined,{view:bad});check(!x.panel.active()&&!x.root.children.length&&x.notices.at(-1).includes('stale or could not be verified'),'invalid view rendered '+JSON.stringify(bad));}cases.push('closed-projection-literal-source-license-time-bounds');
  for(const status of ['unavailable','cancelled','not-found','redirect','disambiguation','throttled']){const x=fixture(source);x.open();x.preview();x.review();x.confirm();x.result(undefined,{status,view:null,display_ms:0});check(!x.panel.active()&&!x.root.children.length&&!x.notices.at(-1).includes('Exact English Wikipedia article introduction'),'failure shown as success');check(x.sent.filter(v=>v.type.endsWith('confirm')).length===1,'automatic retry');}cases.push('truthful-failure-and-no-expansion-or-retry');
  const expiry=fixture(source);expiry.open();expiry.preview();expiry.review(undefined,{review:{review_id:reviewId,review_digest:reviewDigest,args:selected,expires_in_ms:1}});expiry.advance(1);check(!expiry.panel.active()&&!expiry.sent.some(x=>x.type.endsWith('confirm')),'expired review usable');const pre=fixture(source);pre.open();pre.preview();pre.advance(8000);check(!pre.panel.active()&&pre.notices.at(-1).includes('No article lookup requested'),'preview timeout unclear');cases.push('review-and-preview-timeouts');
  const off=fixture(source);off.set({scope:2,generation:3,offline:true});check(!off.panel.open()&&!off.sent.length,'offline request form open');off.set(null);check(!off.panel.open(),'private form open');cases.push('normal-owner-binding-only');
  return {cases,evidence:'isolated production JS panel with deterministic DOM/frames and time, no host/provider/browser or spend'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/wikipedia-public-article-panel.js',import.meta.url),'utf8')),null,2));
