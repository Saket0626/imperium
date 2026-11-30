// Tests the exact production panel against an isolated DOM and clipboard fixture.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
let guards=0;
const check=(value,message)=>{if(!value)throw Error(message);guards++;};
class Element {
  constructor(tag='div'){this.tag=tag;this.children=[];this.hidden=false;this.disabled=false;this.events={};this.attrs={};this._text='';this.value='';this.open=true;}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
  set innerHTML(_){throw Error('unsafe markup');}
  append(...e){this.children.push(...e);}
  replaceChildren(...e){this._text='';this.children=e;}
  setAttribute(k,v){this.attrs[k]=String(v);}
  addEventListener(k,fn){this.events[k]=fn;}
  click(){if(!this.disabled)this.events.click?.();}
  focus(){this.focused=true;} select(){this.selected=true;}
}
function fixture(source,{available=true,copy=true}={}){
  const root=new Element('section'),details=new Element('details'),copied=[],callbacks=[],events={},windowEvents={};
  let current=available?{scope:4,generation:9}:null;
  root.closest=()=>details;
  const document={hidden:false,visibilityState:'visible',createElement:t=>new Element(t),addEventListener:(k,fn)=>events[k]=fn};
  const window={addEventListener:(k,fn)=>windowEvents[k]=fn};
  new Function('window','document','navigator',source)(window,document,{});
  const clipboard=copy?value=>{copied.push(value);return new Promise((resolve,reject)=>callbacks.push({resolve,reject}));}:null;
  const api=window.VanceCompanyLetterPanel.mount(root,{binding:()=>current,copy:clipboard});
  const walk=e=>[e,...e.children.flatMap(walk)],id=name=>walk(root).find(e=>e.id==='studio-company-letter-'+name);
  const input=(name,v)=>{id(name).value=v;id(name).events.input();};
  return {root,id,input,api,copied,callbacks,walk,state(v){current=v;api.sync();},collapse(open){details.open=open;details.events.toggle();},
    hidden(v){document.hidden=v;document.visibilityState=v?'hidden':'visible';events.visibilitychange();},pagehide(){windowEvents.pagehide();}};
}
export async function run(source){
  guards=0;
  let f=fixture(source,{available:false});
  const empty=()=>['greeting','update','question','closing','output','status'].every(n=>!(f.id(n).value||f.id(n).textContent));
  check(f.root.hidden&&empty()&&f.id('start').disabled,'unavailable panel exposed');
  f.state({scope:4,generation:9,forged:true});check(f.root.hidden&&f.id('start').disabled,'malformed binding exposed panel');
  f.state({scope:4,generation:9});f.id('start').click();
  check(!f.id('editor').hidden&&f.id('greeting').focused,'start did not focus explicit editor');
  f.input('greeting','Hi family,');f.input('update','<img src=x>\nKeep this exact.');f.input('closing','Love, me');
  const note='Hi family,\n\n<img src=x>\nKeep this exact.\n\nLove, me';
  check(f.id('output').value===note&&f.id('output').readOnly&&!f.copied.length,'changed or implicitly copied literal');
  check(!f.walk(f.root).some(e=>['img','script','a'].includes(e.tag)),'literal became markup');
  f.id('copy').click();f.id('copy').click();check(f.copied.length===1&&f.copied[0]===note&&f.id('copy').disabled,'not exact or duplicated copy');
  f.api.retire();f.callbacks.shift().resolve();await Promise.resolve();
  check(empty()&&f.id('editor').hidden,'late copy completion restored content or success');
  f.id('start').click();f.input('question','a'.repeat(401));check(!f.id('output').value&&f.id('copy').disabled,'oversized field copied');
  f.input('question','bad\u0000text');check(!f.id('output').value,'control character copied');
  f.input('question','How are you?');f.id('copy').click();f.callbacks.shift().reject(Error('fixture denied'));await Promise.resolve();
  check(f.id('status').textContent.includes('unavailable')&&f.id('output').value==='How are you?','copy failure not honest/recoverable');
  f.id('select').click();check(f.id('output').selected&&f.copied.length===2,'manual select implicitly copied or not selectable');
  f.id('copy').click();f.callbacks.shift().resolve();await Promise.resolve();check(f.id('status').textContent==='Copied locally. Nothing was sent.','confirmed local copy not differentiated');
  f.state({scope:4,generation:10});check(empty()&&f.id('editor').hidden,'generation transition retained text');
  f.id('start').click();f.input('update','Clear on collapse');f.collapse(false);check(empty()&&f.root.hidden,'collapsed private text');f.collapse(true);
  f.id('start').click();f.input('update','Clear on hide');f.hidden(true);check(empty()&&f.root.hidden,'hidden private text');f.hidden(false);
  f.id('start').click();f.input('update','Clear on scope');f.state({scope:5,generation:10});check(empty(),'scope transition retained text');
  f.id('start').click();f.input('update','Clear on explicit button');f.id('clear').click();check(empty(),'clear button retained text');
  f.id('start').click();f.input('update','Clear on pagehide');f.pagehide();check(empty()&&f.root.hidden,'pagehide retained text');
  f.state({scope:6,generation:11});check(f.root.hidden,'ended panel reopened');
  f=fixture(source,{copy:false});f.id('start').click();f.input('update','Manual only');
  check(f.id('copy').disabled&&!f.id('select').disabled,'missing clipboard failed to keep selection');f.api.end();check(empty()&&f.root.hidden,'End retained note');
  return {passed:true,guards,synthetic_clipboard:true};
}
if(process.argv[1]===fileURLToPath(import.meta.url)){
  const source=readFileSync(new URL('../prototype/imperium/pilot/voice_lab/company_letter_panel.js',import.meta.url),'utf8');
  console.log(JSON.stringify(await run(source)));
}
