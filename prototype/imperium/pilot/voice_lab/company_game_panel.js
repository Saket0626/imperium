'use strict';

// Temporary local Company word chain. The authenticated host owns the game;
// this panel never opens a socket, writes a journal, stores words on disk,
// speaks, or invokes a model. Existing ordinary conversation controls win.
(() => {
  const types=Object.freeze({
    turn:'studio-word-game-turn', reply:'studio-word-game-reply',
    displayed:'studio-word-game-displayed', result:'studio-word-game-result',
    retire:'studio-word-game-retire', retired:'studio-word-game-retired',
  });
  const keys=(v,expected)=>v!==null&&typeof v==='object'&&!Array.isArray(v)&&
    Object.keys(v).sort().join(',')===expected;
  const integer=v=>Number.isSafeInteger(v)&&v>=0;
  const noncePattern=/^[a-f0-9]{24}$/;
  const same=(a,b)=>a!==null&&b!==null&&a.scope===b.scope&&a.generation===b.generation;
  const samePanel=(a,b)=>same(a,b)&&a.panel===b.panel;
  const textLiteral=v=>typeof v==='string'&&/^[\x20-\x7e]{1,420}$/.test(v);

  function mount(root,{request,binding,nonce=()=>Array.from(window.crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join(''),
      scheduleDisplay=fn=>window.requestAnimationFrame(()=>window.requestAnimationFrame(fn))}={}){
    if(!root||typeof root.replaceChildren!=='function'||typeof request!=='function'||typeof binding!=='function'||
       typeof nonce!=='function'||typeof scheduleDisplay!=='function')throw Error('Invalid temporary game panel host');
    const node=(tag,id,value)=>{const e=document.createElement(tag);if(id)e.id=id;if(value!==undefined)e.textContent=value;return e;};
    const heading=node('h3','studio-word-game-title','Word chain');
    root.setAttribute('aria-labelledby',heading.id);
    const note=node('p','studio-word-game-note','Local choice \u00b7 Temporary \u00b7 No saved history');
    note.className='note';
    const description=node('p','studio-word-game-description','An optional short game. Play one English word at a time here. Your game words are not saved to conversation history or memory.');
    description.className='note';
    const controls=node('div','studio-word-game-controls');controls.className='controls';
    const start=node('button','studio-word-game-start','Start word chain');start.type='button';
    const stop=node('button','studio-word-game-stop','Game stop');stop.type='button';
    const close=node('button','studio-word-game-close','Clear game');close.type='button';
    controls.append(start,stop,close);
    const reply=node('p','studio-word-game-reply');reply.setAttribute('aria-live','polite');
    const form=node('form','studio-word-game-form');form.setAttribute('autocomplete','off');
    const label=node('label','studio-word-game-label','Your word');label.className='stacked-label';label.htmlFor='studio-word-game-input';
    const input=node('input','studio-word-game-input');input.type='text';input.maxLength=64;input.autocomplete='off';input.spellcheck=false;
    input.setAttribute('aria-describedby','studio-word-game-description');
    label.append(input);
    const play=node('button','studio-word-game-play','Play word');play.type='submit';play.className='primary';
    form.append(label,play);
    const status=node('p','studio-word-game-status');status.className='note';status.setAttribute('role','status');
    root.replaceChildren(heading,note,description,controls,reply,form,status);

    const container=root.closest?.("details")||null;
    let selected=null,pending=null,timer=null,active=false,lastGameGeneration=0,ended=false;
    const requests=new Set();
    function current(){
      if(ended||document.hidden||document.visibilityState!=='visible'||(container&&!container.open))return null;
      try{
        const value=binding();
        return keys(value,'generation,scope')&&integer(value.scope)&&integer(value.generation)?
          {scope:value.scope,generation:value.generation}:null;
      }catch{return null;}
    }
    function send(value){try{return request(value)===true;}catch{return false;}}
    function clearTimer(){if(timer!==null){clearTimeout(timer);timer=null;}}
    function clear(notify=true,message=''){
      const previous=selected;
      selected=pending=null;active=false;lastGameGeneration=0;
      clearTimer();reply.textContent='';input.value='';status.textContent=message;
      if(notify&&previous)send({type:types.retire,...previous});
    }
    function sync(){
      const now=current();
      if(selected&&!same(selected,now))clear(true);
      root.hidden=now===null;
      const available=now!==null&&!pending&&requests.size<256;
      start.disabled=!available;start.textContent=active?'Start a new game':'Start word chain';
      play.disabled=!available||!active;
      input.disabled=play.disabled;
      stop.disabled=!available||!active;
      close.disabled=root.hidden||selected===null;
      return now;
    }
    function retire(notify=true){
      clear(notify);sync();
    }
    function unavailable(message='The temporary game was cleared. Start a new game if you would like.'){
      clear(true,message);sync();
    }
    function expire(item){
      clearTimer();timer=setTimeout(()=>{
        if(pending===item)unavailable('Game response expired. Start a new game if you would like.');
      },15000);
    }
    function nextNonce(){
      if(requests.size>=256)return null;
      let id;try{id=nonce();}catch{return null;}
      if(typeof id!=='string'||!noncePattern.test(id)||requests.has(id))return null;
      requests.add(id);return id;
    }
    function submit(command){
      const now=sync();
      if(!now||pending||requests.size>=256)return;
      if(!selected){
        const panel=nextNonce();if(panel===null){unavailable();return;}
        selected={...now,panel};
      }
      const id=nextNonce();if(id===null){unavailable();return;}
      const item={...selected,request:id,phase:'turn',game_generation:null};
      pending=item;reply.textContent='';input.value='';status.textContent='Waiting for the local game...';
      sync();
      if(!send({type:types.turn,...selected,request:id,command})){
        unavailable('Game request was not sent.');return;
      }
      expire(item);
    }
    function receive(value){
      const now=sync();
      if(!now||!selected||!same(now,selected)||!value||typeof value!=='object')return;
      if(value.type===types.retired&&keys(value,'generation,panel,scope,type')&&samePanel(value,selected)){
        clear(false,'Temporary game cleared.');sync();return;
      }
      const item=pending;
      if(!item||value.request!==item.request||!samePanel(value,item))return;
      if(value.type===types.reply&&item.phase==='turn'){
        if(!keys(value,'game_generation,generation,panel,request,scope,text,type')||!integer(value.game_generation)||
           value.game_generation<=lastGameGeneration||!textLiteral(value.text)){
          unavailable('The game reply was not accepted.');return;
        }
        item.phase='paint';item.game_generation=value.game_generation;
        const literal=value.text;
        reply.textContent=literal;status.textContent='';
        // Wait for the exact literal DOM update to have a display opportunity;
        // this is text presentation only, never evidence of heard audio.
        try{scheduleDisplay(()=>{
          const latest=sync();
          if(pending!==item||item.phase!=='paint'||!same(latest,item)||reply.textContent!==literal)return;
          if(!reply.isConnected||!reply.getClientRects().length||reply.closest('[hidden],[aria-hidden="true"],details:not([open])')||
             window.getComputedStyle(reply).visibility!=='visible'||
             (reply.checkVisibility&&!reply.checkVisibility({opacityProperty:true,visibilityProperty:true,contentVisibilityAuto:true}))){
            unavailable('The game reply was not displayed.');return;
          }
          item.phase='ack';
          if(!send({type:types.displayed,scope:item.scope,generation:item.generation,panel:item.panel,request:item.request,
                    game_generation:item.game_generation,characters:Array.from(literal).length})){
            unavailable('The game display could not be confirmed.');
          }
        });}catch{unavailable('The game display could not be confirmed.');}
        return;
      }
      if(value.type===types.result&&item.phase==='ack'){
        if(!keys(value,'accepted,active,game_generation,generation,panel,request,rounds,scope,type')||
           value.game_generation!==item.game_generation||value.accepted!==true||typeof value.active!=='boolean'||
           !integer(value.rounds)||value.rounds>(value.active?7:0)){
          unavailable('The game move was not confirmed.');return;
        }
        clearTimer();pending=null;active=value.active;lastGameGeneration=value.game_generation;
        status.textContent=active?`Round ${value.rounds} of 8 \u00b7 Temporary game`:'Game is not running.';
        sync();
      }
    }
    start.addEventListener('click',()=>{if(!start.disabled)submit('Short game');});
    stop.addEventListener('click',()=>{if(!stop.disabled)submit('Game stop');});
    close.addEventListener('click',()=>{if(!close.disabled)retire();});
    form.addEventListener('submit',event=>{
      event.preventDefault();sync();
      if(play.disabled)return;
      // Local validation avoids sending a malformed/mixed prompt. The host
      // independently checks the exact command, never treats it as chat.
      const word=input.value.trim();
      if(!/^[A-Za-z]{2,24}$/.test(word)){
        status.textContent='Use one A to Z word with 2 to 24 letters.';return;
      }
      submit('Game word '+word);
    });
    const hide=()=>{if(document.hidden){retire();}else sync();};
    document.addEventListener('visibilitychange',hide);
    container?.addEventListener('toggle',()=>{if(!container.open)retire();else sync();});
    window.addEventListener('pagehide',()=>{clear(true);ended=true;sync();});
    sync();
    return Object.freeze({
      sync,receive,retire,
      end(){clear(true);ended=true;sync();},
    });
  }
  window.VanceCompanyWordGamePanel=Object.freeze({mount});
})();
