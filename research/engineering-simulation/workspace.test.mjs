import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import * as T from "./workspace/vendor/three/three.module.min.js";
import { HandInput } from "./workspace/hand-control.mjs";
import { FingertipZoom, HandView } from "./workspace/hand-view.mjs";
import { InspectionGesture } from "./workspace/inspection-gesture.mjs";
import { SpatialGrab } from "./workspace/xr-grab.mjs";
import { pairTransform } from "./workspace/screen-transform.mjs";
import { palmMotion } from "./workspace/palm-motion.mjs";
import { parseOBJ } from "./workspace/mesh.mjs";

test("two-hand zoom holds through a small retreat and accepts a slow reversal", () => {
  const view = new HandView(),
    p = new T.Vector3(),
    q = new T.Quaternion();
  let time = 0;
  const update = (z) =>
    view.update("Leftindex+Rightindex", p, q, (time += 16), z);
  update(1);
  update(1.1);
  for (let i = 0; i < 20; i++) update(1.1);
  const peak = view.zoom;
  for (const z of [1.099, 1.097, 1.095]) {
    update(z);
    assert.ok(view.zoom >= peak);
  }
  update(1.09);
  assert.ok(view.zoom < peak);
  view.update("", p, q, (time += 16), 1);
  update(1);
  assert.equal(view.zoom, 1);
});

test("five-finger zoom reverses after deliberate closure and holds its scale through jitter", () => {
  for (const dt of [25, 50, 95]) {
    const gesture = new InspectionGesture();
    let time = 0,
      zoom = 1;
    const pose = (gap, options = {}) => ({
      spread: gap,
      compact: gap < 0.55,
      open: gap >= 1.34,
      gaps: Array(4).fill(gap),
      fingerSpan: gap * 0.5,
      extension: gap * 0.4,
      ...options,
    });
    function feed(sample, duration = dt, side = "Left") {
      for (let elapsed = 0; elapsed < duration; elapsed += dt) {
        time += dt;
        zoom *= gesture.update(side, sample, time)?.scale ?? 1;
      }
    }
    feed(pose(0.28), 250);
    feed(pose(0.9));
    assert(zoom > 1 && zoom < 2.4);
    feed(pose(1.45));
    assert(Math.abs(zoom - 2.4) < 1e-8);
    feed(pose(1.26)); // one brief contraction, then open again
    feed(pose(1.45), 250);
    assert(Math.abs(zoom - 2.4) < 1e-8);
    feed(pose(0.94), 200);
    const midway = zoom;
    assert(midway > 1 && midway < 2.4);
    feed(pose(0.94), 400);
    assert.equal(zoom, midway);
    feed(pose(0.28));
    assert(Math.abs(zoom - 1) < 1e-8);
    feed(pose(1.45), 200);
    assert(Math.abs(zoom - 2.4) < 1e-8);
    feed(null);
    feed(pose(0.28), dt, "Right");
    assert(Math.abs(zoom - 2.4) < 1e-8);
  }
});

