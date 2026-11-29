/* Explicit one-use public NWS forecast. Local review, no inferred location. */
(() => {
  'use strict';
  const PREFIX='nws-public-forecast-',SOURCE='U.S. National Weather Service public 12-hour grid forecast (prediction, not observation or alerts)';
  const keys=(v,s)=>!!v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join(',')===s;
  const hex=(v,n)=>typeof v==='string'&&v.length===n&&!/[^a-f0-9]/.test(v);
  const scopeValue=v=>Number.isSafeInteger(v)&&v>=0;
  const argsEqual=(a,b)=>keys(a,'latitude,longitude,periods')&&keys(b,'latitude,longitude,periods')&&a.latitude===b.latitude&&a.longitude===b.longitude&&a.periods===b.periods;
  function coord(value,limit){
    if(typeof value!=='string'||value.length>9||/[\r\n]/.test(value)||!/^(-?)(0|[1-9][0-9]{0,2})(?:\.([0-9]{1,4}))?$/.test(value)||Math.abs(Number(value))>limit)return null;
    const [,negative,whole,fraction='']=value.match(/^(-?)(0|[1-9][0-9]{0,2})(?:\.([0-9]{1,4}))?$/),rest=fraction.replace(/0+$/,'');
    return (negative&&(whole!=='0'||rest)?'-':'')+whole+(rest?'.'+rest:'');
  }
  function argumentsFor(latitude,longitude,periods){
    const lat=coord(latitude,90),lon=coord(longitude,180);
    return lat===null||lon===null||!Number.isInteger(periods)||periods<1||periods>4?null:{latitude:lat,longitude:lon,periods};
  }
  function instant(v){
    if(typeof v!=='string'||v.length>40)return null;
    const m=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$/.exec(v);if(!m||m[0]!==v)return null;
    const offset=m[7]==='Z'?0:(m[7][0]==='-'?-1:1)*(Number(m[7].slice(1,3))*60+Number(m[7].slice(4,6)));
    if(m[7]!=='Z'&&(Number(m[7].slice(1,3))>23||Number(m[7].slice(4,6))>59))return null;
    const ms=Date.parse(v);if(!Number.isFinite(ms))return null;
    const roundtrip=new Date(ms+offset*60000);
    if(roundtrip.getUTCFullYear()!==Number(m[1])||roundtrip.getUTCMonth()+1!==Number(m[2])||roundtrip.getUTCDate()!==Number(m[3])||roundtrip.getUTCHours()!==Number(m[4])||roundtrip.getUTCMinutes()!==Number(m[5])||roundtrip.getUTCSeconds()!==Number(m[6]))return null;
    return ms;
  }
  function literal(v,n){
    if(typeof v!=='string'||!v.length||Array.from(v).length>n||/[\x00-\x1f\x7f]/.test(v))return false;
    for(const c of v){const code=c.codePointAt(0);if(code>=0xd800&&code<=0xdfff)return false;}
    return true;
  }
  function projection(v,selected,now,displayMs){
    if(!keys(v,'alerts_retrieved,forecast,fresh_until,latitude,longitude,metadata_retention,observations_retrieved,retrieved_at,safety_authority,source')||v.source!==SOURCE||v.metadata_retention!=='transient-only'||v.latitude!==selected.latitude||v.longitude!==selected.longitude||v.alerts_retrieved!==false||v.observations_retrieved!==false||v.safety_authority!==false||!Number.isInteger(displayMs)||displayMs<1||displayMs>60000)return null;
    const retrieved=instant(v.retrieved_at),fresh=instant(v.fresh_until),f=v.forecast;
    if(retrieved===null||fresh===null||!Number.isFinite(now)||retrieved>now+5000||fresh<=Math.max(retrieved,now)||displayMs>fresh-retrieved||!keys(f,'generated_at,omitted_periods,periods,requested_count_available,requested_periods,returned_periods,source_periods,updated_at')||f.requested_periods!==selected.periods||!Array.isArray(f.periods)||!Number.isInteger(f.source_periods)||f.source_periods<1||f.source_periods>16||!Number.isInteger(f.returned_periods)||f.returned_periods!==Math.min(selected.periods,f.source_periods)||f.periods.length!==f.returned_periods||f.omitted_periods!==f.source_periods-f.returned_periods||f.requested_count_available!==(f.returned_periods===selected.periods))return null;
    const generated=instant(f.generated_at),updated=instant(f.updated_at),age=12*3600000;
    if(generated===null||updated===null||updated<retrieved-age||updated>generated||generated>retrieved+5000||fresh>updated+age)return null;
    let previous=null;
    for(const item of f.periods){
      if(!keys(item,'end,is_daytime,name,short_forecast,start,temperature,temperature_unit')||!literal(item.name,100)||!literal(item.short_forecast,512)||typeof item.is_daytime!=='boolean'||!Number.isInteger(item.temperature)||item.temperature< -160||item.temperature>160||!['F','C'].includes(item.temperature_unit))return null;
      const start=instant(item.start),end=instant(item.end);
      if(start===null||end===null||end<=start||end>start+25*3600000||end<=retrieved||start>retrieved+8*86400000||(previous===null?(start>retrieved+13*3600000||fresh>end):start!==previous))return null;
      previous=end;
    }
    return {view:v,ttl:Math.min(displayMs,fresh-now)};
  }

  function create({document:doc,send,binding,nonce,notice=()=>{},onState=()=>{},setTimer=setTimeout,clearTimer=clearTimeout,clock=()=>Date.now()}){
    const root=doc.getElementById('studio-nws-public-forecast-panel');if(!root)return null;
    let active=null,timer=null;
    const node=(tag,cls,text)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
    const button=(text,cls,fn)=>{const b=node('button',cls,text);b.type='button';b.addEventListener('click',fn);return b;};
    const label=(text,input)=>{const l=node('label','stacked-label',text);l.append(input);return l;};
    function current(){const b=doc.hidden?null:binding();return b&&scopeValue(b.scope)&&scopeValue(b.generation)&&b.offline===false?b:null;}
    function live(s){const b=current();return !!s&&s===active&&!!b&&b.scope===s.scope&&b.generation===s.generation;}
    function stopTimer(){if(timer!==null)clearTimer(timer);timer=null;}
    function retireHost(s){if(s?.previewRequest){try{send({type:PREFIX+'retire',scope:s.scope,generation:s.generation,preview_request:s.previewRequest});}catch{}s.previewRequest=null;}}
    function retire(message=''){
      const s=active;active=null;stopTimer();retireHost(s);root.replaceChildren();root.hidden=true;onState(false);if(message)notice(message);
    }
    function arm(s,ms,message){stopTimer();timer=setTimer(()=>{if(active===s)retire(message);},ms);}
    function exactFields(s){return argumentsFor(s.latitude.value,s.longitude.value,Number(s.periods.value));}
    function enable(s,value){s.latitude.disabled=!value;s.longitude.disabled=!value;s.periods.disabled=!value;s.preview.disabled=!value;}
    function reset(s){
      if(!live(s))return retire();if(s.phase==='dispatching')return retire('Forecast request retired. No verified result.');
      retireHost(s);stopTimer();s.phase='entry';s.args=null;s.reviewId=null;s.confirmRequest=null;s.result.replaceChildren();enable(s,true);
    }
    function open(initial){
      if(initial!==undefined&&(!keys(initial,'latitude,longitude,periods')||!argsEqual(initial,argumentsFor(initial.latitude,initial.longitude,initial.periods))))return false;
      if(active)retire();const b=current();if(!b)return false;
      const latitude=node('input'),longitude=node('input'),periods=node('select');
      for(const field of [latitude,longitude]){field.type='text';field.inputMode='decimal';field.maxLength=9;field.autocomplete='off';field.spellcheck=false;}
      const ref=node('option','', 'Choose');ref.value='';ref.disabled=true;ref.selected=true;periods.append(ref);
      for(let n=1;n<=4;n++){const item=node('option','',`${n} ${n===1?'period':'periods'}`);item.value=String(n);periods.append(item);}periods.value='';
      if(initial!==undefined){latitude.value=initial.latitude;longitude.value=initial.longitude;periods.value=String(initial.periods);}
      const result=node('div','nws-forecast-result');result.setAttribute('role','status');
      const s={scope:b.scope,generation:b.generation,phase:'entry',latitude,longitude,periods,result,args:null,previewRequest:null,reviewId:null,confirmRequest:null};active=s;
      s.preview=button('Check exact coordinates','',()=>preview(s));
      const actions=node('div','controls');actions.append(s.preview,button('Close','',()=>retire()));
      root.replaceChildren(node('h4','','Public NWS forecast'),node('p','note','No account connection. Enter coordinates for a public landmark or public place only. VANCE does not use GPS, stored location, traffic, geocoding or memory to fill this form. Checking is local; nothing is sent until you explicitly confirm.'),label('Public latitude (up to four decimal places)',latitude),label('Public longitude (up to four decimal places)',longitude),label('12-hour forecast periods',periods),actions,result);
      for(const input of [latitude,longitude,periods])input.addEventListener('input',()=>reset(s));
      periods.addEventListener('change',()=>reset(s));root.hidden=false;onState(true);latitude.focus();return true;
    }
    function preview(s){
      if(!live(s)||s.phase!=='entry')return;
      const args=exactFields(s),request=nonce();if(!args||!hex(request,24)){s.result.replaceChildren(node('p','note','Enter valid signed decimal public coordinates (latitude ±90, longitude ±180) and select 1–4 periods.'));return;}
      s.previewRequest=request;s.args=args;s.phase='checking';s.preview.disabled=true;s.result.replaceChildren(node('p','note','Checking exact coordinates locally…'));
      if(send({type:PREFIX+'preview',request,scope:s.scope,generation:s.generation,args:{...args}})!==true)return retire('The local coordinate review was not requested.');
      arm(s,8000,'Local review unavailable. No forecast requested.');
    }
    function showReview(s,frame){
      stopTimer();const r=frame.review;
      if(!keys(r,'args,expires_in_ms,review_id')||!hex(r.review_id,32)||!argsEqual(r.args,s.args)||!argsEqual(s.args,exactFields(s))||!Number.isInteger(r.expires_in_ms)||r.expires_in_ms<1||r.expires_in_ms>120000)return retire('The exact public coordinate review could not be confirmed. No forecast requested.');
      s.reviewId=r.review_id;s.phase='review';s.result.replaceChildren();
      const consent=node('input');consent.type='checkbox';consent.checked=false;
      const confirm=button('Confirm public forecast read','primary',()=>dispatch(s,consent,confirm));confirm.disabled=true;
      consent.addEventListener('change',()=>{confirm.disabled=!(live(s)&&s.phase==='review'&&consent.checked===true);});
      s.result.append(node('h4','','Review exact public location'),node('p','task-meta',`Latitude ${s.args.latitude} · Longitude ${s.args.longitude}`),node('p','task-meta',`${s.args.periods} requested ${s.args.periods===1?'period':'periods'}`),node('p','note','Confirming sends only these exact public coordinates to the fixed U.S. National Weather Service API at https://api.weather.gov, then requests its mapped grid forecast. Do not use a home, private address, exact personal location or sensitive site.'),label('These coordinates identify a public place',consent),confirm);
      arm(s,r.expires_in_ms,'Public coordinate review expired. No forecast requested.');
    }
    function dispatch(s,consent,confirm){
      if(!live(s)||s.phase!=='review'||consent.checked!==true||!argsEqual(s.args,exactFields(s))||!hex(s.reviewId,32))return;
      const request=nonce();if(!hex(request,24)||request===s.previewRequest)return retire('The public forecast read was not confirmed.');
      stopTimer();s.confirmRequest=request;s.phase='dispatching';confirm.disabled=true;consent.disabled=true;enable(s,false);
      s.result.replaceChildren(node('p','note','Requesting the reviewed public forecast. Waiting for verified data…'));
      if(send({type:PREFIX+'confirm',request,scope:s.scope,generation:s.generation,preview_request:s.previewRequest,review_id:s.reviewId,args:{...s.args},public_location_reviewed:true})!==true)return retire('The public forecast read could not be confirmed. No automatic retry.');
      arm(s,30000,'The forecast could not be verified. Coordinates may already have reached NWS. No automatic retry.');
    }
    function showResult(s,frame){
      stopTimer();const status=frame.status;
      if(status!=='verified'){
        if(!['unavailable','cancelled','uncertain','throttled'].includes(status)||frame.view!==null||frame.display_ms!==0)return retire('The forecast response could not be verified. No automatic retry.');
        const text={unavailable:'No verified forecast is available. No automatic retry.',cancelled:'The forecast request was retired. No verified result is shown.',uncertain:'The forecast could not be verified. Coordinates may already have reached NWS. No automatic retry.',throttled:'The public forecast request was throttled. No automatic retry.'};return retire(text[status]);
      }
      const validated=projection(frame.view,s.args,clock(),frame.display_ms);if(!validated)return retire('The forecast response was stale or could not be verified. No automatic retry.');
      s.phase='result';const v=validated.view,f=v.forecast,rows=node('ul','nws-forecast-periods');
      for(const item of f.periods){const li=node('li','nws-forecast-period');li.append(node('strong','',item.name),node('p','task-meta',`${item.start} – ${item.end} · ${item.is_daytime?'Day':'Night'}`),node('p','',`${item.temperature} °${item.temperature_unit} · ${item.short_forecast}`));rows.append(li);}
      s.result.replaceChildren(node('h4','','Verified public grid forecast'),node('p','note','Prediction, not live observed conditions or warnings. No alerts, traffic, navigation or safety advice. Not for operational decisions.'),node('p','task-meta',`Public coordinates ${v.latitude}, ${v.longitude}`),node('p','note',SOURCE),node('p','task-meta',`Retrieved: ${v.retrieved_at}`),node('p','task-meta',`Source updated: ${f.updated_at} · Generated: ${f.generated_at}`),node('p','task-meta',`Verified cache freshness until: ${v.fresh_until}`),node('p','note',`${f.returned_periods} of ${f.requested_periods} requested periods shown; NWS returned ${f.source_periods} source periods, ${f.omitted_periods} omitted. ${f.requested_count_available?'Requested count available.':'Fewer periods were available than requested.'}`),rows,node('p','note','Temporary display. Nothing is saved in this panel; no automatic refresh.'));
      arm(s,validated.ttl,'The temporary verified forecast display expired. Request a fresh reviewed read if needed.');
    }
    function receive(frame){
      const s=active;if(!live(s)){if(s)retire();return;}
      if(!frame||frame.scope!==s.scope||frame.generation!==s.generation)return;
      if(s.phase==='checking'&&frame.type===PREFIX+'preview'&&frame.request===s.previewRequest){
        if(!keys(frame,'generation,request,review,scope,type'))return retire('The exact public coordinate review could not be confirmed.');showReview(s,frame);return;
      }
      if(s.phase==='dispatching'&&frame.type===PREFIX+'result'&&frame.request===s.confirmRequest&&frame.review_id===s.reviewId){
        if(!keys(frame,'display_ms,generation,request,review_id,scope,status,type,view'))return retire('The forecast response could not be verified.');showResult(s,frame);
      }
    }
    return Object.freeze({open,retire,receive,sync(){if(active&&!live(active))retire();},active(){return !!active;}});
  }
  window.VanceNwsPublicForecastPanel=Object.freeze({create,argumentsFor,projection});
})();
