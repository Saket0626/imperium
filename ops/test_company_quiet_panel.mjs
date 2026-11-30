/* Exact production controller, synthetic monotonic clock and isolated DOM. */
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
export function run(source){
  let guards=0;const check=(v,m)=>{if(!v)throw Error(m);guards++;};
  const events={},windowEvents={};let current=null,blocked=false,ts=1000,serial=0;const timers=new Map(),cancelled=[];
  class Element{constructor(tag){this.tag=tag;this.children=[];this.events={};this.attrs={};this.hidden=false;this.disabled=false;this.open=true;this._text='';}
    set textContent(v){this._text=String(v);this.children=[];}get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}append(...e){this.children.push(...e);}replaceChildren(...e){this._text='';this.children=e;}setAttribute(k,v){this.attrs[k]=String(v);}addEventListener(k,fn){this.events[k]=fn;}click(){if(!this.disabled)this.events.click?.();}focus(){document.activeElement=this;}set innerHTML(_){throw Error('unsafe markup');}}
  const document={hidden:false,visibilityState:'visible',activeElement:null,createElement:t=>new Element(t),addEventListener:(k,fn)=>events[k]=fn};
  const window={addEventListener:(k,fn)=>windowEvents[k]=fn};new Function('window','document',source)(window,document);
  const root=new Element('section'),container=new Element('details');root.closest=()=>container;
  const api=window.VanceCompanyQuietPanel.mount(root,{binding:()=>current,otherActivity:()=>blocked,now:()=>ts,
    schedule:(f,ms)=>{const id=++serial;timers.set(id,{f,ms});return id;},cancel:id=>{cancelled.push(id);timers.delete(id);}});
  const walk=e=>[e,...e.children.flatMap(walk)],id=n=>walk(root).find(e=>e.id==='studio-company-quiet-'+n),click=n=>id(n).click(),set=b=>{current=b;api.sync();};
  const advance=ms=>{ts+=ms;const [n,item]=[...timers.entries()][0];timers.delete(n);item.f();};
  const base={scope:2,generation:4},empty=()=>id('card').hidden&&id('time').textContent===''&&timers.size===0&&id('duration-self').attrs['aria-pressed']==='true';
  check(root.hidden&&empty()&&id('start').disabled,'unbound');set({...base,extra:true});check(root.hidden,'malformed binding');set(base);
  check(!root.hidden&&!id('start').disabled&&empty(),'no implicit begin');click('start');check(!id('card').hidden&&id('time').textContent==='Your own pace'&&id('progress').hidden&&!timers.size,'self-paced no timer');
  check(document.activeElement===id('finish'),'start focus');click('finish');check(empty()&&id('status').textContent==='Finished. Nothing was saved.'&&document.activeElement===id('start'),'explicit finish');
  click('duration-1');click('start');check(id('time').textContent==='1:00'&&id('progress').value===0&&timers.size===1,'one minute');advance(2100);check(id('time').textContent==='0:58'&&Math.abs(id('progress').value-3.5)<.001&&timers.size===1,'monotonic time');
  const composer=new Element('textarea');composer.focus();advance(57900);check(empty()&&id('status').textContent.includes('Return when you like')&&document.activeElement===composer,'completion no follow-up or focus stealing');
  click('duration-3');click('start');check(id('time').textContent==='3:00','three minutes');const late=[...timers.values()][0].f;api.retire();check(empty()&&cancelled.length>0,'retirement cancellation');
  click('duration-5');click('start');const fresh=[...timers.keys()][0];late();check(id('time').textContent==='5:00'&&timers.has(fresh),'stale callback disturbed newer timer');
  set({...base,generation:5});check(empty()&&!id('status').textContent,'generation cleared');click('duration-3');set({...base,scope:3});check(empty(),'scope clears selection too');
  blocked=true;api.sync();check(id('start').disabled&&id('status').textContent.includes('other local activity'),'does not discard existing draft/game');blocked=false;api.sync();click('start');blocked=true;api.sync();check(empty()&&id('start').disabled,'other activity retires moment');blocked=false;api.sync();
  click('duration-1');click('start');document.hidden=true;document.visibilityState='hidden';events.visibilitychange();check(empty()&&root.hidden,'hidden retire');document.hidden=false;document.visibilityState='visible';events.visibilitychange();check(empty()&&!root.hidden,'no hidden replay');
  click('duration-1');click('start');container.open=false;container.events.toggle();check(empty()&&root.hidden,'collapse');container.open=true;container.events.toggle();click('start');set(null);check(empty()&&root.hidden,'revoke');set(base);click('duration-3');click('start');windowEvents.pagehide();set(base);check(empty()&&root.hidden,'pagehide ends');
  return {passed:true,guards};
}
if(process.argv[1]===fileURLToPath(import.meta.url))console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/company_quiet_panel.js',import.meta.url),'utf8'))));
