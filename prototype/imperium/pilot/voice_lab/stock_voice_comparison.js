/* Two explicit samples of the existing fixed preview only; preference stays local. */
(()=>{
  'use strict';
  function view(raw){
    if(!raw||!Number.isSafeInteger(raw.scope)||raw.scope<0||!Number.isSafeInteger(raw.generation)||raw.generation<0||!Array.isArray(raw.voices)||raw.voices.length<2||raw.voices.length>16)return null;
    const voices=raw.voices.filter(v=>v&&typeof v.id==='string'&&/^pocket-[a-z]+$/.test(v.id)&&typeof v.label==='string'&&v.label.length>0&&v.label.length<=32).map(v=>({id:v.id,label:v.label}));
    if(voices.length!==raw.voices.length||new Set(voices.map(v=>v.id)).size!==voices.length||!voices.some(v=>v.id===raw.active))return null;
    const saved=typeof raw.saved==='string'&&/^pocket-[a-z]+$/.test(raw.saved)?raw.saved:null;
    return {scope:raw.scope,generation:raw.generation,active:raw.active,saved,voices};
  }
  const signature=value=>value?JSON.stringify(value):'';
  function create({document:doc,root,binding,play,stop,selectInPicker}){
    if(!root||typeof binding!=='function'||typeof play!=='function'||typeof stop!=='function'||typeof selectInPicker!=='function')throw Error('Invalid voice comparison host');
    const make=(tag,id,cls,text)=>{const e=doc.createElement(tag);if(id)e.id='studio-stock-compare-'+id;if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
    const heading=make('summary','heading','','Compare two voices');
    const intro=make('p','intro','note','Same fixed English reference. Play each voice separately. Normal playback adjustments are not applied here.');
    const rows=make('div','rows','stock-compare-rows');
    const a=make('section','a','stock-compare-row'),b=make('section','b','stock-compare-row');
    const aLabel=make('p','a-label','stock-compare-label'),aNote=make('p','a-note','note'),aStatus=make('p','a-status','stock-compare-phase');aStatus.setAttribute('role','status');
    const bLabel=make('label','b-label','stacked-label','B · Alternative voice'),candidate=make('select','candidate');bLabel.htmlFor=candidate.id;candidate.setAttribute('aria-label','Alternative admitted expressive voice');bLabel.append(candidate);
    const bStatus=make('p','b-status','stock-compare-phase');bStatus.setAttribute('role','status');
    const button=(id,text,fn)=>{const e=make('button',id,'',text);e.type='button';e.addEventListener('click',fn);return e;};
    const levels=make('div','levels','stock-compare-levels');
    const levelButton=button('level-toggle','Match digital levels',toggleLevels);levelButton.setAttribute('aria-pressed','false');
    const levelNote=make('p','level-note','note','Original sample levels · default');
    levels.append(levelButton,levelNote);
    const playA=button('play-a','Play A',()=>begin('a')),playB=button('play-b','Play B',()=>begin('b'));
    const aIdentity=make('div','','stock-compare-identity');aIdentity.append(aLabel,aNote);
    a.append(aIdentity,playA,aStatus);b.append(bLabel,playB,bStatus);rows.append(a,b);
    const stopButton=button('stop','Stop comparison',()=>{reset(true);render();result.textContent='Comparison stopped. No saved change.';});stopButton.className='outline-danger';
    const feedback=make('section','feedback','stock-compare-feedback');feedback.hidden=true;
    const feedbackTitle=make('h4','','','After both browser samples finish');
    const feedbackNote=make('p','','note','If you heard the samples, you can report a preference. Browser playback events do not prove audibility or human listening.');
    const choices=make('div','feedback-choices','stock-compare-choices');
    const reports=[['a','Prefer A'],['b','Prefer B'],['neutral','No preference'],['unheard','Couldn’t hear']];
    const reportButtons=reports.map(([key,label])=>{const e=button('report-'+key,label,()=>report(key));e.setAttribute('aria-pressed','false');choices.append(e);return [key,e];});
    const result=make('p','result','stock-compare-result','');result.setAttribute('role','status');
    const picker=button('picker','Select B in voice picker ↗',choose);picker.className='stock-compare-picker';
    feedback.append(feedbackTitle,feedbackNote,choices,picker,make('p','','note','Selecting B here only changes the existing picker. Use this voice is the separate save action.'));
    root.replaceChildren(heading,intro,levels,rows,stopButton,result,feedback);root.setAttribute('aria-labelledby',heading.id);
    let currentSignature='',currentView=null,selected='',active=null,phases={a:'idle',b:'idle'},levelMode=false,matched={a:false,b:false},preference=null,ended=false;
    function current(){try{return ended||doc.hidden?null:view(binding());}catch{return null;}}
    function reset(cancel){const owned=active;active=null;selected='';phases={a:'idle',b:'idle'};matched={a:false,b:false};levelMode=false;preference=null;result.textContent='';if(cancel&&owned)stop(owned);}
    function chooseOptions(v){candidate.replaceChildren();const placeholder=make('option','','','Choose an alternative');placeholder.value='';candidate.append(placeholder);
      for(const voice of v?.voices||[]){if(voice.id===v.active)continue;const option=make('option','','',voice.label);option.value=voice.id;candidate.append(option);}candidate.value=selected;}
    const phaseText={idle:'Not played',preparing:'Preparing sample…',playing:'Playing…',completed:'Browser playback finished',unavailable:'Sample unavailable. Try again.',timeout:'Sample timed out. Try again.'};
    function render(){
      const v=currentView,enabled=!!v&&root.open&&!root.hidden;
      aLabel.textContent=v?`A · ${v.voices.find(x=>x.id===v.active).label}`:'';
      aNote.textContent=v?v.saved===v.active?'Current saved voice':'Current fallback here · saved choice unchanged':'';
      candidate.value=selected;candidate.disabled=!enabled||!!active;
      levelButton.disabled=!enabled||!!active;levelButton.setAttribute('aria-pressed',String(levelMode));
      levelNote.textContent=levelMode?'Digital RMS match · comparison only. Not perceived loudness. If matching fails, the original plays and is labelled.':'Original sample levels · default';
      playA.disabled=!enabled||!!active;playB.disabled=!enabled||!!active||!selected;stopButton.disabled=!enabled||!active;stopButton.hidden=!enabled||!active;
      const phase=lane=>phaseText[phases[lane]]+(levelMode&&['playing','completed'].includes(phases[lane])?(matched[lane]?' · Digital levels matched':' · Original level; match unavailable'):'');
      aStatus.textContent=phase('a');bStatus.textContent=phase('b');
      playA.textContent=phases.a==='completed'?'Replay A':'Play A';playB.textContent=phases.b==='completed'?'Replay B':'Play B';
      const both=enabled&&!active&&phases.a==='completed'&&phases.b==='completed'&&(!levelMode||matched.a&&matched.b);feedback.hidden=!both;picker.disabled=!both;
      for(const [key,control] of reportButtons){control.disabled=!both;control.setAttribute('aria-pressed',String(preference===key));}
    }
    function sync(){const now=current(),sig=signature(now);if(sig!==currentSignature){reset(true);currentSignature=sig;currentView=now;chooseOptions(now);}
      root.hidden=!now;if(!now)root.open=false;render();}
    function valid(ticket){return !!ticket&&active===ticket&&root.open&&!root.hidden&&signature(current())===ticket.signature;}
    function begin(lane){
      sync();const v=currentView;if(!v||!root.open||active||lane==='b'&&!selected)return;
      const identity=lane==='a'?v.active:selected;if(!v.voices.some(x=>x.id===identity))return;
      phases[lane]='preparing';matched[lane]=false;preference=null;result.textContent='';const ticket=Object.freeze({scope:v.scope,generation:v.generation,voice:identity,lane,signature:currentSignature,matchLevels:levelMode});active=ticket;render();
      let accepted=false;try{accepted=play(ticket)===true;}catch{}
      if(!accepted&&active===ticket){active=null;phases[lane]='unavailable';render();}
    }
    function progress(ticket,levelMatched=false){if(!valid(ticket)){sync();return false;}matched[ticket.lane]=ticket.matchLevels&&levelMatched===true;phases[ticket.lane]='playing';render();return true;}
    function finish(ticket,outcome){if(!valid(ticket)||!['completed','unavailable','timeout'].includes(outcome)){sync();return false;}active=null;phases[ticket.lane]=outcome;
      if(levelMode&&phases.a==='completed'&&phases.b==='completed'&&!(matched.a&&matched.b))result.textContent='A matched comparison is unavailable. Retry or switch matching off and replay both at original levels.';render();return true;}
    function toggleLevels(){sync();if(!currentView||!root.open||root.hidden||active)return;levelMode=!levelMode;phases={a:'idle',b:'idle'};matched={a:false,b:false};preference=null;result.textContent='Level mode changed. Replay both samples to compare.';render();}
    function report(key){sync();if(feedback.hidden||!reports.some(row=>row[0]===key))return;preference=key;render();result.textContent={a:'You reported preferring A. No saved change.',b:'You reported preferring B. No saved change.',neutral:'You reported no preference. No saved change.',unheard:'You reported that the samples were not audible enough to compare. Revisit sound setup if needed.'}[key];}
    function choose(){sync();if(feedback.hidden||!currentView||!selected)return;let ok=false;try{ok=selectInPicker(selected,{scope:currentView.scope,generation:currentView.generation,active:currentView.active})===true;}catch{}result.textContent=ok?'B is selected in the existing picker. Nothing is saved.':'The current voice selection changed. Reopen the comparison.';}
    candidate.addEventListener('change',()=>{const requested=candidate.value;sync();if(active||!currentView||!root.open||!currentView.voices.some(x=>x.id===requested&&x.id!==currentView.active)){render();return;}selected=requested;phases.b='idle';matched.b=false;preference=null;result.textContent='';render();});
    root.addEventListener('toggle',()=>{if(!root.open)reset(true);sync();});
    root.parentElement?.closest('details')?.addEventListener('toggle',()=>{if(!root.parentElement.closest('details').open){reset(true);root.open=false;}sync();});
    doc.addEventListener('visibilitychange',()=>{if(doc.hidden){reset(true);root.open=false;}sync();});
    window.addEventListener('pagehide',()=>{ended=true;reset(true);sync();});
    sync();return Object.freeze({sync,retire(){reset(false);render();},valid,progress,finish});
  }
  window.VanceStockVoiceComparison=Object.freeze({create,view});
})();
