/* Exact production controller with isolated DOM, monotonic clock and callbacks. */
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
export function run(source){
  let checks=0;const check=(v,m)=>{if(!v)throw Error(m);checks++;};
  const docEvents={},winEvents={};let binding=null,ts=1000,serial=0,failSchedule=false;
  const jobs=new Map(),cancelled=[];
  class Element{
    constructor(tag){this.tag=tag;this.children=[];this.events={};this.attrs={};this.hidden=false;this.disabled=false;this.open=false;this.value='';this._text='';}
    set textContent(v){this._text=String(v);this.children=[];}get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
    append(...e){this.children.push(...e);}replaceChildren(...e){this._text='';this.children=e;}
    setAttribute(k,v){this.attrs[k]=String(v);}addEventListener(k,fn){this.events[k]=fn;}
    click(){if(!this.disabled)this.events.click?.({preventDefault(){}});}
    focus(){document.activeElement=this;}set innerHTML(_){throw Error('unsafe markup');}
  }
  const document={hidden:false,visibilityState:'visible',activeElement:null,createElement:t=>new Element(t),addEventListener:(k,f)=>docEvents[k]=f};
  const window={addEventListener:(k,f)=>winEvents[k]=f};
  new Function('window','document',source)(window,document);
  const root=new Element('details'),api=window.VanceSessionTimer.mount(root,{binding:()=>binding,now:()=>ts,
    schedule:(fn,ms)=>{if(failSchedule)throw Error('schedule');const id=++serial;jobs.set(id,{fn,ms});return id;},
    cancel:id=>{cancelled.push(id);jobs.delete(id);}
  });
  const walk=e=>[e,...e.children.flatMap(walk)],id=n=>walk(root).find(e=>e.id==='session-timer-'+n);
  const set=b=>{binding=b;api.sync();},open=()=>{root.open=true;root.events.toggle();};
  const fields=(m,s)=>{id('minutes').value=m;id('minutes').events.input();id('seconds').value=s;id('seconds').events.input();};
  const submit=()=>id('form').events.submit({preventDefault(){}});
  const advance=ms=>{ts+=ms;const [n,j]=[...jobs.entries()][0];jobs.delete(n);j.fn();};
  const noTimer=()=>jobs.size===0&&id('cancel').hidden;
  const cleared=()=>noTimer()&&id('clock').textContent===''&&id('status').textContent===''&&id('minutes').value===''&&id('seconds').value==='';
  const base={scope:7};
  check(root.hidden&&cleared(),'unbound');set({scope:7,generation:4});check(root.hidden,'extra binding field');
  set({scope:-1});check(root.hidden,'negative scope');set(base);check(!root.hidden&&!root.open&&id('start').disabled&&cleared(),'closed eligible');
  open();check(id('start').disabled,'blank');
  for(const [m,s] of [['0','0'],['121','0'],['120','1'],['0','60'],['-1','1'],['1.5','0'],['1e2','0'],['x','2'],[' 1','0'],['1','001']]){fields(m,s);submit();check(id('start').disabled&&noTimer(),'invalid '+m+':'+s);}
  fields('1','05');check(!id('start').disabled&&noTimer(),'explicit duration no auto start');submit();
  check(id('clock').textContent==='1:05'&&id('progress').value===0&&jobs.size===1&&[...jobs.values()][0].ms===1000,'started');
  check(document.activeElement===id('cancel'),'start focus');
  advance(2200);check(id('clock').textContent==='1:03'&&Math.abs(id('progress').value-100*2200/65000)<.001,'recompute monotonic not tick count');
  api.sync();check(jobs.size===1&&id('clock').textContent==='1:03','same scope ordinary sync continues');
  const late=[...jobs.values()][0].fn;id('cancel').click();
  check(noTimer()&&id('status').textContent.includes('cancelled')&&id('minutes').value==='1'&&document.activeElement===id('start'),'explicit cancel preserves editable duration');
  fields('0','3');submit();const fresh=[...jobs.keys()][0];late();
  check(jobs.has(fresh)&&id('clock').textContent==='0:03','late callback no newer mutation');
  advance(1100);const composer=new Element('textarea');composer.focus();
  advance(1900);check(noTimer()&&!id('result').hidden&&id('clock').textContent==='0:00'&&id('progress').value===100&&id('status').textContent.includes('complete')&&document.activeElement===composer,'visual expiry no focus steal');
  fields('120','0');check(id('result').hidden&&!id('start').disabled,'new explicit max clears old result');submit();
  check(id('clock').textContent==='120:00'&&jobs.size===1&&[...jobs.values()][0].ms<=1000,'max bounded');
  advance(1000);advance(-100);check(cleared(),'clock regression clears');
  ts=5000;fields('0','1');failSchedule=true;submit();check(cleared(),'schedule failure clears');failSchedule=false;
  ts=NaN;fields('0','5');submit();check(noTimer(),'invalid initial clock');ts=6000;
  fields('0','10');submit();root.events.keydown({key:'Escape',preventDefault(){}});check(noTimer()&&id('status').textContent.includes('cancelled'),'explicit Escape');
  fields('0','10');submit();set({scope:8});check(cleared(),'scope change');
  fields('0','10');submit();set(null);check(cleared()&&root.hidden&&!root.open,'mute/revoke');
  set(base);open();fields('0','10');submit();document.hidden=true;document.visibilityState='hidden';docEvents.visibilitychange();
  check(cleared()&&root.hidden&&!root.open,'hidden retires immediately');document.hidden=false;document.visibilityState='visible';docEvents.visibilitychange();
  check(!root.hidden&&!root.open&&cleared(),'no visible replay');open();
  fields('0','10');submit();id('summary').click();check(cleared(),'summary collapse sync');root.open=false;root.events.toggle();check(cleared(),'collapse');
  open();fields('0','10');submit();docEvents.freeze();check(cleared(),'freeze');docEvents.resume();check(cleared(),'no freeze resume replay');
  fields('0','10');submit();root.open=false;advance(1000);check(cleared(),'tick closed before toggle');open();
  fields('0','10');submit();winEvents.pagehide();set(base);open();check(root.hidden&&cleared(),'pagehide permanently ends');
  check(cancelled.length>=7,'owned callbacks cancelled');
  return {passed:true,checks};
}
if(process.argv[1]===fileURLToPath(import.meta.url))console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/session-timer-panel.js',import.meta.url),'utf8'))));
