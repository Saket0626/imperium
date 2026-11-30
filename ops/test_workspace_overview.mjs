import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
export function run(source){
  let guards=0;const check=(v,m)=>{if(!v)throw Error(m);guards++;};
  class Element {constructor(tag='div'){this.tag=tag;this.children=[];this.dataset={};this.attrs={};this.events={};this.hidden=false;this.disabled=false;this._text='';}set textContent(v){this._text=String(v);this.children=[];}get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}append(...e){this.children.push(...e);}replaceChildren(...e){this.children=e;this._text='';}setAttribute(k,v){this.attrs[k]=v;}addEventListener(k,f){this.events[k]=f;}click(){if(!this.disabled)this.events.click?.();}set innerHTML(_){throw Error('unsafe HTML');}}
  const docEvents={},windowEvents={},doc={createElement:tag=>new Element(tag),addEventListener:(k,f)=>docEvents[k]=f};
  const window={addEventListener:(k,f)=>windowEvents[k]=f};new Function('window',source)(window);
  const root=new Element(),selected=[],base={scope:4,mode:'normal',planAvailable:true,actions:['local-plan','checklist','reminders','activity','connections','unknown'],reminders:25,checklist:{open:4,completed:1,day:'2026-11-29',asOf:'2026-11-29T18:00:00+00:00',title:'PRIVATE'},activity:{total:6,verified:2,review:1,exceptions:2,raw:'PRIVATE'},connections:{saved:3,setup:2,blocked:1,unverified:2,private:'PRIVATE'}};
  let snapshot=null;const api=window.VanceWorkspaceOverview.create({document:doc,root,snapshot:()=>snapshot,select:(key,b)=>selected.push({key,b})});
  const walk=x=>[x,...x.children.flatMap(walk)],button=key=>walk(root).find(x=>x.dataset.overviewAction===key),id=key=>walk(root).find(x=>x.id===`studio-overview-${key}`);
  check(root.hidden&&button('local-plan').disabled,'unbound controls exposed');
  snapshot=base;api.sync();check(!root.hidden&&root.textContent.includes('25+ visible one-time due notices')&&root.textContent.includes('4 open · 1 marked complete locally'),'exact bounded notice/checklist summary missing');
  check(root.textContent.includes('6 recent current-scope journal records')&&root.textContent.includes('Not full history')&&root.textContent.includes('3 saved · 2 need setup')&&!root.textContent.includes('PRIVATE'),'aggregate metadata or content leak');
  check(!button('local-plan').disabled&&button('company').hidden,'normal actions unavailable/Company action exposed');
  button('local-plan').click();check(selected.length===1&&selected[0].key==='local-plan'&&selected[0].b.scope===4,'not exact current binding dispatch');
  snapshot={...base,actions:[]};api.sync();button('local-plan').click();check(selected.length===1&&button('local-plan').disabled&&!root.hidden,'busy allowed action or hid admitted read-only summary');
  snapshot={...base,scope:5,mode:'company',actions:['company','connections','local-plan']};api.sync();button('connections').click();check(id('plan').hidden&&id('work').hidden&&id('connections').hidden&&!id('company').hidden&&!root.textContent.includes('3 saved')&&!root.textContent.includes('6 recent')&&button('local-plan').disabled&&selected.length===1,'private retained normal metadata/authority');
  button('company').click();check(selected.length===2&&selected.at(-1).b.mode==='company','private control missing');
  snapshot={...base,scope:6,mode:'offline'};api.sync();check(!id('plan').hidden&&button('connections').hidden&&root.textContent.includes('Provider credentials are not loaded')&&!root.textContent.includes('3 saved'),'offline exposed provider state');
  snapshot={...base,reminders:0,checklist:null,activity:null,connections:null};api.sync();check(root.textContent.includes('0 visible one-time due notices')&&root.textContent.includes('Checklist not currently inspected')&&root.textContent.includes('Recent work snapshot unavailable')&&root.textContent.includes('Connection snapshot unavailable'),'zero/unknown distinction wrong');
  snapshot={...base,reminders:26,activity:{total:2,verified:2,review:1,exceptions:0},checklist:{...base.checklist,open:33},connections:{saved:-1,setup:0,blocked:0,unverified:0}};api.sync();check(root.textContent.includes('One-time due notices unavailable')&&root.textContent.includes('Recent work snapshot unavailable')&&!root.textContent.includes('33 open'),'malformed bounded values admitted');
  snapshot=null;docEvents.visibilitychange();check(root.hidden&&button('local-plan').disabled&&!root.textContent.includes('visible one-time due notices'),'hidden projection retained data');
  snapshot=base;api.sync();const stale=button('connections');snapshot={scope:9,mode:'company',actions:['company']};stale.click();check(selected.length===2&&id('connections').hidden,'late stale click dispatched');
  snapshot=base;api.sync();windowEvents.pagehide();api.sync();check(root.hidden&&button('activity').disabled,'pagehide revived previous state');
  return {passed:true,guards};
}
if(process.argv[1]===fileURLToPath(import.meta.url))console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/workspace_overview.js',import.meta.url),'utf8'))));
