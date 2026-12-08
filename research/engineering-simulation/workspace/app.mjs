import * as T from "./vendor/three/three.module.min.js";
import { gearbox, importedParts, moduleParts } from "./assemblies.mjs";
import { parseOBJ, maxBytes } from "./mesh.mjs";
import { HandInput } from "./hand-control.mjs";
import { FingertipZoom, HandView } from "./hand-view.mjs";
import { pairTransform } from "./screen-transform.mjs";
import { SpatialGrab } from "./xr-grab.mjs";
import { aircraftParts } from "./aircraft.mjs";

const el = (id) => document.getElementById(id);
const status = (text) => {
  el("status").textContent = text;
};
const stage = el("stage"),
  scene = new T.Scene(),
  camera = new T.PerspectiveCamera(40, 1, 0.01, 80);
const root = new T.Group(),
  content = new T.Group();
// Keep the same controls and handlers when switching assemblies or entering XR.
const toolsPanel = el("tools"),
  toolsButton = el("show-tools"),
  viewNav = el("view-nav");
const slots = [
  [el("camera"), document.querySelector("header")],
  [el("tracking"), document.querySelector("header")],
  [el("back"), viewNav],
  [el("fit"), viewNav],
  [document.querySelector(".bar"), toolsPanel],
  [el("timing"), toolsPanel],
  [document.querySelector(".work details"), toolsPanel],
  [el("xr"), toolsPanel],
].map(([node, destination]) => {
  const anchor = document.createComment(node.id || node.tagName);
  node.before(anchor);
  return { node, destination, anchor };
});
function setTools(open) {
  toolsButton.setAttribute("aria-expanded", String(open));
  toolsPanel.hidden = !open;
}
function layoutShowcase() {
  const enabled =
    lastMode === "aircraft" &&
    !xrSession &&
    !new URLSearchParams(location.search).has("trial");
  if (document.body.classList.contains("showcase") === enabled) return;
  document.body.classList.toggle("showcase", enabled);
  for (const { node, destination, anchor } of slots) {
    if (enabled) destination.append(node);
    else anchor.after(node);
  }
  viewNav.hidden = toolsButton.hidden = !enabled;
  el("fullscreen").hidden = !enabled || !document.fullscreenEnabled;
  setTools(!enabled);
  el("fit").textContent = enabled ? "Home" : "Fit view";
  el("fit").title = enabled
    ? "Return to the whole aircraft"
    : "Fit the assembly";
}
toolsButton.onclick = () => setTools(toolsPanel.hidden);
document.addEventListener("fullscreenchange", () => {
  el("fullscreen").textContent = document.fullscreenElement
    ? "Exit full screen"
    : "Enter full screen";
});
el("fullscreen").onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
    setTools(false);
    toolsButton.focus();
  } catch {
    status("The browser could not change full-screen mode.");
  }
};
document.addEventListener("keydown", (e) => {
  if (
    e.key === "Escape" &&
    document.body.classList.contains("showcase") &&
    !toolsPanel.hidden
  ) {
    setTools(false);
    toolsButton.focus();
  }
});
const feed = el("feed");
feed.addEventListener("resize", () => {
  if (feed.videoHeight)
    el("camera-preview").style.setProperty(
      "--feed-ratio",
      feed.videoWidth / feed.videoHeight,
    );
});
root.add(content);
scene.add(root);
scene.add(new T.HemisphereLight(0xedf9ff, 0x8caba4, 2.1));
for (const [x, y, z, intensity] of [
  [2, 4, 5, 3],
  [-3, 1, -2, 2],
]) {
  const light = new T.DirectionalLight(0xffffff, intensity);
  light.position.set(x, y, z);
  scene.add(light);
}
let renderer,
  revision = 0,
  request = 0,
  drive = null,
  currentRun = null,
  baselineRun = null,
  frames = null,
  started = null,
  isolated = false,
  selected = -1;
let baseScale = 1,
  zoom = 1,
  pointer = null,
  lastMode = "module",
  applying = false,
  xrSession = null,
  grasp = null;
const cameraHome = 2.6;
let renderingPreview = false,
  lastPreview = null;
let dirty = true,
  placeInXR = false;
let trialDraw;
let focusFlight = null;
const parentViews = new Map();
const touches = new Map();
let handTap = null;
let lastHandMove = -Infinity;
const hubOpen = () =>
  !!engine &&
  (content.children[selected]?.name === "Fan hub" ||
    content.children[selected]?.userData.inHub);
let inspecting = false,
  engine = null,
  dwell = null,
  pointed = false,
  pinchHold = null;
const removed = new Set();
const v = new T.Vector3(),
  ray = new T.Raycaster();
