import * as T from "./vendor/three/three.module.min.js";
import { toothProfile, transmission } from "./gearing.mjs";

export function mesh(name, geometry, color) {
  const part = new T.Mesh(
    geometry,
    new T.MeshStandardMaterial({
      color,
      roughness: 0.52,
      metalness: 0.22,
      side: T.DoubleSide,
    }),
  );
  part.name = name;
  return part;
}
export async function moduleParts() {
  const [meta, bin] = await Promise.all([
    fetch("./module/scene.json"),
    fetch("./module/geometry.bin"),
  ]);
  if (!meta.ok || !bin.ok) throw Error("Module geometry unavailable.");
  const [entries, bytes] = await Promise.all([meta.json(), bin.arrayBuffer()]);
  return entries.map((e) => {
    const geo = new T.BufferGeometry();
    geo.setAttribute(
      "position",
      new T.BufferAttribute(
        Float32Array.from(new Int16Array(bytes, e.vo, e.vn), (n) => n * 0.01),
        3,
      ),
    );
    geo.setIndex(new T.BufferAttribute(new Uint32Array(bytes, e.io, e.ic), 1));
    geo.computeVertexNormals();
    return mesh(e.label, geo, e.color);
  });
}
function pathFor(teeth, internal) {
  return toothProfile(teeth, internal).map(([x, y]) => new T.Vector2(x, y));
}
function gear(name, teeth, internal, color) {
  let shape;
  if (internal) {
    shape = new T.Shape();
    shape.absarc(
      0,
      0,
      (transmission.module * teeth) / 2 + 4,
      0,
      2 * Math.PI,
      false,
    );
    shape.holes.push(new T.Path(pathFor(teeth, true)));
  } else {
    shape = new T.Shape(pathFor(teeth, false));
    const hole = new T.Path();
    hole.absarc(0, 0, 3.2, 0, 2 * Math.PI, true);
    shape.holes.push(hole);
  }
  const geometry = new T.ExtrudeGeometry(shape, {
    depth: 5,
    bevelEnabled: false,
    curveSegments: 48,
  });
  return mesh(name, geometry, color);
}
export function gearbox() {
  const ring = gear("Fixed ring", transmission.ring, true, 0x889d9e);
  const sun = gear("Sun gear", transmission.sun, false, 0xf1ae65);
  const planets = Array.from({ length: 3 }, (_, i) =>
    gear("Planet " + (i + 1), transmission.planet, false, 0x71bcaf),
  );
  const carrier = mesh(
    "Carrier plate",
    new T.CylinderGeometry(31, 31, 2, 48),
    0x576977,
  );
  carrier.geometry.rotateX(Math.PI / 2);
  carrier.geometry.translate(0, 0, -2);
  const pose = (frame) => {
    sun.rotation.z = T.MathUtils.degToRad(frame.sun_angle_deg);
    carrier.rotation.z = T.MathUtils.degToRad(frame.carrier_angle_deg);
    planets.forEach((p, i) => {
      const [x, y] = frame.planet_centers_m[i];
      p.position.set(1000 * x, 1000 * y, 0);
      p.rotation.z =
        T.MathUtils.degToRad(frame.planet_spin_angle_deg) +
        Math.PI / transmission.planet;
    });
  };
  const orbit =
    (transmission.module * (transmission.sun + transmission.planet)) / 2000;
  const initial = {
    sun_angle_deg: 0,
    carrier_angle_deg: 0,
    planet_spin_angle_deg: 0,
    planet_centers_m: planets.map((_, i) => [
      orbit * Math.cos((2 * Math.PI * i) / 3),
      orbit * Math.sin((2 * Math.PI * i) / 3),
    ]),
  };
  const reset = () => pose(initial);
  reset();
  return { parts: [ring, carrier, sun, ...planets], pose, reset };
}
export function importedParts(parts) {
  return parts.map(({ name, positions }, i) => {
    const geo = new T.BufferGeometry();
    geo.setAttribute("position", new T.Float32BufferAttribute(positions, 3));
    geo.computeVertexNormals();
    return mesh(name, geo, [0xadc3bf, 0x809fa3, 0xbba084, 0x859aaa][i % 4]);
  });
}
