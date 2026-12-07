import { PrecisionClutch } from '../pad-precision/precision-clutch.mjs';

// Optional relative input for short, user-selected dial strokes on a calibrated axis.
// Gyros report mean degrees/second over the previous source-time interval.
// The camera and contact selector establish ownership; this class never chooses a target.
const roles = ['thumb', 'index'];
const strokeLimitMs = 300;
const holdRateMs = 25;
const maxTransportMs = 45;

export class RelativeDial {
  constructor({gain = 1, calibration} = {}) {
    if (!(gain > 0 && gain <= 1)) throw Error('Gain must be in (0, 1].');
    this.gain = gain;
    this.clutch = new PrecisionClutch(32, calibration);
    this.events = [];
    this.rates = {thumb: [], index: []};
    this.last = -Infinity;
    this.index = 0;
    this.output = 0;
    this.held = false;
    this.paused = false;
  }

  record(e) {
    if (!roles.includes(e.role) || !Number.isFinite(e.dps) || Math.abs(e.dps) >= 980 ||
        !(e.period >= 5 && e.period <= 40) || e.epoch == null || e.at-e.t > maxTransportMs) return;
    const list = this.rates[e.role];
    const prev = list.at(-1);
    if (prev && prev.epoch !== e.epoch) {
      list.length = 0;
      if (this.held) this.paused = true;
    } else if (prev && e.t <= prev.t) return;
    list.push({t:e.t, from:e.t-e.period, dps:e.dps, epoch:e.epoch});
    while (list.length && list[0].t < e.t-strokeLimitMs-100) list.shift();
  }

  rateAt(role,t) {
    const list = this.rates[role];
    for (let i=list.length-1; i>=0; i--) {
      const sample = list[i];
      if (sample.from>t) continue;
      if (t<=sample.t || t-sample.t<=holdRateMs) return sample.dps;
      break;
    }
    return null;
  }

  delta(from,to) {
    if (to<=from) return {degrees:0, valid:true, through:from};
    // Packet interval boundaries make the integration exact for the held-rate model.
    const cuts = new Set([from,to]);
    for (const role of roles) {
      for (const p of this.rates[role]) {
        for (const t of [p.from,p.t,p.t+holdRateMs]) if (t>from && t<to) cuts.add(t);
      }
    }
    const knots = [...cuts].sort((a,b)=>a-b);
    let degrees = 0;
    for (let i=1; i<knots.length; i++) {
      const t=(knots[i]+knots[i-1])/2;
      const a=this.rateAt('thumb',t), b=this.rateAt('index',t);
      if (a===null && b===null) return {degrees,valid:false,through:knots[i-1]};
      const rate=a===null?b:b===null?a:(a+b)/2;
      degrees+=rate*(knots[i]-knots[i-1])/1000;
    }
    return {degrees,valid:true,through:to};
  }

  advance(now) {
    if (!this.held || this.paused) return;
    const end=Math.min(now, this.endEdge??now, this.start+strokeLimitMs);
    const step = this.delta(this.start,end);
    this.output=this.base+this.gain*step.degrees;
    this.recent=step.valid;
    // Two ordinary radio phases can briefly leave the very latest display tick
    // unsupported. Hold the known prefix while waiting for the next delivered interval.
    if ((!step.valid && end-step.through>65) || now-this.start>=strokeLimitMs) this.paused=true;
  }

  drain(now) {
    while(this.index<this.clutch.events.length) {
      const event=this.clutch.events[this.index++];
      if(event.type==='grab') {
        this.held=true;
        this.paused=false;
        this.start=this.clutch.runStart;
        this.base=this.output;
        this.endEdge=null;
        this.advance(now);
      } else if(event.type==='release' || event.type==='loss') {
        // The last confirmed incoming evidence determines the held output. A lost
        // stream gives no evidence of new motion up to the inactivity timeout.
        if(event.type==='release') this.advance(now);
        this.held=false;
        this.paused=false;
      }
      this.events.push(event);
    }
  }

  input(e) {
    if(!Number.isFinite(e.t)||!Number.isFinite(e.at)||e.at<this.last||e.t>e.at) return;
    this.last=e.at;
    if(e.kind==='imu') this.record(e);
    this.clutch.input(e);
    if(this.held && e.kind==='contact' && this.clutch.lastPad===e.t) {
      this.endEdge=this.clutch.run===false?this.clutch.runStart:null;
    }
    this.drain(e.at);
  }

  tick(now) {
    if (!Number.isFinite(now)||now<this.last) throw Error('The render clock must be monotonic.');
    this.last=now;
    this.clutch.tick(now);
    this.drain(now);
    this.advance(now);
    return {angle:this.output,held:this.held,responding:this.held&&!this.paused&&this.recent};
  }
}