const markers = [];
const drawn = {
  position: new T.Vector3(),
  rotation: new T.Quaternion(),
  scale: new T.Vector3(),
};
let drawnAssembly = null;
function buildMarkers() {
  markers.length = 0;
  el("engine-targets").replaceChildren();
  for (const shell of content.children.filter((p) => p.userData.engineShell)) {
    const button = document.createElement("button");
    button.textContent = shell.name.replace(" exterior", "");
    button.title = "Inspect " + shell.name;
    button.onclick = () => choosePart(shell);
    el("engine-targets").append(button);
    const anchor = shell.geometry.boundingBox.getCenter(new T.Vector3());
    markers.push({ shell, button, anchor, screen: new T.Vector3() });
  }
}
function renderView() {
  renderer.render(scene, camera);
  drawnAssembly = content.children[0];
  drawn.position.copy(root.position);
  drawn.rotation.copy(root.quaternion);
  drawn.scale.copy(root.scale);
  const overlay = el("engine-targets");
  overlay.hidden = inspecting || !!xrSession || !markers.length;
  if (overlay.hidden) return;
  const width = stage.clientWidth,
    height = stage.clientHeight;
  for (const m of markers)
    m.screen.copy(m.anchor).applyMatrix4(m.shell.matrixWorld).project(camera);
  for (const [i, m] of markers.entries()) {
    const p = m.screen;
    const other = markers[1 - i]?.screen;
    const left = other && (p.x < other.x || (p.x === other.x && i === 0));
    m.button.hidden =
      Math.abs(p.x) > 1 || Math.abs(p.y) > 1 || Math.abs(p.z) > 1;
    const x = (0.5 + p.x / 2) * width;
    const labelX = left ? `calc(${x - 5}px - 100%)` : `${x + 5}px`;
    m.button.style.transform = `translate(clamp(4px,${labelX},calc(${width - 4}px - 100%)),${(0.5 - p.y / 2) * height}px) translateY(-50%)`;
  }
}
function reportHand(text) {
  const status = el("tracking");
  const button = el("camera");
  const label = hand.active ? "Stop camera" : "Start camera";
  if (status.textContent !== text) status.textContent = text;
  if (button.textContent !== label) button.textContent = label;
}
function hitPart(raycaster) {
  // The hand renderer can be between two confirmed poses when the user
  // points or clicks. Intersect the transform actually drawn in the canvas.
  const between =
    !xrSession &&
    drawnAssembly === content.children[0] &&
    (!drawn.position.equals(root.position) ||
      !drawn.rotation.equals(root.quaternion) ||
      !drawn.scale.equals(root.scale));
  const saved = between && [
    root.position.clone(),
    root.quaternion.clone(),
    root.scale.clone(),
  ];
  if (between) {
    root.position.copy(drawn.position);
    root.quaternion.copy(drawn.rotation);
    root.scale.copy(drawn.scale);
  }
  root.updateMatrixWorld(true);
  try {
    const hits = raycaster.intersectObjects(
      content.children.filter(
        (p) =>
          p.visible &&
          (!engine || p.userData.insert) &&
          (!hubOpen() || p.userData.inHub),
      ),
      true,
    );
    const focused = content.children[selected];
    const leaf = focused?.userData.insert && focused.name !== "Fan hub";
    const hit = (leaf && hits.find((h) => h.object === focused)) || hits[0];
    let part = hit?.object;
    while (part && part.parent !== content) part = part.parent;
    return part ?? null;
  } finally {
    if (saved) {
      root.position.copy(saved[0]);
      root.quaternion.copy(saved[1]);
      root.scale.copy(saved[2]);
      root.updateMatrixWorld(true);
    }
  }
}
function pick(raycaster) {
  const part = hitPart(raycaster);
  if (part) choosePart(part);
  return !!part;
}
function screenHit(x, y) {
  ray.setFromCamera(new T.Vector2(x * 2 - 1, 1 - y * 2), camera);
  return hitPart(ray);
}
function aim(
  frame,
  grab,
  holding,
  slot,
  soleGrip,
  releasedIndex,
  oneVisible,
  palm,
) {
  const cursor = el(slot ? "aim-other" : "aim");
  const dot = el(slot ? "feed-right" : "feed-left");
  dot.hidden = !frame;
  if (frame) {
    dot.style.left = frame.x * 100 + "%";
    dot.style.top = frame.y * 100 + "%";
  }
  cursor.hidden = !frame;
  delete cursor.dataset.part;
  cursor.classList.toggle("holding", Boolean(holding));
  if (cursor.hidden) {
    if (handTap?.slot === slot) handTap = null;
    if (pinchHold?.slot === slot) pinchHold = null;
    return;
  }
  const diameter = holding
    ? 16
    : 16 + 14 * T.MathUtils.clamp((frame.aperture - 0.24) / 0.5, 0, 1);
  cursor.style.width = cursor.style.height = diameter + "px";
  cursor.style.left = 100 * frame.x + "%";
  cursor.style.top = 100 * frame.y + "%";
  if (handTap?.slot === slot) {
    const moved = Math.hypot(frame.x - handTap.x, frame.y - handTap.y);
    const px = palm.x - handTap.palmX,
      py = palm.y - handTap.palmY;
    const palmTravel = Math.hypot(px, py);
    // A fingertip shifts as it closes. Coherent fingertip and palm travel
    // identifies a small deliberate drag sooner than cursor distance alone.
    const dragging =
      palmTravel > 0.025 ||
      (palmTravel > 0.01 &&
        ((frame.x - handTap.x) * px + (frame.y - handTap.y) * py) / palmTravel >
          0.01);
    if (!holding) {
      const tap = handTap;
      handTap = null;
      // Fingertips separate on release, moving their midpoint. Use the
      // confirmed target while held. Missing/ambiguous readings cancel.
      if (
        releasedIndex &&
        palmTravel < 0.018 &&
        performance.now() - tap.start <= 520 &&
        tap.part.visible &&
        tap.part.parent === content
      ) {
        choosePart(tap.part);
      }
    } else if (
      !soleGrip ||
      !oneVisible ||
      dragging ||
      moved > 0.035 ||
      performance.now() - handTap.start > 520
    ) {
      const tap = handTap;
      handTap = null;
      if (soleGrip && oneVisible && (tap.dx || tap.dy))
        handMotion(tap.dx, tap.dy, "index");
    }
  }
  if (
    grab &&
    !pointer &&
    !xrSession &&
    (el("mode").value === "Pick part" || lastMode === "aircraft")
  ) {
    ray.setFromCamera(new T.Vector2(2 * frame.x - 1, 1 - 2 * frame.y), camera);
    const part = hitPart(ray);
    if (part?.userData.fastener && oneVisible)
      pinchHold = { part, slot, start: performance.now() };
    else if (part && el("mode").value === "Pick part") choosePart(part);
    else if (part && oneVisible && lastMode === "aircraft")
      handTap = {
        part,
        slot,
        x: frame.x,
        y: frame.y,
        palmX: palm.x,
        palmY: palm.y,
        start: performance.now(),
        dx: 0,
        dy: 0,
      };
  }
  if (pinchHold?.slot === slot) {
    if (
      !holding &&
      releasedIndex &&
      !pinchHold.done &&
      performance.now() - pinchHold.start <= 520 &&
      pinchHold.part.visible &&
      pinchHold.part.parent === content
    ) {
      choosePart(pinchHold.part);
    }
    if (
      !holding ||
      !oneVisible ||
      !soleGrip ||
      (!pinchHold.done && screenHit(frame.x, frame.y) !== pinchHold.part)
    )
      pinchHold = null;
    else if (!pinchHold.done && performance.now() - pinchHold.start >= 650) {
      toggleScrew(pinchHold.part);
      pinchHold.done = true;
    }
  }
  const candidate =
    handTap?.slot === slot
      ? handTap
      : pinchHold?.slot === slot
        ? pinchHold
        : null;
  if (candidate) cursor.dataset.part = candidate.part.name;
}
const hand = new HandInput(
  el("feed"),
  reportHand,
  (dx, dy, finger) => {
    if (!pointer) handMotion(dx, dy, finger);
  },
  aim,
  (text) => {
    el("timing").textContent = text;
  },
  transformPair,
);
hand.fastNavigation = () =>
  !pointer && !xrSession && el("mode").value !== "Pick part";
