"""Inventory and package the current source snapshot, never private state.

This is a source/package contract check, not full behavioral coverage or a
claim that the mutable working tree is a committed release.
"""

from __future__ import annotations
import argparse
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

from verify_pilot_archive import ROOT, expected_runtime, parity, _run
import run_shared_voice_studio as studio
from studio_asset_contract import static_asset_paths


def inventory(root):
    expected = sorted(expected_runtime(root))
    records = []
    functions = classes = 0
    for name in expected:
        file = root / "prototype" / name
        data = file.read_bytes()
        entry = {"path": name, "sha256": sha256(data).hexdigest(), "bytes": len(data)}
        if file.suffix == ".py":
            tree = ast.parse(data, filename=name)
            entry["functions"] = sum(
                isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(tree)
            )
            entry["classes"] = sum(isinstance(n, ast.ClassDef) for n in ast.walk(tree))
            functions += entry["functions"]
            classes += entry["classes"]
        records.append(entry)
    return {
        "runtime_paths": len(records),
        "by_extension": dict(Counter(Path(r["path"]).suffix for r in records)),
        "parsed_python_functions": functions,
        "parsed_python_classes": classes,
        "entries": records,
        "assets": static_asset_paths(root),
    }


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    source, wheels = output / "source", output / "wheels"
    source.mkdir()
    wheels.mkdir()
    original = inventory(ROOT)
    report = {
        "complete": False,
        "spend": 0,
        "source_type": "current working snapshot (not a Git release)",
        "inventory": original,
    }

    def save():
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    save()
    for entry in original["entries"]:
        rel = Path("prototype") / entry["path"]
        dest = source / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
        assert sha256(dest.read_bytes()).hexdigest() == entry["sha256"], rel
    shutil.copyfile(ROOT / "pyproject.toml", source / "pyproject.toml")
    assert inventory(source) == original
    build = ROOT / ".vance/build-env/Scripts/python.exe"
    runner = ROOT / ".vance/activity-env/Scripts/python.exe"
    assert build.is_file() and runner.is_file()
    env = studio.isolated_environment()
    env["PIP_NO_INDEX"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    # No source checkout imports or provider credentials during build.
    env.pop("PYTHONPATH", None)
    code, elapsed = _run(
        [
            str(build),
            "-m",
            "pip",
            "wheel",
            "--no-index",
            "--no-deps",
            "--no-build-isolation",
            "-w",
            str(wheels),
            str(source),
        ],
        source,
        env,
        output / "build.log",
    )
    report.update(build_exit=code, build_seconds=elapsed)
    if code:
        save()
        raise RuntimeError("snapshot wheel failed")
    packed = list(wheels.glob("vance_pilot-*.whl"))
    assert len(packed) == 1
    wheel = packed[0]
    report.update(
        wheel_sha256=sha256(wheel.read_bytes()).hexdigest(), runtime_byte_matches=parity(source, wheel)
    )
    env["PYTHONPATH"] = str(wheel)
    smoke = (
        "import sys; from pathlib import Path; import imperium.pilot.local_voice as v; "
        "assert str(Path(sys.argv[1])) in str(v.__file__); "
        "from imperium.pilot import engine, voice, studio_state, quick_replies, studio_google_connect; "
        "print('exact snapshot wheel imports verified')"
    )
    proc = subprocess.run(
        [str(runner), "-B", "-c", smoke, str(wheel)], cwd=source, env=env, capture_output=True, text=True
    )
    (output / "wheel-import.log").write_text(proc.stdout + proc.stderr, encoding="utf8")
    report["wheel_import_verified"] = (
        proc.returncode == 0 and "exact snapshot wheel imports verified" in proc.stdout
    )
    report["source_unchanged"] = inventory(ROOT) == original
    report["complete"] = report["wheel_import_verified"] and report["source_unchanged"]
    save()
    assert report["complete"]
    return {k: v for k, v in report.items() if k != "inventory"} | {
        "runtime_paths": original["runtime_paths"],
        "by_extension": original["by_extension"],
        "static_routes": len(original["assets"]["routes"]),
        "html_resources": len(original["assets"]["html_resources"]),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(studio.private_file(a.output)), indent=2))
