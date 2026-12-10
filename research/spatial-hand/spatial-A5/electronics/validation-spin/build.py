"""Rebuild the reviewed single-up JLC files using KiCad 10 Python and CLI."""
import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from xml.sax.saxutils import escape
import pcbnew as k

ROOT = Path(__file__).resolve().parents[1]
PCB = ROOT / "design/digit_a3.kicad_pcb"
SCH = PCB.with_suffix(".kicad_sch")
LAYERS = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.Mask,B.Mask,F.Silkscreen,B.Silkscreen,Edge.Cuts"
# Exact supplier matches. An empty code requires exact-MPN global sourcing.
CODES = dict(C1="C28323", C2="", C3="C117956", C4="C14663", C5="C2182735",
             C6="C14663", C7="C14663", D1="C125099", J1="C160402", R1="C14675",
             R3="C14675", R6="C114662", R7="C114662", R11="C22548", SW1="C221841",
             U1="", U2="C2860914", U3="C5299881", U4="C481766", U6="C2681320", U7="C2869734", U8="C687395", Q1="", D2="C194628", D3="",
             R2="C112307", R4="", R5="C114662", C8="C14663", C9="C14663")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def cam_content(path):
    # Only exporter-clock metadata varies between otherwise identical plots.
    return b"".join(line for line in path.read_bytes().splitlines(keepends=True)
                    if not line.startswith((b"%TF.CreationDate,", b"G04 Created by KiCad ",
                                            b"; DRILL file KiCad ", b"; #@! TF.CreationDate,")))

def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)

def placement_map(out, footprints):
    """Stationary antenna edge up. Mirror the *drawing* only for underside inspection."""
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 660">',
           '<rect width="720" height="660" fill="#fff"/>',
           '<g font-family="sans-serif" fill="#182b37">',
           '<text x="26" y="32" font-size="22">Locate A5 Ã‚Â· placement review</text>',
           '<text x="26" y="55" font-size="14">Antenna edge up on both faces. Orange = land 1. Blue = land 2.</text>']
    for bottom, left, title in ((False,30,"Top Ã‚Â· radio"),(True,390,"Bottom Ã‚Â· optical")):
        svg.append(f'<text x="{left}" y="92" font-size="18">{title}</text>')
        svg.append(f'<rect x="{left}" y="113" width="280" height="500" fill="#f2f6f6" stroke="#223"/>')
        def xy(point):
            x=k.ToMM(point.x)
            return left+20*(14-x if bottom else x),113+20*k.ToMM(point.y)
        labels=[]
        for ref,f in sorted(footprints.items()):
            if f.IsFlipped()!=bottom:
                continue
            for pad in f.Pads():
                x,y=xy(pad.GetPosition())
                color={"1":"#d85400","2":"#247ba0"}.get(pad.GetNumber(),"#819697")
                # Land centers, not a second set of copper fabrication artwork.
                svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="{color}"/>')
            x,y=xy(f.GetPosition())
            labels.append(f'<text x="{x:.2f}" y="{y-4:.2f}" text-anchor="middle" font-size="12" '
                          f'stroke="white" stroke-width="2.5" paint-order="stroke">{escape(ref)}</text>')
        svg.extend(labels)
    svg.append('<text x="26" y="643" font-size="14">J4 = bare SWD lands. CPL uses one common board coordinate system.</text></g></svg>')
    (out/"placement.svg").write_text("\n".join(svg)+"\n",encoding="utf8",newline="\n")