hand.canResumeNavigation = () =>
  hand.fastNavigation() && !handTap && !pinchHold;
const handView = new HandView();
const fingertipZoom = new FingertipZoom();
let zoomAnchor = null;
let returnLatched = null;
function inspectHand(gesture, time, side) {
  const cursor = el(side === "Right" ? "aim-other" : "aim");
  for (const id of ["aim", "aim-other"])
    el(id).classList.remove("pointing", "returning");
  if (pointer || xrSession || !gesture?.point) {
    dwell = null;
    pointed = false;
    returnLatched = null;
    if (gesture?.scale && gesture.scale !== 1) focusFlight = null;
    if (!pointer && !xrSession && gesture?.scale) {
      if (zoomAnchor && zoomAnchor.side !== side) {
        fingertipZoom.cancel();
        zoomAnchor = null;
      }
      if (gesture.scale !== 1) zoomAnchor ??= { ...gesture.anchor, side };
      fingertipZoom.add(zoom, gesture.scale, performance.now());
    } else {
      fingertipZoom.cancel();
      zoomAnchor = null;
    }
    return;
  }
  fingertipZoom.cancel();
  zoomAnchor = null;
  if (focusFlight || returnLatched === side) return;
  if (
    pointed &&
    Math.hypot(gesture.point.x - pointed.x, gesture.point.y - pointed.y) < 0.08
  )
    return;
  if (pointed) {
    pointed = false;
    dwell = null;
  }
  const point = gesture.point;
  const box = stage.getBoundingClientRect();
  const surface = document.elementFromPoint(
    box.left + point.x * box.width,
    box.top + point.y * box.height,
  );
  const nav = surface?.closest("#view-nav button");
  const badge = markers.find((m) => m.button === surface);
  if (!nav && !badge && surface !== renderer.domElement) {
    dwell = null;
    return;
  }
  const part = nav ? null : (badge?.shell ?? screenHit(point.x, point.y));
  const action = nav || (!part && inspecting ? el("back") : null);
  const target = action || part;
  if (!target) {
    dwell = null;
    return;
  }
  const duration = action ? 800 : 250;
  if (
    target !== dwell?.target ||
    side !== dwell.side ||
    time - dwell.last > 200 ||
    Math.hypot(point.x - dwell.x, point.y - dwell.y) > (action ? 0.032 : 0.024)
  )
    dwell = { target, side, time, x: point.x, y: point.y, samples: 0 };
  dwell.samples++;
  dwell.last = time;
  cursor.classList.add("pointing");
  cursor.dataset.part = action ? action.textContent : part.name;
  if (action) cursor.classList.add("returning");
  cursor.style.setProperty(
    "--hold",
    Math.min(100, (100 * (time - dwell.time)) / duration) + "%",
  );
  if (time - dwell.time >= duration && dwell.samples >= 3) {
    if (action) {
      action.click();
      returnLatched = side;
    } else choosePart(part);
    pointed = point;
    dwell = null;
  }
}
hand.confirmedView = () => {
  if (!hand.control || pointer || xrSession) return "";
  if (hand.control.includes("+")) return hand.control;
  const mode = hand.control.endsWith("middle") ? "Move" : el("mode").value;
  return mode === "Orbit" ||
    mode === "Move" ||
    (lastMode === "aircraft" && mode === "Scale")
    ? hand.control + mode
    : "";
};
function handMotion(dx, dy, finger) {
  if (pinchHold) return;
  if (handTap) {
    handTap.dx += dx;
    handTap.dy += dy;
    return;
  }
  const mode = finger === "middle" ? "Move" : el("mode").value;
  // About 213 degrees across the full camera width for a one-hand orbit.
  // The controller reports 1.65 times normalized palm travel. For pan,
  // restore viewport fractions so a horizontal and vertical drag both
  // keep pace with the hand on this particular screen.
  const gain = mode === "Orbit" ? 0.5625 : mode === "Move" ? 1 / 1.65 : 1;
  if (!renderingPreview) lastHandMove = performance.now();
  motion(dx * gain, dy * gain, mode);
}
function transformPair(before, after, touch = false) {
  if ((pointer && !touch) || xrSession) return;
  focusFlight = null;
  const height =
    2 *
    (camera.position.z - root.position.z) *
    Math.tan(T.MathUtils.degToRad(camera.fov / 2));
  const next = pairTransform(
    before,
    after,
    camera.aspect,
    height,
    root.position,
    zoom,
    touch,
  );
  if (!next) return;
  if (!renderingPreview && !touch) lastHandMove = performance.now();
  setZoom(next.zoom);
  root.position.x = limitPan(next.x, root.position.x);
  root.position.y = limitPan(next.y, root.position.y);
  root.rotateOnWorldAxis(new T.Vector3(0, 0, 1), next.angle);
}
function limitPan(value, current) {
  const limit =
    lastMode === "aircraft"
      ? 2 * Math.max(1, zoom) * Math.max(1, camera.aspect)
      : 2;
  return T.MathUtils.clamp(
    value,
    Math.min(-limit, current),
    Math.max(limit, current),
  );
}
function motion(dx, dy, mode = el("mode").value) {
  if (mode === "Pick part") return;
  focusFlight = null;
  dirty = true;
  if (mode === "Scale") setZoom(zoom * Math.exp(-dy * 3));
  else if (mode === "Move") {
    const height =
      2 *
      (camera.position.z - root.position.z) *
      Math.tan(T.MathUtils.degToRad(camera.fov / 2));
    root.position.x = limitPan(
      root.position.x + dx * height * camera.aspect,
      root.position.x,
    );
    root.position.y = limitPan(root.position.y - dy * height, root.position.y);
  } else {
    root.rotateOnWorldAxis(new T.Vector3(0, 1, 0), dx * 4);
    root.rotateOnWorldAxis(new T.Vector3(1, 0, 0), dy * 4);
  }
}
function setZoom(value) {
  fingertipZoom.cancel();
  zoomAnchor = null;
  applyZoom(value);
}
function zoomAt(value, point) {
  const before = zoom;
  applyZoom(value);
  if (!point || zoom === before) return;
  // Any point on the cursor ray has the same projected position. Scale
  // around its intersection with the assembly's pan plane.
  const height =
    2 *
    (camera.position.z - root.position.z) *
    Math.tan(T.MathUtils.degToRad(camera.fov / 2));
  const x = (point.x - 0.5) * height * camera.aspect,
    y = (0.5 - point.y) * height;
  root.position.x = x + ((root.position.x - x) * zoom) / before;
  root.position.y = y + ((root.position.y - y) * zoom) / before;
}
function applyZoom(value) {
  dirty = true;
  zoom = T.MathUtils.clamp(value, 0.12, 16);
  const label = Math.round(100 * zoom) + "%";
  if (!renderingPreview && el("zoom").textContent !== label)
    el("zoom").textContent = label;
  root.scale.setScalar(
    baseScale * zoom * (renderer?.xr.isPresenting ? 0.32 : 1),
  );
}
function currentView() {
  return {
    pivot: content.position.clone(),
    rotation: root.quaternion.clone(),
    scale: root.scale.x,
    position: root.position.clone(),
    zoom,
    isolated,
    aspect: camera.aspect,
  };
}
function flightStart(animate) {
  return (
    animate &&
    !xrSession &&
    !matchMedia("(prefers-reduced-motion: reduce)").matches && {
      ...currentView(),
      start: performance.now(),
    }
  );
}
function fit(part, animate = false) {
  const from = flightStart(animate);
  focusFlight = null;
  grasp?.clear();
  // Measure in assembly coordinates so edits to view scale never change the geometry or solver.
  content.position.set(0, 0, 0);
  const box = new T.Box3();
  for (const obj of part
    ? [part]
    : content.children.filter((p) => !p.userData.insert)) {
    if (!obj.geometry.boundingBox) obj.geometry.computeBoundingBox();
    obj.updateMatrix();
    box.union(obj.geometry.boundingBox.clone().applyMatrix4(obj.matrix));
  }
  if (box.isEmpty()) return;
  content.position.copy(box.getCenter(v)).negate();
  const size = box.getSize(v).length();
  baseScale = 1.6 / Math.max(size, 1e-9);
  if (lastMode === "aircraft" && !part)
    baseScale *= Math.min(1.42, camera.aspect * 1.18);
  root.position.set(0, 0, 0);
  if (renderer?.xr.isPresenting) placeInXR = true;
  if (lastMode === "aircraft") {
    if (engine) {
      const winding = part?.name.startsWith("Display winding ");
      root.rotation.set(0.18, winding ? 0.85 : Math.PI / 2 - 0.12, -0.1);
    } else if (!part) root.rotation.set(-0.66, 0.32, -0.33);
  } else if (lastMode === "file" || lastMode === "glider")
    root.rotation.set(0.82, -0.57, -0.12);
  else root.rotation.set(-0.35, 0.25, 0.05);
  setZoom(1);
  if (from) startFlight(from);
  if (!part || lastMode !== "aircraft") hand.release();
}
function startFlight(from) {
  focusFlight = { ...from, to: currentView() };
  flyToPart(from.start);
}
function restoreView(view) {
  const from = flightStart(true);
  focusFlight = null;
  content.position.copy(view.pivot);
  root.position.copy(view.position);
  root.quaternion.copy(view.rotation);
  baseScale = view.scale / view.zoom;
  if (!inspecting && view.aspect !== camera.aspect) {
    baseScale *=
      Math.min(1.42, camera.aspect * 1.18) / Math.min(1.42, view.aspect * 1.18);
    root.position.x *= camera.aspect / view.aspect;
  }
  setZoom(view.zoom);
  if (from) startFlight(from);
}
function flyToPart(time) {
  const f = focusFlight;
  if (!f) return;
  const t = T.MathUtils.smootherstep((time - f.start) / 420, 0, 1);
  const scale = f.scale * Math.pow(f.to.scale / f.scale, t);
  baseScale = scale / zoom;
  const ratio = f.scale / f.to.scale;
  const pan =
    Math.abs(1 - ratio) < 0.001 ? t : (1 - f.scale / scale) / (1 - ratio);
  content.position.lerpVectors(f.pivot, f.to.pivot, pan);
  root.position.lerpVectors(f.position, f.to.position, t);
  root.quaternion.slerpQuaternions(f.rotation, f.to.rotation, t);
  root.scale.setScalar(scale);
  dirty = true;
  if (t === 1) focusFlight = null;
}
function parentPart(part) {
  if (!part?.userData.insert) return null;
  return content.children.find((p) =>
    part.userData.inHub
      ? p.name === "Fan hub" &&
        p.userData.engineName === part.userData.engineName
      : p.name === part.userData.engineName,
  );
}
function choosePart(part, restore = null) {
  const i = content.children.indexOf(part);
  if (lastMode === "aircraft" && !xrSession) {
    const previous = content.children[selected] ?? null;
    const parents = new Set([null]);
    for (let p = parentPart(part); p; p = parentPart(p)) parents.add(p);
    if (parents.has(previous) && previous !== part)
      parentViews.set(previous, focusFlight?.to ?? currentView());
    for (const p of parentViews.keys())
      if (!parents.has(p)) parentViews.delete(p);
    isolated = restore?.isolated ?? false;
    inspecting = true;
    if (part.userData.engineShell) engine = part;
    else if (!part.userData.insert) engine = null;
    else
      engine = content.children.find(
        (p) => p.name === part.userData.engineName,
      );
    updatePartOptions();
    select(i);
    if (restore) restoreView(restore);
    else fit(framingPart(part), true);
    status(
      engine
        ? "Illustrative cutaway · " +
            engine.name +
            " / " +
            (part === engine ? "Display fan" : part.name)
        : "Exterior inspection · " + part.name,
    );
  } else select(i);
}
function framingPart(part) {
  return engine && part === engine
    ? content.children.find(
        (p) =>
          p.userData.engineName === engine.name && p.name === "Display ring",
      )
    : part;
}
function toggleScrew(part) {
  if (!engine || !part?.userData.fastener) return;
  const key = engine.name + part.name;
  const delta = new T.Vector3(1.3, 0.8, 1.8).applyQuaternion(part.quaternion);
  if (removed.delete(key)) part.position.sub(delta);
  else {
    removed.add(key);
    part.position.add(delta);
  }
  select(content.children.indexOf(part));
  status(
    part.name +
      (removed.has(key)
        ? " removed · display insert"
        : " restored · display insert"),
  );
}
function select(index) {
  dirty = true;
  selected = index;
  el("under-pointer").hidden = true;
  el("part").value = String(index);
  const part = content.children[index];
  const insideHub = hubOpen();
  const showingHub = part?.name === "Fan hub";
  for (const [i, p] of content.children.entries()) {
    const hubChild = showingHub && p.userData.inHub;
    const inSelection =
      engine &&
      (part === engine || hubChild) &&
      p.userData.engineName === engine.name;
    p.visible =
      (!p.userData.insert || p.userData.engineName === engine?.name) &&
      (!isolated || i === index || inSelection);
    if (p.userData.inHub && !insideHub) p.visible = false;
    if (lastMode === "aircraft") {
      const ghost =
        inspecting &&
        (engine
          ? !p.userData.insert ||
            (insideHub && !p.userData.inHub) ||
            (part?.userData.insert && !hubChild && i !== index)
          : i !== index);
      p.traverse((child) => {
        child.material.opacity = ghost
          ? p === engine
            ? 0.12
            : engine && !p.userData.insert
              ? 0.022
              : 0.075
          : (child.userData.opacity ?? 1);
        child.material.transparent = child.material.opacity < 1;
        child.material.depthWrite = !ghost;
        child.renderOrder = ghost ? -1 : 0;
      });
    }
    p.material.emissive.setHex(i === index ? 0x2c3833 : 0);
  }
  el("focus").disabled = el("isolate").disabled = index < 0;
  el("isolate").textContent = isolated ? "Show all" : "Isolate";
  el("screw").hidden = !content.children[index]?.userData.fastener;
  el("back").hidden = !inspecting;
  if (lastMode === "aircraft") {
    el("source").textContent = engine
      ? "F-22 Raptor / illustrative fan cutaway"
      : inspecting
        ? "F-22 Raptor / exterior"
        : "Blender exterior";
    el("name").textContent = inspecting
      ? (content.children[index]?.name ?? "F-22 Raptor")
      : "F-22 Raptor";
  }
  el("screw").textContent = removed.has(
    engine?.name + content.children[index]?.name,
  )
    ? "Restore display screw"
    : "Remove display screw";
}
const runRates = [["Sun", "sun"], ["Carrier", "carrier"], ["Planet spin", "planet_absolute"]];
const rpmFormat = new Intl.NumberFormat(undefined, { maximumSignificantDigits: 6 });
function renderComparison() {
  const table = el("run-comparison"), body = table.tBodies[0];
  el("pin-run").disabled = !currentRun || baselineRun === currentRun;
  el("clear-baseline").hidden = !baselineRun;
  table.hidden = !baselineRun;
  body.replaceChildren();
  if (!baselineRun) return;
  for (const [label, field] of runRates) {
    const row = body.insertRow(), name = document.createElement("th");
    name.scope = "row";
    name.textContent = label;
    row.append(name);
    const baseline = baselineRun[field].rpm;
    row.insertCell().textContent = rpmFormat.format(baseline);
    row.insertCell().textContent = currentRun ? rpmFormat.format(currentRun[field].rpm) : "—";
    const delta = currentRun ? currentRun[field].rpm - baseline : null;
    row.insertCell().textContent = delta === null ? "—" : (delta > 0 ? "+" : "") + rpmFormat.format(delta);
  }
}
el("pin-run").onclick = () => {
  if (currentRun) baselineRun = currentRun;
  renderComparison();
};
el("clear-baseline").onclick = () => {
  baselineRun = null;
  renderComparison();
};
function clearSimulation() {
  dirty = true;
  request++;
  started = null;
  frames = null;
  currentRun = null;
  renderComparison();
  drive?.reset();
  el("time").disabled = true;
  el("time").value = "0";
}
function dispose(parts) {
  const textures = new Set();
  for (const part of parts)
    part.traverse((p) => {
      p.geometry?.dispose();
      for (const tex of [
        p.material?.map,
        p.material?.normalMap,
        p.material?.roughnessMap,
        p.material?.metalnessMap,
      ])
        if (tex) textures.add(tex);
      p.material?.dispose();
    });
  for (const tex of textures) tex.dispose();
}
function updatePartOptions() {
  el("part").replaceChildren(new Option("Choose a part", "-1"));
  const groups = new Map();
  for (const [i, p] of content.children.entries()) {
    if (p.userData.insert && p.userData.engineName !== engine?.name) continue;
    let parent = el("part");
    if (lastMode === "aircraft") {
      const group = p.userData.insert
        ? "Illustrative fan cutaway"
        : "Aircraft exterior";
      if (!groups.has(group)) {
        const opt = document.createElement("optgroup");
        opt.label = group;
        parent.append(opt);
        groups.set(group, opt);
      }
      parent = groups.get(group);
    }
    parent.append(new Option(p.name, String(i)));
  }
}
function install(parts, title, kind, newDrive = null) {
  if (!parts.length) throw Error("Assembly is empty.");
  baselineRun = null;
  clearSimulation();
  drive = newDrive;
  hand.release();
  dispose(content.children);
  content.clear();
  content.add(...parts);
  el("name").textContent = title;
  el("source").textContent =
    kind === "aircraft"
      ? "Blender exterior · interactive showcase"
      : kind === "file"
        ? "Local mesh · visual inspection"
        : kind === "glider"
          ? "Example assembly · visual inspection"
          : "Hardware reference";
  el("sim").hidden = !drive;
  el("model").querySelector('[value="file"]')?.remove();
  if (kind === "file") el("model").add(new Option(title, "file"));
  el("model").value = lastMode = kind;
  layoutShowcase();
  hand.inspect = kind === "aircraft" ? inspectHand : null;
  inspecting = false;
  engine = null;
  updatePartOptions();
  buildMarkers();
  dwell = null;
  pointed = false;
  pinchHold = null;
  removed.clear();
  parentViews.clear();
  clearTimeout(pointer?.timer);
  pointer = null;
  touches.clear();
  isolated = false;
  select(-1);
  fit();
  status(
    parts.length +
      " parts · " +
      (kind === "aircraft"
        ? "Click an engine exterior to explore the fan cutaway."
        : drive
          ? "Choose a sun speed to simulate."
          : "Select a part to inspect."),
  );
}
async function load(kind, file) {
  const current = ++revision;
  clearSimulation();
  applying = true;
  try {
    let parts,
      title,
      gear = null;
    if (kind === "aircraft") {
      parts = await aircraftParts();
      title = "F-22 Raptor";
    } else if (kind === "file") {
      if (!file || file.size > maxBytes)
        throw Error("Choose an OBJ file under 12 MiB.");
      const parsed = parseOBJ(await file.text());
      if (current !== revision) return;
      parts = importedParts(parsed);
      title = file.name;
    } else if (kind === "glider") {
      const response = await fetch("./desk-glider.obj");
      if (!response.ok) throw Error("Example assembly unavailable.");
      parts = importedParts(parseOBJ(await response.text()));
      title = "Desk glider";
    } else if (kind === "gear") {
      gear = gearbox();
      parts = gear.parts;
      title = "Planetary drive";
    } else {
      parts = await moduleParts();
      title = "Finger module";
    }
    if (current !== revision) {
      dispose(parts);
      return;
    }
    install(parts, title, kind, gear);
  } catch (error) {
    if (current === revision) {
      if (kind === "aircraft" && !content.children.length) {
        await load("module");
        if (revision === current + 1) status(error.message);
        return;
      }
      el("model").value = lastMode;
      status(error.message);
    }
  } finally {
    if (current === revision) applying = false;
  }
}
el("model").onchange = () => load(el("model").value);
el("file").onchange = (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (file) load("file", file);
};
el("part").onchange = () => {
  const i = Number(el("part").value);
  if (i < 0) el("fit").click();
  else choosePart(content.children[i]);
};
el("focus").onclick = () =>
  lastMode === "aircraft"
    ? choosePart(content.children[selected])
    : fit(content.children[selected]);
