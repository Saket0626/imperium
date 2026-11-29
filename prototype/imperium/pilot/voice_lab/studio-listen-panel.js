'use strict';
// Presentation only. Exact current host state, existing canonical resume
// command. No conversation/work approval, saved data or network transport.
(()=>{
  const protocol='vance-studio-listening-v1',resumeText='You can answer now.';
  const serial=value=>Number.isSafeInteger(value)&&value>=0;
  function create({panel,button,state,resume}){
    let binding=null,floorScope=-1,floorGeneration=-1;
    function current(){
      const value=state();
      if(!value||typeof value.live!=='boolean'||typeof value.visible!=='boolean'||
         typeof value.canResume!=='boolean'||!serial(value.scope)||!serial(value.generation))return null;
      return value;
    }
    function sync(){
      const value=current();
      const monotonic=value?.live&&value.scope>=floorScope&&value.generation>=floorGeneration;
      if(monotonic){floorScope=value.scope;floorGeneration=value.generation;}
      if(!value||!value.live||!binding||binding.scope!==value.scope||binding.generation!==value.generation)binding=null;
      if(!monotonic)binding=null;
      const show=!!binding&&!!value?.visible;
      panel.hidden=!show;
      button.disabled=!(show&&value.canResume);
    }
    function accept(frame){
      sync();
      const value=current();
      if(!value?.live||!frame||typeof frame!=='object'||Array.isArray(frame)||
         Object.keys(frame).sort().join(',')!=='active,generation,protocol,scope'||
         frame.protocol!==protocol||typeof frame.active!=='boolean'||!serial(frame.scope)||!serial(frame.generation)||
         frame.scope!==value.scope||frame.generation!==value.generation||
         frame.scope<floorScope||frame.generation<floorGeneration){sync();return false;}
      binding=frame.active?Object.freeze({scope:frame.scope,generation:frame.generation}):null;
      sync();return true;
    }
    function clear(){binding=null;sync();}
    // Only the caller's verified fresh authenticated ready boundary may
    // reset the session-local monotonic high-water mark.
    function reset(){binding=null;floorScope=-1;floorGeneration=-1;sync();}
    button.addEventListener('click',()=>{
      sync();
      if(!binding||button.disabled||panel.hidden)return;
      // Caller uses the existing submitText boundary. Never touch composer
      // value, queue work, request approval or infer an unmute.
      resume(resumeText);
      sync();
    });
    sync();
    return Object.freeze({accept,sync,clear,reset});
  }
  globalThis.VanceStudioListenPanel=Object.freeze({protocol,create});
})();
