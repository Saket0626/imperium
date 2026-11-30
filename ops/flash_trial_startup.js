(()=>{"use strict";
 const key=location.hash.slice(1),label=document.getElementById("state"),button=document.getElementById("cancel");
 const phases=["prepare","model","check","audio","ready"],messages={prepare:"Preparing the private local runtime…",model:"Loading the conversation model…",check:"Checking that the model can respond…",audio:"Preparing the experimental voice and recognition…",ready:"Ready. Opening your trial…",cancelled:"Preparation cancelled. No normal settings changed."};
 const trial=!document.body.dataset.mode;
 if(!trial){messages.check="Confirming authenticated model readiness…";messages.audio="Preparing local voice and your private workspace…";messages.ready="Ready. Opening your private Studio…";messages.cancelled="Preparation cancelled. No new work was sent."}
 const launchName=trial?"voice trial":"private Studio";
 const localFallback=trial?"":" If the model cannot start, open VANCE Studio - Local Essentials from Start for local reminders and private controls.";
 let terminal=false,inFlight=false,cancelling=false,timer=0,failures=0;
 function announce(message){if(label.textContent!==message)label.textContent=message}
 function stop(message){terminal=true;clearTimeout(timer);announce(message);button.disabled=true}
 function show(data){if(!data||!Object.hasOwn(messages,data.phase))throw new Error("invalid phase");
   let target=null;
   if(data.phase==="ready"){target=new URL(data.target);if(target.protocol!=="http:"||target.hostname!=="127.0.0.1"||!target.port||target.port===location.port||target.username||target.password||target.pathname!=="/"||target.search||!/^#[A-Za-z0-9_-]{20,128}$/.test(target.hash))throw new Error("invalid target")}
   announce(messages[data.phase]);
   if(document.body.dataset.phase!==data.phase){const previous=phases.indexOf(document.body.dataset.phase);document.body.dataset.phase=data.phase;
      const ix=phases.indexOf(data.phase),completed=data.phase==="cancelled"?Math.max(previous,0):ix;document.querySelectorAll(".stage").forEach((row,i)=>{
        row.classList.toggle("current",i===ix);row.classList.toggle("done",completed>i);
        if(i===ix)row.setAttribute("aria-current","step");else row.removeAttribute("aria-current");
        const mark=row.querySelector(".stage-status");
        mark.textContent=completed>i?"Done":i===ix?"In progress":data.phase==="cancelled"?(i===completed&&previous>=0?"Last seen":"Unconfirmed"):"Waiting";
      });}
   if(data.phase==="cancelled"){stop(messages.cancelled);return}
   button.disabled=cancelling||data.phase==="ready";
   if(data.phase==="ready"){terminal=true;clearTimeout(timer);location.replace(target.href)}
 }
 async function poll(){if(terminal||inFlight||cancelling)return;inFlight=true;
   try{const r=await fetch("/status",{headers:{"X-Vance-Startup-Key":key},cache:"no-store",credentials:"omit",redirect:"error"});if(!r.ok)throw new Error("unavailable");const data=await r.json();if(!cancelling&&!terminal){show(data);failures=0}}
   catch{if(++failures>=4&&!cancelling)stop("Preparation is no longer available. Reopen the "+launchName+" to try again."+localFallback)}
   finally{inFlight=false;if(!terminal&&!cancelling)timer=setTimeout(poll,500)}
 }
 button.addEventListener("click",async()=>{if(terminal||cancelling)return;cancelling=true;button.disabled=true;clearTimeout(timer);announce("Cancelling preparation…");
   try{const r=await fetch("/cancel",{method:"POST",headers:{"X-Vance-Startup-Key":key},cache:"no-store",credentials:"omit",redirect:"error"});if(r.status===409){cancelling=false;poll();return}if(!r.ok)throw new Error("unavailable");show(await r.json())}
   catch{stop("Could not confirm cancellation. Close the local launcher to stop it.")}
 });
 if(!/^[A-Za-z0-9_-]{43}$/.test(key)){stop("This preparation link is unavailable. Open "+launchName+" from Start.");return}poll();
})();
