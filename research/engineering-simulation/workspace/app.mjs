import * as T from "./vendor/three/three.module.min.js";
import { gearbox, importedParts, moduleParts } from "./assemblies.mjs";
import { parseOBJ, maxBytes } from "./mesh.mjs";
import { HandInput } from "./hand-control.mjs";
import { HandView } from "./hand-view.mjs";
import { pairTransform } from "./screen-transform.mjs";
import { SpatialGrab } from "./xr-grab.mjs";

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
const v = new T.Vector3(),
  ray = new T.Raycaster();
function reportHand(text) {
  const status = el("tracking");
  const button = el("camera");
  const label = hand.active ? "Stop camera" : "Start camera";
  if (status.textContent !== text) status.textContent = text;
  if (button.textContent !== label) button.textContent = label;
}
function pick(raycaster) {
  const hit = raycaster.intersectObjects(
    content.children.filter((p) => p.visible),
    false,
  )[0];
  if (hit) select(content.children.indexOf(hit.object));
  return Boolean(hit);
}
function aim(frame, grab, holding, slot) {
  const cursor = el(slot ? "aim-other" : "aim");
  cursor.hidden = !frame;
  cursor.classList.toggle("holding", Boolean(holding));
  if (cursor.hidden) return;
  const diameter = holding
    ? 16
    : 16 + 14 * T.MathUtils.clamp((frame.aperture - 0.24) / 0.5, 0, 1);
  cursor.style.width = cursor.style.height = diameter + "px";
  cursor.style.left = 100 * frame.x + "%";
  cursor.style.top = 100 * frame.y + "%";
  if (grab && !pointer && !xrSession && el("mode").value === "Pick part") {
    ray.setFromCamera(new T.Vector2(2 * frame.x - 1, 1 - 2 * frame.y), camera);
    pick(ray);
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
hand.confirmedView = () => {
  if (!hand.control || pointer || xrSession) return "";
  if (hand.control.includes("+")) return hand.control;
  const mode = hand.control.endsWith("middle") ? "Move" : el("mode").value;
  return mode === "Orbit" || mode === "Move" ? hand.control + mode : "";
};
function handMotion(dx, dy, finger) {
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
  for (const obj of part ? [part] : content.children) {
    obj.geometry.computeBoundingBox();
    obj.updateMatrix();
    box.union(obj.geometry.boundingBox.clone().applyMatrix4(obj.matrix));
  }
  if (box.isEmpty()) return;
  content.position.copy(box.getCenter(v)).negate();
  const size = box.getSize(v).length();
  baseScale = 1.6 / Math.max(size, 1e-9);
  root.position.set(0, 0, 0);
  if (renderer?.xr.isPresenting) placeInXR = true;
  if (lastMode === "file" || lastMode === "glider")
    root.rotation.set(0.82, -0.57, -0.12);
  else root.rotation.set(-0.35, 0.25, 0.05);
  setZoom(1);
  hand.release();
}
function select(index) {
  dirty = true;
  selected = index;
  el("part").value = String(index);
  for (const [i, p] of content.children.entries()) {
    p.visible = !isolated || i === index;
    p.material.emissive.setHex(i === index ? 0x2c3833 : 0);
  }
  el("focus").disabled = el("isolate").disabled = index < 0;
  el("isolate").textContent = isolated ? "Show all" : "Isolate";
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
  for (const part of parts) {
    part.geometry.dispose();
    part.material.dispose();
  }
}
function install(parts, title, kind, newDrive = null) {
  if (!parts.length) throw Error("Assembly is empty.");
  clearSimulation();
  drive = newDrive;
  hand.release();
  dispose(content.children);
  content.clear();
  content.add(...parts);
  el("part").replaceChildren(
    new Option("Choose a part", "-1"),
    ...parts.map((p, i) => new Option(p.name, String(i))),
  );
  el("name").textContent = title;
  el("source").textContent =
    kind === "file"
      ? "Local mesh · visual inspection"
      : kind === "glider"
        ? "Example assembly · visual inspection"
        : "Hardware reference";
  el("sim").hidden = !drive;
  el("model").querySelector('[value="file"]')?.remove();
  if (kind === "file") el("model").add(new Option(title, "file"));
  el("model").value = lastMode = kind;
  isolated = false;
  select(-1);
  fit();
  status(
    parts.length +
      " parts · " +
      (drive ? "Choose a sun speed to simulate." : "Select a part to inspect."),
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
    if (kind === "file") {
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
  if (i < 0) isolated = false;
  select(i);
};
el("focus").onclick = () => fit(content.children[selected]);
el("isolate").onclick = () => {
  isolated = !isolated;
  select(selected);
  fit(isolated ? content.children[selected] : null);
};
el("fit").onclick = () => {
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
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (pointer?.id !== e.pointerId) return;
    const dx = e.clientX - pointer.x,
      dy = e.clientY - pointer.y;
    pointer.travel += Math.hypot(dx, dy);
    motion(dx / canvas.clientWidth, dy / canvas.clientHeight);
    pointer.x = e.clientX;
    pointer.y = e.clientY;
  };
  canvas.onpointerup = (e) => {
    if (pointer?.id !== e.pointerId) return;
    if (pointer.travel < 4) {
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
  await load(["gear", "glider"].includes(initial) ? initial : "module");
  const token = new URLSearchParams(location.search).get("trial");
  if (/^[0-9a-f]{32}$/.test(token ?? "")) {
    const { mountTrial } = await import("./hand-trial.mjs");
    trialDraw = mountTrial(token, hand, shutdownCamera);
  }
}
init().catch((e) => status("3D workspace unavailable. " + e.message));
