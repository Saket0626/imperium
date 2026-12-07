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
let inspecting = false,
  engine = null,
  dwell = null,
  pointed = false,
  pinchHold = null;
const removed = new Set();
const v = new T.Vector3(),
  ray = new T.Raycaster();
function reportHand(text) {
  const status = el("tracking");
  const button = el("camera");
  const label = hand.active ? "Stop camera" : "Start camera";
  if (status.textContent !== text) status.textContent = text;
  if (button.textContent !== label) button.textContent = label;
}
function hitPart(raycaster) {
  const hit = raycaster.intersectObjects(
    content.children.filter((p) => p.visible && (!engine || p.userData.insert)),
    true,
  )[0];
  let part = hit?.object;
  while (part && part.parent !== content) part = part.parent;
  return part ?? null;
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
function aim(frame, grab, holding, slot, soleGrip) {
  const cursor = el(slot ? "aim-other" : "aim");
  cursor.hidden = !frame;
  cursor.classList.toggle("holding", Boolean(holding));
  if (cursor.hidden) {
    if (pinchHold?.slot === slot) pinchHold = null;
    return;
  }
  const diameter = holding
    ? 16
    : 16 + 14 * T.MathUtils.clamp((frame.aperture - 0.24) / 0.5, 0, 1);
  cursor.style.width = cursor.style.height = diameter + "px";
  cursor.style.left = 100 * frame.x + "%";
  cursor.style.top = 100 * frame.y + "%";
  if (
    grab &&
    !pointer &&
    !xrSession &&
    (el("mode").value === "Pick part" || engine)
  ) {
    ray.setFromCamera(new T.Vector2(2 * frame.x - 1, 1 - 2 * frame.y), camera);
    const part = hitPart(ray);
    if (part?.userData.fastener)
      pinchHold = { part, slot, start: performance.now() };
    else if (part && el("mode").value === "Pick part") choosePart(part);
  }
  if (pinchHold?.slot === slot) {
    if (
      !holding ||
      !soleGrip ||
      (!pinchHold.done && screenHit(frame.x, frame.y) !== pinchHold.part)
    )
      pinchHold = null;
    else if (!pinchHold.done && performance.now() - pinchHold.start >= 650) {
      toggleScrew(pinchHold.part);
      pinchHold.done = true;
    }
  }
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
const handView = new HandView();
const fingertipZoom = new FingertipZoom();
function inspectHand(gesture, time, side) {
  const cursor = el(side === "Right" ? "aim-other" : "aim");
  for (const id of ["aim", "aim-other"]) el(id).classList.remove("pointing");
  if (pointer || xrSession || !gesture?.point) {
    dwell = null;
    pointed = false;
    if (!pointer && !xrSession && gesture?.scale)
      fingertipZoom.add(zoom, gesture.scale, performance.now());
    else fingertipZoom.cancel();
    return;
  }
  fingertipZoom.cancel();
  if (
    pointed &&
    Math.hypot(gesture.point.x - pointed.x, gesture.point.y - pointed.y) < 0.08
  )
    return;
  if (pointed) {
    pointed = false;
    dwell = null;
  }
  const part = screenHit(gesture.point.x, gesture.point.y);
  if (!part) {
    dwell = null;
    return;
  }
  cursor.classList.add("pointing");
  if (part !== dwell?.part || side !== dwell.side) dwell = { part, side, time };
  else if (time - dwell.time >= 380) {
    choosePart(part);
    pointed = gesture.point;
  }
}
hand.confirmedView = () => {
  if (!hand.control || pointer || xrSession) return "";
  if (hand.control.includes("+")) return hand.control;
  const mode = hand.control.endsWith("middle") ? "Move" : el("mode").value;
  return mode === "Orbit" || mode === "Move" ? hand.control + mode : "";
};
function handMotion(dx, dy, finger) {
  if (pinchHold) return;
  const mode = finger === "middle" ? "Move" : el("mode").value;
  // About 213 degrees across the full camera width for a one-hand orbit.
  const gain = mode === "Orbit" ? 0.5625 : 1;
  motion(dx * gain, dy * gain, mode);
}
function transformPair(before, after) {
  if (pointer || xrSession) return;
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
  );
  if (!next) return;
  setZoom(next.zoom);
  root.position.x = T.MathUtils.clamp(next.x, -2, 2);
  root.position.y = T.MathUtils.clamp(next.y, -2, 2);
  root.rotateOnWorldAxis(new T.Vector3(0, 0, 1), next.angle);
}
function motion(dx, dy, mode = el("mode").value) {
  if (mode === "Pick part") return;
  dirty = true;
  if (mode === "Scale") setZoom(zoom * Math.exp(-dy * 3));
  else if (mode === "Move") {
    root.position.x = T.MathUtils.clamp(root.position.x + dx * 2, -2, 2);
    root.position.y = T.MathUtils.clamp(root.position.y - dy * 2, -2, 2);
  } else {
    root.rotateOnWorldAxis(new T.Vector3(0, 1, 0), dx * 4);
    root.rotateOnWorldAxis(new T.Vector3(1, 0, 0), dy * 4);
  }
}
function setZoom(value) {
  fingertipZoom.cancel();
  applyZoom(value);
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
function fit(part) {
  grasp?.clear();
  // Measure in assembly coordinates so edits to view scale never change the geometry or solver.
  content.position.set(0, 0, 0);
  const box = new T.Box3();
  for (const obj of part
    ? [part]
    : content.children.filter((p) => !p.userData.insert)) {
    obj.geometry.computeBoundingBox();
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
    if (engine) root.rotation.set(0.18, -0.12, -0.1);
    else if (!part) root.rotation.set(-0.66, 0.32, -0.33);
  } else if (lastMode === "file" || lastMode === "glider")
    root.rotation.set(0.82, -0.57, -0.12);
  else root.rotation.set(-0.35, 0.25, 0.05);
  setZoom(1);
  if (!part || lastMode !== "aircraft") hand.release();
}
function choosePart(part) {
  const i = content.children.indexOf(part);
  if (lastMode === "aircraft" && !xrSession) {
    isolated = false;
    inspecting = true;
    if (part.name.endsWith("engine exterior")) engine = part;
    else if (!part.userData.insert) engine = null;
    else
      engine ??= content.children.find((p) =>
        p.name.endsWith("engine exterior"),
      );
    if (engine) {
      engine.geometry.computeBoundingBox();
      const anchor = engine.geometry.boundingBox.getCenter(new T.Vector3());
      anchor.z = engine.geometry.boundingBox.max.z + 2;
      for (const p of content.children.filter((p) => p.userData.insert)) {
        p.position.copy(anchor);
        if (removed.has(engine.name + p.name))
          p.position.add(new T.Vector3(1.3, 0.8, 1.8));
      }
    }
    select(i);
    fit(
      part === engine
        ? content.children.find((p) => p.name === "Display ring")
        : part,
    );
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
function toggleScrew(part) {
  if (!engine || !part?.userData.fastener) return;
  const key = engine.name + part.name;
  const delta = new T.Vector3(1.3, 0.8, 1.8);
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
  el("part").value = String(index);
  for (const [i, p] of content.children.entries()) {
    p.visible = (!p.userData.insert || !!engine) && (!isolated || i === index);
    if (lastMode === "aircraft") {
      const ghost =
        inspecting &&
        (engine
          ? !p.userData.insert ||
            (selected >= 0 &&
              content.children[selected]?.userData.insert &&
              i !== index)
          : i !== index);
      p.traverse((child) => {
        child.material.opacity = ghost
          ? engine && !p.userData.insert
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
function clearSimulation() {
  dirty = true;
  request++;
  started = null;
  frames = null;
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
function install(parts, title, kind, newDrive = null) {
  if (!parts.length) throw Error("Assembly is empty.");
  clearSimulation();
  drive = newDrive;
  hand.release();
  dispose(content.children);
  content.clear();
  content.add(...parts);
  el("part").replaceChildren(new Option("Choose a part", "-1"));
  const groups = new Map();
  for (const [i, p] of parts.entries()) {
    let parent = el("part");
    if (kind === "aircraft") {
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
  hand.inspect = kind === "aircraft" ? inspectHand : null;
  inspecting = false;
  engine = null;
  dwell = null;
  pointed = false;
  pinchHold = null;
  removed.clear();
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
  if (engine && content.children[selected]?.userData.insert) choosePart(engine);
  else el("fit").click();
};
el("isolate").onclick = () => {
  isolated = !isolated;
  select(selected);
  fit(isolated ? content.children[selected] : null);
};
el("fit").onclick = () => {
  engine = null;
  inspecting = false;
  pinchHold = null;
  if (lastMode === "aircraft")
    status(
      "Choose an exterior surface. The engine exteriors open an illustrative cutaway.",
    );
  isolated = false;
  select(-1);
  fit();
};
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
      receipt.physical_validation !== false
    )
      throw Error("Unexpected simulation receipt.");
    frames = receipt.result.scene.frames;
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
  hand.stop();
  reportHand("Camera off. Mouse control available.");
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) shutdownCamera();
});
window.addEventListener("pagehide", shutdownCamera);
function controls(canvas) {
  canvas.onpointerdown = (e) => {
    if (pointer) return;
    hand.release();
    pointer = { id: e.pointerId, x: e.clientX, y: e.clientY, travel: 0 };
    const rect = canvas.getBoundingClientRect();
    const part = screenHit(
      (e.clientX - rect.left) / rect.width,
      (e.clientY - rect.top) / rect.height,
    );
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
    if (pointer?.id !== e.pointerId) return;
    const dx = e.clientX - pointer.x,
      dy = e.clientY - pointer.y;
    pointer.travel += Math.hypot(dx, dy);
    if (!pointer.screw || pointer.travel >= 4)
      motion(dx / canvas.clientWidth, dy / canvas.clientHeight);
    pointer.x = e.clientX;
    pointer.y = e.clientY;
  };
  canvas.onpointerup = (e) => {
    if (pointer?.id !== e.pointerId) return;
    clearTimeout(pointer.timer);
    if (pointer.travel < 4 && !pointer.handled) {
      const rect = canvas.getBoundingClientRect();
      ray.setFromCamera(
        new T.Vector2(
          (2 * (e.clientX - rect.left)) / rect.width - 1,
          1 - (2 * (e.clientY - rect.top)) / rect.height,
        ),
        camera,
      );
      pick(ray);
    }
    pointer = null;
    hand.release();
  };
  canvas.onpointercancel = canvas.onlostpointercapture = () => {
    clearTimeout(pointer?.timer);
    pointer = null;
    hand.release();
  };
  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      setZoom(zoom * Math.exp(-e.deltaY * 0.0015));
    },
    { passive: false },
  );
}
async function init() {
  renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(1.75, devicePixelRatio));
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
    camera.aspect = stage.clientWidth / stage.clientHeight;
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
        shutdownCamera();
        session.addEventListener(
          "end",
          () => {
            grasp.clear();
            xrSession = null;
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
    const nextZoom = fingertipZoom.step(zoom, _time);
    if (nextZoom !== zoom) applyZoom(nextZoom);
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
          renderer.render(scene, camera);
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
          renderer.render(scene, camera);
          trialDraw?.(handView.zoom, root, null, selected);
        } finally {
          root.position.copy(confirmedPosition);
          root.quaternion.copy(confirmedRotation);
          root.scale.setScalar(confirmedScale);
          root.updateMatrixWorld(true);
        }
      } else {
        renderer.render(scene, camera);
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