test("open-hand zoom can start independently while ordinary pinches and pointing keep their controls", () => {
  const g = new InspectionGesture();
  const pose = (spread, open, gaps) => ({
    spread,
    open,
    gaps,
    compact: false,
    fingerSpan: spread * 0.5,
    extension: spread * 0.4,
  });
  const open = pose(1.5, true, [1.5, 1.5, 1.5, 1.5]);
  const indexOnly = pose(1.12, false, [0.4, 1.5, 1.5, 1.5]);
  for (const t of [0, 100, 170]) assert.equal(g.update("Right", open, t), null);
  for (const t of [200, 270])
    assert.equal(g.update("Right", indexOnly, t), null);
  const thumbOnly = {
    ...open,
    open: false,
    gaps: [0.85, 0.85, 0.85, 0.85],
    spread: 0.85,
  };
  for (const t of [280, 370])
    assert.equal(g.update("Right", thumbOnly, t), null);
  assert.equal(g.update("Right", { ...indexOnly, pinch: true }, 390), null);
  for (const t of [400, 490, 555]) g.update("Right", open, t);
  const closed = { ...pose(0.3, false, [0.3, 0.3, 0.3, 0.3]), compact: true };
  assert.equal(g.update("Right", closed, 580).scale, 1);
  assert(Math.abs(g.update("Right", closed, 650).scale - 1 / 2.4) < 1e-8);
  const point = { x: 0.5, y: 0.5 };
  assert.deepEqual(g.update("Right", { ...open, point }, 660), { point });
  assert.equal(g.update("Right", open, 740), null);
  g.update("Right", closed, 780);
  g.update("Right", closed, 880);
  assert.equal(g.update("Left", open, 930), null);
  g.update("Left", open, 1030);
  assert.equal(g.update("Left", closed, 1400).scale, 1);
});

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
test("a committed index drag keeps moving when the other fingertips curl", () => {
  let t = 1000;
  const moves = [],
    inspections = [];
  const input = new HandInput(
    null,
    () => {},
    (...args) => moves.push(args),
    () => {},
  );
  input.inspect = (gesture) => inspections.push(gesture);
  function send(x, closed, curled) {
    const result = landmarks(x, closed);
    if (!curled)
      for (const i of [12, 16, 20]) result.landmarks[0][i].x = x + 0.22;
    t += 42;
    input.consume({ result, width: 640, height: 480, time: t }, t + 15);
  }
  send(0.4, false, false);
  send(0.4, true, false);
  send(0.4, true, false);
  for (let i = 1; i <= 8; i++) {
    send(0.4 + i * 0.013, true, true);
    assert.equal(input.control, "Rightindex");
  }
  assert.equal(moves.length, 8);
  assert(inspections.every((g) => !g));
  send(0.51, false, false);
  assert.equal(input.control, "");
});