el("screw").onclick = () => toggleScrew(content.children[selected]);
el("back").onclick = () => {
  const parent = parentPart(content.children[selected]);
  const saved = parentViews.get(parent);
  if (parent) choosePart(parent, saved);
  else showOverview(saved);
};
el("isolate").onclick = () => {
  isolated = !isolated;
  select(selected);
  fit(isolated || inspecting ? framingPart(content.children[selected]) : null);
};
el("fit").onclick = () => showOverview();
function showOverview(saved) {
  parentViews.clear();
  engine = null;
  updatePartOptions();
  inspecting = false;
  pinchHold = null;
  if (lastMode === "aircraft")
    status(
      "Choose an exterior surface. The engine exteriors open an illustrative cutaway.",
    );
  isolated = false;
  select(-1);
  if (saved) {
    hand.release();
    restoreView(saved);
  } else fit();
}
el("mode").onchange = () => {
  hand.release();
  const hints = {
    Orbit: "Drag to orbit.",
    Move: "Drag to move the assembly.",
    Scale: "Drag upward to enlarge the assembly.",
    "Pick part": "Click a part, or aim and pinch with the camera on.",
  };
  reportHand(
    hand.active ? "Open your hand, then pinch." : hints[el("mode").value],
  );
};
el("rpm").oninput = () => {
  clearSimulation();
  status("Speed changed. Run to calculate a new result.");
};
el("solve").onclick = async () => {
  if (!drive || applying) return;
  clearSimulation();
  const serial = request,
    rpm = el("rpm").valueAsNumber;
  if (!Number.isFinite(rpm) || Math.abs(rpm) > 600) {
    status("Enter a speed from −600 to 600 rpm.");
    return;
  }
  try {
    const r = await fetch("./reference?sun_rpm=" + encodeURIComponent(rpm));
    if (!r.ok) throw Error("Could not verify the calculation.");
    const receipt = await r.json();
    if (serial !== request) return;
    if (
      receipt.kind !== "planetary-kinematics" ||
      receipt.scenario.drive.sun_rpm !== rpm ||
      receipt.physical_validation !== false ||
      receipt.scenario.drive.ring_rpm !== 0 ||
      receipt.result.rates?.sun?.rpm !== rpm ||
      !runRates.every(([, field]) => Number.isFinite(receipt.result.rates?.[field]?.rpm))
    )
      throw Error("Unexpected simulation receipt.");
    frames = receipt.result.scene.frames;
    currentRun = receipt.result.rates;
    renderComparison();
    el("time").disabled = false;
    started = performance.now();
    status(
      "Carrier " +
        receipt.result.rates.carrier.rpm +
        " rpm · planet spin " +
        receipt.result.rates.planet_absolute.rpm +
        " rpm · analytical reference",
    );
  } catch (error) {
    if (serial === request) status(error.message);
  }
};
el("time").oninput = () => {
  started = null;
  if (frames) {
    drive.pose(frames[Number(el("time").value)]);
    dirty = true;
  }
};
el("camera").onclick = () => {
  if (hand.active) {
    hand.stop();
    reportHand("Camera off.");
  } else {
    hand.start();
    reportHand("Waiting for camera…");
  }
};
function shutdownCamera() {
  clearTimeout(pointer?.timer);
  pointer = null;
  touches.clear();
  hand.stop();
  reportHand("Camera off. Mouse control available.");
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) shutdownCamera();
});
window.addEventListener("pagehide", shutdownCamera);
function controls(canvas) {
  canvas.oncontextmenu = (e) => {
    if (lastMode === "aircraft") e.preventDefault();
  };
  const touchPoint = (e) => {
    const rect = canvas.getBoundingClientRect();
    return {
      x: (e.clientX - rect.left) / rect.width,
      y: (e.clientY - rect.top) / rect.height,
      clientX: e.clientX,
      clientY: e.clientY,
    };
  };
  canvas.onpointerdown = (e) => {
    if (
      e.pointerType === "touch" &&
      lastMode === "aircraft" &&
      (!pointer || touches.size)
    ) {
      touches.set(e.pointerId, touchPoint(e));
      canvas.setPointerCapture(e.pointerId);
      if (touches.size >= 2) {
        clearTimeout(pointer?.timer);
        pointer = { pair: true };
        focusFlight = null;
        hand.release();
        return;
      }
    }
    if (pointer) return;
    focusFlight = null;
    hand.release();
    pointer = { id: e.pointerId, x: e.clientX, y: e.clientY, travel: 0 };
    pointer.originX = e.clientX;
    pointer.originY = e.clientY;
    if (
      lastMode === "aircraft" &&
      e.pointerType === "mouse" &&
      (e.button === 1 || e.button === 2)
    ) {
      pointer.dragOnly = true;
      pointer.mode = "Move";
      canvas.setPointerCapture(e.pointerId);
      return;
    }
    const rect = canvas.getBoundingClientRect();
    const part = screenHit(
      (e.clientX - rect.left) / rect.width,
      (e.clientY - rect.top) / rect.height,
    );
    pointer.part = part;
    if (part?.userData.fastener) {
      const press = pointer;
      press.screw = true;
      press.timer = setTimeout(() => {
        if (
          pointer === press &&
          press.travel < 4 &&
          part.parent === content &&
          part.visible
        ) {
          press.handled = true;
          toggleScrew(part);
        }
      }, 650);
    }
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (touches.has(e.pointerId)) {
      const before = [...touches.values()];
      touches.set(e.pointerId, touchPoint(e));
      if (pointer?.pair) {
        if (touches.size === 2)
          transformPair(before, [...touches.values()], true);
        return;
      }
    }
    if (pointer?.id !== e.pointerId) {
      if (
        !pointer &&
        lastMode === "aircraft" &&
        !hand.control &&
        !focusFlight
      ) {
        const rect = canvas.getBoundingClientRect();
        const part = screenHit(
          (e.clientX - rect.left) / rect.width,
          (e.clientY - rect.top) / rect.height,
        );
        const hint = el("under-pointer");
        hint.hidden = !part;
        if (part && hint.textContent !== part.name)
          hint.textContent = part.name;
        canvas.style.cursor = part ? "pointer" : "grab";
      }
      return;
    }
    pointer.travel = Math.max(
      pointer.travel,
      Math.hypot(e.clientX - pointer.originX, e.clientY - pointer.originY),
    );
    if ((!pointer.dragOnly && pointer.travel < 4) || pointer.handled) return;
    motion(
      (e.clientX - pointer.x) / canvas.clientWidth,
      (e.clientY - pointer.y) / canvas.clientHeight,
      pointer.mode,
    );
    pointer.x = e.clientX;
    pointer.y = e.clientY;
  };
  canvas.onpointerleave = () => {
    el("under-pointer").hidden = true;
  };
  function endTouch(id) {
    if (!touches.delete(id) || !pointer?.pair) return false;
    if (touches.size === 1) {
      const [[remaining, p]] = touches;
      pointer = {
        id: remaining,
        x: p.clientX,
        y: p.clientY,
        originX: p.clientX,
        originY: p.clientY,
        travel: 0,
        dragOnly: true,
      };
    } else if (!touches.size) pointer = null;
    return true;
  }
  canvas.onpointerup = (e) => {
    if (endTouch(e.pointerId)) return;
    if (pointer?.id !== e.pointerId) return;
    clearTimeout(pointer.timer);
    if (
      pointer.travel < 4 &&
      !pointer.handled &&
      pointer.part?.parent === content &&
      pointer.part.visible
    )
      choosePart(pointer.part);
    pointer = null;
    hand.release();
  };
  canvas.onpointercancel = canvas.onlostpointercapture = (e) => {
    if (endTouch(e.pointerId) || pointer?.id !== e.pointerId) return;
    clearTimeout(pointer?.timer);
    pointer = null;
    hand.release();
  };
  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      focusFlight = null;
      const rect = canvas.getBoundingClientRect();
      const pixels =
        e.deltaY *
        (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? rect.height : 1);
      const next = zoom * Math.exp(-pixels * 0.0015);
      if (lastMode === "aircraft" && !xrSession) {
        fingertipZoom.cancel();
        zoomAnchor = null;
        zoomAt(next, {
          x: (e.clientX - rect.left) / rect.width,
          y: (e.clientY - rect.top) / rect.height,
        });
      } else setZoom(next);
    },
    { passive: false },
  );
}
async function init() {
  renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
  let nativeRatio = Math.min(1.75, devicePixelRatio),
    workingRatio = nativeRatio;
  let reduced = false;
  renderer.setPixelRatio(nativeRatio);
  renderer.setClearColor(0, 0);
  renderer.xr.enabled = true;
  renderer.xr.setReferenceSpaceType("local");
  const hands = [renderer.xr.getController(0), renderer.xr.getController(1)];
  grasp = new SpatialGrab(root);
  scene.add(...hands);
  for (const controller of hands) {
    controller.addEventListener("selectstart", () => {
      if (!xrSession || !controller.visible) return;
      const r = new T.Raycaster();
      r.ray.origin.setFromMatrixPosition(controller.matrixWorld);
      r.ray.direction.set(0, 0, -1).transformDirection(controller.matrixWorld);
      if (pick(r) || grasp.held.size) grasp.start(controller);
    });
    controller.addEventListener("selectend", () => grasp.end(controller));
    controller.addEventListener("disconnected", () => grasp.clear());
  }
  document.addEventListener("beforexrselect", (e) => {
    if (e.target.closest?.("aside,header,.bar")) e.preventDefault();
  });
  stage.prepend(renderer.domElement);
  controls(renderer.domElement);
  function resize() {
    if (renderer.xr.isPresenting || stage.clientHeight === 0) return;
    dirty = true;
    nativeRatio = Math.min(1.75, devicePixelRatio);
    workingRatio = Math.min(
      nativeRatio,
      Math.sqrt(900000 / (stage.clientWidth * stage.clientHeight)),
    );
    const previousAspect = camera.aspect;
    camera.aspect = stage.clientWidth / stage.clientHeight;
    if (
      lastMode === "aircraft" &&
      !inspecting &&
      camera.aspect !== previousAspect
    ) {
      baseScale *=
        Math.min(1.42, camera.aspect * 1.18) /
        Math.min(1.42, previousAspect * 1.18);
      applyZoom(zoom);
    }
    camera.updateProjectionMatrix();
    renderer.setSize(stage.clientWidth, stage.clientHeight, false);
  }
  camera.position.z = cameraHome;
  new ResizeObserver(resize).observe(stage);
  resize();
  if (
    await navigator.xr?.isSessionSupported("immersive-ar").catch(() => false)
  ) {
    el("xr").disabled = false;
    el("xr").textContent = "Open in AR";
    el("xr").onclick = async () => {
      if (xrSession) {
        await xrSession.end();
        return;
      }
      try {
        const session = await navigator.xr.requestSession("immersive-ar", {
          optionalFeatures: ["dom-overlay"],
          domOverlay: { root: document.body },
        });
        xrSession = session;
        parentViews.clear();
        layoutShowcase();
        shutdownCamera();
        session.addEventListener(
          "end",
          () => {
            grasp.clear();
            xrSession = null;
            layoutShowcase();
            camera.position.set(0, 0, cameraHome);
            camera.quaternion.identity();
            el("xr").textContent = "Open in AR";
            requestAnimationFrame(() => {
              fit();
              resize();
            });
          },
          { once: true },
        );
        await renderer.xr.setSession(session);
        camera.position.set(0, 0, 0);
        fit();
        el("xr").textContent = "Leave AR";
      } catch (error) {
        await xrSession?.end();
        status(error.message);
      }
    };
  }
  renderer.setAnimationLoop((_time, frame) => {
    flyToPart(_time);
    const nextZoom = fingertipZoom.step(zoom, _time);
    if (nextZoom !== zoom) zoomAt(nextZoom, zoomAnchor);
    if (frame && xrSession && placeInXR) {
      const pose = frame.getViewerPose(renderer.xr.getReferenceSpace());
      if (pose) {
        const p = pose.transform.position,
          q = pose.transform.orientation;
        root.position
          .set(0, 0, -0.9)
          .applyQuaternion(new T.Quaternion(q.x, q.y, q.z, q.w))
          .add(new T.Vector3(p.x, p.y, p.z));
        placeInXR = false;
      }
    }
    if (xrSession) grasp.update();
    if (started !== null && frames) {
      const i = Math.min(
        frames.length - 1,
        Math.floor(((performance.now() - started) * 60) / 1000),
      );
      drive.pose(frames[i]);
      el("time").value = String(i);
      dirty = true;
      if (i === frames.length - 1) started = null;
    }
    const viewKey = hand.confirmedView();
    if (!xrSession) {
      // The tracker and the aircraft share a GPU on integrated laptops.
      // Reserve pixels for tracking during a slow drag. The camera, cursor
      // and picking rays keep their original resolution.
      if (!hand.active || !viewKey || lastMode !== "aircraft") reduced = false;
      else if (hand.inferenceMs > 55 && performance.now() - lastHandMove < 150)
        reduced = true;
      const ratio = reduced ? workingRatio : nativeRatio;
      if (renderer.getPixelRatio() !== ratio) {
        renderer.setPixelRatio(ratio);
        dirty = true;
      }
    }
    const preview =
      !viewKey &&
      !xrSession &&
      !pointer &&
      hand.preview?.expires >= performance.now()
        ? hand.preview
        : null;
    const viewChanged = handView.update(
      viewKey,
      root.position,
      root.quaternion,
      _time,
      zoom,
    );
    if (dirty || xrSession || preview !== lastPreview || viewChanged) {
      if (preview !== lastPreview) {
        for (const [side, id] of [
          ["Left", "aim"],
          ["Right", "aim-other"],
        ]) {
          const delta = preview?.cursors[side],
            style = el(id).style;
          style.marginLeft = delta ? delta.x * stage.clientWidth + "px" : "";
          style.marginTop = delta ? delta.y * stage.clientHeight + "px" : "";
        }
      }
      if (preview) {
        // Preview one draw. Picking, later handoffs and solver state always
        // see the last landmark-confirmed pose, even if the next frame drops.
        const position = root.position.clone(),
          rotation = root.quaternion.clone(),
          scale = root.scale.clone(),
          savedZoom = zoom;
        renderingPreview = true;
        try {
          const { before, after, finger } = preview;
          if (before.length === 2) transformPair(before, after);
          else
            handMotion(
              1.65 * (after[0].x - before[0].x),
              1.65 * (after[0].y - before[0].y),
              finger,
            );
          renderView();
          trialDraw?.(zoom, root, preview, selected);
        } finally {
          root.position.copy(position);
          root.quaternion.copy(rotation);
          root.scale.copy(scale);
          zoom = savedZoom;
          root.updateMatrixWorld(true);
          renderingPreview = false;
        }
      } else if (viewKey) {
        const confirmedPosition = root.position.clone(),
          confirmedRotation = root.quaternion.clone(),
          confirmedScale = root.scale.x;
        try {
          root.position.copy(handView.position);
          root.quaternion.copy(handView.rotation);
          root.scale.setScalar(confirmedScale * (handView.zoom / zoom));
          renderView();
          trialDraw?.(handView.zoom, root, null, selected);
        } finally {
          root.position.copy(confirmedPosition);
          root.quaternion.copy(confirmedRotation);
          root.scale.setScalar(confirmedScale);
          root.updateMatrixWorld(true);
        }
      } else {
        renderView();
        trialDraw?.(zoom, root, null, selected);
      }
      lastPreview = preview;
      dirty = false;
    }
  });
  const initial = location.hash.slice(1);
  if (initial === "fixture")
    el("model").add(new Option("Desk glider · test fixture", "glider"));
  await load(
    initial === "fixture"
      ? "glider"
      : ["gear", "module"].includes(initial)
        ? initial
        : "aircraft",
  );
  const token = new URLSearchParams(location.search).get("trial");
  if (/^[0-9a-f]{32}$/.test(token ?? "")) {
    const { mountTrial } = await import("./hand-trial.mjs");
    trialDraw = mountTrial(token, hand, shutdownCamera);
  }
}
init().catch((e) => status("3D workspace unavailable. " + e.message));
