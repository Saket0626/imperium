/* Session-local outcome of the explicit, already-authorized stock preview. */
(()=>{
  'use strict';
  function create({root,status,feedback,recovery,clearButton,quietButton,silentButton,previewButton,binding}){
    let active=null,phase='idle';
    const bound=b=>b&&Number.isSafeInteger(b.scope)&&b.scope>=0&&Number.isSafeInteger(b.generation)&&b.generation>=0&&typeof b.voice==='string'&&/^pocket-[a-z]+$/.test(b.voice);
    const same=(a,b)=>bound(a)&&bound(b)&&a.scope===b.scope&&a.generation===b.generation&&a.voice===b.voice;
    const current=()=>{try{return binding();}catch{return null;}};
    const lines={
      awaiting:'Browser sample finished. How did the speech sound?',
      clear:'You reported hearing the voice clearly.',
      quiet:'You reported that the voice was too quiet.',
      silent:'You reported no audible voice.',
      unavailable:'The browser could not complete the voice sample.',
      timeout:'The voice sample did not finish in time.',
    };
    function render(){
      root.hidden=!Object.hasOwn(lines,phase);
      status.textContent=lines[phase]||'';
      feedback.hidden=phase!=='awaiting';
      recovery.hidden=!['quiet','silent','unavailable','timeout'].includes(phase);
      recovery.dataset.outcome=phase;
      for(const button of [clearButton,quietButton,silentButton])button.disabled=phase!=='awaiting';
    }
    function reset(){active=null;phase='idle';render();}
    function sync(){if(active&&!same(current(),active))reset();}
    function start(voice){
      reset();const now=current();if(!bound(now)||now.voice!==voice)return null;
      active=Object.freeze({...now});phase='pending';render();return active;
    }
    function finish(ticket,outcome){
      if(active!==ticket||phase!=='pending')return false;
      if(!same(current(),active)){reset();return false;}
      if(!['awaiting','unavailable','timeout'].includes(outcome)){reset();return false;}
      phase=outcome;render();return true;
    }
    function report(outcome){
      if(phase!=='awaiting'||!active)return;
      if(!same(current(),active)){reset();return;}
      phase=outcome;render();previewButton.focus({preventScroll:true});
    }
    clearButton.addEventListener('click',()=>report('clear'));
    quietButton.addEventListener('click',()=>report('quiet'));
    silentButton.addEventListener('click',()=>report('silent'));
    reset();return Object.freeze({start,finish,reset,sync});
  }
  window.VanceSetupVoiceAudition=Object.freeze({create});
})();
