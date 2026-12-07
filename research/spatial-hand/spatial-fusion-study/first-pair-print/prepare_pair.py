"""Extract two archived A5 carriers, check mesh identity/topology, optionally dry-slice."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
SOURCE = (HERE.parent.parent / "spatial-A5" / "mechanical" / "hand-first" /
          "first-print" / "01-five-finger-tag-saddles.3mf")
SOURCE_SHA = "0cac4fa4933d669b0509c1b87c3b21c0585a9010fb6d05b76ce89cb079141672"
MODEL = "3D/3dmodel.model"
PARTS = {"1": "thumb", "2": "index"}
NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
ET.register_namespace("", NS)


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def xyz(v):
    return tuple(float(v.get(k)) for k in "xyz")


def mesh(obj):
    verts = [xyz(v) for v in obj.findall(".//{*}vertex")]
    faces = [tuple(int(f.get(k)) for k in ("v1", "v2", "v3"))
             for f in obj.findall(".//{*}triangle")]
    return verts, faces


def face_normal(a, b, c):
    u = [q-p for q, p in zip(b, a)]
    v = [q-p for q, p in zip(c, a)]
    return (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])


def overlaps_passage(triangle, rectangle):
    # Projection along the strap feed axis: test its full swept path from side to side.
    yz = [(v[1],v[2]) for v in triangle]
    axes = [(1,0), (0,1)]
    for (y,z),(yy,zz) in zip(yz,yz[1:]+yz[:1]):
        if abs(yy-y) + abs(zz-z) > 1e-12:
            axes.append((z-zz,yy-y))
    for u,v in axes:
        tri=[u*y+v*z for y,z in yz]
        rect=[u*y+v*z for y,z in rectangle]
        if max(tri)<min(rect) or max(rect)<min(tri):
            return False
    return True


def inspect(verts, faces):
    assert len(verts) == len(set(verts))
    edges = defaultdict(list)
    volume = land_area = 0.
    for fi, face in enumerate(faces):
        assert len(set(face)) == 3 and min(face) >= 0 and max(face) < len(verts)
        a, b, c = (verts[i] for i in face)
        n = face_normal(a, b, c)
        assert math.hypot(*n) > 0
        volume += sum(x*y for x, y in zip(a, n))/6
        if max(abs(p[2]) for p in (a, b, c)) < 1e-5:
            land_area -= n[2]/2
        for i, j in zip(face, face[1:]+face[:1]):
            edges[min(i,j),max(i,j)].append((i, j, fi))
    near = defaultdict(list)
    for uses in edges.values():
        assert len(uses)==2
        a, b = uses
        assert a[:2] == (b[1], b[0])
        near[a[2]].append(b[2])
        near[b[2]].append(a[2])
    stack, seen = [0], set()
    while stack:
        f = stack.pop()
        if f not in seen:
            seen.add(f)
            stack.extend(near[f])
    assert len(seen)==len(faces)
    lo = [min(axis) for axis in zip(*verts)]
    hi = [max(axis) for axis in zip(*verts)]
    assert abs(lo[2])<1e-5 and land_area>250 and volume>0
    center_y, center_z = (lo[1]+hi[1])/2, 3.65-(.95+2.48)/2
    gauge = [(center_y+dy,center_z+dz) for dy,dz in
             ((-2.95,-.575),(2.95,-.575),(2.95,.575),(-2.95,.575))]
    hits = sum(overlaps_passage([verts[i] for i in face],gauge) for face in faces)
    assert hits==0, "strap gauge intersects part geometry"
    return {"vertices":len(verts), "triangles":len(faces), "components":1,
            "closed_and_consistently_oriented":True, "bounds_mm":[lo, hi],
            "size_xyz_mm":[round(q-p,4) for p,q in zip(lo,hi)],
            "flat_face_on_bed_mm2":round(land_area,3), "solid_volume_mm3":round(volume,3),
            "full_x_travel_mesh_gauge_width_thickness_mm":[5.9,1.15],"intersected_triangles":hits}


def write_stl(path, verts, faces):
    with path.open("wb") as f:
        f.write(("VANCE A5 "+path.stem+" millimetres, paper face down").encode().ljust(80,b" "))
        f.write(struct.pack("<I",len(faces)))
        for face in faces:
            tri = [verts[i] for i in face]
            n = face_normal(*tri)
            magnitude = math.hypot(*n)
            f.write(struct.pack("<12fH", *(x/magnitude for x in n), *tri[0], *tri[1], *tri[2], 0))
    data = path.read_bytes()
    assert len(data)==84+50*len(faces) and struct.unpack_from("<I", data, 80)[0]==len(faces)
    for i, face in enumerate(faces):
        coords = struct.unpack_from("<9f",data,84+50*i+12)
        assert max(abs(x-y) for x,y in zip(coords,(c for j in face for c in verts[j])))<5e-6


def slice_file(slicer, plate, outdir, model_height):
    out = outdir/(plate.stem+".gcode")
    args = [str(slicer),"--export-gcode","--dont-arrange","--bed-shape","0x0,200x0,200x200,0x200",
            "--layer-height","0.16","--first-layer-height","0.20","--nozzle-diameter","0.4",
            "--filament-diameter","1.75","--perimeters","3","--fill-density","20%",
            "--no-support-material","--brim-width","0","--output",str(out),str(plate)]
    proc = subprocess.run(args,check=True,capture_output=True,text=True)
    raw = out.read_text(errors="replace")
    def match(expression):
        return re.search(expression, raw, flags=re.M).group(1).strip()
    problems = [s for s in (proc.stdout+proc.stderr).splitlines() if re.search(r"warn|error",s,re.I)]
    assert not problems, problems
    last_z = [float(z) for z in re.findall(r"^;Z:([\d.]+)",raw,re.M)]
    assert last_z and abs(min(last_z)-.20)<.001 and abs(max(last_z)-model_height)<=.18
    assert "G1 " in raw and len(last_z)==raw.count(";LAYER_CHANGE")
    return {"slicer":match(r"^; generated by (PrusaSlicer [^ ]+)"),
            "layer_count":len(last_z), "first_and_last_layer_z_mm":[last_z[0],last_z[-1]],
            "extruded_cm3":float(match(r"^; filament used \[cm3\] = ([\d.]+)")),
            "estimated_normal_time":match(r"^; estimated printing time \(normal mode\) = ([^\n]+)"),
            "support":False,"brim_mm":0,"warnings":problems}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--slicer", type=Path, help="Optional PrusaSlicer console binary.")
    p.add_argument("--source", type=Path, default=SOURCE)
    p.add_argument("--out", type=Path, default=HERE)
    args = p.parse_args()
    folder = args.out
    folder.mkdir(parents=True,exist_ok=True)
    assert digest(args.source)==SOURCE_SHA, "unexpected source revision"
    with ZipFile(args.source) as zin:
        root=ET.fromstring(zin.read(MODEL))
        assert root.get("unit")=="millimeter"
        objs,build=root.find("{*}resources"),root.find("{*}build")
        kept={}
        for obj in list(objs):
            i=obj.get("id")
            if i not in PARTS:
                objs.remove(obj)
                continue
            assert obj.get("name")==PARTS[i]
            kept[i]=ET.tostring(obj)
        for item in list(build):
            if item.get("objectid") not in PARTS:
                build.remove(item)
        assert [x.attrib for x in build]==[{"objectid":"1"},{"objectid":"2"}]
        plate=folder/"thumb-index-passive.3mf"
        with ZipFile(plate,"w") as dst:
            for name in zin.namelist():
                entry=ZipInfo(name,(2026,1,1,0,0,0))
                entry.compress_type=ZIP_DEFLATED
                dst.writestr(entry,ET.tostring(root,encoding="utf-8",xml_declaration=True)
                             if name==MODEL else zin.read(name))
    report={"source_sha256":SOURCE_SHA,"three_mf_sha256":digest(plate),"units":"mm","parts":{}}
    with ZipFile(plate) as z:
        assert z.testzip() is None
        tree=ET.fromstring(z.read(MODEL))
        assert [x.attrib for x in tree.find("{*}build")]==[{"objectid":"1"},{"objectid":"2"}]
        for obj in tree.find("{*}resources"):
            i,name=obj.get("id"),obj.get("name")
            assert ET.tostring(obj)==kept[i]
            verts,faces=mesh(obj)
            info=inspect(verts,faces)
            stl=folder/f"{name}-passive.stl"
            write_stl(stl,verts,faces)
            info["binary_stl_sha256"]=digest(stl)
            report["parts"][name]=info
    a,b=(report["parts"][n]["bounds_mm"] for n in PARTS.values())
    report["minimum_x_gap_between_bounds_mm"]=round(b[0][0]-a[1][0],4)
    assert report["minimum_x_gap_between_bounds_mm"]>4
    if args.slicer:
        with TemporaryDirectory() as tmp:
            heights={p:row["size_xyz_mm"][2] for p,row in report["parts"].items()}
            jobs=[(plate,max(heights.values()))]+[(folder/f"{p}-passive.stl",z) for p,z in heights.items()]
            report["dry_slice"]={f.name:slice_file(args.slicer, f, Path(tmp), z) for f,z in jobs}
    result_name="checks.json" if args.slicer else "geometry-checks.json"
    (folder/result_name).write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
