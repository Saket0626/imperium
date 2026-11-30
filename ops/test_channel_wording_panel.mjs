import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
export function run(source){
  let guards=0;const check=(v,m)=>{if(!v)throw Error(m);guards++;};
  class Element {constructor(){this.children=[];this.attrs={};this.events={};this.hidden=false;this.disabled=false;this.value='';this._text='';}set textContent(v){this._text=String(v);this.children=[];}get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}append(...e){this.children.push(...e);}replaceChildren(...e){this.children=e;this._text='';}setAttribute(k,v){this.attrs[k]=v;}addEventListener(k,f){this.events[k]=f;}click(){if(!this.disabled)this.events.click?.();}set innerHTML(_){throw Error('unsafe markup');}}
  const events={},win={},doc={hidden:false,createElement:()=>new Element(),addEventListener:(k,f)=>events[k]=f};const window={addEventListener:(k,f)=>win[k]=f};new Function('window',source)(window);
  const root=new Element(),sent=[],timers=new Map();let next=0,refreshed=0,current=null;
  const base={version:'vance-studio-wording-channels-v1',scope:4,default:'friend',sms:null,voice:null,samples:{butler:'Butler exact <literal>',friend:'Friend exact',robotic:'Robotic exact'}};
  const api=window.VanceChannelWordingPanel.create({document:doc,root,binding:()=>current,request:v=>{sent.push(v);return true;},nonce:()=>String(++next).padStart(24,'0'),refresh:()=>refreshed++,setTimer:fn=>{timers.set(++next,fn);return next;},clearTimer:id=>timers.delete(id)});
  const walk=x=>[x,...x.children.flatMap(walk)],id=n=>walk(root).find(x=>x.id===`studio-channel-wording-${n}`),choose=(channel,value)=>{id(channel+'-choice').value=value;id(channel+'-choice').events.change();};
  const frame=(req,status,view)=>({type:'studio-wording-channel-result',scope:req.scope,generation:req.generation,request:req.request,result:view?{status,view}:{status}});
  check(root.hidden&&!api.accept(base),'unauthenticated view rendered');
  current={scope:4,generation:9,visible:true,idle:true};api.accept(base);check(!root.hidden&&id('default').textContent==='Saved default · Friend'&&id('sms-saved').textContent==='Friend · follows default','saved default source');
  choose('sms','robotic');id('sms-preview').click();check(id('sms-sample').textContent==='Robotic exact'&&!id('sms-sample').hidden&&!sent.length,'preview sent or modified');
  id('sms-save').click();const a=sent.at(-1);check(a.channel==='sms'&&a.profile==='robotic'&&JSON.stringify(a.expected)==='{"default":"friend","sms":null,"voice":null}'&&id('voice-save').disabled&&id('sms-saved').textContent==='Friend · follows default','optimistic or wrong frame');
  check(!api.receive({...frame(a,'saved',{...base,sms:'robotic'}),request:'f'.repeat(24)})&&id('voice-save').disabled,'foreign receipt accepted');
  api.receive(frame(a,'saved',{...base,sms:'robotic'}));check(id('sms-saved').textContent==='Robotic · saved override'&&id('voice-saved').textContent==='Friend · follows default'&&id('status').textContent.startsWith('Saved this channel'),'saved evidence wrong');
  choose('voice','butler');id('voice-preview').click();check(id('voice-sample').textContent==='Butler exact <literal>'&&!sent.at(-1).channel.includes('voice'),'literal preview dispatched');
  id('voice-save').click();const b=sent.at(-1);api.receive(frame(b,'changed',{...base,sms:'robotic',voice:'friend'}));check(id('voice-saved').textContent==='Friend · saved override'&&id('status').textContent.includes('changed elsewhere'),'CAS change claimed save');
  id('sms-reset').click();const c=sent.at(-1);check(c.profile===null&&c.expected.sms==='robotic'&&c.channel==='sms','reset affected wrong channel');
  api.receive(frame(c,'saved',{...base,voice:'friend'}));check(id('sms-saved').textContent==='Friend · follows default'&&id('voice-saved').textContent==='Friend · saved override','channel reset cleared peer override');
  choose('voice','robotic');id('voice-save').click();const d=sent.at(-1);for(const fn of [...timers.values()])fn();check(id('status').textContent.includes('could not be confirmed')&&id('voice-save').disabled&&sent.at(-1)===d,'timeout automatically retried or claimed');
  api.accept({...base,voice:'robotic'});check(id('voice-saved').textContent==='Robotic · saved override'&&id('status').textContent.includes('could not be confirmed'),'refresh invented receipt');
  current={...current,idle:false};api.sync();id('voice-reset').click();check(sent.length===4&&id('voice-preview').disabled,'busy mutation');
  current={scope:5,generation:10,visible:true,idle:true};api.sync();check(root.hidden&&id('voice-saved').textContent===''&&!api.receive(frame(d,'saved',{...base,voice:'robotic'})),'scope retained data/result');
  api.accept({...base,scope:5});doc.hidden=true;events.visibilitychange();check(root.hidden&&id('sms-sample').textContent==='','hidden private text');
  doc.hidden=false;events.visibilitychange();api.accept({...base,scope:5});win.pagehide();check(root.hidden&&!api.accept({...base,scope:5}),'pagehide restored private state');
  return {passed:true,guards,refreshes:refreshed};
}
if(process.argv[1]===fileURLToPath(import.meta.url))console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/channel_wording_panel.js',import.meta.url),'utf8'))));
