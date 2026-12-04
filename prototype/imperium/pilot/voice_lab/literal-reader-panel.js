/* Explicit literal read-aloud using only admitted installed system speech voices. */
(()=>{
  'use strict';
  const MAX_POINTS=1200,MAX_BYTES=4800,MAX_CHUNKS=64,START_WATCHDOG=6000,WATCHDOG=45000;
  const keys=(v,s)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const serial=v=>Number.isSafeInteger(v)&&v>=0;
  const validBinding=b=>keys(b,'context,generation,scope')&&['normal','personal','habitat'].includes(b.context)&&serial(b.scope)&&serial(b.generation);
  const same=(a,b)=>validBinding(a)&&validBinding(b)&&a.context===b.context&&a.scope===b.scope&&a.generation===b.generation;
  const points=s=>Array.from(s).length;
  const literal=s=>typeof s==='string'&&!!s.trim()&&points(s)<=MAX_POINTS&&new TextEncoder().encode(s).length<=MAX_BYTES&&!/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\uD800-\uDFFF]/u.test(s);
  const descriptor=v=>v&&v.localService===true&&typeof v.voiceURI==='string'&&v.voiceURI.length>0&&v.voiceURI.length<=256&&typeof v.name==='string'&&v.name.length>0&&v.name.length<=128&&typeof v.lang==='string'&&/^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}$/.test(v.lang)&&!/[\u0000-\u001f\u007f-\u009f]/.test(v.voiceURI+v.name);
  const exactVoice=(v,t)=>descriptor(v)&&v.voiceURI===t.voiceURI&&v.name===t.name&&v.lang===t.lang;
  function mount(root,{binding,installed,preferred=()=>'',idle,claim,owns,release,speech,utterance,chunk,schedule=(fn,ms)=>setTimeout(fn,ms),cancel=id=>clearTimeout(id)}={}){
    if(!root||![binding,installed,idle,claim,owns,release,utterance,chunk].every(x=>typeof x==='function'))throw Error('Invalid local reader host');
    const node=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id='literal-reader-'+id;if(text!==undefined)e.textContent=text;return e;};
    const summary=node('summary','summary','Read text aloud');
    const panel=node('div','panel');panel.className='literal-reader-panel';
    const intro=node('p','intro','Paste your own text and explicitly read it with a local system voice. This is separate from chat, saved voice settings and work. Nothing is saved or sent.');intro.className='note';
    const inputLabel=node('label','','Text to read');inputLabel.htmlFor='literal-reader-text';
    const input=node('textarea','text');input.rows=5;input.maxLength=2400;input.placeholder='Paste or type a short passage.';input.setAttribute('autocomplete','off');input.setAttribute('spellcheck','false');
    const count=node('p','count');count.className='note';input.setAttribute('aria-describedby','literal-reader-count');
    const choices=node('div','choices');choices.className='literal-reader-choices';
    const voiceLabel=node('label','');voiceLabel.append(node('span','','Local system voice'));const menu=node('select','voice');voiceLabel.append(menu);
    const paceLabel=node('label','');paceLabel.append(node('span','','Reading pace'));const pace=node('select','pace');
    for(const [v,label] of [['0.85','Slower (0.85×)'],['1','Normal (1×)'],['1.15','Faster (1.15×)']]){const e=node('option','',label);e.value=v;pace.append(e);}pace.value='1';paceLabel.append(pace);choices.append(voiceLabel,paceLabel);
    const availability=node('p','availability');availability.className='note';
    const button=(id,text,fn)=>{const e=node('button',id,text);e.type='button';e.addEventListener('click',fn);return e;};
    const read=button('read','Read aloud',begin);read.className='primary';
    const stop=button('stop','Stop reading',()=>stopManual());stop.className='outline-danger';
    const clearButton=button('clear','Clear text',()=>{retire();input.focus?.();});
    const actions=node('div','actions');actions.className='literal-reader-actions';actions.append(read,stop,clearButton);
    const status=node('p','status','');status.className='note';status.setAttribute('role','status');
    panel.append(intro,inputLabel,input,count,choices,availability,actions,status);root.replaceChildren(summary,panel);
    let active=null,last=null,ended=false,signature=null;
    function current(){if(ended||document.hidden||document.visibilityState!=='visible')return null;try{const b=binding();return validBinding(b)?{...b}:null;}catch{return null;}}
    function localVoices(){try{const all=installed();if(!Array.isArray(all))return [];const admitted=all.filter(descriptor),uris=new Map();for(const v of admitted)uris.set(v.voiceURI,(uris.get(v.voiceURI)||0)+1);return admitted.filter(v=>uris.get(v.voiceURI)===1);}catch{return [];}}
    function ownsCurrent(t){try{return owns(t)===true;}catch{return false;}}
    function canStart(){try{return !!speech&&typeof speech.speak==='function'&&typeof speech.cancel==='function'&&idle()===true;}catch{return false;}}
    function refreshVoices(reset=false){
      const admitted=localVoices(),sig=JSON.stringify(admitted.map(v=>[v.voiceURI,v.name,v.lang]));
      if(sig!==signature||reset){const prior=reset?'':menu.value;menu.replaceChildren();const none=node('option','','Choose an installed local voice');none.value='';menu.append(none);
        for(const v of admitted){const option=node('option','',v.name+' · '+v.lang);option.value=v.voiceURI;menu.append(option);}
        let fallback='';try{fallback=preferred()||'';}catch{}
        menu.value=admitted.some(v=>v.voiceURI===prior)?prior:admitted.some(v=>v.voiceURI===fallback)?fallback:'';
        signature=sig;
      }
      return admitted;
    }
    function render(){
      const b=current(),show=!!b,opened=show&&root.open,admitted=refreshVoices();
      root.hidden=!show;if(!show&&root.open)root.open=false;
      const chosen=admitted.find(v=>v.voiceURI===menu.value),validPace=['0.85','1','1.15'].includes(pace.value);
      input.disabled=menu.disabled=pace.disabled=!opened||!!active;
      read.disabled=!opened||!!active||!literal(input.value)||!chosen||!validPace||!canStart();
      stop.disabled=!opened||!active;clearButton.disabled=!opened||(!active&&!input.value&&!status.textContent);
      count.textContent=opened?points(input.value).toLocaleString()+' / 1,200 characters · up to 4,800 UTF-8 bytes':'';
      availability.textContent=!opened?'':!admitted.length?'No installed local system voice is available here. No remote fallback.':!chosen?'Choose a local system voice; this does not change your saved voice.':active?'Using the selected local system voice; hearing is not verified.':canStart()?'Ready to read locally when you choose.':'Finish current speech or capture before reading.';
    }
    function clearWatch(item){if(item.watch!==null){try{cancel(item.watch);}catch{}item.watch=null;}}
    function detach(item){clearWatch(item);const u=item.current;if(u){u.onstart=null;u.onend=null;u.onerror=null;item.current=null;}}
    function cancelItem(item,external=false){
      if(!item)return;detach(item);const allowed=external||ownsCurrent(item.ticket);
      if(allowed){try{speech.cancel();}catch{}}
      if(!external&&allowed){try{release(item.ticket);}catch{}}
    }
    function reset(){input.value='';status.textContent='';count.textContent='';pace.value='1';refreshVoices(true);}
    function retire(){const item=active;active=null;cancelItem(item);reset();last=current();render();}
    function hostStop(ticket){if(active?.ticket!==ticket)return false;const item=active;active=null;cancelItem(item,true);reset();last=current();render();return true;}
    function stopManual(){if(!active)return;const item=active;active=null;cancelItem(item);status.textContent='Reading stopped. Text remains in this editor only.';render();}
    function fail(item,message='Local system playback could not be confirmed. Nothing was sent.'){
      if(active!==item)return;active=null;cancelItem(item);status.textContent=message;render();
    }
    function sync(){
      const b=current();if(!same(b,last)||!root.open&&(active||input.value||status.textContent)){retire();last=b;return b;}
      last=b;
      if(active&&(!ownsCurrent(active.ticket)||!localVoices().some(v=>exactVoice(v,active.ticket)))){fail(active,'Selected local voice is no longer available. Reading stopped; no remote fallback.');}
      render();return b;
    }
    function validItem(item){return active===item&&root.open&&same(current(),item.ticket.binding)&&ownsCurrent(item.ticket);}
    function done(item){
      if(!validItem(item)){if(active===item)retire();return;}
      active=null;detach(item);try{release(item.ticket);}catch{}
      status.textContent='Local system playback reported complete. Hearing is not verified.';render();
    }
    function next(item){
      if(!validItem(item)){if(active===item)retire();return;}
      const v=localVoices().find(voice=>exactVoice(voice,item.ticket));
      if(!v){fail(item,'Selected local voice is no longer available. Reading stopped; no remote fallback.');return;}
      if(item.index>=item.pieces.length){done(item);return;}
      let u;try{u=utterance(item.pieces[item.index]);u.voice=v;u.lang=v.lang;u.rate=item.ticket.rate;}catch{fail(item);return;}
      item.current=u;let started=false;
      const exact=()=>validItem(item)&&item.current===u;
      u.onstart=()=>{if(!exact()||started)return;started=true;clearWatch(item);status.textContent='Local system playback started · part '+(item.index+1)+' of '+item.pieces.length+'.';try{item.watch=schedule(()=>{if(exact())fail(item,'Local system playback timed out. Nothing was retried or sent.');},WATCHDOG);}catch{fail(item);}};
      u.onend=()=>{if(!exact())return;if(!started){fail(item);return;}detach(item);item.index++;next(item);};
      u.onerror=()=>{if(exact())fail(item);};
      try{item.watch=schedule(()=>{if(exact()&&!started)fail(item,'Local system voice did not start. No remote fallback; nothing was sent.');},START_WATCHDOG);speech.speak(u);}
      catch{fail(item);}
    }
    function begin(){
      const b=sync();if(!b||!root.open||active||!literal(input.value)||!canStart()||!['0.85','1','1.15'].includes(pace.value))return;
      const v=localVoices().find(voice=>voice.voiceURI===menu.value);if(!v)return;
      const text=input.value;let pieces;try{pieces=chunk(text);}catch{pieces=null;}
      if(!Array.isArray(pieces)||pieces.length<1||pieces.length>MAX_CHUNKS||!pieces.every(p=>typeof p==='string'&&p.length>0&&points(p)<=180)||pieces.join('')!==text){status.textContent='This exact passage cannot be read in bounded local chunks. Use a shorter passage.';render();return;}
      const ticket=Object.freeze({binding:Object.freeze({...b}),voiceURI:v.voiceURI,name:v.name,lang:v.lang,rate:Number(pace.value)});
      let admitted=false;try{admitted=claim(ticket)===true;}catch{}
      if(!admitted){status.textContent='The local audio lane is busy. Finish current speech and try again.';render();return;}
      const item={ticket,pieces:[...pieces],index:0,current:null,watch:null};active=item;
      status.textContent='Starting selected local system voice…';render();next(item);
    }
    input.addEventListener('input',()=>{if(!active)status.textContent='';render();});
    menu.addEventListener('change',()=>{if(!active)status.textContent='';render();});
    pace.addEventListener('change',()=>{if(!active)status.textContent='';render();});
    summary.addEventListener('click',()=>{if(root.open)retire();});
    root.addEventListener('toggle',()=>root.open?sync():retire());
    root.addEventListener('keydown',e=>{if(e.key==='Escape'&&active){e.preventDefault();stopManual();}});
    document.addEventListener('visibilitychange',()=>document.hidden?retire():sync());
    document.addEventListener('freeze',retire);
    document.addEventListener('resume',sync);
    window.addEventListener('pagehide',()=>{ended=true;retire();});
    speech?.addEventListener?.('voiceschanged',sync);
    sync();return Object.freeze({sync,retire,hostStop,end(){ended=true;retire();}});
  }
  window.VanceLiteralReader=Object.freeze({mount});
})();
