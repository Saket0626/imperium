import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const check=(condition,message)=>{if(!condition)throw Error(message);};
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const selected={isbn:'9780140328721'},reviewId='a'.repeat(32),reviewDigest='b'.repeat(64);
const now=Date.parse('2026-11-28T12:00:00+00:00');
const sourceName='Open Library public catalog record for reviewed ISBN (not independently verified)';
const authors=['ZoÃƒÂ« Example <img src=x>','Group <script>literal</script>',...Array.from({length:6},(_,n)=>'Fixture '+n)];
const record={edition_id:'OL7353617M',title:'A literal <i>synthetic title</i>',subtitle:null,publication_date:'October 1, 1988',number_of_pages:96,authors,authors_reported:10,authors_omitted:2,publishers:['Fixture Publisher'],publishers_reported:1,publishers_omitted:0};
const view={metadata_retention:'transient-only',source:sourceName,isbn:selected.isbn,record,retrieved_at:'2026-11-28T12:00:00+00:00',display_until:'2026-11-28T12:02:00+00:00',book_content_requested:false};

function fixture(source){
  class E{constructor(tag){this.tagName=tag;this.children=[];this.listeners={};this.textContent='';this.value='';this.hidden=false;this.disabled=false;}setAttribute(k,v){this[k]=v;}addEventListener(k,v){this.listeners[k]=v;}fire(k){this.listeners[k]?.();}click(){if(!this.disabled)this.fire('click');}append(...items){this.children.push(...items);}replaceChildren(...items){this.children=[...items];}focus(){this.focused=true;}}
  const root=new E('section'),document={hidden:false,getElementById:id=>id==='studio-openlibrary-public-isbn-panel'?root:null,createElement:tag=>new E(tag)},window={},sent=[],notices=[],states=[];
  let b={scope:2,generation:3,offline:false},count=1,timer=null,clock=now,available=true;
  new Function('window',source)(window);const api=window.VanceOpenLibraryPublicIsbnPanel;
  const panel=api.create({document,binding:()=>b,nonce:()=>String(count++).padStart(24,'0'),send:x=>{sent.push(x);return available;},notice:x=>notices.push(x),onState:x=>states.push(x),clock:()=>clock,setTimer:(fn,ms)=>{timer={fn,at:clock+ms};return 1;},clearTimer:()=>{timer=null;}});
  const nodes=()=>{const all=[];function walk(e){all.push(e);for(const child of e.children)walk(child);}walk(root);return all;};
  const find=text=>nodes().find(x=>x.tagName==='button'&&x.textContent===text);
  const allText=()=>nodes().map(x=>x.textContent).join(' ');
  function open(isbn=selected.isbn){check(panel.open(),'panel did not open');const input=nodes().find(x=>x.tagName==='input'&&x.type==='text');input.value=isbn;return input;}
  function preview(){find('Review exact ISBN').click();return sent.at(-1);}
  function review(request=sent.at(-1),over={}){panel.receive({type:'openlibrary-public-isbn-preview',request:request.request,scope:request.scope,generation:request.generation,review:{review_id:reviewId,review_digest:reviewDigest,args:request.args,expires_in_ms:120000},...over});}
  function confirm(){const consent=nodes().find(x=>x.type==='checkbox');consent.checked=true;consent.fire('change');find('Confirm public ISBN read').click();return sent.at(-1);}
  function result(request=sent.at(-1),over={}){panel.receive({type:'openlibrary-public-isbn-result',request:request.request,scope:request.scope,generation:request.generation,review_id:request.review_id,review_digest:request.review_digest,status:'verified',view,display_ms:60000,...over});}
  function advance(ms){clock+=ms;if(timer&&clock>=timer.at){const old=timer;timer=null;old.fn();}}
  return {api,panel,root,document,sent,notices,states,nodes,find,allText,open,preview,review,confirm,result,advance,set:b2=>{b=b2;},available:x=>{available=x;}};
}

