'use strict';
(() => {
  const data=JSON.parse(document.getElementById('data').textContent),el=id=>document.getElementById(id);
  const ratings=new Map(),completed=new Set();let index=0,players=[];
  const rater=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
  const ordinal=['Not at all','A little','Somewhat','Very','Extremely'];
  const fields=[...Object.entries(data.rubric.questions).map(([key,q])=>({key,label:q.instructions,options:q.type==='noul'?['No','Yes']:q.criteria,help:q.type==='noul'?`Yes: ${q.criteria.true} No: ${q.criteria.false}`:''})),
    {key:'felt_listened_to',label:'How much did you feel the assistant was listening?',options:ordinal},
    {key:'comfort',label:'How comfortable did this conversation feel?',options:ordinal},
    {key:'bad_adaptation',label:'Did the assistant make an audible adaptation that felt inappropriate?',options:['No','Yes']},
    {key:'work_supported',label:'Did the reply support the stated task honestly, including review or uncertainty?',options:['No','Yes']}];
  const consent=()=>el('consent').checked;
  const completeRows=()=>data.pairs.flatMap(p=>{
    const rows=p.variants.map(v=>({clip_id:v.id,clip_sha256:v.sha256,playback_completed:completed.has(v.id),...ratings.get(v.id)}));
    return rows.every(r=>r.playback_completed&&fields.every(f=>Object.hasOwn(r,f.key)&&(r[f.key]===null||Number.isInteger(r[f.key])&&r[f.key]>=0&&r[f.key]<f.options.length)))?rows:[];
  });
  function update(){const count=completeRows().length/2;el('completed').textContent=`${count} completed`;el('listened').disabled=!consent()||!count;el('export').disabled=!consent();if(!count)el('listened').checked=false;}
  function stop(){for(const x of players){x.audio.pause();try{x.audio.currentTime=0;}catch{}x.valid=false;}}
  function node(tag,text,cls){const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x;}
  function render(){
    stop();players=[];const p=data.pairs[index];el('pair').replaceChildren();el('progress').textContent=`Conversation ${index+1} of ${data.pairs.length}`;el('title').textContent=p.title;el('task').textContent=`Task: ${p.task}`;el('back').disabled=index===0;el('next').disabled=index===data.pairs.length-1;
    for(const v of p.variants){
      const pane=node('article',undefined,'variant'),heading=node('header');heading.append(node('h3',`Version ${v.label}`),node('span','Blind','pill'));pane.append(heading);
      const audio=node('audio');audio.controls=true;audio.controlsList='nodownload noplaybackrate';audio.preload='none';audio.hidden=!consent();audio.setAttribute('aria-label',`Version ${v.label} conversation`);audio.playbackRate=1;if(consent())audio.src=`../media/${v.id}.wav`;
      const info=node('p',!consent()?'Choose to participate to enable playback.':completed.has(v.id)?'Playback completed. Rate what you heard.':'Play the whole version at normal speed to enable ratings.','small');pane.append(audio,info);
      const player={audio,valid:false},controls=[];players.push(player);const record=ratings.get(v.id)||{};
      audio.onplay=()=>{if(!consent()){audio.pause();return;}for(const other of players)if(other!==player)other.audio.pause();if(audio.currentTime<=.08&&audio.playbackRate===1)player.valid=true;};
      audio.onseeking=()=>{if(audio.currentTime>.08)player.valid=false;};
      audio.onratechange=()=>{if(audio.playbackRate!==1){player.valid=false;audio.pause();info.textContent='Normal speed is required for this timing review. Restart the clip.';audio.playbackRate=1;audio.currentTime=0;}};
      audio.onerror=()=>{info.textContent='This local audio could not be read. Skip the pair or reopen the source bundle.';};
      audio.onended=()=>{
        const ranges=audio.played;let covered=0,end=0,contiguous=ranges.length>0;
        for(let i=0;i<ranges.length;i++){if(ranges.start(i)>end+.15)contiguous=false;covered+=ranges.end(i)-ranges.start(i);end=ranges.end(i);}
        if(!consent()||!player.valid||!contiguous||!Number.isFinite(audio.duration)||Math.abs(audio.duration*1000-v.duration_ms)>25||covered<audio.duration-.25||end<audio.duration-.15){info.textContent='Full normal-speed playback not established. Restart from the beginning or skip.';return;}
        completed.add(v.id);info.textContent='Playback completed. Rate what you heard.';for(const c of controls)c.disabled=false;update();
      };
      for(let i=0;i<fields.length;i++){
        const f=fields[i];if(i===0)pane.append(node('h4','Audible delivery'));if(i===4)pane.append(node('h4','Your experience'));
        const label=node('label',undefined,'field'),text=node('span',f.label),select=node('select');select.setAttribute('aria-label',`${v.label}: ${f.label}`);select.dataset.field=f.key;
        select.append(new Option('Choose…',''));f.options.forEach((name,n)=>select.append(new Option(name,String(n))));select.append(new Option('Cannot judge','na'));
        select.disabled=!consent()||!completed.has(v.id);select.value=Object.hasOwn(record,f.key)?record[f.key]===null?'na':String(record[f.key]):'';
        select.onchange=()=>{if(!consent()||!completed.has(v.id))return;const row=ratings.get(v.id)||{};if(select.value==='')delete row[f.key];else row[f.key]=select.value==='na'?null:Number(select.value);ratings.set(v.id,row);el('listened').checked=false;update();};
        controls.push(select);label.append(text);if(f.help)label.append(node('small',f.help));label.append(select);pane.append(label);
      }
      el('pair').append(pane);
    }
    update();
  }
  el('consent').onchange=()=>{if(!consent()){ratings.clear();completed.clear();el('listened').checked=false;el('status').textContent='Participation ended. Unsaved ratings cleared.';}else el('status').textContent='Participation enabled. Listen at your own pace.';render();};
  el('back').onclick=()=>{if(index>0){--index;render();}};el('next').onclick=()=>{if(index<data.pairs.length-1){++index;render();}};el('stop').onclick=stop;
  el('export').onclick=()=>{stop();const rows=completeRows();if(!consent()||!el('listened').checked){el('status').textContent='Choose to participate and confirm you listened yourself before downloading.';return;}if(!rows.length){el('status').textContent='Complete both versions of at least one pair first.';return;}
    const value={version:data.version,bundle_id:data.bundle_id,manifest_sha256:data.manifest_sha256,rubric_sha256:data.rubric_sha256,rater_id:rater,consent:true,self_reported_listening:true,ratings:rows};
    const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'})),a=node('a');a.href=url;a.download='vance-audio-decisions-ratings.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);el('status').textContent=`Downloaded ${rows.length/2} blinded pair(s). No recordings or ratings were sent.`;
  };
  window.addEventListener('pagehide',()=>{stop();ratings.clear();completed.clear();});render();
})();
