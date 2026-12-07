const roles = ['thumb', 'index'];
const finite = Number.isFinite;
const boardId = x => typeof x === 'string' && /^[0-9a-f]{16}$/i.test(x) && !/^(0{16}|f{16})$/i.test(x);

export function validateCalibration(c) {
  if (!c || ![c.target?.x,c.target?.y,c.target?.radius].every(finite) || c.target.radius <= 0 ||
      !finite(c.gain) || c.gain <= 0 || c.gain > 1 || typeof c.mountCheck !== 'string' || !c.mountCheck.trim())
    throw Error('Supply calibrated planar target, gain and a recorded mounted-axis check');
  const ids = new Set();
  for (const role of roles) {
    const part = c[role];
    if (!boardId(part?.chipId) || ids.has(part.chipId.toLowerCase()))
      throw Error('Supply two distinct verified factory chip IDs');
    ids.add(part.chipId.toLowerCase());
    for (const name of ['turn','opening']) {
      const axis = part[name];
      if (![0,1,2].includes(axis?.axis) || ![1,-1].includes(axis?.sign))
        throw Error('Supply the physically checked axis and sign for '+role+' '+name);
    }
  }
}

export function decodeRadio(rows, c, origin, lagMs) {
  validateCalibration(c);
  if (!finite(lagMs) || lagMs < 0 || lagMs > 1000) throw Error('Specify assumed pre-bridge radio delay in ms, between 0 and 1000');
  const header=rows[0], end=rows.at(-1);
  if (header?.kind !== 'header' || header.mode !== 'a5-radio' || header.schema !== 1 ||
      header.clock !== 'time.monotonic_ns' || end?.kind !== 'end')
    throw Error('Expected a complete same-host A5 JSONL capture');
  const counters={snapshots:0,thumb:{},index:{}}, entries=[], prev={}, keys={};
  const bump=(role,k)=>counters[role][k]=(counters[role][k]??0)+1;
  let bridge=null, prevNs=-Infinity;
  for(const [line,r] of rows.entries()) {
    if (!Number.isSafeInteger(r.host_monotonic_ns) || r.host_monotonic_ns < prevNs)
      throw Error('Invalid radio capture timestamp/order');
    prevNs=r.host_monotonic_ns;
    if (line===0 || line===rows.length-1) continue;
    if (r.kind!=='snapshot' || typeof r.bridgeId!=='string' || !r.bridgeId) throw Error('Invalid radio snapshot');
    const at=(r.host_monotonic_ns-origin)/1e6;
    counters.snapshots++;
    if(bridge!==null && bridge!==r.bridgeId){
      entries.push({type:'boundary',reason:'radio_bridge_restart',at});
      for(const role of roles){delete prev[role];delete keys[role];}
    }
    bridge=r.bridgeId;
    for (const role of roles) {
      const p=r.roles?.[role], cfg=c[role];
      if (!p || p.identityVerified!==true || !boardId(p.chipId) || p.chipId.toLowerCase()!==cfg.chipId.toLowerCase()) {
        if(keys[role]!==undefined){
          entries.push({type:'boundary',reason:role+'_identity_lost',at});delete keys[role];
        }
        delete prev[role]; bump(role,'missingOrUnverified'); continue;
      }
      if (!Number.isSafeInteger(p.session) || p.session<0 || !Number.isSafeInteger(p.integrationEpoch) || p.integrationEpoch<0){
        if(keys[role]!==undefined)entries.push({type:'boundary',reason:role+'_epoch_unknown',at});
        delete keys[role];delete prev[role];bump(role,'unknownEpoch');continue;
      }
      const epoch=[bridge,p.chipId.toLowerCase(),p.session,p.integrationEpoch].join('/');
      if (keys[role]!==undefined && keys[role]!==epoch) {
        entries.push({type:'boundary',reason:role+'_new_epoch',at});delete prev[role];
      }
      keys[role]=epoch;
      if (p.state!=='fresh' || p.biasReady!==true || !Number.isInteger(p.sequence) || p.sequence<0 || p.sequence>65535 ||
          !Array.isArray(p.integratedDeg) || p.integratedDeg.length!==3 || !p.integratedDeg.every(finite) ||
          !finite(p.ageMs) || p.ageMs<0 || !finite(r.localSseDelayMs) || r.localSseDelayMs<0 ||
          p.ageMs+r.localSseDelayMs+lagMs>45) {
        delete prev[role];bump(role,'staleOrUnusable');continue;
      }
      const t=at-p.ageMs-r.localSseDelayMs-lagMs, old=prev[role];
      if(old) {
        const step=(p.sequence-old.seq+65536)%65536;
        if(step===0){bump(role,'duplicate');continue;}
        if(step>=32768 || t<=old.t){bump(role,'reordered');continue;}
        if(step===1 && t-old.t>=5 && t-old.t<=40){
          const rate=axis=>1000*axis.sign*(p.integratedDeg[axis.axis]-old.angles[axis.axis])/(t-old.t);
          const dps=rate(cfg.turn), opening=rate(cfg.opening);
          if (Math.abs(dps)<980 && Math.abs(opening)<980) {
            entries.push({type:'imu',kind:'imu',role,epoch,period:t-old.t,dps,rate:opening,at,t});
            bump(role,'accepted');
          } else bump(role,'clipped');
        } else bump(role,'gap');
      } else bump(role,'seed');
      prev[role]={t,seq:p.sequence,angles:p.integratedDeg};
    }
  }
  if(counters.snapshots===0) throw Error('Radio capture has no snapshots');
  return {entries,counters,start:(header.host_monotonic_ns-origin)/1e6,end:(end.host_monotonic_ns-origin)/1e6,endReason:end.reason};
}
