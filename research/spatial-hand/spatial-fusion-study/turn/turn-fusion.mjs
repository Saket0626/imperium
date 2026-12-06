/** Causal, optically referenced angle for an already engaged single-axis manipulation.
 * One instance per grab. Times in ms on a shared monotonic clock. Angles/degrees, gyro/deg/s. */
const wrap = (v) => ((((v + 180) % 360) + 360) % 360) - 180;
const clamp = (n, min, max) => Math.max(min, Math.min(max, n));
const median = (values) => {
  const v = values.slice().sort((a, b) => a - b);
  return (v[Math.floor((v.length - 1) / 2)] + v[Math.floor(v.length / 2)]) / 2;
};
function finiteTime(t, arrival, last) {
  return (
    Number.isFinite(t) &&
    Number.isFinite(arrival) &&
    t <= arrival + 0.001 &&
    arrival >= last
  );
}
export class TurnFusion {
  constructor({
    roles = ["thumb", "index"],
    mode = "fusion",
    horizonMs = 250,
    rolePolicy = "grip",
    cameraGain = 0.78,
  } = {}) {
    if (
      !["fusion", "hold", "opticalCV", "opticalDamped"].includes(mode) ||
      !Number.isFinite(horizonMs) ||
      horizonMs <= 0 ||
      horizonMs > 1000 ||
      !(cameraGain > 0 && cameraGain <= 1)
    )
      throw Error("Invalid estimator configuration");
    this.roles = new Set(roles);
    this.mode = mode;
    this.horizon = horizonMs;
    this.policy = rolePolicy;
    this.gain = cameraGain;
    this.reset();
  }
  reset() {
    this.fix = null;
    this.camera = [];
    this.rates = new Map([...this.roles].map((role) => [role, []]));
    this.last = -Infinity;
    this.identities = new Map();
    this.bridge = null;
    this.frozen = null;
  }
  invalidate(role, t) {
    const rates = this.rates.get(role),
      prev = rates.at(-1);
    if (prev && prev.rate !== null)
      rates.push({ t: Math.max(t, prev.t), rate: null, epoch: null });
  }
  imu({ role, t, dps, epoch }, arrival) {
    const rates = this.rates.get(role);
    if (
      !rates ||
      !finiteTime(t, arrival, this.last) ||
      !Number.isFinite(dps) ||
      Math.abs(dps) >= 980 ||
      epoch == null ||
      arrival - t > 85
    )
      return false;
    const prev = rates.at(-1);
    if (prev && t <= prev.t) return false;
    if (this.fix && t > this.fix.t + this.horizon && this.frozen === null)
      this.frozen = this.at(this.fix.t + this.horizon).angleDeg;
    rates.push({ t, rate: dps, epoch });
    while (rates.length > 1 && rates[1].t < t - this.horizon - 125)
      rates.shift();
    this.last = arrival;
    return true;
  }
  fromA5(
    role,
    b,
    bridgeId,
    arrival,
    { axis = 2, sign = 1, transportMs = 0 } = {},
  ) {
    if (
      !this.roles.has(role) ||
      typeof bridgeId !== "string" ||
      !bridgeId.length ||
      ![0, 1, 2].includes(axis) ||
      ![1, -1].includes(sign) ||
      !Number.isFinite(transportMs) ||
      transportMs < 0 ||
      !Number.isFinite(arrival) ||
      arrival < this.last
    )
      return false;
    if (this.bridge !== null && this.bridge !== bridgeId) {
      for (const r of this.roles) this.invalidate(r, arrival);
      this.identities.clear();
    }
    this.bridge = bridgeId;
    if (
      !b ||
      b.state !== "fresh" ||
      !b.identityVerified ||
      !b.biasReady ||
      !b.chipId ||
      !Number.isInteger(b.sequence) ||
      b.integrationEpoch == null ||
      !Number.isFinite(b.ageMs) ||
      b.ageMs < 0 ||
      b.ageMs + transportMs > 85 ||
      !Number.isFinite(b.integratedDeg?.[axis])
    ) {
      this.invalidate(role, arrival);
      this.identities.delete(role);
      return false;
    }
    const t = arrival - b.ageMs - transportMs,
      epoch = [bridgeId, b.chipId, b.integrationEpoch, axis, sign].join("/");
    const prev = this.identities.get(role),
      angle = b.integratedDeg[axis] * sign;
    if (prev?.epoch === epoch && prev.seq === b.sequence) return false;
    if (
      prev?.epoch === epoch &&
      (t <= prev.t || ((b.sequence - prev.seq) & 65535) > 32767)
    )
      return false;
    this.identities.set(role, { t, angle, epoch, seq: b.sequence });
    if (!prev || prev.epoch !== epoch || t - prev.t > 60) {
      this.invalidate(role, t);
      return false;
    }
    if (t - prev.t < 3) return false;
    const ok = this.imu(
      { role, t, dps: (1000 * (angle - prev.angle)) / (t - prev.t), epoch },
      arrival,
    );
    if (!ok) this.invalidate(role, t);
    return ok;
  }
  velocity() {
    const a = this.camera;
    if (a.length < 2) return 0;
    const dt = a.at(-1).t - a[0].t;
    if (dt <= 0 || dt > 150) return 0;
    const t0 = a.reduce((s, x) => s + x.t, 0) / a.length;
    const d0 = a.reduce((s, x) => s + x.angle, 0) / a.length;
    return clamp(
      (1000 * a.reduce((s, x) => s + (x.t - t0) * (x.angle - d0), 0)) /
        a.reduce((s, x) => s + (x.t - t0) ** 2, 0),
      -650,
      650,
    );
  }
  optical({ t, angleDeg }, arrival) {
    if (
      !finiteTime(t, arrival, this.last) ||
      !Number.isFinite(angleDeg) ||
      arrival - t > 120 ||
      (this.fix && t <= this.fix.t)
    )
      return false;
    const prev = this.camera.at(-1);
    const angle = prev ? prev.angle + wrap(angleDeg - prev.angle) : angleDeg;
    const blind = this.fix ? t - this.fix.t > this.horizon : false;
    const predicted = this.fix && !blind ? this.at(t).angleDeg : angle;
    this.fix = { t, angle: predicted + this.gain * wrap(angle - predicted) };
    this.frozen = null;
    if (blind) this.camera.length = 0;
    this.camera.push({ t, angle });
    // Comparable velocity-smoothing duration at 30, 60 and 120 Hz.
    while (this.camera.length > 2 && t - this.camera[0].t > 75)
      this.camera.shift();
    this.last = arrival;
    return true;
  }
  rateAt(t) {
    const values = [];
    const primary = [];
    for (const [role, rates] of this.rates) {
      let i = rates.length - 1;
      while (i >= 0 && rates[i].t > t) i--;
      const recent = rates[i];
      if (!recent || recent.rate === null || t - recent.t >= 45) continue;
      values.push(recent.rate);
      if (role === "thumb" || role === "index") primary.push(recent.rate);
    }
    // A thumb/index pinch defines the task. Extra digits substitute briefly only
    // if both participating sensors are unavailable. 'median' is an explicit comparator.
    const used = this.policy === "grip" && primary.length ? primary : values;
    return used.length ? median(used) : null;
  }
  at(now) {
    if (!this.fix || !Number.isFinite(now) || now < this.fix.t)
      return { angleDeg: null, status: "uninitialized", ageMs: null };
    const { t, angle } = this.fix,
      ageMs = now - t;
    if (this.mode === "hold")
      return {
        angleDeg: angle,
        status: ageMs >= this.horizon ? "expired" : "optical hold",
        ageMs,
      };
    if (ageMs >= this.horizon && this.frozen !== null)
      return { angleDeg: this.frozen, status: "expired", ageMs };
    const end = Math.min(now, t + this.horizon),
      v = this.velocity();
    let estimate = angle,
      state = "optical prediction";
    if (this.mode === "opticalCV") estimate += (v * (end - t)) / 1000;
    else if (this.mode === "opticalDamped")
      estimate += v * 0.08 * (1 - Math.exp(-(end - t) / 80));
    else {
      // Integrate piecewise at actual packet times, including the end of a sample's validity.
      const knots = new Set([t, end]);
      for (const rates of this.rates.values())
        for (const s of rates)
          for (const time of [s.t, s.t + 45])
            if (time > t && time < end) knots.add(time);
      const times = [...knots].sort((a, b) => a - b);
      for (let i = 1; i < times.length; i++) {
        const w = this.rateAt((times[i - 1] + times[i]) / 2);
        state = w === null ? "optical prediction" : "inertial";
        estimate += ((w ?? v) * (times[i] - times[i - 1])) / 1000;
      }
    }
    return {
      angleDeg: estimate,
      status: ageMs >= this.horizon ? "expired" : state,
      ageMs,
    };
  }
}
