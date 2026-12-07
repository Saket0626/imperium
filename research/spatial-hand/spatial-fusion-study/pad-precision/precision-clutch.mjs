// Fixed desk target and projected marker geometry. Measurements must be calibrated for another setup.
export const deskCalibration = {
  x: 319.5, y: 179.5, radius: 46.8, tagSize: 24, padOffset: 18,
  pairedUncertainty: 8, singleUncertainty: 19, freshMs: 60
};

export class PrecisionClutch {
  constructor(holdMs = 32, calibration = deskCalibration, {guardRelease = true} = {}) {
    this.holdMs = holdMs;
    this.c = calibration;
    this.guardRelease = guardRelease;
    this.gyro = {};
    this.events = [];
    this.observations = [];
    this.lastVision = -Infinity;
    this.lastPad = -Infinity;
    this.padAt = -Infinity;
    this.lastInput = -Infinity;
    this.run = null;
    this.count = 0;
    this.armed = false;
    this.held = false;
    this.attempted = false;
    this.openFrames = 0;
    this.previewed = false;
  }
  emit(type, at) {
    this.events.push({type, at});
  }
  // Call even when the sender falls silent. Faults end ownership and require a new open contact.
  tick(now) {
    if (now - this.padAt > 48 && this.run !== null) {
      if (this.held) this.emit('loss', now);
      this.held = false;
      this.run = null;
      this.armed = false;
      this.attempted = false;
      this.previewed = false;
      this.count = 0;
    }
  }
  observe(e) {
    if (e.t <= this.lastVision || e.at - e.t > this.c.freshMs) return;
    this.lastVision = e.t;
    const a = e.points?.thumb, b = e.points?.index, c = this.c;
    const valid = p => p && [p.x, p.y, p.size].every(Number.isFinite) && p.size > 0;
    const both = valid(a) && valid(b);
    if (this.held && both && Math.hypot(a.x-b.x, a.y-b.y) > 2.9*(a.size+b.size)/2) {
      if (++this.openFrames >= 2) {
        this.emit('loss', e.at); // optical contradiction while pads remain asserted
        this.held = false;
        this.armed = false;
        this.attempted = true;
      }
    } else this.openFrames = 0;
    let inside = false;
    let geometry;
    if (both) {
      geometry = {x:(a.x+b.x)/2, y:(a.y+b.y)/2, spread:c.pairedUncertainty};
    } else if (valid(a) || valid(b)) {
      const p = valid(a) ? a : b;
      const scale = p.size / c.tagSize;
      geometry = {x:p.x + (valid(a) ? 1 : -1)*c.padOffset*scale, y:p.y, spread:c.singleUncertainty*scale};
    }
    if (geometry) inside = Math.hypot(geometry.x-c.x, geometry.y-c.y) + geometry.spread < c.radius;
    // All-missing observations break continuity immediately. A single center is usable only
    // if its full calibrated error disk fits the target. Require two consecutive eligible frames.
    const previous = this.observations.at(-1);
    this.observations = [previous,{t:e.t,inside}].filter(Boolean);
  }
  aimed(now) {
    const [a,b] = this.observations;
    return a?.inside && b?.inside && b.t-a.t <= 55 && now-b.t <= this.c.freshMs;
  }
  isOpening(now) {
    const {thumb,index} = this.gyro;
    // Projected signed rates in the calibrated common pinch plane. Subtraction
    // rejects a rigid common-rate wrist turn at simultaneous sample times.
    return thumb && index && now-thumb.t<=42 && now-index.t<=42 &&
      Math.abs(thumb.t-index.t)<=21 && index.rate-thumb.rate>45;
  }
  input(e) {
    if (![e.t,e.at].every(Number.isFinite) || e.at < this.lastInput || e.t > e.at) return;
    this.tick(e.at);
    this.lastInput = e.at;
    if(e.kind==='imu'){
      if((e.role==='thumb'||e.role==='index') && Number.isFinite(e.rate) &&
         Math.abs(e.rate)<980 && e.at-e.t<=40 && e.t>(this.gyro[e.role]?.t??-Infinity)) {
        this.gyro[e.role]={t:e.t,rate:e.rate};
      }
      return;
    }
    if (e.kind === 'vision') {
      this.observe(e);
      return;
    }
    if (e.kind !== 'contact' || typeof e.pressed !== 'boolean' || e.t <= this.lastPad || e.at-e.t > 32) return;
    if (e.t-this.lastPad > 24) {
      // Never count a missing interval as continuously sampled contact.
      this.run = null;
      this.count = 0;
    }
    this.lastPad = e.t;
    this.padAt = e.at;
    if (e.pressed !== this.run) {
      this.run = e.pressed;
      this.runStart = e.t;
      this.count = 0;
    }
    this.count++;
    if (!e.pressed) {
      if (this.count < 2) return;
      if (this.held && this.guardRelease && !this.isOpening(e.at) && e.t-this.runStart+1e-6<24) return;
      if (this.held) this.emit('release', e.at);
      this.held = false;
      this.armed = true;
      this.previewed = false;
      this.attempted = false;
      this.openFrames = 0;
      return;
    }
    if (!this.armed || this.attempted) return;
    if (this.count >= 2 && !this.previewed && this.aimed(e.at)) {
      this.emit('preview', e.at);
      this.previewed = true;
    }
    if (this.count < 2 || e.t-this.runStart < this.holdMs) return;
    this.attempted = true; // if aiming failed, wait for a new pinch to select anything
    this.armed = false;
    if (!this.aimed(e.at)) return;
    this.held = true;
    this.openFrames = 0;
    this.emit('grab', e.at);
  }
}
