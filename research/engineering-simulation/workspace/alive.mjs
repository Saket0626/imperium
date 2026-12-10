import * as T from "./vendor/three/three.module.min.js";
import { gearbox } from "./assemblies.mjs";
import { LocateClutch } from "./alive-control.mjs";

const byId = id => document.getElementById(id);
const canvas = document.querySelector("canvas");
const renderer = new T.WebGLRenderer({canvas, antialias:true});
renderer.setSize(1920, 1080, false);
const scene = new T.Scene(), camera = new T.PerspectiveCamera(36, 16/9, 0.1, 1000);
const model = new T.Group();
model.add(...gearbox().parts);
scene.add(model, new T.HemisphereLight(0xf6fff9, 0x52666a, 2.4));
const light = new T.DirectionalLight(0xffffff, 2.7);
light.position.set(1,2,4); scene.add(light);
// A future anchored camera can implement this same view update.
function headLockedView(camera) { camera.position.set(0,-36,148); camera.lookAt(0,0,0); }
const view = headLockedView, clutch = new LocateClutch();
const role = byId("role"), status = byId("state");
let events, expiry = 0, details;
function disengage(message) {
  clutch.release(); expiry = 0; status.textContent = message;
  byId("arm").textContent = "Engage ring";
}
function render() {
  if (expiry && performance.now() >= expiry) disengage("Locate expired · holding position");
  model.rotation.z = T.MathUtils.degToRad(clutch.angle);
  byId("witness").classList.toggle("on", clutch.angle >= 5);
  view(camera); renderer.render(scene, camera); requestAnimationFrame(render);
}
function connect() {
  events?.close(); if (document.hidden) return;
  events = new EventSource("/locate-events");
  events.onmessage = e => {
    if (expiry && performance.now() >= expiry) disengage("Locate expired · holding position");
    try {
      const s = JSON.parse(e.data), wall = Date.now();
      status.textContent = clutch.update(s, role.value, wall);
      if (clutch.armed) {
        expiry = performance.now() + Math.max(0, 85 - s.roles[role.value].ageMs - (wall - s.sentEpochMs));
      } else { expiry = 0; byId("arm").textContent = "Engage ring"; }
    } catch { disengage("Unreadable Locate sample"); }
  };
  events.onerror = () => disengage("Locate bridge offline · holding position");
}
byId("arm").onclick = () => {
  if (clutch.armed) disengage("Released");
  else { clutch.listen(); byId("arm").textContent = "Release ring"; }
};
role.onchange = () => disengage("Role changed · engage again");
document.addEventListener("keydown", e => {
  if (e.code === "Space" && document.fullscreenElement && !e.repeat) {
    e.preventDefault(); byId("arm").click();
  }
});
document.addEventListener("visibilitychange", () => { disengage("Paused"); connect(); });
window.addEventListener("pagehide", () => events?.close());
byId("screens").onclick = async () => {
  try {
    details = await window.getScreenDetails();
    const choices = details.screens.map((s,i) => new Option(s.label || ("Display "+(i+1)), String(i)));
    byId("screen").replaceChildren(...choices);
    byId("screen").selectedIndex = details.screens.indexOf(details.currentScreen);
    details.onscreenschange = () => {
      details = null;
      byId("screen").replaceChildren(new Option("Current display"));
      byId("display").textContent = "Display configuration changed. Find displays again.";
      disengage("Display changed · ring released");
    };
    byId("display").textContent = "Select the glasses, then Present.";
  } catch { details = null; byId("display").textContent = "Move this window to the glasses, then Present."; }
};
byId("present").onclick = async () => {
  try {
    const target = details?.screens[byId("screen").selectedIndex];
    await document.documentElement.requestFullscreen(target ? {screen:target} : {});
  } catch { byId("display").textContent = "Move this window to the extended display and use its full-screen control."; }
};
document.addEventListener("fullscreenchange", () => {
  if (!document.fullscreenElement) disengage("Presentation closed · ring released");
});
connect(); render();
