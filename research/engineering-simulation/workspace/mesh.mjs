export const maxBytes = 12 * 1024 * 1024;

// Preserve named objects/groups and vertex order. All external material files are ignored.
export function parseOBJ(text) {
  if (text.length > maxBytes) throw Error("OBJ exceeds the 12 MiB limit.");
  const vertices = [],
    parts = [];
  let name = "Mesh",
    part = null,
    faces = 0;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.split("#", 1)[0].trim();
    if (!line) continue;
    const [tag, ...fields] = line.split(/\s+/);
    if (tag === "v") {
      const xyz = fields.map(Number);
      if (
        xyz.length !== 3 ||
        !xyz.every((n) => Number.isFinite(n) && Math.abs(n) <= 1e8)
      ) {
        throw Error("Use finite XYZ vertices without vertex colors.");
      }
      if (vertices.length >= 250000)
        throw Error("Export a smaller assembly (250,000 vertices maximum).");
      vertices.push(xyz);
    } else if (tag === "o" || tag === "g") {
      name = fields.join(" ").slice(0, 140) || "Mesh";
      part = null;
    } else if (tag === "f") {
      if (fields.length !== 3)
        throw Error("Enable Triangulated Mesh when exporting the OBJ.");
      if (++faces > 250000)
        throw Error("Export a smaller assembly (250,000 triangles maximum).");
      if (!part) {
        if (parts.length >= 2048) throw Error("Export fewer than 2,049 parts.");
        part = { name, positions: [] };
        parts.push(part);
      }
      for (const token of fields) {
        const index = token.split("/")[0];
        if (!/^-?[1-9]\d*$/.test(index)) throw Error("Invalid face index.");
        const number = Number(index);
        const vertex =
          vertices[number < 0 ? vertices.length + number : number - 1];
        if (!vertex) throw Error("Face references an unavailable vertex.");
        part.positions.push(...vertex);
      }
    } else if (!["s", "vn", "vt", "usemtl", "mtllib"].includes(tag)) {
      throw Error("Export a triangle mesh using named objects.");
    }
  }
  if (!parts.length) throw Error("The OBJ contains no triangle faces.");
  return parts;
}
