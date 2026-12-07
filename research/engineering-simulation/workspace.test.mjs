import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import * as T from "./workspace/vendor/three/three.module.min.js";
import { HandInput } from "./workspace/hand-control.mjs";
import { SpatialGrab } from "./workspace/xr-grab.mjs";
import { parseOBJ } from "./workspace/mesh.mjs";

test("OBJ names and triangles survive Blender-style slash and negative indices", () => {
  const parts = parseOBJ(
    readFileSync(
      new URL("./workspace/desk-glider.obj", import.meta.url),
      "utf8",
    ),
  );
  assert.deepEqual(
    parts.map((p) => p.name),
    [
      "Fuselage",
      "Port wing",
      "Port stabilizer",
      "Starboard wing",
      "Starboard stabilizer",
      "Vertical fin",
    ],
  );
  const base = "v 0 0 0\nv 1 0 0\nv 0 1 0\nmtllib remote.mtl\n";
  assert.deepEqual(
    parseOBJ(base + "f -3/1/1 -2/2/1 -1/3/1")[0].positions,
    [0, 0, 0, 1, 0, 0, 0, 1, 0],
  );
  for (const face of [
    "f 1 2 3 1",
    "f 1 2 4",
    "f 0 2 3",
    "f a 2 3",
    "f 1 2",
    "curv 1 2 3",
  ])
    assert.throws(() => parseOBJ(base + face));
});

function landmarks(x, closed, side = "Right") {
  const hand = Array.from({ length: 21 }, () => ({ x, y: 0.5, z: 0 }));
  hand[0] = { x, y: 0.7, z: 0 };
  hand[9] = { x, y: 0.4, z: 0 };
  hand[4].x = x - (closed ? 0.012 : 0.11);
  hand[8].x = x + (closed ? 0.012 : 0.11);
  const world = hand.map(() => ({ x: 0, y: 0, z: 0 }));
  world[17].x = 0.08;
  world[8].x = closed ? 0.01 : 0.06;
  return {
    landmarks: [hand],
    worldLandmarks: [world],
    handedness: [[{ categoryName: side, score: 0.99 }]],
  };
}
test("camera pinch moves on fresh input, releases on loss, and requires reopening", () => {
  const moves = [],
    picks = [];
  const input = new HandInput(
    null,
    () => {},
    (x, y) => moves.push([x, y]),
    (point, picked) => {
      if (picked) picks.push(point);
    },
  );
  input.release();
  const start = performance.now() + 1;
  function frame(ms, x, held, lag = 5) {
    const time = start + ms;
    input.consume(
      { time, result: landmarks(x, held), width: 320, height: 240 },
      time + lag,
    );
  }
  frame(0, 0.4, false);
  for (const t of [30, 60, 90, 120]) frame(t, 0.4, true);
  frame(150, 0.43, true);
  frame(180, 0.46, true);
  assert.equal(picks.length, 1);
  assert(moves.some(([x]) => x < 0));
  const before = moves.length;
  frame(200, 0.45, true, 360);
  for (const t of [400, 450, 500, 550]) frame(t, 0.5, true);
  assert.equal(moves.length, before);
  frame(600, 0.5, false);
  for (const t of [630, 660, 690, 730]) frame(t, 0.5, true);
  assert.equal(picks.length, 2);
});
test("screen pinch selects once, drags, releases and reacquires at 5–30 Hz", () => {
  for (const hz of [5, 8, 10, 12, 15, 30]) {
    let picks = 0,
      total = 0,
      clock = 1000;
    const input = new HandInput(
      null,
      () => {},
      (dx) => (total += dx),
      (_, picked) => (picks += Number(Boolean(picked))),
    );
    function send(closed, x = 0.5) {
      clock += 1000 / hz;
      const result = landmarks(x, closed);
      // Simulate a noisy 3-D tip distance while the on-screen tips clearly touch.
      result.worldLandmarks[0][8].x = 0.033;
      result.worldLandmarks[0][8].z = 0.064;
      input.consume(
        { time: clock, result, width: 320, height: 240 },
        clock + 165,
      );
    }
    send(false);
    for (let i = 0; i < 6; i++) send(true, 0.5 + i * 0.015);
    assert.equal(picks, 1, "first grab at " + hz);
    assert(total < 0);
    for (let i = 0; i < 4; i++) send(false);
    const released = total;
    send(false, 0.65);
    assert.equal(total, released);
    for (let i = 0; i < 6; i++) send(true);
    assert.equal(picks, 2);
  }
});
test("a stationary grip stays still through finger motion and small camera noise", () => {
  const moves = [];
  const input = new HandInput(
    null,
    () => {},
    (x, y) => moves.push([x, y]),
    () => {},
  );
  let time = performance.now() + 1;
  function send(closed, palm, fingertips) {
    const result = landmarks(palm, closed);
    for (const index of [4, 8]) result.landmarks[0][index].x += fingertips;
    input.consume({ result, width: 640, height: 480, time }, time + 10);
    time += 1000 / 30;
  }
  send(false, 0.5, 0);
  for (let i = 0; i < 5; i++) send(true, 0.5, 0);
  for (let i = 0; i < 60; i++) {
    const sign = i % 2 ? -1 : 1;
    send(true, 0.5 + sign * 0.002, sign * 0.015);
  }
  assert.equal(input.grip.mode, "held");
  assert.deepEqual(moves, []);
  send(true, 0.56, 0);
  assert.equal(moves.length, 1);
  assert(
    -moves[0][0] > 0.9 * 0.06 * 1.65,
    "follow a deliberate sweep on its first frame",
  );
  send(false, 0.59, 0);
  send(false, 0.63, 0);
  assert.equal(moves.length, 1, "no settling motion after release");
});

