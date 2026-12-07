"""Record the two desk sensors together and replay their common observation period."""
import argparse
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent


def environment():
    problems = []
    try:
        import cv2
        if not hasattr(cv2, "aruco"):
            problems.append("This OpenCV installation lacks ArUco support.")
    except ImportError:
        problems.append("OpenCV with ArUco is missing.")
    ports = []
    try:
        from serial.tools import list_ports
        ports = [port.device for port in list_ports.comports()]
    except ImportError:
        problems.append("pyserial is missing.")
    if not shutil.which("node"):
        problems.append("Node.js is missing.")
    return problems, ports


def capture_pair(commands, duration):
    children = []
    try:
        for command in commands:
            children.append(subprocess.Popen(command))
        deadline = time.monotonic() + duration + 30
        while True:
            results = [child.poll() for child in children]
            if any(result not in (None, 0) for result in results):
                raise RuntimeError("A recorder failed. Its diagnostic appears above. Partial logs are preserved.")
            if all(result == 0 for result in results):
                return
            if time.monotonic() > deadline:
                raise RuntimeError("A recorder did not finish within the trial window. Partial logs are preserved.")
            time.sleep(.08)
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true", help="List prerequisites and serial ports without opening either device.")
    p.add_argument("--port", help="Port belonging to your programmed Uno, such as COM5.")
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--plane", action="store_true", help="Also measure knob and hand angles against the printed A5 desk sheet.")
    p.add_argument("--seconds", type=int, default=40)
    p.add_argument("--out", type=Path, help="New directory for logs. Defaults to VANCE-hand-trials under your user folder.")
    args = p.parse_args()
    problems, ports = environment()
    if args.check:
        print("Serial ports visible:", ", ".join(ports) or "(none)")
        print("Runtime:", " ".join(problems) if problems else "Python camera/serial packages and Node available.")
        return 0
    if not args.port or args.camera < 0 or not 5 <= args.seconds <= 1800:
        p.error("Supply --port for the programmed Uno, a nonnegative camera index, and 5 to 1800 seconds.")
    if problems:
        p.error(" ".join(problems) + " See THUMB_INDEX_BEFORE_ORDER.md for dependencies.")
    if args.port.casefold() not in {port.casefold() for port in ports}:
        p.error("Selected serial port is unavailable. Use --check to see connected ports.")
    directory = args.out or Path.home()/"VANCE-hand-trials"/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    pad, optics, result = (directory/n for n in ("pad.jsonl", "optics.jsonl", "result.json"))
    print("Recording numeric features in", directory, flush=True)
    capture_pair([
        [sys.executable, str(ROOT/"pad-bench/log_pad.py"), "--port", args.port,
         "--seconds", str(args.seconds), "--out", str(pad)],
        [sys.executable, str(ROOT/"optical-bench/record_optics.py"), "--camera", str(args.camera),
         "--seconds", str(args.seconds), "--out", str(optics)] + (["--plane"] if args.plane else [])
    ], args.seconds)
    subprocess.run([shutil.which("node"), str(ROOT/"bench-replay/replay.mjs"), "--pad", str(pad),
                    "--optics", str(optics), "--same-host-session", "--out", str(result)], check=True)
    print("Paired trial report:", result)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
