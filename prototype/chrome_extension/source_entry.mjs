// Expanded-profile entry only; the navigation-only manifest never loads this.
// Importing the accepted navigation entry installs its independent toolbar once.
import './worker.mjs';
import {createSelectionWorker} from './selection_worker.mjs';
import {SOURCE_ORIGIN} from './source_config.mjs';
export function installSourceProfile({chrome,sourceOrigin=SOURCE_ORIGIN,
  clock=()=>Math.floor(performance.now()),newId=()=>crypto.randomUUID(),
  setTimer=(fn,ms)=>setTimeout(fn,ms),clearTimer=handle=>clearTimeout(handle)}={}) {
  let worker=null;
  try {
    if (sourceOrigin===null) return null;
    worker=createSelectionWorker({chrome,allowedOrigin:sourceOrigin,clock,newId,setTimer,clearTimer,
      // Cooperating local predicate for this dispatch only. Browser permission
      // and the point-in-time HOST hello remain separate gates.
      hasGrant:()=>{const state=worker?.status();return state?.installed===true && state.closed===false && state.gesture==='active';}});
    worker.install();return worker;
  } catch {try{worker?.close();}catch{}return null;}
}
const ambient=typeof chrome==='undefined'?undefined:chrome;
if(ambient)installSourceProfile({chrome:ambient});
