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
  frame(200, 0.45, true, 180);
  for (const t of [400, 450, 500, 550]) frame(t, 0.5, true);
  assert.equal(moves.length, before);
  frame(600, 0.5, false);
  for (const t of [630, 660, 690, 730]) frame(t, 0.5, true);
  assert.equal(picks.length, 2);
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
