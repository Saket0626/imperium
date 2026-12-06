import test from "node:test";
import assert from "node:assert/strict";
import { TurnFusion } from "./turn-fusion.mjs";
const near = (actual, expected) =>
  assert.ok(
    Math.abs(actual - expected) < 1e-7,
    "Expected " + expected + " got " + actual,
  );
const opt = (f, t, a = t, angle = 0.1 * t) =>
  f.optical({ t, angleDeg: angle }, a);
const rate = (f, t, a = t, w = 100, role = "index") =>
  f.imu({ role, t, dps: w, epoch: "A" }, a);
function board(sequence, angle, epoch = "A", overrides = {}) {
  return {
    state: "fresh",
    identityVerified: true,
    biasReady: true,
    chipId: "test",
    sequence,
    integrationEpoch: epoch,
    ageMs: 0,
    integratedDeg: [0, 0, angle],
    ...overrides,
  };
}
test("a delayed optical fix is applied at its exposure and replayed forward", () => {
  const f = new TurnFusion({ roles: ["index"], cameraGain: 1 });
  assert.equal(f.at(0).angleDeg, null);
  opt(f, 0);
  for (const t of [0, 20, 40, 60, 80]) rate(f, t);
  near(f.at(90).angleDeg, 9);
  opt(f, 50, 90, 8);
  near(f.at(90).angleDeg, 12);
});
test("rejects future camera and IMU, late arrival older than already processed and dated fixes", () => {
  const f = new TurnFusion();
  assert.equal(rate(f, 10, 8), false);
  assert.equal(opt(f, 10, 8), false);
  assert.equal(opt(f, 50, 60), true);
  assert.equal(opt(f, 49, 61), false);
  assert.equal(rate(f, 58, 59), false);
  assert.equal(opt(f, 70, 195), false);
});
test("expired rotation remains fixed across new packets and reanchors on recovery", () => {
  const f = new TurnFusion({ roles: ["index"] });
  opt(f, 0);
  for (let t = 0; t <= 900; t += 20) {
    rate(f, t);
    if (t >= 260) {
      near(f.at(t + 1).angleDeg, 25);
      assert.equal(f.at(t + 1).status, "expired");
    }
  }
  opt(f, 910, 930, 105);
  near(f.at(910).angleDeg, 105);
});
test("lost role falls back after 45 ms and a subsequent camera reset rejects ancient drift", () => {
  const f = new TurnFusion({ roles: ["index"] });
  opt(f, 0);
  rate(f, 0);
  near(f.at(100).angleDeg, 4.5);
  assert.equal(f.at(100).status, "optical prediction");
  opt(f, 300, 320, 80);
  near(f.at(300).angleDeg, 80);
});
test("prevents cross-epoch integration, rejects duplicate, stale and clipped A5 samples", () => {
  const f = new TurnFusion({ roles: ["index"] });
  opt(f, 0);
  assert.equal(f.fromA5("index", board(1, 0), "bridge", 0), false);
  assert.equal(f.fromA5("index", board(2, 2), "bridge", 20), true);
  assert.equal(f.fromA5("index", board(2, 2), "bridge", 21), false);
  near(f.at(40).angleDeg, 2);
  assert.equal(
    f.fromA5("index", board(3, 8, "A", { state: "stale" }), "bridge", 41),
    false,
  );
  assert.equal(f.fromA5("index", board(50, 0, "B"), "bridge", 42), false);
  assert.equal(f.fromA5("index", board(51, 200, "B"), "bridge", 62), false);
  assert.equal(f.fromA5("index", board(52, 202, "B"), "bridge2", 82), false);
  assert.equal(f.fromA5("index", board(53, 204, "B"), "bridge2", 102), true);
  assert.equal(
    f.fromA5("index", board(54, 206, "B"), "bridge2", 122, {
      transportMs: 100,
    }),
    false,
  );
});
test("changing calibration axis or reversing sign requires a fresh pair of packets", () => {
  const f = new TurnFusion({ roles: ["index"] });
  opt(f, 0);
  f.fromA5("index", board(65535, 0), "b", 0);
  assert.equal(f.fromA5("index", board(0, 2), "b", 20), true);
  assert.equal(f.fromA5("index", board(1, 4), "b", 40, { sign: -1 }), false);
  assert.equal(f.fromA5("index", board(2, 6), "b", 60, { sign: -1 }), true);
  near(f.at(70).angleDeg, 1);
});
test("crossing the signed angle seam is continuous", () => {
  const f = new TurnFusion({ mode: "hold", cameraGain: 1 });
  opt(f, 0, 0, 177);
  opt(f, 33, 57, -178);
  near(f.at(60).angleDeg, 182);
});
test("role weighting respects a pinch when the three other fingers move independently", () => {
  const f = new TurnFusion({
    roles: ["thumb", "index", "middle", "ring", "little"],
  });
  opt(f, 0);
  for (const role of f.roles)
    rate(f, 0, 0, ["thumb", "index"].includes(role) ? 100 : -100, role);
  near(f.at(20).angleDeg, 2);
});
test("indistinguishable signatures cannot identify object slip", () => {
  const estimate = () => {
    const f = new TurnFusion({ roles: ["index"] });
    opt(f, 0);
    for (const t of [0, 20, 40, 60, 80]) rate(f, t);
    return f.at(100).angleDeg;
  };
  const rigid = estimate(),
    slipping = estimate();
  near(rigid, slipping);
  near(Math.abs(rigid - 10), 0);
  near(Math.abs(slipping - 0), 10);
});
