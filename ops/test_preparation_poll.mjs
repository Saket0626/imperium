/* Browser-VM test helper for the exact startup polling script. */
async function runPreparationPollTests(code){
  const check=(pass,label)=>{if(!pass)throw Error(label);};
  async function setup(rows,mode="offline"){
    const callbacks=[],navigations=[],button={disabled:true,addEventListener(){}};
    let annunciations=0, labelText="";
    const label={get textContent(){return labelText},set textContent(value){annunciations++;labelText=value}};
    const phaseRows=Array.from({length:4},()=>{const mark={textContent:"Waiting"},attrs={};return {mark,attrs,classList:{toggle(){}},setAttribute(name,value){attrs[name]=value},removeAttribute(name){delete attrs[name]},querySelector(){return mark}}});
    const body={dataset:mode?{mode}:{}};
    const document={body,getElementById:id=>id==="state"?label:button,querySelectorAll:()=>phaseRows};
    const location={hash:"#"+ "x".repeat(43),port:"12345",replace:url=>navigations.push(url)};
    let calls=0;
    const nativeTimeout=globalThis.setTimeout;
    const fixture={document,location,URL,Set,
      fetch:async()=>({ok:true,json:async()=>rows[Math.min(calls++,rows.length-1)]}),
      setTimeout:fn=>(callbacks.push(fn),callbacks.length),clearTimeout(){}};
    const run=new Function(...Object.keys(fixture),code);
    run(...Object.values(fixture));
    const flush=()=>new Promise(resolve=>nativeTimeout(resolve,0));
    await flush();
    return {label,button,body,navigations,callbacks,flush,calls:()=>calls,annunciations:()=>annunciations,phaseRows};
  }
  const result=[];
  for(const [label,row] of [["invalid-phase",{phase:"unknown"}],["invalid-target",{phase:"ready",target:"https://example.test/#"+"x".repeat(43)}]]){
    const qa=await setup([row]);
    for(let i=0;i<3;i++){check(qa.callbacks.length,"missing-retry");qa.callbacks.shift()();await qa.flush();}
    check(qa.calls()===4,"not-bounded");
    check(/Preparation is no longer available/.test(qa.label.textContent),"missing-terminal-status");
    check(qa.label.textContent.includes("VANCE Studio - Local Essentials"),"missing-owner-fallback");
    check(qa.button.disabled===true,"cancel-not-disabled");
    check(qa.navigations.length===0,"untrusted-handoff");
    check(qa.body.dataset.phase!=="ready","invalid-ready-announcement");
    result.push(label);
  }
  const target="http://127.0.0.1:12346/#"+"y".repeat(43);
  const qa=await setup([{phase:"prepare"},{phase:"model"},{phase:"check"},{phase:"audio"},{phase:"ready",target}]);
  for(let i=0;i<4;i++){check(qa.callbacks.length,"missing-phase");qa.callbacks.shift()();await qa.flush();}
  check(qa.navigations.length===1&&qa.navigations[0]===target,"wrong-handoff");
  check(qa.body.dataset.phase==="ready"&&qa.button.disabled&&qa.callbacks.length===0,"late-retry");
  result.push("exact-private-handoff");
  const qa2=await setup([{phase:"model"},{phase:"model"},{phase:"check"},{phase:"cancelled"}]);
  check(qa2.annunciations()===1,"initial-announcement");
  check(qa2.phaseRows[1].attrs["aria-current"]==="step"&&qa2.phaseRows[0].mark.textContent==="Done","initial-a11y-state");
  qa2.callbacks.shift()();await qa2.flush();
  check(qa2.annunciations()===1,"repeated-live-region-announcement");
  qa2.callbacks.shift()();await qa2.flush();
  check(qa2.annunciations()===2&&qa2.phaseRows[2].attrs["aria-current"]==="step"&&!qa2.phaseRows[1].attrs["aria-current"],"step-a11y-update");
  qa2.callbacks.shift()();await qa2.flush();
  check(qa2.annunciations()===3&&qa2.phaseRows.every(row=>!row.attrs["aria-current"]),"cancel-a11y-state");
  check(qa2.phaseRows.map(row=>row.mark.textContent).join("|")==="Done|Done|Last seen|Unconfirmed","cancelled-stage-history");
  check(qa2.button.disabled&&qa2.callbacks.length===0,"cancel-terminal");
  result.push("accessible-distinct-stage-messages");
  return result;
}
