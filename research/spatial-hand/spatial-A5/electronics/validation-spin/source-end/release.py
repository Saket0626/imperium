"""Build or verify the SE-01 quote packet. Run with ordinary Python and KiCad 10 CLI."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

HERE = Path(__file__).resolve().parent
LAYERS = "F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts"
# Package-face pin numbers. Compare the independent circuit contract to the native netlist.
PINS = {
    "J1": "RAW GND", "J2": "OUT GND", "SW1": "- RAW BSW", "SW2": "BIAS BTN",
    "R7": "RAW KELVIN", "U1": "BIAS - LIMIT GND GND CLEAR KELVIN RAW",
    "U2": "COMM KELVIN GND RUN - RAW", "U3": "COMM KELVIN GND RUN - RAW",
    "L1": "COMM OUT", "D1": "COMM GND", "U4": "CLK BIAS - GND RUN CLEAR BIAS BIAS",
    "R8": "POR_CT BIAS", "U5": "CLEAR GND BIAS POR_CT BIAS BIAS", "U6": "- FILTER GND CLK BIAS",
    "R1": "BSW BIAS", "R2": "LIMIT GND", "R3": "BIAS CLEAR", "R4": "BTN FILTER",
    "R5": "FILTER GND", "R6": "RUN GND", "C1": "BIAS GND", "C2": "BIAS GND",
    "C3": "BIAS GND", "C4": "BIAS GND", "C5": "FILTER GND",
}


def normalized(file):
    # Remove exporter wall-clock metadata while preserving the actual CAM records.
    skip = (b"%TF.CreationDate,", b"G04 Created by KiCad ", b"; DRILL file KiCad ", b"; #@! TF.CreationDate,")
    return b"".join(line for line in file.read_bytes().splitlines(keepends=True) if not line.startswith(skip))


def write_csv(file, header, rows):
    with file.open("w", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def export(cli, root, output):
    def run(*args):
        subprocess.run([cli, *args], check=True, stdout=subprocess.DEVNULL)
    sch, pcb = HERE / "source_end.kicad_sch", HERE / "source_end.kicad_pcb"
    for kind, source, extra in [("sch", sch, []), ("pcb", pcb, ["--schematic-parity", "--all-track-errors"])]:
        check = "erc" if kind == "sch" else "drc"
        run(kind, check, "--severity-all", "--exit-code-violations", *extra, "--format", "json", "-o", root / check, source)
        report = json.loads((root / check).read_bytes())
        report.pop("date", None)
        (output / (check + ".json")).write_bytes((json.dumps(report, indent=2) + "\n").encode())
    run("sch", "export", "netlist", "--format", "kicadxml", "-o", root / "nets.xml", sch)
    xml = ET.parse(root / "nets.xml")
    nets = {(n.get("ref"), n.get("pin")): net.get("name") for net in xml.findall(".//nets/net") for n in net.findall("node")}
    expected = {(ref, str(i)): net for ref, pins in PINS.items() for i, net in enumerate(pins.split(), 1)}
    actual = {pin: "-" if net.startswith("unconnected-") else net for pin, net in nets.items()}
    if actual != expected:
        raise ValueError("Schematic differs from the pack-end pin contract")
    groups = {}
    for comp in xml.findall(".//components/comp"):
        ref = comp.get("ref")
        if ref in ("J1", "J2"):
            continue
        key = comp.findtext("./fields/field[@name='MPN']"), comp.findtext("footprint").split(":")[1]
        groups.setdefault(key, []).append(ref)
    write_csv(output / "BOM.csv", ["Comment", "Designator", "Footprint", "LCSC Part #"],
              [(mpn, ",".join(sorted(refs)), fp, "") for (mpn, fp), refs in sorted(groups.items())])
    run("pcb", "export", "pos", "--format", "csv", "--side", "both", "--units", "mm", "-o", root / "pos.csv", pcb)
    with (root / "pos.csv").open(encoding="utf8") as stream:
        rows = [r for r in csv.DictReader(stream) if r["Ref"] not in ("J1", "J2")]
    if {r["Ref"] for r in rows} != set(PINS) - {"J1", "J2"} or len(rows) != len(PINS) - 2:
        raise ValueError("Placement/BOM designators differ")
    write_csv(output / "CPL.csv", ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"],
              [(r["Ref"], r["PosX"], r["PosY"], r["Side"].capitalize(), r["Rot"]) for r in rows])
    cam = root / "cam"
    run("pcb", "export", "gerbers", "--check-zones", "--no-protel-ext", "--layers", LAYERS, "-o", cam, pcb)
    run("pcb", "export", "gerbers", "--no-protel-ext", "--layers", "F.Cu,B.Cu", "-o", root / "saved", pcb)
    for layer in ("F_Cu", "B_Cu"):
        name = "source_end-" + layer + ".gbr"
        if normalized(cam / name) != normalized(root / "saved" / name):
            raise ValueError("Saved copper differs from filled plot")
    run("pcb", "export", "drill", "--excellon-separate-th", "-o", cam, pcb)
    files = sorted([*cam.glob("*.drl"), *cam.glob("*.gbr")])
    if len(list(cam.glob("*.gbr"))) != 9 or not list(cam.glob("*PTH.drl")):
        raise ValueError("Incomplete CAM")
    with zipfile.ZipFile(output / "SE-01-CAM.zip", "w") as archive:
        for f in files:
            archive.writestr(zipfile.ZipInfo(f.name), normalized(f), compress_type=zipfile.ZIP_DEFLATED)


def hashes(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli")
    parser.add_argument("--output", type=Path, help="New directory for an export. Default compares the issued packet.")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        out = args.output or root / "packet"
        out.mkdir()
        export(args.cli, root, out)
        actual = hashes(out)
        if args.output is None and actual != hashes(HERE / "package"):
            raise SystemExit("Issued source-end files differ")
        print(json.dumps(actual, indent=2, sort_keys=True))
