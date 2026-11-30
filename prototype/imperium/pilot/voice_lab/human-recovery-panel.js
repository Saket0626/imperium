'use strict';
// Exact saved human-priority state only; never initiates media or work.
(()=>{
  const command='Resume company',serial=v=>Number.isSafeInteger(v)&&v>=0;
  function create({panel,title,description,button,state,resume}){
    function current(){
      const v=state();
      if(!v||!['hidden','saving','retry','paused','resuming','ended','contact-lost'].includes(v.mode)||typeof v.visible!=='boolean'||typeof v.canResume!=='boolean'||!serial(v.scope)||!serial(v.generation))return null;
      return v;
    }
    function sync(){
      const v=current(),show=!!v?.visible&&v.mode!=='hidden';
      panel.hidden=!show;button.hidden=!show||v.mode!=='paused';button.disabled=!(show&&v.canResume&&v.mode==='paused');
      if(!show){title.textContent=description.textContent='';return;}
      title.textContent=({saving:'Pausing for human communication',retry:'Human channel is still protected here',paused:'Human communication has priority',resuming:'Checking the local resume',ended:'Private session ended', 'contact-lost':'Local contact lost'})[v.mode];
      description.textContent=({saving:'Microphone and replies are off here. Waiting for the saved mute; do not resume yet.',retry:'The mute was not confirmed saved. Use Human channel · mute again to save it. Do not resume yet.',paused:v.canResume?'When it is appropriate, resume local text conversation. Microphone and spoken replies stay off until you choose them.':'Clear or copy any unsent text first, or wait until the local session is ready. Microphone and replies remain paused.',resuming:'Waiting for the current local session to confirm. Nothing resumes automatically.',ended:'Open a fresh private session from your trusted local launcher. There is no automatic reconnection or resume.', 'contact-lost':'Microphone and replies stopped. Open a fresh private session from your trusted local launcher. A previous saved mute still requires explicit resume.'})[v.mode];
    }
    button.addEventListener('click',()=>{
      const v=current();sync();
      if(!v||v.mode!=='paused'||!v.visible||!v.canResume||panel.hidden||button.disabled)return;
      resume(command,{scope:v.scope,generation:v.generation});sync();
    });
    sync();return Object.freeze({sync});
  }
  globalThis.VanceHumanRecovery=Object.freeze({create});
})();
