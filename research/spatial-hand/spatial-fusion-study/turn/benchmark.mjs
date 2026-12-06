/** Paired causal replay. All sensor errors, timing, slips and poses are modeled. */
import { writeFileSync } from "node:fs";
import { TurnFusion } from "./turn-fusion.mjs";
const digits = ["thumb", "index", "middle", "ring", "little"],
  roles = [...digits, "palm"];
const ms = 1000,
  horizon = 250,
  duration = 2300,
  trials = 6;
const outageFor = (seed) => [590, 760, 830, 930, 1040, 1160][seed - 1];
const configs = [
  ["hold30", "hold", [], 30],
  ["opt30", "opticalCV", [], 30],
  ["damped30", "opticalDamped", [], 30],
  ["opt60", "opticalCV", [], 60],
  ["opt120", "opticalCV", [], 120],
  ["index", "fusion", ["index"], 30],
  ["pair", "fusion", digits.slice(0, 2), 30],
  ["five", "fusion", digits, 30],
  ["fiveMedian", "fusion", digits, 30, "median"],
  ["palm", "fusion", ["palm"], 30],
  ["pair60", "fusion", digits.slice(0, 2), 60],
];
function generator(seed) {
  let a = seed | 0;
  const r = () => {
    a = (Math.imul(1664525, a) + 1013904223) | 0;
    return (a >>> 0) / 4294967296;
  };
  return {
    u: r,
    n: () => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r()),
  };
}
function bag() {
  return {
    error: [],
    hidden: [],
    early: [],
    visible: [],
    returnStep: [],
    samples: 0,
    bounded: 0,
    hiddenSamples: 0,
    hiddenBounded: 0,
    fail: 0,
  };
}
function summarize(b) {
  const quant = (v, q) => {
    if (!v.length) return null;
    const a = v.sort((x, y) => x - y);
    return +a[Math.floor(q * (a.length - 1))].toFixed(3);
  };
  return {
    samples: b.samples,
    p95Deg: quant(b.error, 0.95),
    hiddenP95Deg: quant(b.hidden, 0.95),
    earlyHiddenP95Deg: quant(b.early, 0.95),
    visibleP95Deg: quant(b.visible, 0.95),
    reacquisitionJumpP95Deg: quant(b.returnStep, 0.95),
    maxDeg: quant(b.error, 1),
    coveragePct: +((100 * b.bounded) / b.samples).toFixed(1),
    hiddenCoveragePct: b.hiddenSamples
      ? +((100 * b.hiddenBounded) / b.hiddenSamples).toFixed(1)
      : null,
    over10degPct: +((100 * b.fail) / b.samples).toFixed(2),
  };
}
// Smooth low/high speeds, reversals and sharp stop; idle slip deliberately breaks rigid-body assumption.
function trajectory(motion, seed) {
  const phase = 0.065 * seed,
    amp = 1 + 0.025 * (seed - 2),
    direction = seed % 2 ? 1 : -1;
  const turn = (s) =>
    direction *
    amp *
    (46 * Math.sin(4.8 * s + phase) + 11 * Math.sin(9.7 * s + 1.2 * phase));
  const stopTime = 0.84 + 0.025 * (seed % 3);
  const truth = (t) => {
    const s = t / ms;
    return motion === "idleSlip"
      ? 4 * Math.sin(2.5 * Math.min(s, 0.68))
      : turn(motion === "hardStop" ? Math.min(s, stopTime) : s);
  };
  const speed = (t) => (ms * (truth(t) - truth(t - 0.5))) / 0.5;
  function anatomical(role, t) {
    const i = roles.indexOf(role),
      s = t / ms;
    const flick =
      Math.sin((14 + i) * s + 1.23 * i + phase) * Math.sin(3 * s + phase);
    const sign = direction;
    if (motion === "idleSlip") {
      const factor = [0.8, 1, 0.5, 0.85, -0.65, 0.1][i],
        inSlip = s > 0.7 && s < 1.38;
      return (
        speed(t) +
        (inSlip ? factor * 112 * Math.sin(11 * (s - 0.7)) * sign : 0) +
        flick * 5
      );
    }
    if (motion === "fingerPivot") {
      const fc = [0.92, 1.05, 0.32, -0.08, 0.14, 0.12][i];
      return fc * speed(t) + flick * [29, 33, 57, 74, 89, 12][i];
    }
    return (
      speed(t) * [0.98, 1.02, 0.96, 1.06, 1.01, 1.0][i] +
      flick * [8, 12, 17, 26, 31, 4][i]
    );
  }
  return { truth, anatomical };
}
function cameraStream(seed, truth, dark, profile, fps) {
  const rng = generator(11101 + seed),
    events = [],
    outageStart = outageFor(seed);
  let firstReturn = true;
  for (let t = 0; t < duration; t += ms / fps) {
    const u = rng.u(),
      noise = (profile === "clean" ? 0.6 : 1.2) * rng.n(),
      jitter = rng.u(),
      tCam = Math.floor(t * 1000) / 1000;
    if (
      (dark && tCam >= outageStart && tCam < outageStart + dark) ||
      u < (profile === "clean" ? 0.015 : 0.08)
    )
      continue;
    const lag = profile === "clean" ? 19 + 8 * jitter : 32 + 22 * jitter; // pipeline delay stays comparable across frame rates
    const after = dark > 0 && tCam >= outageStart + dark && firstReturn;
    if (after) firstReturn = false;
    events.push({
      k: "opt",
      t: tCam,
      angleDeg: truth(tCam) + noise,
      a: tCam + lag,
      after,
    });
  }
  return events;
}
function imuStream(seed, anatomical, profile) {
  const all = [];
  for (const [i, role] of roles.entries()) {
    const rng = generator(53891 + seed * 43 + i * 11197),
      bias = (profile === "clean" ? 1.4 : 4) * rng.n(),
      mount = 1 + (profile === "clean" ? 0.018 : 0.05) * rng.n(),
      clockOffset = (profile === "clean" ? 1.5 : 4) * (2 * rng.u() - 1);
    for (let t = i * 2.04; t < duration; t += ms / 52) {
      const drop = rng.u(),
        noise = (profile === "clean" ? 2 : 6) * rng.n(),
        radio = rng.u();
      const burst =
        profile === "rough" &&
        ((role === "index" && t >= 740 && t <= 900) ||
          (role === "thumb" && t >= 810 && t <= 910));
      if (burst || drop < (profile === "clean" ? 0.015 : 0.12)) continue;
      // Model packet as a calibrated rate over the preceding sample interval.
      const w = (anatomical(role, t) + anatomical(role, t - ms / 52)) / 2;
      all.push({
        k: "imu",
        role,
        t: t + clockOffset,
        dps: w * mount + bias + noise,
        epoch: "a",
        a: t + (profile === "clean" ? 8 + 7 * radio : 11 + 21 * radio),
      });
    }
  }
  return all;
}
const pool = new Map(),
  runs = [];
