import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
export function run(source){
  let guards=0;
  const check=(v,message)=>{if(!v)throw Error(message);guards++;};
  class Element {constructor(){this.hidden=false;this.disabled=false;this.textContent='';this.dataset={};this.events={};}addEventListener(k,f){this.events[k]=f;}click(){if(!this.disabled)this.events.click();}focus(){this.focused=true;}}
  const window={},ids=['root','status','feedback','recovery','clearButton','quietButton','silentButton','previewButton'];
  const elements=Object.fromEntries(ids.map(k=>[k,new Element()]));
  const base={scope:4,generation:9,voice:'pocket-george'};let binding={...base};
  new Function('window',source)(window);
  const api=window.VanceSetupVoiceAudition.create({...elements,binding:()=>binding});
  const {root,status,feedback,recovery,clearButton,quietButton,silentButton,previewButton}=elements;
  check(root.hidden&&feedback.hidden&&quietButton.disabled,'initial false confirmation');
  const first=api.start(base.voice);
  check(!!first&&root.hidden&&!api.finish({...first},'awaiting'),'copied token finished sample');
  check(api.finish(first,'awaiting')&&!root.hidden&&!feedback.hidden&&recovery.hidden&&status.textContent.startsWith('Browser sample finished'),'missing browser completion prompt');
  check(!status.textContent.includes('You reported'),'invented explicit hearing');
  silentButton.click();check(feedback.hidden&&!recovery.hidden&&status.textContent==='You reported no audible voice.'&&previewButton.focused,'silent recovery missing');
  check(!api.finish(first,'awaiting'),'duplicate callback');
  const next=api.start(base.voice);check(next!==first&&root.hidden&&!api.finish(first,'timeout'),'replay revived prior outcome');
  api.finish(next,'awaiting');quietButton.click();check(recovery.dataset.outcome==='quiet'&&status.textContent.includes('too quiet'),'quiet recovery missing');
  api.finish(api.start(base.voice),'awaiting');clearButton.click();check(status.textContent==='You reported hearing the voice clearly.'&&recovery.hidden,'explicit clear report missing');
  api.finish(api.start(base.voice),'unavailable');check(feedback.hidden&&!recovery.hidden&&status.textContent.includes('could not complete'),'failure offered hearing report');
  api.finish(api.start(base.voice),'timeout');check(recovery.dataset.outcome==='timeout'&&feedback.hidden,'timeout recovery unavailable');
  const stale=api.start(base.voice);binding={...base,generation:10};check(!api.finish(stale,'awaiting')&&root.hidden,'stale generation reported');
  const changed=api.start(base.voice);binding={...base,voice:'pocket-alba'};check(!api.finish(changed,'awaiting'),'changed voice reported');
  binding={...base};api.finish(api.start(base.voice),'awaiting');binding=null;api.sync();check(root.hidden&&clearButton.disabled,'unavailable session retained report');
  check(!api.start(base.voice)&&root.hidden,'start unavailable session');
  binding={...base};const stopped=api.start(base.voice);api.reset();check(!api.finish(stopped,'awaiting')&&root.hidden,'retired media callback restored report');
  return {passed:true,guards};
}
if(process.argv[1]===fileURLToPath(import.meta.url))console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/setup_voice_audition.js',import.meta.url),'utf8'))));
