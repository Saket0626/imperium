import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
export function run(source){
  let guards=0;const check=(v,m)=>{if(!v)throw Error(m);guards++;};
  class Element {constructor(tag='div'){this.tag=tag;this.children=[];this.attrs={};this.events={};this.hidden=false;this.disabled=false;this.open=false;this.value='';this._text='';this.parentElement=null;}set textContent(v){this._text=String(v);this.children=[];}get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}append(...e){for(const n of e)n.parentElement=this;this.children.push(...e);}replaceChildren(...e){this.children=[];this._text='';this.append(...e);}setAttribute(k,v){this.attrs[k]=v;}addEventListener(k,f){this.events[k]=f;}click(){if(!this.disabled)this.events.click?.();}closest(tag){return this.tag===tag?this:this.parentElement?.closest(tag)||null;}set innerHTML(_){throw Error('unsafe markup');}}
  const root=new Element('details'),host=new Element('details');host.open=true;host.append(root);
  const events={},winEvents={},doc={hidden:false,createElement:tag=>new Element(tag),addEventListener:(k,f)=>events[k]=f};
  const window={addEventListener:(k,f)=>winEvents[k]=f};new Function('window',source)(window);
  const voices=[{id:'pocket-george',label:'George'},{id:'pocket-alba',label:'Alba'},{id:'pocket-marius',label:'Marius'}],base={scope:2,generation:3,active:'pocket-george',saved:'pocket-george',voices};
  const sent=[],stopped=[],picker=[];let current=null,allowPlay=true;
  const api=window.VanceStockVoiceComparison.create({document:doc,root,binding:()=>host.open?current:null,play:t=>{sent.push(t);return allowPlay;},stop:t=>stopped.push(t),selectInPicker:(id,b)=>{picker.push({id,b});return true;}});
  const walk=e=>[e,...e.children.flatMap(walk)],id=n=>walk(root).find(x=>x.id===`studio-stock-compare-${n}`),open=()=>{root.open=true;root.events.toggle();},choose=v=>{id('candidate').value=v;id('candidate').events.change();};
  check(root.hidden&&id('play-a').disabled&&!sent.length,'unbound preview');
  current=base;api.sync();open();check(!root.hidden&&id('a-label').textContent==='A · George'&&id('a-note').textContent==='Current saved voice'&&id('play-b').disabled&&!sent.length,'identity or autoplay');
  id('play-a').click();const a=sent.at(-1);check(a.voice==='pocket-george'&&a.lane==='a'&&id('play-b').disabled&&id('stop').disabled===false&&!api.finish({...a},'completed'),'wrong A or foreign callback');
  check(api.progress(a)&&api.finish(a,'completed')&&id('feedback').hidden&&!api.finish(a,'completed'),'duplicate or premature report');
  choose('pocket-alba');check(!id('play-b').disabled&&id('a-status').textContent==='Browser playback finished'&&!sent.at(-1).voice.includes('alba'),'candidate erased valid A or autoplay');
  id('play-b').click();const b=sent.at(-1);check(b.voice==='pocket-alba'&&b.lane==='b'&&id('feedback').hidden&&!api.finish(a,'completed'),'stale A completed B');
  api.progress(b);api.finish(b,'completed');check(!id('feedback').hidden&&!id('picker').disabled&&!root.textContent.includes('You reported'),'browser events invented hearing report');
  id('report-unheard').click();check(id('result').textContent.includes('not audible enough')&&!picker.length,'unheard report saved or claimed');
  id('report-b').click();id('picker').click();check(picker.length===1&&picker[0].id==='pocket-alba'&&picker[0].b.scope===2&&id('result').textContent.includes('Nothing is saved'),'not exact explicit picker');
  choose('pocket-marius');check(id('feedback').hidden&&id('b-status').textContent==='Not played'&&id('a-status').textContent==='Browser playback finished','changed B retained report');
  id('play-b').click();const old=sent.at(-1);id('stop').click();check(stopped.at(-1)===old&&!api.finish(old,'completed')&&id('feedback').hidden&&id('candidate').value==='','stop allowed late completion');
  choose('pocket-alba');id('play-b').click();const hidden=sent.at(-1);doc.hidden=true;events.visibilitychange();check(root.hidden&&stopped.at(-1)===hidden&&!api.finish(hidden,'completed'),'hidden retained playback');
  doc.hidden=false;events.visibilitychange();open();check(!root.hidden&&id('feedback').hidden&&id('candidate').value==='','hidden restore replayed');
  current={...base,saved:'pocket-anna'};api.sync();check(id('a-note').textContent.includes('fallback')&&!id('a-note').textContent.includes('Current saved voice'),'fallback called saved');
  current={...base,generation:4};api.sync();open();allowPlay=false;id('play-a').click();check(id('a-status').textContent.includes('unavailable')&&id('feedback').hidden,'failed start invented proof');
  allowPlay=true;id('play-a').click();const timeout=sent.at(-1);api.finish(timeout,'timeout');check(id('a-status').textContent.includes('timed out')&&id('feedback').hidden,'timeout report exposed preference');
  id('play-a').click();const retiring=sent.at(-1);current={...base,scope:5};api.sync();check(stopped.at(-1)===retiring&&!api.valid(retiring)&&id('feedback').hidden,'stale scope');
  current={...base,voices:[voices[0],voices[0]]};api.sync();check(root.hidden,'duplicate admitted IDs');
  current=base;api.sync();open();id('play-a').click();const final=sent.at(-1);host.open=false;host.events.toggle();check(root.hidden&&stopped.at(-1)===final,'parent collapse retained audio');
  host.open=true;host.events.toggle();open();winEvents.pagehide();api.sync();check(root.hidden&&id('play-a').disabled,'pagehide reopened');
  return {passed:true,guards};
}
if(process.argv[1]===fileURLToPath(import.meta.url))console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/stock_voice_comparison.js',import.meta.url),'utf8'))));
