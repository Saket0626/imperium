/* Local presentation of the host-issued review deadline. This controller
 * never authorizes, cancels, renews, or checks provider work. */
(()=>{
  'use strict';
  const actionId=value=>typeof value==='string'&&/^[0-9a-f]{32}$/.test(value)&&value.length===32;
  const digest=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value)&&value.length===64;
  function deadline(review){
    // local_review._review_json serializes the durable epoch in seconds.
    // Missing/malformed clocks must not masquerade as a timeless approval.
    if(!review||review.state!=='proposed'||!actionId(review.action_id)||!digest(review.digest)||typeof review.expires_at!=='number'||!Number.isFinite(review.expires_at)||review.expires_at<=0||review.expires_at>=1e12)return null;
    const value=review.expires_at*1000;return Number.isFinite(value)&&value<=8640000000000000?value:null;
  }
  function expired(review,now=Date.now()){const end=deadline(review);return end===null||!Number.isFinite(now)||now>=end;}
  function remaining(ms){
    const seconds=Math.max(1,Math.ceil(ms/1000));
    if(seconds<60)return `${seconds}s`;
    const minutes=Math.floor(seconds/60),tail=seconds%60;
    if(minutes<60)return `${minutes}m ${String(tail).padStart(2,'0')}s`;
    // Unusually long review deadlines remain truthful, not an overflowing
    // giant seconds counter. The exact expiry is visible in action detail.
    const hours=Math.floor(minutes/60);return hours<48?`${hours}h ${minutes%60}m`:`${Math.floor(hours/24)}d ${hours%24}h`;
  }
  function create({now=()=>Date.now(),setTimer=(fn,ms)=>setTimeout(fn,ms),clearTimer=id=>clearTimeout(id)}={}){
    let active=null,timer=null;
    const stop=()=>{if(timer!==null){clearTimer(timer);timer=null;}};
    const disable=slot=>{for(const button of slot.buttons)button.disabled=true;};
    function clear(){
      stop();const previous=active;active=null;
      if(previous){disable(previous);previous.output.textContent='';previous.announcement.textContent='';}
    }
    function current(slot){return active===slot&&slot.current()===true;}
    function expireSlot(slot,unavailable=false){
      stop();slot.retired=true;disable(slot);
      slot.output.textContent=unavailable?'Review deadline unavailable. Approval is unavailable.':'Review time ended. Start a fresh review to approve.';
      if(!slot.announced){slot.announced=true;slot.announcement.textContent=unavailable?'The review deadline is unavailable.':'This review has expired. You can still check recorded status.';}
    }
    function update(slot){
      if(active!==slot)return;
      stop();
      if(!current(slot)){clear();return;}
      if(slot.retired)return;
      const time=now();
      if(slot.deadline===null||!Number.isFinite(time)||slot.review.action_id!==slot.action_id||slot.review.digest!==slot.digest||deadline(slot.review)!==slot.deadline){expireSlot(slot,true);return;}
      if(time>=slot.deadline){expireSlot(slot);return;}
      const left=slot.deadline-time;
      slot.output.textContent=`Review expires in ${remaining(left)}`;
      // Refresh at next whole displayed second or exact deadline. No live
      // countdown announcement, focus change, or button re-enable.
      const boundary=left%1000||1000;
      timer=setTimer(()=>{if(active===slot)update(slot);},Math.max(1,Math.min(left,boundary)));
    }
    function attach({review,output,announcement,buttons,current:isCurrent}){
      clear();
      if(!review||review.state!=='proposed'||!output||!announcement||!Array.isArray(buttons)||typeof isCurrent!=='function')return false;
      const slot={review,output,announcement,buttons:buttons.slice(),current:isCurrent,deadline:deadline(review),action_id:review.action_id,digest:review.digest,retired:false,announced:false};
      active=slot;announcement.textContent='';update(slot);return active===slot&&!slot.retired;
    }
    function allowed(review){
      const slot=active;if(!slot||slot.review!==review||!current(slot)||slot.retired)return false;
      const time=now(),unavailable=slot.deadline===null||!Number.isFinite(time)||review.action_id!==slot.action_id||review.digest!==slot.digest||deadline(review)!==slot.deadline;
      if(unavailable||expired(review,time)){expireSlot(slot,unavailable);return false;}
      return true;
    }
    function sync(){if(active)update(active);}
    return Object.freeze({attach,clear,allowed,sync});
  }
  window.VanceActionReviewDeadline=Object.freeze({deadline,expired,create});
})();