def build(out, tmp):
    out.mkdir(parents=True, exist_ok=False)
    cli = Path(sys.executable).with_name("kicad-cli.exe")
    def run(*args):
        subprocess.run([cli, *args], check=True)

    run("sch", "erc", "--severity-all", "--exit-code-violations", "--format", "json", "-o", tmp/"erc.json", SCH)
    run("pcb", "drc", "--refill-zones", "--all-track-errors", "--schematic-parity", "--severity-all",
        "--exit-code-violations", "--format","json","-o",tmp/"drc.json",PCB)
    run("sch","export","netlist","--format","kicadxml","-o",tmp/"net.xml",SCH)
    run("pcb","export","gerbers","--check-zones","--no-protel-ext","--layers",LAYERS,"-o",tmp,PCB)
    saved = tmp/"saved-copper"
    run("pcb","export","gerbers","--no-protel-ext","--layers","F.Cu,In1.Cu,In2.Cu,B.Cu","-o",saved,PCB)
    saved_layers = list(saved.glob("*.gbr"))
    assert len(saved_layers)==4
    for layer in saved_layers:
        assert cam_content(layer)==cam_content(tmp/layer.name), f"Stale saved copper: {layer.name}"
    run("pcb","export","drill","--excellon-separate-th","-o",tmp,PCB)
    run("pcb","export","pos","--side","both","--format","csv","--units","mm","-o",tmp/"pos.csv",PCB)
    erc, drc = (json.loads((tmp/n).read_bytes()) for n in ("erc.json","drc.json"))
    assert not any(s["violations"] for s in erc["sheets"])
    assert not any(drc[n] for n in ("violations","unconnected_items","schematic_parity"))
    board = k.LoadBoard(str(PCB))
    antenna = [z for z in board.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowPads()]
    assert len(antenna)==1
    keepout = antenna[0]
    bounds = keepout.GetBoundingBox()
    assert [k.ToMM(x) for x in (bounds.GetLeft(),bounds.GetTop(),bounds.GetRight(),bounds.GetBottom())] == [0,0,14,3.15]
    assert set(keepout.GetLayerSet().Seq()) == {k.F_Cu,k.In1_Cu,k.In2_Cu,k.B_Cu}
    assert keepout.GetDoNotAllowZoneFills() and keepout.GetDoNotAllowVias() and keepout.GetDoNotAllowTracks()
    fp = {f.GetReference():f for f in board.GetFootprints()}
    net = ET.parse(tmp/"net.xml")
    sch = {c.get("ref"):c for c in net.findall(".//components/comp")}
    sch_pins = {(n.get("ref"),n.get("pin")):v.get("name") for v in net.findall(".//nets/net") for n in v.findall("node")}
    pcb_pins = {(ref,p.GetNumber()):p.GetNetname() for ref,f in fp.items() for p in f.Pads() if p.GetNumber() and p.GetNetname()}
    assert pcb_pins == sch_pins
    for key, net_name in {("U1","1"):"PROTECTED", ("U1","2"):"GND", ("U1","3"):"UV_RUN",
                          ("U1","5"):"VPRE", ("C1","1"):"VPRE", ("C1","2"):"GND",
                          ("C2","1"):"PROTECTED", ("C2","2"):"GND"}.items():
        assert pcb_pins[key] == net_name, key
    audit = {r["reference"]:r for r in csv.DictReader((ROOT/"design/component-audit.csv").read_text().splitlines())}
    cpl, groups, pads, orientation = [], defaultdict(list), {}, []
    library_board = k.BOARD()
    library_board.SetCopperLayerCount(board.GetCopperLayerCount())
    pos = {r["Ref"]:r for r in csv.DictReader((tmp/"pos.csv").read_text().splitlines())}
    assert set(sch)==set(fp)==set(audit)==set(pos)==set(CODES)|{"J4"}
    for ref,f in sorted(fp.items()):
        row = audit[ref]
        mpn = sch[ref].find("./fields/field[@name='MPN']").text
        assert mpn==row["MPN_or_board_feature"]==f.GetFieldText("MPN")
        assert sch[ref].findtext("footprint")==row["footprint"]==f.GetFPIDAsString()
        pkg = row["footprint"].split(":")[1]
        lib = k.FootprintLoad(str(ROOT/"libraries/Pod_R2.pretty"),pkg)
        assert lib
        library_board.Add(lib)
        # Compare every placed copper land with the same library pattern,
        # after reproducing its native side and rotation.
        if f.IsFlipped():
            lib.Flip(lib.GetPosition(), k.FLIP_DIRECTION_TOP_BOTTOM)
        lib.SetOrientation(f.GetOrientation())
        lib.SetPosition(f.GetPosition())
        def lands(item):
            return sorted((p.GetNumber(),p.GetPosition().x,p.GetPosition().y,p.GetSize().x,p.GetSize().y,
                           p.GetShape(),p.GetOrientationDegrees() % 180,p.GetRoundRectRadiusRatio(),
                           p.GetDrillSize().x,p.GetDrillSize().y,p.GetLayerSet().FmtHex()) for p in item.Pads())
        assert lands(f)==lands(lib),ref
        pads[ref]=len(lands(f))
        p=pos[ref]
        assert abs(float(p["PosX"])-float(row["x_mm"]))<0.00001
        assert abs(float(p["PosY"])+float(row["y_mm"]))<0.00001
        assert abs((float(p["Rot"])-float(row["rotation_deg"])+180)%360-180)<0.00001
        assert p["Side"]=={"F.Cu":"top","B.Cu":"bottom"}[row["side"]]
        if ref!="J4":
            groups[mpn,pkg,CODES[ref]].append(ref)
            cpl.append([ref,p["PosX"],p["PosY"],p["Side"].capitalize(),p["Rot"]])
            for land in f.Pads():
                if land.GetNumber() in ("1","2"):
                    xy = land.GetPosition()
                    orientation.append([ref,p["Side"],land.GetNumber(),k.ToMM(xy.x),-k.ToMM(xy.y),land.GetNetname()])
    write_csv(out/"BOM.csv",["Comment","Designator","Footprint","LCSC Part #"],
              ([mpn,",".join(refs),pkg,code] for (mpn,pkg,code),refs in groups.items()))
    write_csv(out/"CPL.csv",["Designator","Mid X","Mid Y","Layer","Rotation"],cpl)
    write_csv(out/"orientation.csv",["Ref","Side","Land","Board X mm","Board Y mm","Net"],sorted(orientation))
    placement_map(out,fp)
    with (ROOT/"five-role-first/parts-to-order.csv").open(encoding="utf8", newline="") as source:
        ordered = {}
        for row in csv.DictReader(source):
            refs = row["Reference(s)"].split()
            if not any(ref in CODES for ref in refs):
                continue  # off-board test fixture
            assert all(ref in CODES and ref not in ordered for ref in refs)
            assert int(row["Qty one assembled board"]) == len(refs)
            assert int(row["Qty five assembled boards"]) == 5*len(refs)
            ordered.update(dict.fromkeys(refs,row["Exact manufacturer part"]))
    assert ordered == {r:audit[r]["MPN_or_board_feature"] for r in CODES}
    assert ordered["U1"] == "TPS7A2025PDBVR" and ordered["C1"] == "CL21B105KBFNNNE"
    assert ordered["C2"] == "C1608X7R1H105K080AB"
    assert len(cpl)==30 and Counter(r[3] for r in cpl)=={"Top":11,"Bottom":19}
    # Reopen the customer-facing CSVs, including quoted, grouped designators.
    issued = {}
    for row in csv.DictReader((out/"BOM.csv").read_text().splitlines()):
        for ref in row["Designator"].split(","):
            assert ref not in issued and row["LCSC Part #"] == CODES[ref]
            assert row["Footprint"] == audit[ref]["footprint"].split(":")[1]
            issued[ref] = row["Comment"]
    assert issued == ordered
    positions = list(csv.DictReader((out/"CPL.csv").read_text().splitlines()))
    assert len(positions)==len(issued) and {r["Designator"] for r in positions}==set(issued)
    for row in positions:
        part = fp[row["Designator"]]
        assert (float(row["Mid X"]),float(row["Mid Y"])) == (k.ToMM(part.GetX()),-k.ToMM(part.GetY()))
        assert row["Layer"] == ("Bottom" if part.IsFlipped() else "Top")
        assert abs((float(row["Rotation"])-part.GetOrientationDegrees()+180)%360-180)<1e-6
    outline=(tmp/"digit_a3-Edge_Cuts.gbr").read_text()
    assert "%FSLAX46Y46*%" in outline and "%MOMM*%" in outline
    corners=re.findall(r"X(-?\d+)Y(-?\d+)D0[12]\*",outline)
    assert len(corners)==8 and {(int(x),int(y)) for x,y in corners}=={(0,0),(14000000,0),(0,-25000000),(14000000,-25000000)}
    assert board.GetCopperLayerCount()==4 and k.ToMM(board.GetDesignSettings().GetBoardThickness())==1
    holes=defaultdict(list)
    def hole(pos,diameter):
        return (round(k.ToMM(pos.x),3),round(-k.ToMM(pos.y),3),round(k.ToMM(diameter),3))
    vias=Counter()
    for tr in board.GetTracks():
        if isinstance(tr,k.PCB_VIA):
            holes["PTH"].append(hole(tr.GetPosition(),tr.GetDrillValue()))
            vias[k.ToMM(tr.GetWidth(k.F_Cu)),k.ToMM(tr.GetDrillValue())]+=1
    for f in fp.values():
        for pad in f.Pads():
            drill=pad.GetDrillSize()
            if drill.x:
                assert drill.x==drill.y
                holes["NPTH" if pad.GetAttribute()==k.PAD_ATTRIB_NPTH else "PTH"].append(hole(pad.GetPosition(),drill.x))
    for kind,expected in holes.items():
        lines=(tmp/f"digit_a3-{kind}.drl").read_text().splitlines()
        tools={int(m[1]):float(m[2]) for l in lines if (m:=re.fullmatch(r"T(\d+)C([\d.]+)",l))}
        hits=[]
        for l in lines:
            if re.fullmatch(r"T\d+",l): dia=tools[int(l[1:])]
            if m:=re.fullmatch(r"X([-.\d]+)Y([-.\d]+)",l): hits.append((float(m[1]),float(m[2]),dia))
        assert sorted(expected)==sorted(hits),kind
    assert "%TO.C,J4*%" not in (tmp/"digit_a3-B_Paste.gbr").read_text()
    assert vias=={(0.45,0.2):56} and len(holes["NPTH"])==2
    files=sorted([*tmp.glob("*.gbr"),*tmp.glob("*.drl")])
    assert len(files)==13
    for layer in tmp.glob("*.gbr"):
        body = layer.read_text()
        assert "%TF.FileFunction," in body and body.rstrip().endswith("M02*"), layer.name
    with zipfile.ZipFile(out/"Locate-A5-CAM.zip","w") as z:
        for p in files:
            z.writestr(zipfile.ZipInfo(p.name),cam_content(p),compress_type=zipfile.ZIP_DEFLATED)
    for report,name in ((drc,"DRC"),(erc,"ERC")):
        report.pop("date",None)
        (out/(name+".json")).write_text(json.dumps(report,indent=2)+"\n",encoding="utf8",newline="\n")
    manifest=dict(kicad=k.GetBuildVersion(),source_sha256_lf=digest(PCB.read_bytes().replace(b"\r\n",b"\n")),pads_by_reference=pads,
                  named_pad_entries=len(pcb_pins),declared_no_connect_entries=sum(n.startswith("unconnected-") for n in pcb_pins.values()),
                  via_pad_drill_mm={str(key):v for key,v in vias.items()},
                  holes={k:len(v) for k,v in holes.items()},placements=len(cpl),files={p.name:digest(p.read_bytes()) for p in sorted(out.iterdir())})
    (out/"checks.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf8",newline="\n")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path,help="New output directory")
    with tempfile.TemporaryDirectory() as work:
        build(parser.parse_args().output.resolve(),Path(work))
