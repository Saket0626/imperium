"""Recheck the issued Locate manufacturing files and Alive v1 draft in disposable directories."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
V1 = HERE.parents[3] / "engineering-simulation/alive/v1"

def sums(directory):
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(directory.iterdir()) if f.is_file()}

def run(kicad_python):
    cli = kicad_python.with_name("kicad-cli.exe" if sys.platform=="win32" else "kicad-cli")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        packet = work/"packet"
        subprocess.run([kicad_python,HERE/"build.py",packet], check=True)
        expected = sums(HERE/"package")
        actual = sums(packet)
        if actual != expected:
            raise ValueError("Issued files differ: "+", ".join(
                k for k in sorted(actual.keys()|expected.keys()) if actual.get(k)!=expected.get(k)))
        geometry = work/"review"
        subprocess.run([kicad_python,HERE/"review_board.py",geometry],check=True)
        for name in ("pad-review.csv","geometry.json"):
            if (geometry/name).read_bytes() != (HERE/"review"/name).read_bytes():
                raise ValueError("Production design-review evidence changed: "+name)
        for script, record in (("power_bounds.py", "power-bounds.json"),
                               ("pack_fault_bounds.py", "pack-fault-bounds.json")):
            result = subprocess.check_output([sys.executable, HERE / script])
            if json.loads(result) != json.loads((HERE / "review" / record).read_bytes()):
                raise ValueError(f"Calculated evidence changed: {record}")
        se = HERE / "source-end"
        subprocess.run([sys.executable, se / "release.py", cli], check=True)
        subprocess.run([kicad_python, se / "check_sense.py"], check=True)
        lands = subprocess.check_output([kicad_python, se / "probe_lands.py"]).splitlines()
        if lands != (se / "probe-lands.csv").read_bytes().splitlines():
            raise ValueError("Source coupon probe locations changed")
        margins = json.loads(subprocess.check_output([sys.executable, se / "margins.py"]))
        if margins != json.loads((se / "margins.json").read_bytes()):
            raise ValueError("Source coupon calculated margins changed")
        subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", se, "-p", "test_grade_fault.py"], check=True)
        v1 = work/"v1"
        v1.mkdir()
        for source in ("draft.py","sym-lib-table","alive-v1.kicad_pro"):
            shutil.copyfile(V1/source,v1/source)
        subprocess.run([sys.executable,v1/"draft.py"],check=True)
        for filename in ("Alive.kicad_sym","alive-v1.kicad_sch"):
            if (v1/filename).read_bytes() != (V1/filename).read_bytes():
                raise ValueError(filename+" stale")
        sch = v1/"alive-v1.kicad_sch"
        subprocess.run([cli,"sch","erc","--severity-all","--exit-code-violations","--format","json",
                        "-o",work/"erc.json",sch],check=True)
        subprocess.run([cli,"sch","export","netlist","--format","kicadxml","-o",work/"net.xml",sch],check=True)
        xml = ET.parse(work/"net.xml")
        nets = {net.get("name").lstrip("/"):sorted((n.get("ref"),n.get("pin")) for n in net.findall("node"))
                for net in xml.findall(".//nets/net")}
        # Independent rev-7 boundary checks: bench power, FPGA control and pixel timing.
        boundaries = {
            "BENCH_CELL_SIM":[("J1","1"),("U3","E3")],
            "PANEL_10V":[("A1","IF5"),("J3","1")],
            "SPI_CLK":[("U1","K4"),("U2","D2")], "SPI_CS":[("U1","K3"),("U2","B1")],
            "SPI_COPI":[("U1","K2"),("U2","C3")], "SPI_CIPO":[("U1","K7"),("U2","D3")],
            "PIX_CLK":[("A1","IF1"),("U2","G5")], "H_SYNC":[("A1","IF2"),("U2","G6")],
            "V_SYNC":[("A1","IF3"),("U2","G4")],
        }
        for name, endpoints in boundaries.items():
            if nets.get(name) != endpoints:
                raise ValueError(f"Unexpected {name} endpoints: {nets.get(name)}")
        digest=hashlib.sha256(json.dumps(nets,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        release = json.loads((V1.parent/"evidence/v1-netlist.json").read_text())
        if digest!=release["nets_sha256"] or len(nets)!=release["nets"]:
            raise ValueError("Alive pin/net projection changed")
        print(f"Exact match: {len(actual)} released files; Alive draft {len(nets)} labeled nets, SHA-256 {digest}")

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kicad_python",type=Path)
    run(parser.parse_args().kicad_python.resolve())
