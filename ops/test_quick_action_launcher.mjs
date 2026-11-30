import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
export function run(source){
  let guards=0;const check=(v,m)=>{if(!v)throw Error(m);guards++;};
  let doc;
  class Element {constructor(){this.children=[];this.attrs={};this.dataset={};this.events={};this.hidden=false;this.disabled=false;this.value='';this.textContent='';this.isConnected=true;}append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}setAttribute(k,v){this.attrs[k]=v;}addEventListener(k,f){this.events[k]=f;}click(){if(!this.disabled)this.events.click?.();}focus(){doc.activeElement=this;}closest(){return null;}contains(target){return this===target||this.children.some(x=>x.contains(target));}scrollIntoView(){}set innerHTML(_){throw Error('unsafe HTML');}}
  const values=Object.fromEntries(['trigger','region','search','list','empty','status','close'].map(k=>[k,new Element()]));
  const {trigger,region,search,list,empty,status,close}=values;region.append(search,list,empty,status,close);
  const events={},windowEvents={},composer=new Element();doc={hidden:false,activeElement:composer,createElement:()=>new Element(),addEventListener:(k,f)=>events[k]=f};
  const window={addEventListener:(k,f)=>windowEvents[k]=f};
  let context=null,targets=[],go=[];
  const row=(id,title,kind='nav')=>({id,title,note:'No send',keywords:title,kind,go:()=>go.push(id)});
  const bind=()=>!doc.hidden?context:null;
  new Function('window',source)(window);
  const api=window.VanceQuickActionLauncher.create({document:doc,...values,binding:bind,entries:()=>targets});
  const key=(key,target=doc.activeElement,extra={})=>{let stopped=false;events.keydown({key,target,preventDefault(){stopped=true;},...extra});return stopped;};
  const ids=()=>list.children.map(x=>x.dataset.quickAction);
  check(trigger.disabled&&region.hidden&&list.children.length===0,'unavailable trigger exposed');
  check(!key('k',composer,{ctrlKey:true}),'stole unavailable browser shortcut');
  context={scope:4,mode:'normal'};targets=[row('reminder','Reminder'),row('activity','Activity'),row('draft','Draft message','draft')];api.sync();
  check(!trigger.disabled&&key('k',composer,{ctrlKey:true})&&!region.hidden&&doc.activeElement===search&&ids().length===3&&!go.length,'open dispatched or focus missing');
  check(key('ArrowDown')&&doc.activeElement===list.children[0]&&key('ArrowUp')&&doc.activeElement===search,'arrow keys failed');
  const old=list.children[0];search.value='draft';search.events.input();check(ids().join()==='draft'&&status.textContent==='1 action','search missed exact static label');old.click();check(!go.length,'stale filtered button acted');
  check(key('Enter')&&go.join()==='draft'&&region.hidden&&search.value==='','Enter did not invoke only chosen local callback');
  trigger.click();search.value='not found';search.events.input();check(!empty.hidden&&list.children.length===0&&!key('Enter')&&go.length===1,'no result acted');
  check(key('Escape')&&region.hidden&&search.value===''&&list.children.length===0,'Escape retained private query');
  composer.focus();key('K',composer,{metaKey:true});check(!region.hidden,'Meta K failed');close.click();check(doc.activeElement===composer,'close failed restore focus');
  trigger.click();const stale=list.children[0];context={scope:5,mode:'offline'};targets=[row('local','Local list')];api.sync();stale.click();check(region.hidden&&go.length===1,'scope change reused target');
  trigger.click();const disappeared=list.children[0];targets=[];api.sync();disappeared.click();check(trigger.disabled&&go.length===1,'revoked target acted');
  targets=[row('local','Local list')];api.sync();trigger.click();doc.hidden=true;events.visibilitychange();check(trigger.disabled&&region.hidden&&search.value==='','hidden tray retained target');
  doc.hidden=false;events.visibilitychange();trigger.click();windowEvents.pagehide();check(region.hidden&&!list.children.length,'pagehide retained scope');
  return {passed:true,guards};
}
if(process.argv[1]===fileURLToPath(import.meta.url))console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/quick_action_launcher.js',import.meta.url),'utf8'))));
