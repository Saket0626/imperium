import * as T from "./vendor/three/three.module.min.js";
import { mesh } from "./assemblies.mjs";

// An illustrative display insert. Each blade, lead and fastener has its own
// geometry and pick identity. All dimensions here are arbitrary scene units.
export function displayInsert() {
  const parts = [];
  function add(name, geo, color) {
    const p = mesh(name, geo, color);
    p.userData.insert = true;
    parts.push(p);
    return p;
  }
  add("Display ring", new T.TorusGeometry(5, 0.48, 24, 128), 0x657786);
  const cowl = new T.LatheGeometry(
    [
      [4.62, -1.54],
      [4.88, -1.62],
      [5.17, -1.5],
      [5.25, -1.28],
      [5.2, 0.07],
      [5.0, 0.28],
      [4.76, 0.2],
      [4.68, -0.1],
      [4.62, -1.54],
    ].map(([r, z]) => new T.Vector2(r, z)),
    128,
  );
  cowl.rotateX(Math.PI / 2);
  add("Fan housing", cowl, 0x465965);
  const grille = add(
    "Rear grille",
    new T.TorusGeometry(4.35, 0.085, 12, 128),
    0x778c90,
  );
  grille.geometry.translate(0, 0, -1.3);
  for (const radius of [1.55, 2.25, 2.95, 3.65]) {
    const hoop = mesh(
      "Grille hoop",
      new T.TorusGeometry(radius, 0.055, 10, 96),
      0x74858d,
    );
    hoop.position.z = -1.3;
    grille.add(hoop);
  }
  for (let i = 0; i < 10; i++) {
    const rib = mesh(
      "Grille rib",
      new T.CylinderGeometry(0.07, 0.07, 4.2, 10),
      0x72848a,
    );
    const a = (i * Math.PI) / 5;
    rib.rotation.z = a - Math.PI / 2;
    rib.position.set(2.33 * Math.cos(a), 2.33 * Math.sin(a), -1.36);
    grille.add(rib);
  }
  const hub = add("Fan hub", new T.SphereGeometry(1.25, 48, 32), 0x97afba);
  hub.scale.z = 0.68;
  // Nested illustration of a small electric display fan, in local art units.
  const core = (name, geo, color) => {
    const p = add(name, geo, color);
    p.userData.inHub = true;
    return p;
  };
  const rotor = new T.CylinderGeometry(0.46, 0.46, 0.52, 64);
  rotor.rotateX(Math.PI / 2);
  core("Display motor rotor", rotor, 0x768b90);
  const race = new T.TorusGeometry(0.37, 0.1, 16, 64);
  race.translate(0, 0, 0.38);
  core("Bearing ring", race, 0xc1c5bd);
  for (let i = 0; i < 6; i++) {
    const a = (i * Math.PI) / 3,
      wire = [];
    for (let j = 0; j <= 192; j++) {
      const phase = (j * Math.PI) / 16,
        r = 0.68 + 0.1 * Math.cos(phase);
      wire.push(
        new T.Vector3(
          r * Math.cos(a) - 0.15 * Math.sin(phase) * Math.sin(a),
          r * Math.sin(a) + 0.15 * Math.sin(phase) * Math.cos(a),
          -0.25 + (0.5 * j) / 192,
        ),
      );
    }
    core(
      "Display winding " + (i + 1),
      new T.TubeGeometry(new T.CatmullRomCurve3(wire), 288, 0.029, 16, false),
      0xc47b49,
    );
  }
  const blade = new T.Shape();
  blade.moveTo(0.8, -0.14);
  blade.bezierCurveTo(2, -0.12, 3.8, 0.2, 4.8, 1.05);
  blade.lineTo(4.58, 1.57);
  blade.bezierCurveTo(3.65, 0.93, 2.1, 0.55, 0.82, 0.26);
  blade.closePath();
  for (let i = 0; i < 18; i++) {
    const geo = new T.ExtrudeGeometry(blade, {
      depth: 0.09,
      bevelEnabled: true,
      bevelThickness: 0.035,
      bevelSize: 0.035,
      bevelSegments: 3,
      curveSegments: 24,
    });
    const pos = geo.attributes.position;
    for (let j = 0; j < pos.count; j++)
      pos.setZ(j, pos.getZ(j) + 0.19 * pos.getY(j) + 0.018 * pos.getX(j) ** 2);
    geo.computeVertexNormals();
    geo.rotateZ((i * Math.PI) / 9);
    add(
      "Fan blade " + String(i + 1).padStart(2, "0"),
      geo,
      i % 2 ? 0x9eabb3 : 0xb8c4c8,
    );
  }
  for (const [i, color] of [0xc48044, 0x598f9c, 0xbab9a8].entries()) {
    const path = new T.CatmullRomCurve3(
      [
        [3, -4, 0.6],
        [4.8, -4.9, 0.5],
        [6, -4, 0.5],
        [6.3, -1.6, 0.4],
        [5.6, -0.2, 0.3],
      ].map(([x, y, z]) => new T.Vector3(x + i * 0.27, y - i * 0.12, z)),
    );
    const lead = add(
      "Display lead " + (i + 1),
      new T.TubeGeometry(path, 60, 0.12, 12, false),
      color,
    );
    for (const u of [0.05, 0.94]) {
      const sleeve = mesh(
        "Sleeve",
        new T.CylinderGeometry(0.17, 0.16, 0.45, 20),
        0x25363b,
      );
      sleeve.position.copy(path.getPointAt(u));
      sleeve.quaternion.setFromUnitVectors(
        new T.Vector3(0, 1, 0),
        path.getTangentAt(u),
      );
      lead.add(sleeve);
    }
  }
  for (const [name, x, y] of [
    ["Lead connector", 5.94, -0.13],
    ["Cable clamp", 3.34, -4.12],
  ]) {
    const housing = new T.BoxGeometry(1.15, 0.65, 0.65);
    housing.translate(x, y, 0.42);
    add(name, housing, 0x515b5e);
  }
  for (let i = 0; i < 4; i++) {
    const head = new T.Shape();
    head.absarc(0, 0, 0.43, 0, Math.PI * 2, false);
    const socket = new T.Path();
    for (let j = 0; j <= 6; j++) {
      const a = (-j * Math.PI) / 3;
      socket[j ? "lineTo" : "moveTo"](0.21 * Math.cos(a), 0.21 * Math.sin(a));
    }
    head.holes.push(socket);
    const geo = new T.ExtrudeGeometry(head, {
      depth: 0.19,
      bevelEnabled: true,
      bevelSegments: 2,
      bevelThickness: 0.025,
      bevelSize: 0.025,
      curveSegments: 24,
    });
    const a = (i * Math.PI) / 2 + 0.22;
    const x = 5 * Math.cos(a),
      y = 5 * Math.sin(a);
    geo.translate(x, y, 0.44);
    const p = add("Display screw " + (i + 1), geo, 0xdee0d5);
    p.userData.fastener = true;
    // Children travel with the picked head on removal and restoration.
    const shank = mesh(
      "Shank",
      new T.CylinderGeometry(0.21, 0.21, 0.84, 32),
      0x87949a,
    );
    shank.geometry.rotateX(Math.PI / 2);
    shank.position.set(x, y, 0.02);
    const spiral = Array.from(
      { length: 161 },
      (_, k) =>
        new T.Vector3(
          0.211 * Math.cos((k * Math.PI) / 16),
          0.211 * Math.sin((k * Math.PI) / 16),
          -0.4 + (0.8 * k) / 160,
        ),
    );
    const thread = mesh(
      "Thread",
      new T.TubeGeometry(new T.CatmullRomCurve3(spiral), 160, 0.045, 8, false),
      0xbbc4c2,
    );
    thread.position.set(x, y, 0);
    p.add(shank, thread);
  }
  return parts;
}

