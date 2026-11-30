"""Inspect one official free Flash CPU DLL without installing or changing policy."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
NAME = "libflash_cpu-windows-x86_64-0c1fbc64d3c62be2.dll"
DIGEST = "8c8f8734b2c9baf5babeb3183cce42ab9d3a733e40064567ee96e65bc8bb3863"
SUMS_DIGEST = "6da594a07cf913b79588caf208073ce6bdc9e7e6b34652d2e426fe03bbede7ed"
SIZE = 4947968
RELEASE = "v1.2.1"
EXPORTS = ("flash_engine_create", "flash_engine_destroy", "flash_engine_speak_chunks")


def check(directory):
    directory = directory.resolve()
    if not directory.is_relative_to((ROOT / ".vance").resolve()):
        raise ValueError("private-asset-directory-required")
    dll = directory / NAME
    raw = dll.read_bytes()
    sums = (directory / "SHA256SUMS").read_bytes()
    if len(raw) != SIZE or sha256(raw).hexdigest() != DIGEST or sha256(sums).hexdigest() != SUMS_DIGEST:
        raise ValueError("official-public-asset-mismatch")
    if not any(line.split() == [DIGEST, NAME] for line in sums.decode("ascii").splitlines()):
        raise ValueError("release-checksum-disagreement")
    pe = struct.unpack_from("<I", raw, 0x3C)[0]
    if (
        raw[:2] != b"MZ"
        or raw[pe : pe + 4] != b"PE\0\0"
        or struct.unpack_from("<H", raw, pe + 4)[0] != 0x8664
    ):
        raise ValueError("unexpected-native-architecture")
    return dll


LOAD_PROBE = """import ctypes, json, sys
try:
    lib = ctypes.CDLL(sys.argv[1])
    missing = [name for name in sys.argv[2:] if not hasattr(lib,name)]
    print(json.dumps({'loaded': not missing, 'missing_exports': missing}))
except OSError as exc:
    print(json.dumps({'loaded': False, 'winerror': getattr(exc, 'winerror', None), 'errno': exc.errno, 'error_type': type(exc).__name__}))
"""


def run(directory):
    directory = directory.resolve()
    report_path = directory / "native-admission-report.json"
    if report_path.exists():
        raise ValueError("preserve-existing-native-admission-report")
    dll = check(directory)
    allowed = {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "TEMP", "TMP", "PATH", "PATHEXT"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", LOAD_PROBE, str(dll), *EXPORTS],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    report = {
        "release": RELEASE,
        "asset_verified": True,
        "sha256": DIGEST,
        "size_bytes": SIZE,
        "architecture": "Windows x86-64",
        "authenticode_status": "NotSigned (observed before run)",
        "ordinary_child_exit": result.returncode,
        "spend": 0,
        "weights_downloaded": False,
        "policy_changed": False,
        "actual_speech": False,
        "owner_data": False,
    }
    try:
        report["native_load"] = json.loads(result.stdout.strip())
    except (ValueError, TypeError):
        report["native_load"] = {"loaded": False, "unclassified_child_result": True}
    report["admitted_for_next_lab_stage"] = (
        result.returncode == 0 and report["native_load"].get("loaded") is True
    )
    report_path.write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-directory", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.asset_directory), indent=2))
