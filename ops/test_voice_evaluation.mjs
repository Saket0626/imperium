/* Actual evaluation source in a DOM mock. Synthetic playback events/ratings only. */
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import {Blob} from 'node:buffer';

const source=await readFile(new URL('../prototype/imperium/pilot/voice_lab/evaluation.js',import.meta.url),'utf8');
const fakeData={version:'vance-listening-2026-11-17-v1',bundle_id:'f'.repeat(24),pairs:[0,1].map(i=>({id:String(i),title:`Conversation ${i+1}`,task:'Synthetic task',variants:[0,1].map(j=>({id:String(i*2+j).padStart(24,'0'),label:j?'B':'A'}))})),audio:{}};
export async function exercise(data=fakeData){
  const elements=new Map(),created=[],downloads=[],blobs=[],pageEvents={};
  function element(tag){const value={tag,children:[],disabled:false,checked:false,value:'',textContent:'',currentTime:0,pauses:0,
    append(...nodes){this.children.push(...nodes);},replaceChildren(){this.children=[];},setAttribute(name,v){this[name]=v;},pause(){++this.pauses;},click(){downloads.push(this);}};created.push(value);return value;}
  const el=id=>{if(!elements.has(id))elements.set(id,element(id));return elements.get(id);};
  el('data').textContent=JSON.stringify(data);
  const context={document:{getElementById:el,createElement:element},crypto:{getRandomValues(bytes){bytes.fill(9);return bytes;}},Uint8Array,Map,Set,Blob,
    URL:{createObjectURL(blob){blobs.push(blob);return 'blob:fixture';},revokeObjectURL(){}},setTimeout(){},window:{addEventListener(name,fn){pageEvents[name]=fn;}}};
  vm.createContext(context);vm.runInContext(source,context);
  const panes=()=>el('pair').children;
  const audio=p=>p.children.find(c=>c.tag==='audio');
  const selects=p=>p.children.filter(c=>c.tag==='label').map(c=>c.children[0]);
  assert.equal(panes().length,2);assert.equal(downloads.length,0);
  assert.ok(panes().every(p=>selects(p).every(s=>s.disabled)));
  let first=panes()[0],second=panes()[1];
  const forged=selects(first)[0];forged.disabled=false;forged.value='5';forged.onchange();
  el('listened').checked=true;el('export').onclick();assert.equal(downloads.length,0);
  audio(first).onended();assert.ok(selects(first).every(s=>!s.disabled));assert.ok(selects(second).every(s=>s.disabled));
  audio(second).onended();
  function fill(p){selects(p).forEach((s,i)=>{s.value=i<6?'3':i===6?'unsure':'uncertain';s.onchange();});}
  fill(first);fill(second);
  audio(second).currentTime=2;const before=audio(second).pauses;audio(first).onplay();assert.equal(audio(second).pauses,before+1);
  el('listened').checked=false;el('export').onclick();assert.equal(downloads.length,0);assert.match(el('status').textContent,/Confirm/);
  el('listened').checked=true;el('export').onclick();assert.equal(downloads.length,1);
  const exported=JSON.parse(await blobs.at(-1).text());
  assert.equal(exported.ratings.length,2);assert.equal(exported.bundle_id,data.bundle_id);
  assert.ok(exported.ratings.every(r=>r.playback_ended&&r.comfort===3));
  assert.ok(!JSON.stringify(exported).includes('condition'));assert.ok(!JSON.stringify(exported).includes('audio/wav'));
  el('next').onclick();assert.equal(el('progress').textContent,`2 of ${data.pairs.length}`);
  assert.equal(audio(first).currentTime,0);assert.equal(audio(second).currentTime,0);
  assert.ok(panes().every(p=>selects(p).every(s=>s.disabled)));
  el('export').onclick();assert.equal(JSON.parse(await blobs.at(-1).text()).ratings.length,2);
  el('back').onclick();first=panes()[0];assert.equal(selects(first)[0].value,'3');
  selects(first)[0].value='';selects(first)[0].onchange();el('export').onclick();assert.match(el('status').textContent,/Complete both/);
  const current=audio(first);current.currentTime=5;pageEvents.pagehide();assert.equal(current.currentTime,0);
  return {passed:true,checks:['ratings-disabled-before-playback','forged-change-rejected','per-clip-ended-gate','one-player-at-a-time',
    'explicit-listening-confirmation','anonymous-partial-pair-export','navigation-stops-and-restores','incomplete-pair-not-exported','page-exit-stops-audio'],fixture_export:exported};
}
export const report=await exercise();
