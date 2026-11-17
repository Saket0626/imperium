'use strict';
const data=JSON.parse(document.getElementById('data').textContent), el=id=>document.getElementById(id);
const scores={comfort:'Comfort',listening:'Felt listened to',patience:'Patience',fit:'Conversational fit',timing:'Response timing',agency:'Freedom to pause or stop'};
const choices={bad_adaptation:['Bad adaptation?','yes','no','unsure'],work_supported:['Work supported honestly?','yes','no','uncertain']};
const ratings=new Map(), played=new Set();let index=0,players=[];
const listener=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
function stop(){for(const player of players){player.pause();player.currentTime=0;}}
function render(){
  stop();players=[];const pair=data.pairs[index];el('pair').replaceChildren();el('title').textContent=pair.title;el('task').textContent=`Task: ${pair.task}`;
  el('progress').textContent=`${index+1} of ${data.pairs.length}`;el('back').disabled=index===0;el('next').disabled=index===data.pairs.length-1;
  for(const variant of pair.variants){
    const pane=document.createElement('section');pane.className='variant';const title=document.createElement('h3');title.textContent=`Version ${variant.label}`;
    const audio=document.createElement('audio');audio.controls=true;audio.preload='none';audio.src=data.audio[variant.id];audio.setAttribute('aria-label',`Version ${variant.label} conversation`);
    audio.onplay=()=>{for(const other of players)if(other!==audio)other.pause();};
    const info=document.createElement('p');info.textContent=played.has(variant.id)?'Playback completed.':'Listen to the full clip to enable ratings.';
    const fields=[];const record=ratings.get(variant.id)||{};
    function field(name,label,options){
      const row=document.createElement('label');row.textContent=label;const select=document.createElement('select');select.setAttribute('aria-label',`${variant.label}: ${label}`);
      for(const [value,text] of [['','Choose…'],...options]){const option=document.createElement('option');option.value=value;option.textContent=text;select.append(option);}
      select.value=record[name]===undefined?'':String(record[name]);select.disabled=!played.has(variant.id);
      select.onchange=()=>{if(!played.has(variant.id))return;const current=ratings.get(variant.id)||{};current[name]=name in scores?(select.value?Number(select.value):undefined):(select.value||undefined);ratings.set(variant.id,current);};
      fields.push(select);row.append(select);pane.append(row);
    }
    pane.append(title,audio,info);
    for(const [name,label] of Object.entries(scores))field(name,label,[[1,'1 · poor'],[2,'2'],[3,'3'],[4,'4'],[5,'5 · good']]);
    for(const [name,[label,...options]] of Object.entries(choices))field(name,label,options.map(x=>[x,x]));
    audio.onended=()=>{played.add(variant.id);info.textContent='Playback completed.';for(const select of fields)select.disabled=false;};
    players.push(audio);el('pair').append(pane);
  }
}
function completed(){
  const output=[];
  for(const pair of data.pairs){
    const rows=pair.variants.map(v=>({clip_id:v.id,playback_ended:played.has(v.id),...ratings.get(v.id)}));
    if(rows.every(r=>r.playback_ended&&Object.keys(scores).every(k=>Number.isInteger(r[k])&&r[k]>=1&&r[k]<=5)&&Object.entries(choices).every(([k,[,...allowed]])=>allowed.includes(r[k]))))output.push(...rows);
  }
  return output;
}
el('back').onclick=()=>{if(index>0){--index;render();}};el('next').onclick=()=>{if(index<data.pairs.length-1){++index;render();}};el('stop').onclick=stop;
el('export').onclick=()=>{
  stop();const rows=completed();
  if(!el('listened').checked){el('status').textContent='Confirm that you listened yourself before exporting.';return;}
  if(!rows.length){el('status').textContent='Complete both versions of at least one conversation. Unrated conversations can be skipped.';return;}
  const value={version:data.version,bundle_id:data.bundle_id,listener_id:listener,self_reported_listening:true,ratings:rows};
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download='vance-listening-ratings.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  el('status').textContent=`Downloaded ${rows.length/2} completed conversations. Ratings are self-reported; playback events do not prove someone heard them.`;
};
window.addEventListener('pagehide',stop);render();
