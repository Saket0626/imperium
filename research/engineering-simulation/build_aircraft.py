"""Build local exterior inspection meshes from the supplied Blender artwork."""

from array import array
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import zipfile

import bpy


def surface(name, center):
    x, y, z = center
    side = "Port" if y > 0 else "Starboard"
    if name == "F-22-airframe":
        if x < -22 and abs(y) < 19:
            return f"{side} engine exterior"
        if x < 8 and z > 10 and abs(y) > 12:
            return f"{side} tail fin"
        if x < -14 and abs(y) > 19:
            return f"{side} tailplane"
        if abs(y) > 22:
            return f"{side} wing"
        if x > 109:
            return "Nose"
        return "Fuselage"
    if name == "F-22-landingOn":
        return "Nose gear" if x > 55 else f"{side} main gear"
    return {
        "F-22-canopy": "Canopy",
        "F-22-cockpit": "Cockpit",
        "F-22-landingOnLight": "Landing lights",
        "F-22-hud": "Cockpit glass",
        "F-22-instrGlass": "Exterior lights",
    }[name]


def build(archive, output):
    output.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as source, TemporaryDirectory() as tmp:
        blend = Path(tmp) / "exterior.blend"
        blend.write_bytes(source.read("source/F22Raptor.blend"))
        bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
        groups = defaultdict(lambda: array("f"))
        for obj in bpy.context.scene.objects:
            if obj.type != "MESH" or obj.name == "F-22-landingOff":
                continue
            geo = obj.data
            geo.calc_loop_triangles()
            world = obj.matrix_world
            normal = world.to_3x3().inverted().transposed()
            uv = geo.uv_layers.active.data
            for tri in geo.loop_triangles:
                pts = [world @ geo.vertices[i].co for i in tri.vertices]
                label = surface(obj.name, (pts[0] + pts[1] + pts[2]) / 3)
                for pt, loop in zip(pts, tri.loops):
                    n = (normal @ geo.corner_normals[loop].vector).normalized()
                    groups[label].extend((*pt, *n, *uv[loop].uv))
        entries = []
        with (output / "surfaces.bin").open("wb") as stream:
            for name, buf in groups.items():
                entries.append({"name": name, "offset": stream.tell(), "count": len(buf) // 8})
                buf.tofile(stream)
        for name in ("BaseColor", "Normal", "Roughness", "Metallic"):
            (output / f"{name}.png").write_bytes(bpy.data.images[f"{name}.png"].packed_file.data)
        (output / "surfaces.json").write_text(json.dumps(entries), encoding="utf-8")
        print(f"{len(entries)} exterior regions, {sum(e['count'] for e in entries) // 3:,} source triangles")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "workspace" / "aircraft-local")
    args = parser.parse_args()
    build(args.archive, args.output)
