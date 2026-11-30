/* Existing saved wording lanes, independent of speech rendering and delivery. */
(()=>{
  'use strict';
  const presets=Object.freeze(['butler','robotic','friend']),channels=Object.freeze(['sms','voice']);
  const name=value=>presets.includes(value)?value[0].toUpperCase()+value.slice(1):'';
  const keys=(value,shape)=>value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===shape;
  const serial=n=>Number.isSafeInteger(n)&&n>=0;
  function view(raw){
    if(!keys(raw,'default,samples,scope,sms,version,voice')||raw.version!=='vance-studio-wording-channels-v1'||!serial(raw.scope)||!presets.includes(raw.default)||!channels.every(k=>raw[k]===null||presets.includes(raw[k]))||!keys(raw.samples,'butler,friend,robotic')||!presets.every(k=>typeof raw.samples[k]==='string'&&raw.samples[k].length>0&&raw.samples[k].length<=160))return null;
    return {version:raw.version,scope:raw.scope,default:raw.default,sms:raw.sms,voice:raw.voice,samples:{...raw.samples}};
  }
  const expected=v=>({default:v.default,sms:v.sms,voice:v.voice});
  const same=(a,b)=>!!a&&!!b&&a.scope===b.scope&&a.generation===b.generation;
  function create({document:doc,root,binding,request,nonce,refresh,setTimer=setTimeout,clearTimer=clearTimeout}){
    const make=(tag,id,cls,text)=>{const e=doc.createElement(tag);if(id)e.id='studio-channel-wording-'+id;if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
    const title=make('h3','title','','Wording by channel');root.setAttribute('aria-labelledby',title.id);
    const intro=make('p','','note','Both channels share your assistant; wording can differ. These settings do not change voice identity, accent, language, speed or channel availability.');
    const defaultLine=make('p','default','channel-wording-default');
    const grid=make('div','channels','channel-wording-cards');const rows={};
    function button(id,label,fn){const control=make('button',id,'',label);control.type='button';control.addEventListener('click',fn);return control;}
    for(const channel of channels){
      const card=make('section',channel,'channel-wording-card');
      card.append(make('h4','','',channel==='sms'?'Texts · SMS wording':'Speaking · phone & Studio'));
      const saved=make('p',channel+'-saved','channel-wording-saved');const selector=make('select',channel+'-choice');selector.setAttribute('aria-label',channel==='sms'?'Text wording override':'Speaking wording override');
      for(const [value,label] of [['','Follow default'],...presets.map(p=>[p,name(p)])]){const option=make('option','','',label);option.value=value;selector.append(option);}
      const label=make('label','','stacked-label','Choose override');label.htmlFor=selector.id;label.append(selector);
      const controls=make('div','','channel-wording-buttons'),preview=button(channel+'-preview','Preview wording',()=>showPreview(channel)),save=button(channel+'-save','Save choice',()=>submit(channel,selector.value||null)),reset=button(channel+'-reset','Follow default',()=>submit(channel,null));
      controls.append(preview,save,reset);const sample=make('blockquote',channel+'-sample','channel-wording-sample');sample.hidden=true;
      card.append(saved,label,controls,sample);grid.append(card);rows[channel]={card,saved,selector,preview,save,reset,sample};
      selector.addEventListener('change',()=>{rows[channel].sample.hidden=true;rows[channel].sample.textContent='';render();});
    }
    const status=make('p','status','note');status.setAttribute('role','status');
    root.replaceChildren(title,intro,defaultLine,grid,status,make('p','','note','Preview is an illustrative wording sample, not your actual calendar, and does not send a text or speak. Saved settings apply when that channel is used.'));
    let savedView=null,savedBinding=null,pending=null,timer=null,ended=false,waitingRefresh=false;
    function current(){try{const b=binding();return !ended&&!doc.hidden&&b&&serial(b.scope)&&serial(b.generation)&&typeof b.visible==='boolean'&&typeof b.idle==='boolean'?{...b}:null;}catch{return null;}}
    function clearPending(){clearTimer(timer);timer=null;pending=null;}
    function resetSamples(){for(const row of Object.values(rows)){row.sample.hidden=true;row.sample.textContent='';}}
    function clear(){clearPending();savedView=null;savedBinding=null;waitingRefresh=false;defaultLine.textContent='';status.textContent='';resetSamples();for(const row of Object.values(rows)){row.saved.textContent='';row.selector.value='';}render();}
    function live(){const b=current();return same(b,savedBinding)&&savedView?.scope===b.scope?b:null;}
    function render(){
      const b=live();root.hidden=!b||!b.visible;const allowed=!!b&&b.visible&&b.idle&&!pending&&!waitingRefresh;
      if(b)defaultLine.textContent=`Saved default · ${name(savedView.default)}`;
      for(const channel of channels){const row=rows[channel];if(b)row.saved.textContent=`${name(savedView[channel]||savedView.default)} · ${savedView[channel]===null?'follows default':'saved override'}`;
        row.selector.disabled=!allowed;row.preview.disabled=!allowed;row.save.disabled=!allowed||(!row.selector.value?null:row.selector.value)===savedView?.[channel];row.reset.disabled=!allowed||savedView?.[channel]===null;
      }
    }
    function sync(){if(savedView&&!live()){clear();return;}render();}
    function accept(raw){
      const b=current(),v=view(raw);if(!b||!v||v.scope!==b.scope){clear();return false;}
      if(pending&&same(b,pending.binding))return false;
      const inspecting=waitingRefresh;waitingRefresh=false;
      const unchanged=same(b,savedBinding)&&savedView&&JSON.stringify(expected(savedView))===JSON.stringify(expected(v));
      if(!unchanged||inspecting){resetSamples();if(!inspecting)status.textContent='';for(const channel of channels)rows[channel].selector.value=v[channel]||'';}
      savedView=v;savedBinding={scope:b.scope,generation:b.generation};render();return true;
    }
    function showPreview(channel){sync();const b=live(),row=rows[channel];if(!b||!b.visible||!b.idle||pending||row.preview.disabled)return;
      const selection=row.selector.value||savedView.default;if(!presets.includes(selection))return;row.sample.textContent=savedView.samples[selection];row.sample.hidden=false;}
    function submit(channel,profile){sync();const b=live();if(!b||!b.visible||!b.idle||pending||waitingRefresh||!channels.includes(channel)||profile!==null&&!presets.includes(profile)||savedView[channel]===profile)return;
      const id=nonce();if(typeof id!=='string'||!/^[a-f0-9]{24}$/.test(id))return;
      const p={binding:{scope:b.scope,generation:b.generation},id,channel,profile,expected:expected(savedView)};pending=p;
      status.textContent='Saving this exact wording preference…';render();let sent=false;
      try{sent=request({type:'studio-wording-channel-change',request:id,scope:b.scope,generation:b.generation,channel,profile,expected:p.expected})===true;}catch{}
      if(!sent){clearPending();status.textContent='Save unavailable. Settings were not confirmed.';render();return;}
      timer=setTimer(()=>{if(pending!==p)return;clearPending();waitingRefresh=true;resetSamples();status.textContent='The save could not be confirmed. Inspect the current settings before trying again.';render();refresh();},8000);
    }
    function receive(frame){
      const p=pending,b=current();if(!p||!same(b,p.binding)||!keys(frame,'generation,request,result,scope,type')||frame.type!=='studio-wording-channel-result'||frame.scope!==p.binding.scope||frame.generation!==p.binding.generation||frame.request!==p.id)return false;
      const result=frame.result,v=view(result?.view);clearPending();
      let message='The save could not be confirmed. Inspect the current settings before trying again.';
      if(v&&v.scope===b.scope&&keys(result,'status,view')){
        if(result.status==='changed'){accept(v);message='Saved wording changed elsewhere. Review the latest settings before saving.';}
        else if(['saved','unchanged'].includes(result.status)&&v[p.channel]===p.profile&&['default',...channels.filter(k=>k!==p.channel)].every(k=>v[k]===p.expected[k])){accept(v);message=result.status==='saved'?'Saved this channel’s wording choice. This save did not change other wording or voice settings.':'This channel already follows that choice.';}
        else{waitingRefresh=true;resetSamples();}
      }else{waitingRefresh=true;resetSamples();}
      status.textContent=message;render();refresh();return true;
    }
    doc.addEventListener('visibilitychange',()=>{if(doc.hidden)clear();else if(current())refresh();});
    window.addEventListener('pagehide',()=>{ended=true;clear();});clear();return Object.freeze({accept,receive,sync,clear});
  }
  window.VanceChannelWordingPanel=Object.freeze({create,view});
})();
