import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source=fs.readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8');
const start=source.indexOf('const offlineReferencePublishers=');
const end=source.indexOf('function retireReplyCopy(){',start);
assert(start>=0&&end>start);
const setup=`
const nodes=new Map();
function node(tag='div'){return {tag,hidden:false,open:false,textContent:'',children:[],append(...values){this.children.push(...values);},replaceChildren(){this.children=[];}};}
const el=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
const document={visibilityState:'visible',createElement:node};
let connected=true,closed=false,studioOwnerOffline=true,studioCompanyActive=false,companyMuted=false,browserMute=false,priorityPending=null,generation=1,companyScope=0;
`;
const context=vm.createContext({assert});
vm.runInContext(setup+source.slice(start,end)+`
const fact={subject:'Australia',predicate:'national capital',value:'Canberra',source_id:'un-2025',publisher:'UN Statistics Division',url:'https://unstats.un.org/UNSDWebsite/publications/pocketbook/world-stats-pocketbook-2025.pdf',reviewed_on:'2026-11-28'};
const frame={generation:1,company:{scope:0,active:false},action_id:null,timing:{reply_route:'vance-quick-replies-v2:offline-public-reference',planning_path:'offline-public-reference',tool_state:'saved-local-reference',fact_sources:[{kind:'offline-public-reference',version:'vance-offline-geography-reference-v1',status:'covered',intent:'capital',reviewed_on:'2026-11-28',facts:[fact]}]}};
const editable=()=>JSON.parse(JSON.stringify(frame));
const panel=el('offline-reference-sources'),list=el('offline-reference-list');
assert(validOfflineReference(frame));showOfflineReference(frame);assert.equal(panel.hidden,false);assert.equal(list.children.length,1);
const [p,a,url]=list.children[0].children;assert.equal(p.textContent,'Australia · national capital: Canberra');assert.equal(a.href,fact.url);assert.equal(a.target,'_blank');assert.equal(a.rel,'noopener noreferrer');assert.equal(url.textContent,fact.url);
for(const bad of [
  x=>x.action_id='1', x=>x.work_action_id='1', x=>x.replayed=true,
  x=>x.timing.reply_route='model', x=>x.timing.fact_sources.push({}),
  x=>x.timing.fact_sources[0].facts[0].url='https://example.test/',
  x=>x.timing.fact_sources[0].facts[0].url='javascript:alert(1)',
  x=>x.timing.fact_sources[0].facts[0].publisher='Wrong',
  x=>x.timing.fact_sources[0].facts[0].source_id='__proto__',
  x=>x.timing.fact_sources[0].facts[0].value='x'.repeat(161),
  x=>x.timing.fact_sources[0].facts[0].value='bad\\nline',
  x=>x.timing.fact_sources[0].facts[0].extra='private',
  x=>x.timing.fact_sources[0].reviewed_on='2027-01-01',
  x=>x.timing.fact_sources[0].status='stale',
  x=>x.timing.fact_sources[0].intent='capital-and-detail',
]){const invalid=editable();bad(invalid);assert.equal(validOfflineReference(invalid),null);showOfflineReference(invalid);assert.equal(panel.hidden,true);assert.equal(list.children.length,0);}
for(const status of ['stale','not-covered']){const missing=editable();missing.timing.fact_sources[0].status=status;missing.timing.fact_sources[0].facts=[];showOfflineReference(missing);assert.equal(panel.hidden,false);assert.equal(list.children.length,0);assert(el('offline-reference-note').textContent.includes('No facts supplied'));}
const literal=editable();literal.timing.fact_sources[0].facts[0].value='<img src=x onerror=bad>';showOfflineReference(literal);assert.equal(list.children[0].children[0].textContent,'Australia · national capital: <img src=x onerror=bad>');
const science=editable(),scienceReceipt=science.timing.fact_sources[0];
scienceReceipt.version='vance-offline-science-reference-v1';scienceReceipt.intent='science-topic';
const scienceFact={subject:'Earth',predicate:'mechanism',value:'Short wavelengths scatter more strongly.',source_id:'nasa-sky',publisher:'NASA Space Place',url:'https://spaceplace.nasa.gov/blue-sky/en/',reviewed_on:'2026-11-28'};
scienceReceipt.facts=[scienceFact,{...scienceFact,predicate:'observed color',value:'Blue light arrives from many directions.'}];
assert(validOfflineReference(science));showOfflineReference(science);assert.equal(panel.hidden,false);assert.equal(list.children.length,2);
for(const invalid of [
  x=>x.version='vance-offline-geography-reference-v1',x=>x.intent='capital-and-detail',
  x=>x.version='vance-offline-science-reference-v2',x=>x.facts.pop(),x=>x.facts.push(scienceFact),
  x=>x.facts[0]=fact,x=>x.facts[0].url='https://science.nasa.gov/exoplanets/stars/',
  x=>x.facts[0].publisher='NASA Science',x=>x.status='stale',
]){const copy=JSON.parse(JSON.stringify(science));invalid(copy.timing.fact_sources[0]);assert.equal(validOfflineReference(copy),null);showOfflineReference(copy);assert.equal(panel.hidden,true);}
const crossVersion=editable();crossVersion.timing.fact_sources[0].facts=[scienceFact];assert.equal(validOfflineReference(crossVersion),null);
for(const status of ['stale','not-covered']){const missing=JSON.parse(JSON.stringify(science));missing.timing.fact_sources[0].status=status;missing.timing.fact_sources[0].facts=[];showOfflineReference(missing);assert.equal(panel.hidden,false);assert.equal(list.children.length,0);assert(el('offline-reference-note').textContent.includes('No facts supplied'));}
for(const [set,restore] of [
  [()=>connected=false,()=>connected=true],[()=>closed=true,()=>closed=false],
  [()=>studioOwnerOffline=false,()=>studioOwnerOffline=true],[()=>studioCompanyActive=true,()=>studioCompanyActive=false],
  [()=>companyMuted=true,()=>companyMuted=false],[()=>browserMute=true,()=>browserMute=false],
  [()=>priorityPending='pending',()=>priorityPending=null],[()=>document.visibilityState='hidden',()=>document.visibilityState='visible'],
  [()=>el('studio-room').hidden=true,()=>el('studio-room').hidden=false],[()=>generation=2,()=>generation=1],
  [()=>companyScope=1,()=>companyScope=0],
]){set();showOfflineReference(frame);assert.equal(panel.hidden,true);assert.equal(list.children.length,0);restore();}
showOfflineReference(frame);panel.open=true;clearOfflineReference();assert.equal(panel.hidden,true);assert.equal(panel.open,false);assert.equal(list.children.length,0);
`,context);
assert(source.includes('retireReplyCopy();\n  clearOfflineReference();'));
assert(source.includes('if(oldScope!==companyScope||studioCompanyActive!==false||companyMuted)clearOfflineReference();'));
const visibilityStart=source.indexOf("document.addEventListener('visibilitychange',()=>{if(document.hidden)"),visibilityEnd=source.indexOf('});',visibilityStart);
assert(visibilityStart>=0&&visibilityEnd>visibilityStart);
const visibility=source.slice(visibilityStart,visibilityEnd);
assert(visibility.includes('clearPendingReply()')&&visibility.includes('clearOfflineReference()')&&visibility.includes('retireTasksCreateDraftRequest()')&&visibility.includes('window.VanceStudio?.clearTransientRead?.()'));
console.log('Offline reference source contract passed.');