export async function aircraftParts() {
  const path = "./aircraft-local/";
  const [index, buffer] = await Promise.all(
    ["surfaces.json", "surfaces.bin"].map(async (n) => {
      const response = await fetch(path + n);
      if (!response.ok)
        throw Error(
          "Build the local aircraft from your Blender archive to open this showcase.",
        );
      return n.endsWith("json") ? response.json() : response.arrayBuffer();
    }),
  );
  const loader = new T.TextureLoader();
  const maps = await Promise.all(
    ["BaseColor", "Normal", "Roughness", "Metallic"].map((n) =>
      loader.loadAsync(path + n + ".png"),
    ),
  );
  maps[0].colorSpace = T.SRGBColorSpace;
  const exterior = index.map(({ name, offset, count }) => {
    const geo = new T.BufferGeometry();
    const data = new T.InterleavedBuffer(
      new Float32Array(buffer, offset, count * 8),
      8,
    );
    for (const [key, size, start] of [
      ["position", 3, 0],
      ["normal", 3, 3],
      ["uv", 2, 6],
    ])
      geo.setAttribute(
        key,
        new T.InterleavedBufferAttribute(data, size, start),
      );
    const p = mesh(name, geo, 0xffffff);
    if (name === "Canopy" || name.endsWith("glass")) {
      p.material.color.setHex(0x49707c);
      p.material.transparent = true;
      p.material.opacity = 0.54;
      p.material.roughness = 0.19;
    } else {
      [
        p.material.map,
        p.material.normalMap,
        p.material.roughnessMap,
        p.material.metalnessMap,
      ] = maps;
      p.material.roughness = 0.84;
      p.material.metalness = 0.54;
    }
    p.userData.opacity = p.material.opacity;
    return p;
  });
  const parts = [...exterior];
  for (const shell of exterior.filter((p) =>
    p.name.endsWith("engine exterior"),
  )) {
    shell.geometry.computeBoundingBox();
    const anchor = shell.geometry.boundingBox.getCenter(new T.Vector3());
    shell.userData.engineShell = true;
    for (const component of displayInsert()) {
      component.userData.engineName = shell.name;
      component.position.copy(anchor);
      component.rotation.y = -Math.PI / 2;
      parts.push(component);
    }
  }
  return parts;
}
