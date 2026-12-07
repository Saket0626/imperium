/** One confirmed pinch and one calibrated turn axis. Capture times and delivery times in ms. */
import { TurnFusion } from '../turn/turn-fusion.mjs';

const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const wrap = (x) => ((x + 180) % 360 + 360) % 360 - 180;
const NOMINAL_PERIOD = 1000 / 52;

export class PrecisionTurn extends TurnFusion {
  constructor({ adapt = true, acceleration = true, steady = true, horizonMs = 250 } = {}) {
    super({roles: ['thumb', 'index'], horizonMs});
    this.adapt = adapt;
    this.acceleration = acceleration;
    this.steady = steady;
  }

  reset() {
    super.reset();
    this.scale = 1;
    this.matches = [];
    this.poses = [];
  }

  intervalRate(samples, time) {
    // The A5 bridge adapter differentiates cumulative angles. In this benchmark the
    // firmware sample is an interval average. Its effective time is near the midpoint.
    const reportTime = time + NOMINAL_PERIOD / 2;
    let i = samples.length - 1;
    while (i >= 0 && samples[i].t > reportTime) i--;
    if (i < 0 || samples[i].rate === null) return null;
    const left = samples[i];
    const right = samples[i+1];
    const elapsed = reportTime - left.t;
    if (right && right.epoch === left.epoch && right.rate !== null && right.t - left.t <= 65) {
      return left.rate + (right.rate - left.rate) * elapsed / (right.t - left.t);
    }
    if (elapsed > 64) return null;
    const prev = samples[i-1];
    if (!this.acceleration || !prev || prev.rate === null || prev.epoch !== left.epoch) return left.rate;
    const dt = left.t - prev.t;
    if (dt < 5 || dt > 50) return left.rate;
    const a = clamp((left.rate - prev.rate) / dt, -2.6, 2.6);
    return left.rate + a * Math.min(elapsed, 33);
  }

  travel(start, end, fallback) {
    if (end <= start) return {degrees: 0, validShare: 0};
    // Midpoint integration at <= 9 ms; packets already delivered at query time only.
    const steps = Math.ceil((end - start) / 9);
    const dt = (end - start)/steps;
    let degrees = 0, valid = 0;
    for (let j = 0; j < steps; j++) {
      const t = start + (j + 0.5) * dt;
      let sum = 0, count = 0;
      for (const rates of this.rates.values()) {
        const rate = this.intervalRate(rates, t);
        if (rate !== null) {sum += rate; count++;}
      }
      if (count) valid++;
      degrees += (count ? sum / count : fallback * Math.exp(-Math.max(0,t-start-40)/65)) * dt / 1000;
    }
    return {degrees, validShare: valid/steps};
  }

  optical({t, angleDeg}, arrival) {
    if (!Number.isFinite(t) || !Number.isFinite(angleDeg) || !Number.isFinite(arrival) ||
        t > arrival + .001 || arrival < this.last || arrival - t > 120 || (this.fix && t <= this.fix.t)) return false;
    const prev = this.camera.at(-1);
    const angle = prev ? prev.angle + wrap(angleDeg - prev.angle) : angleDeg;
    const fresh = prev && t - prev.t <= 110;
    if (fresh) {
      const step = this.travel(prev.t, t, 0);
      if (step.validShare > .9) this.matches.push({t, delta: step.degrees, observed: angle-prev.angle});
    } else {
      this.scale = 1;
      this.matches.length = 0;
      this.poses.length = 0;
    }
    this.poses.push({t,angle});
    while (this.poses.length && this.poses[0].t < t-160) this.poses.shift();
    while (this.matches.length && this.matches[0].t < t - 225) this.matches.shift();
    if (this.adapt && this.matches.length >= 2) {
      // Learn coupling from recent optical changes, with a prior for a rigid contact.
      // Use cumulative displacements to reduce differentiation of noisy optical angles.
      let x = 0, y = 0, sumXX = 20, sumXY = 20;
      for (let j = this.matches.length - 1; j >= 0; j--) {
        if (j < this.matches.length-1 && this.matches[j+1].t-this.matches[j].t > 70) break;
        x += this.matches[j].delta;
        y += this.matches[j].observed;
        sumXX += x*x;
        sumXY += x*y;
      }
      this.scale = clamp(sumXY / sumXX, 0, 1.15);
    }
    if (this.steady && this.poses.length >= 4 && t-this.poses[0].t >= 95) {
      // A stable reference over several views is evidence against interpreting
      // fingers rubbing together as object motion. A motion starting blind remains ambiguous.
      const meanT = this.poses.reduce((s,p)=>s+p.t,0)/this.poses.length;
      const meanA = this.poses.reduce((s,p)=>s+p.angle,0)/this.poses.length;
      const velocity = 1000*this.poses.reduce((s,p)=>s+(p.t-meanT)*(p.angle-meanA),0) /
        this.poses.reduce((s,p)=>s+(p.t-meanT)**2,0);
      const dispersion = Math.sqrt(this.poses.reduce((s,p)=>s+(p.angle-meanA)**2,0)/this.poses.length);
      const moving = Math.max(clamp((Math.abs(velocity)-6)/13,0,1),clamp((dispersion-.8)/1.0,0,1));
      this.scale *= moving;
    }
    const blind = !this.fix || t - this.fix.t > this.horizon;
    const prediction = blind ? angle : this.at(t).angleDeg;
    this.fix = {t, angle: prediction + .57 * wrap(angle - prediction)};
    this.frozen = null;
    if (blind) this.camera.length = 0;
    this.camera.push({t, angle});
    while(this.camera.length > 2 && t-this.camera[0].t > 75) this.camera.shift();
    this.last = arrival;
    return true;
  }

  at(now) {
    if (!this.fix || !Number.isFinite(now) || now < this.fix.t) {
      return {angleDeg: null, ageMs: null, status: 'uninitialized'};
    }
    const ageMs = now-this.fix.t;
    if (ageMs >= this.horizon && this.frozen !== null) return {angleDeg:this.frozen, ageMs,status:'expired'};
    const step = this.travel(this.fix.t, Math.min(now,this.fix.t+this.horizon), this.velocity());
    return {angleDeg: this.fix.angle + this.scale*step.degrees, ageMs,
      status: ageMs >= this.horizon ? 'expired' : step.validShare >= .8 ? 'inertial' : 'mixed'};
  }
}