test("fingertip zoom stops at the displayed scale on handoff and bounds a delayed draw", () => {
  const view = new FingertipZoom();
  view.add(1, 2.4, 20);
  const first = view.step(1, 36),
    next = view.step(first, 536);
  assert(first > 1 && next > first && next / first < 1.085);
  view.cancel();
  assert.equal(view.step(next, 552), next);
  view.add(next, 1 / 2.4, 560);
  assert(view.step(next, 576) < next);
});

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
test("a delayed navigation frame freezes, reanchors once and cannot recreate a tap", () => {
  for (const failure of [
    "none",
    "open",
    "other-side",
    "far",
    "expired",
    "pending-tap",
  ]) {
    const deltas = [],
      picks = [];
    const input = new HandInput(
      null,
      () => {},
      (...d) => deltas.push(d),
      (_, g) => {
        if (g) picks.push(g);
      },
    );
    input.confirmedView = () => input.control;
    input.canResumeNavigation = () => failure !== "pending-tap";
    const send = (t, x, closed, lag = 10, side = "Right") =>
      input.consume(
        {
          time: t,
          width: 640,
          height: 480,
          result: landmarks(x, closed, side),
        },
        t + lag,
      );
    send(100, 0.5, false);
    send(140, 0.5, true);
    send(180, 0.5, true);
    send(220, 0.53, true);
    assert.equal(picks.length, 1);
    const count = deltas.length;
    send(260, 0.7, true, 360);
    assert.equal(input.control, "");
    const t = failure === "expired" ? 980 : 640;
    send(
      t,
      failure === "far" ? 0.8 : 0.55,
      failure !== "open",
      20,
      failure === "other-side" ? "Left" : "Right",
    );
    assert.equal(deltas.length, count);
    assert.equal(picks.length, 1);
    assert.equal(input.control, failure === "none" ? "Rightindex" : "");
    if (failure === "none") {
      send(t + 40, 0.57, true);
      assert.equal(deltas.length, count + 1);
    }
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
  assert.equal(input.tracks.get("Right").held, "index");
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
test("two hands can enter, zoom, briefly disappear, and hand off without a jump", () => {
  const moves = [],
    pairs = [],
    picks = [];
  const input = new HandInput(
    null,
    () => {},
    (...args) => moves.push(args),
    (_, pick, held, slot) => {
      if (pick) picks.push(slot);
    },
    () => {},
    (...args) => pairs.push(args),
  );
  let time = performance.now() + 1;
  function send(...hands) {
    time += 33;
    const result = {
      landmarks: hands.map((h) => h.landmarks[0]),
      handedness: hands.map((h) => h.handedness[0]),
    };
    input.consume({ time, result, width: 640, height: 480 }, time + 12);
  }
  const left = (x, held) => landmarks(x, held, "Left"),
    right = (x, held) => landmarks(x, held, "Right");
  send(left(0.3, false));
  send(left(0.3, true));
  send(left(0.3, true));
  send(right(0.7, false), left(0.32, true));
  assert.equal(moves.length, 1);
  const entering = right(0.95, false);
  entering.landmarks[0][8].x = 1.05;
  send(entering, left(0.33, true));
  assert.equal(
    moves.length,
    2,
    "partial hand entering the frame leaves the active grip usable",
  );
  send(left(0.32, true), right(0.7, true));
  send(right(0.7, true), left(0.32, true));
  assert.equal(pairs.length, 0, "second pinch establishes an anchor");
  assert.deepEqual(picks, [0]);
  send(right(0.76, true), left(0.28, true));
  assert.equal(pairs.length, 1);
  // A label flicker at the previously known, distant palm must not swap sides.
  send(left(0.78, true), left(0.26, true));
  assert.equal(pairs.length, 2);
  send(left(0.26, true));
  send(left(0.26, true), right(0.78, true));
  assert.equal(pairs.length, 2, "reappearance only reanchors");
  send(left(0.25, true), right(0.79, true));
  assert.equal(pairs.length, 3);
  const n = moves.length;
  send(left(0.25, false), right(0.81, true));
  assert.equal(moves.length, n);
  send(right(0.83, true));
  assert.equal(moves.length, n + 1);
  assert.deepEqual(picks, [0], "surviving hand does not pick again");
  send(right(0.83, false));
  send(right(0.88, false));
  assert.equal(moves.length, n + 1);
});

test("a well-observed firm closure acquires navigation on a slow frame, while picks and weak evidence debounce", () => {
  function firstContact(
    navigation,
    gap,
    score,
    interval,
    otherFingersOpen = false,
  ) {
    let received = 0;
    const input = new HandInput(
      null,
      () => {},
      () => {},
      (_, acquired) => {
        if (acquired) received++;
      },
    );
    input.fastNavigation = () => navigation;
    let t = 1000;
    function send(distance) {
      const result = landmarks(0.5, false);
      if (otherFingersOpen) result.landmarks[0][12].x = 0.68;
      result.landmarks[0][8].x =
        result.landmarks[0][4].x + (distance * 0.3 * 480) / 640;
      result.handedness[0][0].score = score;
      input.consume({ result, width: 640, height: 480, time: t }, t + 80);
      t += interval;
    }
    send(0.85);
    send(gap);
    return received;
  }
  assert.equal(firstContact(true, 0.17, 0.98, 96), 1);
  assert.equal(firstContact(false, 0.17, 0.98, 96), 0);
  assert.equal(firstContact(true, 0.3, 0.98, 96), 0);
  assert.equal(firstContact(true, 0.17, 0.8, 96), 0);
  assert.equal(firstContact(true, 0.17, 0.98, 33), 0);
  assert.equal(firstContact(true, 0.17, 0.98, 33, true), 1);
  assert.equal(firstContact(false, 0.17, 0.98, 33, true), 0);
  assert.equal(firstContact(true, 0.17, 0.98, 180), 0);
});

test("clear and approximate pinches, incidental near poses and middle-finger pan", () => {
  let time = performance.now() + 1;
  const picks = [],
    moves = [];
  const input = new HandInput(
    null,
    () => {},
    (...args) => moves.push(args),
    (_, pick) => {
      if (pick) picks.push(time);
    },
  );
  function send(indexGap, middleGap, x = 0.5, step = 25) {
    time += step;
    const result = landmarks(x, false);
    const h = result.landmarks[0],
      span = (0.3 * 480) / 640;
    h[4].x = x - 0.04;
    h[8].x = h[4].x + indexGap * span;
    h[12].x = h[4].x + middleGap * span;
    input.consume({ time, result, width: 640, height: 480 }, time + 10);
  }
  send(0.85, 0.8);
  send(0.2, 0.7);
  send(0.2, 0.7);
  assert.equal(picks.length, 1, "firm pinch after 25 ms of evidence");
  send(0.7, 0.8);
  send(0.35, 0.8);
  send(0.45, 0.8);
  send(0.7, 0.8);
  assert.equal(
    picks.length,
    1,
    "passing through a loose pinch is insufficient",
  );
  for (let i = 0; i < 4; i++) send(0.35, 0.8);
  assert.equal(picks.length, 2, "sustained loose pinch");
  send(0.85, 0.8);
  send(0.85, 0.2);
  send(0.85, 0.2);
  send(0.85, 0.2, 0.55);
  assert.equal(moves.at(-1)[2], "middle");
  assert.equal(picks.length, 2, "middle-finger pan never selects");
});

test("partial openings release tight pinches, hand off and re-grab only on renewed closure", () => {
  let time = 1000;
  const input = new HandInput(
    null,
    () => {},
    () => {},
    () => {},
  );
  input.fastNavigation = () => true;
  function frame(leftGap, rightGap, delay = 33) {
    time += delay;
    const hands = [leftGap, rightGap].flatMap((gap, i) => {
      if (gap == null) return [];
      const r = landmarks(i ? 0.7 : 0.3, false, i ? "Right" : "Left");
      const h = r.landmarks[0];
      h[8].x = h[4].x + gap * 0.225;
      h[12].y = 0.85;
      return [r];
    });
    input.consume(
      {
        time,
        width: 640,
        height: 480,
        result: {
          landmarks: hands.map((r) => r.landmarks[0]),
          handedness: hands.map((r) => r.handedness[0]),
        },
      },
      time + 15,
    );
    return input.control;
  }
  frame(0.47, 0.72);
  frame(0.14, 0.42);
  frame(0.14, 0.42);
  assert.equal(
    frame(0.14, 0.42),
    "Leftindex+Rightindex",
    "a sustained loose navigation pinch engages",
  );
  frame(0.33, 0.45);
  assert.equal(
    frame(0.14, 0.46),
    "Leftindex+Rightindex",
    "one noisy sample cannot release the tight grip",
  );
  frame(0.32, 0.43);
  assert.equal(
    frame(0.32, 0.44),
    "Rightindex",
    "small sustained opening hands off with the loose grip intact",
  );
  for (let i = 0; i < 5; i++) assert.equal(frame(0.31, 0.43), "Rightindex");
  frame(0.15, 0.42);
  assert.equal(frame(0.15, 0.42), "Leftindex+Rightindex");
  frame(0.32, 0.42);
  frame(null, 0.42);
  assert.equal(
    frame(0.32, 0.42),
    "Leftindex+Rightindex",
    "a missing observation breaks release debounce",
  );
  assert.equal(frame(0.32, 0.42), "Rightindex");
});

test("image previews follow observed texture and reject stale, flat or inconsistent matches", () => {
  const width = 120,
    height = 90,
    pixels = new Uint8Array(width * height);
  let seed = 8329;
  for (let i = 0; i < pixels.length; i++) {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    pixels[i] = seed >>> 24;
  }
  const base = { width, height, pixels, time: 100 };
  const points = [
    { x: 0.4, y: 0.32 },
    { x: 0.52, y: 0.62 },
    { x: 0.61, y: 0.56 },
  ];
  function translated(dx, dy) {
    const next = new Uint8Array(pixels.length);
    for (let y = 10; y < height - 10; y++)
      for (let x = 10; x < width - 10; x++)
        next[(y + dy) * width + x + dx] = pixels[y * width + x];
    return { width, height, pixels: next, time: 140 };
  }
  const moved = translated(4, -2);
  assert.deepEqual(palmMotion(base, moved, points), {
    x: -4 / width,
    y: -2 / height,
  });
  const reverse = translated(-5, 1);
  assert.deepEqual(palmMotion(base, reverse, points), {
    x: 5 / width,
    y: 1 / height,
  });
  assert.equal(palmMotion(base, { ...moved, time: 251 }, points), null);
  const flat = { ...base, pixels: new Uint8Array(width * height) };
  assert.equal(palmMotion(flat, { ...flat, time: 125 }, points), null);
  // Replay a worker reply for an older frame alongside a newer camera image.
  // Only an existing grip may use that image, and a covered timestamp must
  // not replay its movement when the next landmark result arrives.
  const moves = [],
    picks = [];
  const input = new HandInput(
    null,
    () => {},
    (...d) => moves.push(d),
    (_, pick) => {
      if (pick) picks.push(pick);
    },
  );
  input.confirmedView = () => input.control;
  function send(time, closed, source, live) {
    input.consume(
      { time, width, height, result: landmarks(0.5, closed) },
      time + 55,
      source,
      live,
    );
  }
  send(0, false);
  send(30, true);
  send(60, true);
  send(100, true, base, moved);
  assert.equal(picks.length, 1);
  assert.ok(moves.at(-1)[0] < -0.025);
  const count = moves.length;
  send(130, true);
  assert.equal(moves.length, count);
  send(160, false, { ...base, time: 160 }, { ...moved, time: 190 });
  assert.equal(moves.length, count);
  assert.equal(input.control, "");
  const transforms = [];
  const pair = new HandInput(
    null,
    () => {},
    () => {},
    () => {},
    () => {},
    (...args) => transforms.push(args),
  );
  pair.confirmedView = () => pair.control;
  function sendPair(time, closed, source, live) {
    const hands = [
      landmarks(0.28, closed, "Left"),
      landmarks(0.72, closed, "Right"),
    ];
    const result = {
      landmarks: hands.map((h) => h.landmarks[0]),
      handedness: hands.map((h) => h.handedness[0]),
    };
    pair.consume({ time, width, height, result }, time + 55, source, live);
  }
  sendPair(0, false);
  sendPair(30, true);
  sendPair(60, true);
  const obscured = { ...moved, pixels: moved.pixels.slice() };
  for (let y = 0; y < height; y++)
    obscured.pixels.fill(
      0,
      y * width + Math.floor(0.6 * width),
      (y + 1) * width,
    );
  sendPair(100, true, base, obscured);
  assert.equal(
    transforms.length,
    0,
    "one good patch cannot advance half a two-hand transform",
  );
  sendPair(145, true, { ...base, time: 145 }, { ...moved, time: 183 });
  assert.equal(transforms.length, 1);
  const [before, after] = transforms[0];
  assert.ok(
    Math.abs(after[1].x - after[0].x - (before[1].x - before[0].x)) < 1e-6,
  );
  // Finger texture disappears while palm texture still moves.
  for (let y = 15; y < 42; y++)
    moved.pixels.fill(0, y * width + 27, y * width + 67);
  assert.equal(palmMotion(base, moved, points), null);
});

test("a held single-hand view turns and slides monotonically, reverses, then releases immediately", () => {
  const view = new HandView(),
    target = new T.Vector3(),
    turn = new T.Quaternion(),
    axis = new T.Vector3(0, 1, 0);
  view.update("RightindexOrbit", target, turn, 0);
  let shown = 0;
  for (let t = 16; t <= 192; t += 16) {
    const sample = 1 + Math.floor((t - 16) / 64);
    target.x = sample * 0.1;
    turn.setFromAxisAngle(axis, target.x);
    view.update("RightindexOrbit", target, turn, t);
    assert(view.position.x >= shown && view.position.x <= target.x);
    assert(
      Math.abs(view.rotation.angleTo(new T.Quaternion()) - view.position.x) <
        0.001,
    );
    shown = view.position.x;
  }
  target.x = 0.1;
  turn.setFromAxisAngle(axis, 0.1);
  view.update("RightindexOrbit", target, turn, 208);
  assert(view.position.x < shown && view.position.x > 0.1);
  view.update("", target, turn, 224);
  assert(view.position.equals(target) && view.rotation.equals(turn));
  assert.equal(view.update("", target, turn, 240), false);
});

test("one empty frame freezes a grip, resumes nearby without another pick, and repeated loss releases", () => {
  let time = performance.now() + 1,
    moves = 0,
    picks = 0;
  const input = new HandInput(
    null,
    () => {},
    () => moves++,
    (_, picked) => {
      if (picked) picks++;
    },
  );
  function send(closed, x = 0.5) {
    time += 40;
    input.consume(
      {
        time,
        result: closed === null ? { landmarks: [] } : landmarks(x, closed),
        width: 640,
        height: 480,
      },
      time + 3,
    );
  }
  send(false);
  send(true);
  send(true);
  send(true, 0.52);
  const first = moves;
  send(null);
  send(true, 0.54);
  assert.equal(moves, first);
  assert.equal(picks, 1);
  send(true, 0.58);
  assert.equal(moves, first + 1);
  send(null);
  send(null);
  send(true, 0.6);
  send(true, 0.63);
  assert.equal(moves, first + 1);
  assert.equal(picks, 1);
  send(false);
  send(true);
  send(true);
  assert.equal(picks, 2);
});

test("screen similarity preserves the grabbed midpoint through scale, pan, and twist", () => {
  const a = [
    { x: 0.3, y: 0.5 },
    { x: 0.5, y: 0.5 },
  ];
  const b = [
    { x: 0.6, y: 0.8 },
    { x: 0.6, y: 0.2 },
  ];
  // At aspect 1.5 these spans are 0.3 then 0.6 world units.
  const t = pairTransform(a, b, 1.5, 1, { x: 0, y: 0 }, 1);
  assert(Math.abs(t.zoom - 2) < 1e-9);
  assert(Math.abs(t.angle - Math.PI / 2) < 1e-9);
  assert(Math.abs(t.x - 0.15) < 1e-9 && Math.abs(t.y - 0.3) < 1e-9);
  assert.equal(pairTransform(a, b, 1.5, 1, { x: 0, y: 0 }, 15).zoom, 16);
  assert.equal(pairTransform(a, [a[1], a[0]], 1, 1, { x: 0, y: 0 }, 1), null);
  assert.equal(pairTransform(a, [a[0], a[0]], 1, 1, { x: 0, y: 0 }, 1), null);
});

test("an unobserved release during zoom cannot turn the surviving grip into an orbit", () => {
  let t = 1000,
    turns = 0,
    pairs = 0,
    state = "";
  const input = new HandInput(
    null,
    (text) => {
      state = text;
    },
    () => turns++,
    () => {},
    () => {},
    () => pairs++,
  );
  function send(left, right, x = 0.3) {
    const samples = [];
    if (left !== null) samples.push(landmarks(x, left, "Left"));
    if (right !== null) samples.push(landmarks(0.7, right, "Right"));
    t += 90;
    input.consume(
      {
        time: t,
        width: 640,
        height: 480,
        result: {
          landmarks: samples.map((s) => s.landmarks[0]),
          handedness: samples.map((s) => s.handedness[0]),
        },
      },
      t + 75,
    );
  }
  send(false, false);
  send(true, true);
  send(true, true);
  send(true, true, 0.28);
  assert.equal(pairs, 1);
  send(true, null, 0.24);
  send(true, null, 0.2);
  send(true, null, 0.15);
  assert.match(state, /Zoom paused/);
  send(false, null);
  send(true, null);
  send(true, null);
  send(true, null, 0.2);
  assert.match(state, /Zoom paused/);
  assert.equal(turns, 0);
  assert.equal(input.control, "");
  send(true, false, 0.16); // A visible open hand explicitly hands off.
  assert.equal(turns, 0);
  send(true, false, 0.19);
  assert.equal(turns, 1);
  send(true, true);
  send(true, true);
  assert.match(state, /Two hands engaged/);
  for (let frame = 0; frame < 6; frame++) send(null, null);
  send(true, null);
  send(true, null);
  assert.equal(
    input.control,
    "",
    "returning closed cannot resume a discarded grip",
  );
  send(false, null);
  send(true, null);
  send(true, null);
  const beforeDrag = turns;
  send(true, null, 0.32);
  assert.equal(
    turns,
    beforeDrag + 1,
    "a fresh one-hand grab works after both hands leave",
  );
});

test("wide spreads enlarge more within reach and reverse without scale drift", () => {
  const span = (width) => [
    { x: 0.5 - width / 2, y: 0.5 },
    { x: 0.5 + width / 2, y: 0.5 },
  ];
  const origin = { x: 0, y: 0 };
  const a = span(0.45),
    b = span(0.7),
    c = span(0.55);
  const zoom = (from, to, value) =>
    pairTransform(from, to, 1.5, 1, origin, value).zoom;
  const enlarged = zoom(a, b, 1);
  assert(enlarged > 2 && enlarged < 2.1);
  assert(Math.abs(zoom(b, a, enlarged) - 1) < 1e-9);
  assert(Math.abs(zoom(c, b, zoom(a, c, 1)) - enlarged) < 1e-9);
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