export function run(source){
  const cases=[],f=fixture(source);
  check(equal(f.api.argumentsFor('978-0-14-032872-1'),selected),'canonical ISBN');
  check(equal(f.api.argumentsFor('0-8044-2957-x'),{isbn:'080442957X'}),'ISBN10 X check');
  for(const bad of ['https://openlibrary.org/isbn/9780140328721','9780140328722','0140328727','978--0140328721','9780140328721\n','9780140328721,ISBN:0140328726','ISBN:9780140328721',' 9780140328721','97801403X8721'])check(f.api.argumentsFor(bad)===null,'invalid ISBN accepted '+JSON.stringify(bad));
  cases.push('strict-exact-isbn-grammar');
  f.open(selected.isbn.toUpperCase());check(!f.sent.length,'automatic lookup');const p=f.preview();check(equal(p,{type:'openlibrary-public-isbn-preview',request:'1'.padStart(24,'0'),scope:2,generation:3,args:selected}),'exact preview frame');
  f.review(p);const button=f.find('Confirm public ISBN read');check(button.disabled&&!f.sent.some(x=>x.type.endsWith('confirm')),'implied consent');button.fire('click');check(f.sent.length===1,'unchecked consent dispatched');
  check(f.allText().includes('https://openlibrary.org')&&f.allText().includes('network IP')&&f.allText().includes('This is a public ISBN I intend to send to Open Library')&&f.allText().includes('No account connection'),'transmission disclosure missing');
  const confirm=f.confirm();check(equal(confirm,{type:'openlibrary-public-isbn-confirm',request:'2'.padStart(24,'0'),scope:2,generation:3,preview_request:p.request,review_id:reviewId,review_digest:reviewDigest,args:selected,public_isbn_reviewed:true}),'exact bound confirmation');button.fire('click');check(f.sent.length===2,'duplicate confirm');cases.push('preview-consent-digest-one-use');
  f.result(confirm);check(f.allText().includes('Open Library ISBN catalog record')&&f.allText().includes(record.title)&&f.allText().includes(authors[0])&&f.allText().includes(authors[1])&&!f.nodes().some(x=>['img','script','a'].includes(x.tagName)),'literal metadata missing');
  check(f.allText().includes('8 of 10 catalog entries shown; 2 omitted')&&f.allText().includes('Selected edition ID')&&f.allText().includes('Not reported')&&f.allText().includes('No book text or cover requested or displayed'),'coverage and unknown disclosure');f.advance(59999);check(f.panel.active(),'premature clear');f.advance(1);check(!f.panel.active()&&!f.root.children.length&&f.sent.at(-1).type.endsWith('retire'),'temporary display retention');cases.push('literal-projection-coverage-expiry');
  const changed=fixture(source),input=changed.open(),old=changed.preview();input.value='0140328726';input.fire('input');changed.review(old);check(!changed.find('Confirm public ISBN read')&&changed.sent.at(-1).type.endsWith('retire'),'edited old preview accepted');const newer=changed.preview();changed.review(newer,{review:{review_id:reviewId,review_digest:reviewDigest,args:selected,expires_in_ms:120000}});check(!changed.panel.active(),'mismatched ISBN accepted');cases.push('input-edit-and-wrong-preview-material');
  const tampered=fixture(source);tampered.open();tampered.preview();tampered.review(undefined,{review:{review_id:reviewId,review_digest:'bad',args:selected,expires_in_ms:120000}});check(!tampered.panel.active()&&!tampered.sent.some(x=>x.type.endsWith('confirm')),'invalid digest preview');cases.push('strict-review-digest');
  for(const mode of ['hidden','scope','generation','offline','private','stop','timeout']){const x=fixture(source);x.open();x.preview();x.review();const r=x.confirm();if(mode==='hidden'){x.document.hidden=true;x.panel.sync();x.document.hidden=false;}else if(mode==='scope'){x.set({scope:4,generation:3,offline:false});x.panel.sync();}else if(mode==='generation'){x.set({scope:2,generation:4,offline:false});x.panel.sync();}else if(mode==='offline'){x.set({scope:2,generation:3,offline:true});x.panel.sync();}else if(mode==='private'){x.set(null);x.panel.sync();}else if(mode==='stop')x.panel.retire();else x.advance(25000);x.result(r);check(!x.panel.active()&&!x.root.children.length&&x.sent.at(-1).type.endsWith('retire'),'late result after '+mode);cases.push('retired-'+mode);}
  const stale=fixture(source);stale.open();stale.preview();stale.review();const r=stale.confirm();stale.result(r,{request:'f'.repeat(24)});stale.result(r,{review_id:'f'.repeat(32)});stale.result(r,{review_digest:'f'.repeat(64)});check(!stale.allText().includes('Open Library ISBN catalog record'),'wrong result binding published');stale.result(r);check(stale.allText().includes('Open Library ISBN catalog record'),'exact later result denied');stale.result(r,{view:{...view,isbn:'0140328726'}});check(stale.allText().includes('Open Library ISBN catalog record'),'duplicate replaced result');cases.push('nonce-review-digest-and-duplicate-result');
  for(const bad of [{...view,isbn:'0140328726'},{...view,book_content_requested:true},{...view,source:'Fake'},{...view,display_until:'2026-11-28T12:00:00+00:00'},{...view,retrieved_at:'2026-11-28T12:01:00+00:00'},{...view,record:{...record,authors_omitted:99}},{...view,record:{...record,authors:[{name:'Not a string'},...authors.slice(1)]}},{...view,record:{...record,title:'ÃƒÂ©'.repeat(385)}},{...view,record:{...record,publication_date:'a\u0085b'}},{...view,record:{...record,subtitle:'\ud800'}},{...view,record:{...record,number_of_pages:true}},{...view,record:{...record,edition_id:'OL1M\n'}},{...view,raw:'not projected'}]){const x=fixture(source);x.open();x.preview();x.review();x.confirm();x.result(undefined,{view:bad});check(!x.panel.active()&&!x.root.children.length&&x.notices.at(-1).includes('stale or could not be verified'),'invalid view rendered');}cases.push('closed-projection-exact-utf8-time-count-bounds');
  for(const status of ['unavailable','cancelled','not-found','throttled']){const x=fixture(source);x.open();x.preview();x.review();x.confirm();x.result(undefined,{status,view:null,display_ms:0});check(!x.panel.active()&&!x.root.children.length&&!x.notices.at(-1).includes('Open Library ISBN catalog record'),'failure shown as success');check(x.sent.filter(v=>v.type.endsWith('confirm')).length===1,'automatic retry');}cases.push('truthful-failure-not-found-no-retry');
  const expired=fixture(source);expired.open();expired.preview();expired.review(undefined,{review:{review_id:reviewId,review_digest:reviewDigest,args:selected,expires_in_ms:1}});expired.advance(1);check(!expired.panel.active()&&!expired.sent.some(x=>x.type.endsWith('confirm')),'expired review usable');const previewTimeout=fixture(source);previewTimeout.open();previewTimeout.preview();previewTimeout.advance(8000);check(!previewTimeout.panel.active()&&previewTimeout.notices.at(-1).includes('No ISBN lookup requested'),'preview timeout unclear');cases.push('review-and-preview-timeouts');
  const off=fixture(source);off.set({scope:2,generation:3,offline:true});check(!off.panel.open()&&!off.sent.length,'offline request form open');off.set(null);check(!off.panel.open(),'private form open');cases.push('normal-owner-binding-only');
  return {cases,evidence:'isolated deterministic production panel, exact frames and synthetic time; no host/provider/browser or spend'};
}
export function runIntent(panelSource,intentSource){
  const window={};new Function('window',panelSource)(window);new Function('window',intentSource)(window);
  const intent=window.VancePublicResearchIntent;
  const exact='Please look up the Open Library metadata for ISBN "978-0-14-032872-1".';
  check(intent.recognize(exact)==='openlibrary-isbn'&&equal(intent.arguments(exact,'openlibrary-isbn'),selected),'exact ISBN suggestion');
  check(intent.recognize('Can you recommend some statistics books?')===null,'ordinary chat intercepted');
  check(intent.arguments('Read Open Library metadata for ISBN "9780140328722"','openlibrary-isbn')===null,'invalid checksum prefilled');
  check(intent.arguments(exact+' and send it','openlibrary-isbn')===null,'mixed action prefilled');
  return {cases:['exact-composer-isbn-host-browser-aligned','ordinary-chat-unchanged','bad-checksum-and-mixed-request-closed']};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const root=new URL('../prototype/imperium/pilot/voice_lab/',import.meta.url);
  const panel=readFileSync(new URL('openlibrary-public-isbn-panel.js',root),'utf8'),intent=readFileSync(new URL('public-research-intent.js',root),'utf8');
  console.log(JSON.stringify([run(panel),runIntent(panel,intent)],null,2));
}