test("slow fine adjustments accumulate at different camera rates", () => {
  for (const hz of [5, 15, 30, 60]) {
    let total = 0,
      time = performance.now() + 1;
    const input = new HandInput(
      null,
      () => {},
      (dx) => {
        total += dx;
      },
      () => {},
    );
    function send(closed, x) {
      const result = landmarks(x, closed);
      input.consume({ result, width: 640, height: 480, time }, time + 10);
      time += 1000 / hz;
    }
    send(false, 0.5);
    for (let i = 0; i <= hz; i++) send(true, 0.5);
    for (let i = 1; i <= hz; i++) send(true, 0.5 + (0.04 * i) / hz);
    assert(
      -total > 0.035 * 1.65 && -total <= 0.04001 * 1.65,
      "slow drag at " + hz,
    );
  }
});

test("ambiguous hands and a camera gap require opening again before picking", () => {
  let picks = 0;
  const input = new HandInput(
    null,
    () => {},
    () => {},
    (_, pick) => {
      if (pick) picks++;
    },
  );
  let t = performance.now() + 1000;
  const send = (closed, side = "Right", count = 1) => {
    const result = landmarks(0.5, closed, side);
    if (count === 2) result.landmarks.push(result.landmarks[0]);
    input.consume({ time: t, result, width: 360, height: 240 }, t + 40);
    t += 100;
  };
  send(false);
  send(true);
  send(true);
  assert.equal(picks, 1);
  send(true, "Right", 2);
  send(true);
  send(true);
  assert.equal(picks, 1);
  send(false);
  send(true);
  send(true);
  assert.equal(picks, 2);
  t += 600;
  send(true);
  send(true);
  assert.equal(picks, 2);
  send(false);
  send(true, "Left");
  send(true, "Left");
  assert.equal(picks, 2);
  send(false, "Left");
  send(true, "Left");
  send(true, "Left");
  assert.equal(picks, 3);
});
test("XR grab holds relative transform, scales around midpoint and retires on tracking loss", () => {
  const root = new T.Group(),
    left = new T.Group(),
    right = new T.Group(),
    grab = new SpatialGrab(root);
  root.position.set(0, 0, -1);
  left.position.set(-0.1, 0, -1);
  right.position.set(0.1, 0, -1);
  grab.start(left);
  left.position.y = 0.15;
  grab.update();
  assert.equal(root.position.y, 0.15);
  right.position.y = 0.15;
  grab.start(right);
  right.position.x = 0.3;
  grab.update();
  assert.equal(root.scale.x, 2);
  assert(Math.abs(root.position.x - 0.1) < 1e-8);
  grab.end(right);
  grab.update();
  assert.equal(root.scale.x, 2);
  left.visible = false;
  grab.update();
  assert.equal(grab.held.size, 0);
});