function add(group, o) {
  if (!pool.has(group)) pool.set(group, bag());
  const b = pool.get(group);
  b.error.push(...o.error);
  b.hidden.push(...o.hidden);
  b.early.push(...o.early);
  b.visible.push(...o.visible);
  b.returnStep.push(...o.returnStep);
  for (const field of [
    "samples",
    "bounded",
    "hiddenSamples",
    "hiddenBounded",
    "fail",
  ])
    b[field] += o[field];
}
for (const motion of ["rigid", "hardStop", "fingerPivot", "idleSlip"])
  for (const profile of ["clean", "rough"])
    for (let seed = 1; seed <= trials; seed++) {
      const { truth, anatomical } = trajectory(motion, seed),
        imus = imuStream(seed, anatomical, profile),
        outageStart = outageFor(seed);
      for (const dark of [0, 100, 250, 500, 1000]) {
        const streams = new Map(
          [30, 60, 120].map((f) => [
            f,
            cameraStream(seed, truth, dark, profile, f),
          ]),
        );
        for (const [
          name,
          mode,
          selected,
          fps,
          rolePolicy = "grip",
        ] of configs) {
          const f = new TurnFusion({
            roles: selected,
            mode,
            horizonMs: horizon,
            rolePolicy,
            cameraGain: mode === "hold" ? 1 : 0.78,
          });
          const events = [
            ...streams.get(fps),
            ...imus.filter((x) => selected.includes(x.role)),
          ].sort((a, b) => a.a - b.a);
          const b = bag();
          let ei = 0;
          const returnEvent = streams.get(fps).find((x) => x.after);
          const hiddenEnd = returnEvent?.a ?? 0;
          for (let now = 0; now < duration; now += 1000 / 144) {
            while (ei < events.length && events[ei].a <= now) {
              const e = events[ei++];
              if (e.k === "imu") {
                f.imu(e, e.a);
                continue;
              }
              const previous = e.after ? f.at(e.a).angleDeg : null;
              const accepted = f.optical(e, e.a);
              if (e.after && accepted && previous !== null)
                b.returnStep.push(Math.abs(previous - f.at(e.a).angleDeg));
            }
            if (now < 350) continue;
            const x = f.at(now);
            if (x.angleDeg === null) continue;
            const err = Math.abs(x.angleDeg - truth(now)),
              occluded = dark > 0 && now >= outageStart && now < hiddenEnd;
            b.samples++;
            b.bounded += x.status !== "expired";
            b.fail += err > 10;
            b.error.push(err);
            if (occluded) {
              b.hidden.push(err);
              if (x.ageMs <= 150) b.early.push(err);
              b.hiddenSamples++;
              b.hiddenBounded += x.status !== "expired";
            } else b.visible.push(err);
          }
          add(name + "|all", b);
          add(name + "|" + motion, b);
          add(name + "|dark=" + dark, b);
          add(name + "|" + profile, b);
          runs.push({ name, motion, profile, seed, dark, ...summarize(b) });
        }
      }
    }
const fmt = Object.fromEntries([...pool].map(([k, v]) => [k, summarize(v)]));
writeFileSync(
  new URL("results.json", import.meta.url),
  JSON.stringify(
    {
      synthetic: true,
      units: "degrees, milliseconds",
      trialCount: runs.length / configs.length,
      independentMotionSeeds: trials,
      scenarios: ["rigid", "hardStop", "fingerPivot", "idleSlip"],
      configs,
      aggregate: fmt,
    },
    null,
    2,
  ),
);
writeFileSync(
  new URL("paired-runs.jsonl", import.meta.url),
  runs.map((x) => JSON.stringify(x)).join("\n") + "\n",
);
console.table(Object.fromEntries(configs.map(([n]) => [n, fmt[n + "|all"]])));
