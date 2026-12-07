// Synthetic scene generator derived from ../turn/benchmark.mjs.
// The legacy six development seeds exactly reproduce the archived stimulus.
const digits = ["thumb", "index", "middle", "ring", "little"];
const roles = [...digits, "palm"];
const ms = 1000;
export const duration = 2300;

function outageFor(seed) {
  if (seed <= 6) return [590,760,830,930,1040,1160][seed-1];
  return 530 + 670 * generator(84021 + seed * 235).u();
}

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
function trajectory(motion, seed) {
  const varied = generator(59302 + 173 * seed);
  const phase = seed <= 6 ? 0.065 * seed : .9 * varied.u() - .45,
    amp = seed <= 6 ? 1 + 0.025 * (seed - 2) : .82 + .37 * varied.u(),
    freq = seed <= 6 ? 4.8 : 4 + 1.7 * varied.u(),
    high = seed <= 6 ? 9.7 : 8.3 + 2.9 * varied.u(),
    direction = seed % 2 ? 1 : -1;
  const turn = (s) =>
    direction *
    amp *
    (46 * Math.sin(freq * s + phase) + 11 * Math.sin(high * s + 1.2 * phase));
  const stopTime = seed <= 6 ? 0.84 + 0.025 * (seed % 3) : .71 + .32 * varied.u();
  const slipStart = seed <= 6 ? .7 : .60 + .25 * varied.u();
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
        inSlip = s > slipStart && s < slipStart + .68;
      return (
        speed(t) +
        (inSlip ? factor * 112 * Math.sin(11 * (s - slipStart)) * sign : 0) +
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

export function scene(motion, seed, dark, profile) {
  const {truth, anatomical} = trajectory(motion, seed);
  const optical = cameraStream(seed, truth, dark, profile, 30);
  const inertial = imuStream(seed, anatomical, profile).filter(x => x.role === "thumb" || x.role === "index");
  return {truth, events: [...optical,...inertial].sort((a,b)=>a.a-b.a), dark, outageStart:outageFor(seed),
    hiddenEnd:optical.find(e=>e.after)?.a ?? 0};
}
