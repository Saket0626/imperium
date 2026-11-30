"""Build and verify an exact committed VANCE wheel without touching live state.

Uses the already installed local build/test interpreters, no dependency fetch,
archive-only source and fixture suites. Output must be a new local directory.
The source checkout (including uncommitted changes) is never staged or used to
import the runtime under test.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
import subprocess
import time
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = "imperium/"
DEFAULT_TESTS = (
    "test_pilot_google_forms_provider", "test_pilot_google_forms_connection", "test_pilot_google_forms_setup",
    "test_pilot_forms_transient_workflow", "test_pilot_classroom_transient_workflow",
    "test_pilot_onenote_transient_workflow", "test_pilot_trello_transient_workflow", "test_pilot_gitlab_transient_workflow",
    "test_pilot_transient_read", "test_read_provider_registry_contract", "test_pilot_exact_owner_reads",
    "test_pilot_capability_truth", "test_pilot_connection_directory", "test_pilot_studio_read_targets",
    "test_pilot_local_voice", "test_pilot_reply_evidence", "test_pilot_same_turn_repair",
    "test_pilot_offline_repair_candidate", "test_pilot_offline_reference_projection", "test_pilot_offline_science_reference", "test_pilot_studio_lead_intake",
    "test_pilot_studio_lead_queue", "test_pilot_studio_lead_lifecycle", "test_pilot_studio_lead_followup", "test_pilot_leads",
    "test_pilot_reply_wait", "test_pilot_offline_owner", "test_pilot_company_word_game", "test_pilot_company_game_session",
    "test_pilot_studio_reminder_entry", "test_pilot_studio_reminders",
    "test_pilot_studio_conversation_activity",
    "test_pilot_nws_public_provider", "test_pilot_studio_nws_public",
    "test_vance_owner_studio_provider_keys",
    "test_vance_google_forms_setup_launcher", "test_mcp_curated_read_fixture", "test_stock_voice_listening_builder",
    "test_verify_pilot_archive",
)
_REVISION = re.compile(r"[a-f0-9]{40}\Z")
_MODULE = re.compile(r"test_[a-z0-9_]+\Z")


def fixture_summary(log):
    """Count actual passed fixtures separately from optional skipped cases."""
    counts = re.findall(r"^Ran (\d+) tests? in (\d+(?:\.\d+)?)s$", log, flags=re.MULTILINE)
    if len(counts) != 1:
        return None
    statuses = re.findall(r"^OK(?: \(([^\r\n]+)\))?$", log, flags=re.MULTILINE)
    if len(statuses) != 1:
        return None
    count, seconds = int(counts[0][0]), float(counts[0][1])
    categories = {}
    if statuses[0]:
        for field in statuses[0].split(", "):
            match = re.fullmatch(r"(skipped|expected failures)=(\d+)", field)
            if match is None or match[1] in categories:
                return None
            categories[match[1]] = int(match[2])
    skipped, expected = categories.get("skipped", 0), categories.get("expected failures", 0)
    passed = count - skipped - expected
    if passed <= 0:
        return None
    return {"tests": count, "passed_tests": passed, "skipped_tests": skipped,
            "expected_failures": expected, "fixture_test_seconds": seconds}


def failed_fixture_summary(log):
    """Report actual failed-run aggregates without inventing a pass count.

    unittest failure/error totals include subtest instances, so subtracting
    them from testsRun is not a count of distinct successful test methods.
    """
    counts = re.findall(r"^Ran (\d+) tests? in (\d+(?:\.\d+)?)s$", log, flags=re.MULTILINE)
    statuses = re.findall(r"^FAILED \(([^\r\n]+)\)$", log, flags=re.MULTILINE)
    if len(counts) != 1 or len(statuses) != 1:
        return None
    categories = {}
    keys = {"failures": "failure_instances", "errors": "error_instances", "skipped": "skipped_tests",
            "expected failures": "expected_failures", "unexpected successes": "unexpected_successes"}
    for field in statuses[0].split(", "):
        match = re.fullmatch(r"([a-z ]+)=(\d+)", field)
        if match is None or match[1] not in keys or match[1] in categories:
            return None
        categories[match[1]] = int(match[2])
    if not any(categories.get(k, 0) for k in ("failures", "errors", "unexpected successes")):
        return None
    return {"tests": int(counts[0][0]), "fixture_test_seconds": float(counts[0][1]),
            **{label: categories.get(key, 0) for key, label in keys.items()}}


def archive_paths(names):
    """Reject aliases, parent/absolute paths, backslashes and duplicate names."""
    seen = set()
    for name in names:
        if type(name) is not str or not name or "\\" in name or ":" in name or "\0" in name:
            raise ValueError("invalid-archive-path")
        name = name.removesuffix("/")
        path = PurePosixPath(name)
        if path.is_absolute() or not path.parts or any(p in {".", ".."} for p in name.split("/")) or str(path) != name:
            raise ValueError("invalid-archive-path")
        key = name.casefold()
        if key in seen:
            raise ValueError("duplicate-archive-path")
        seen.add(key)


def extract(archive, dest):
    with ZipFile(archive) as packed:
        archive_paths(packed.namelist())
        for item in packed.infolist():
            if stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError("archive-symlink-refused")
        packed.extractall(dest)


def expected_runtime(source):
    prototype = source / "prototype"
    package = prototype / "imperium"
    expected = {path.relative_to(prototype).as_posix() for path in package.rglob("*.py") if path.is_file()}
    ui = package / "pilot/voice_lab"
    expected |= {path.relative_to(prototype).as_posix() for path in ui.iterdir()
                 if path.is_file() and path.suffix in {".html", ".js", ".css"}}
    expected |= {path.relative_to(prototype).as_posix() for path in (ui / "assets").iterdir()
                 if path.is_file() and path.suffix in {".jpg", ".woff2", ".txt"}}
    if not expected:
        raise ValueError("runtime-source-unavailable")
    return expected


def parity(source, wheel):
    with ZipFile(wheel) as packed:
        archive_paths(packed.namelist())
        names = {name for name in packed.namelist() if name.startswith(RUNTIME) and not name.endswith("/")}
        expected = expected_runtime(source)
        if names != expected:
            raise ValueError("runtime-wheel-coverage-mismatch: " + str({"missing": sorted(expected - names),
                                                                        "extra": sorted(names - expected)}))
        for name in sorted(names):
            if (source / "prototype" / name).read_bytes() != packed.read(name):
                raise ValueError("runtime-wheel-byte-mismatch: " + name)
    return len(names)


def _run(command, cwd, env, log):
    start = time.monotonic()
    with log.open("wb") as output:
        result = subprocess.run(command, cwd=cwd, env=env, stdout=output, stderr=subprocess.STDOUT, check=False)
    return result.returncode, round(time.monotonic() - start, 3)


def _test_environment(wheel, source):
    env = os.environ.copy()
    # Do not inherit a source-checkout PYTHONPATH or private provider variables.
    # Fixture subprocesses can still use the normal OS/DPAPI/synthetic settings.
    for key in list(env):
        upper = key.upper()
        if (upper in {"PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "VIRTUAL_ENV"}
                or upper.startswith(("TWILIO_", "BANDWIDTH_", "HUME_", "GOOGLE_OAUTH_")) or any(
            marker in upper for marker in ("API_KEY", "ACCESS_TOKEN", "AUTH_TOKEN", "CLIENT_SECRET", "VANCE_SECRET",
                                           "TWILIO_ACCOUNT", "BANDWIDTH_ACCOUNT", "GOOGLE_APPLICATION_CREDENTIALS")
        )):
            del env[key]
    env["PYTHONPATH"] = os.pathsep.join(map(str, (wheel, source / "prototype/tests", source / "ops", source)))
    env["PYTHONNOUSERSITE"] = "1"
    env["PIP_NO_INDEX"] = "1"
    return env


_LAUNCHER_TESTS = {"test_pilot_windows_launcher", "test_pilot_provider_secrets"}


def prepare_windows_launcher_fixture(source, installed_venv):
    """Recreate only the archived launcher's expected interpreter entry point.

    The package/archive source stays immutable. Use the already installed
    dependency directory, not a copy of the working-tree source or credentials.
    The standard archived launcher itself supplies archived prototype
    PYTHONPATH to its real child. No change to production launcher or grants.
    """
    source = Path(source).resolve()
    installed_venv = Path(installed_venv).resolve()
    fixture = source / ".venv"
    original_exe = installed_venv / "Scripts/python.exe"
    original_cfg = installed_venv / "pyvenv.cfg"
    dependencies = installed_venv / "Lib/site-packages"
    if fixture.exists() or not original_exe.is_file() or not original_cfg.is_file() or not dependencies.is_dir():
        raise ValueError("launcher-fixture-environment-unavailable")
    (fixture / "Scripts").mkdir(parents=True)
    site_packages = fixture / "Lib/site-packages"
    site_packages.mkdir(parents=True)
    executable = fixture / "Scripts/python.exe"
    shutil.copyfile(original_exe, executable)
    shutil.copyfile(original_cfg, fixture / "pyvenv.cfg")
    # A path-only .pth points at the installed dependencies, not executable
    # code or any private provider configuration.
    (site_packages / "vance-archive-dependencies.pth").write_text(str(dependencies) + "\n", encoding="utf8")
    env = _test_environment(source / "prototype", source)
    env["PYTHONPATH"] = str(source / "prototype")
    check = (
        "import os, sys, pathlib, cryptography.fernet, requests; import imperium.pilot.engine as e; "
        "assert pathlib.Path(sys.prefix).resolve()==pathlib.Path(sys.argv[1]).resolve(); "
        "assert pathlib.Path(e.__file__).resolve().is_relative_to(pathlib.Path(sys.argv[2]).resolve()); "
        "print('archive launcher interpreter and source verified')"
    )
    proved = subprocess.run([str(executable), "-c", check, str(fixture), str(source / "prototype")],
                            cwd=source, env=env, capture_output=True, text=True, timeout=30, check=False)
    if proved.returncode != 0 or proved.stdout.strip() != "archive launcher interpreter and source verified":
        raise RuntimeError("archive-launcher-interpreter-proof-failed")
    return {"prepared": True, "entry_point_byte_match": executable.read_bytes() == original_exe.read_bytes(),
            "exact_archive_source_import": True, "dependency_install": False}


def verify(revision, output, tests, *, verbose=False):
    if not _REVISION.fullmatch(revision) or not tests or any(not _MODULE.fullmatch(test) for test in tests):
        raise ValueError("exact-revision-and-fixture-modules-required")
    if len(set(tests)) != len(tests):
        raise ValueError("duplicate-fixture-module")
    current = subprocess.check_output(["git", "rev-parse", f"{revision}^{{commit}}"], cwd=ROOT, text=True).strip()
    if current != revision:
        raise ValueError("revision-not-exact-commit")
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"revision": revision, "complete": False, "source_only_from_archive": True, "spend": 0,
              "test_modules": list(tests)}

    def record():
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    record()
    archive, source, wheels = output / "source.zip", output / "source", output / "wheel"
    source.mkdir()
    wheels.mkdir()
    try:
        subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), revision], cwd=ROOT, check=True)
        extract(archive, source)
        for test in tests:
            if not any((source / folder / f"{test}.py").is_file() for folder in ("prototype/tests", "ops")):
                raise ValueError("archive-fixture-module-not-found: " + test)
        build = ROOT / ".vance/build-env/Scripts/python.exe"
        runner = ROOT / ".vance/activity-env/Scripts/python.exe"
        if not build.is_file() or not runner.is_file():
            raise ValueError("local-verified-build-or-test-interpreter-unavailable")
        build_env = _test_environment(wheels, source)
        build_env.pop("PYTHONPATH")
        code, elapsed = _run([str(build), "-m", "pip", "wheel", "--no-index", "--no-deps", "--no-build-isolation",
                              "-w", str(wheels), str(source)], source, build_env, output / "build.log")
        report.update(build_exit=code, build_seconds=elapsed)
        record()
        if code != 0:
            raise RuntimeError("archive-wheel-build-failed")
        packed = list(wheels.glob("vance_pilot-*.whl"))
        if len(packed) != 1:
            raise ValueError("archive-wheel-count-mismatch")
        wheel = packed[0]
        report.update(wheel_bytes=wheel.stat().st_size, wheel_sha256=sha256(wheel.read_bytes()).hexdigest(),
                      runtime_byte_matches=parity(source, wheel))
        if sys.platform == "win32" and _LAUNCHER_TESTS.intersection(tests):
            report["launcher_fixture_environment"] = prepare_windows_launcher_fixture(source, ROOT / ".venv")
            if not report["launcher_fixture_environment"]["entry_point_byte_match"]:
                raise RuntimeError("archive-launcher-interpreter-byte-mismatch")
            record()
        env = _test_environment(wheel, source)
        # Import verify before unittest in the same interpreter which will run
        # fixtures. A path leak from the current mutable checkout fails closed.
        fixture = (
            "import sys, os, unittest; import imperium.pilot.engine as engine; "
            "assert os.path.normcase(str(engine.__file__)).startswith(os.path.normcase(sys.argv[1] + os.sep)); "
            "print('exact wheel runtime import verified', flush=True); "
            "unittest.main(module=None, argv=['unittest', *sys.argv[2:], " + repr("-v" if verbose else "-q") + "])"
        )
        code, elapsed = _run([str(runner), "-c", fixture, str(wheel), *tests], source, env, output / "fixtures.log")
        # The full fixture log stays in the private output. Honest pass/skip
        # counts and return code are projected without any fixture content.
        log = (output / "fixtures.log").read_text(encoding="utf-8", errors="replace")
        summary = fixture_summary(log)
        exact_import = "exact wheel runtime import verified" in log
        report.update(fixture_exit=code, fixture_wall_seconds=elapsed, exact_wheel_import=exact_import)
        if summary is not None:
            report.update(summary)
        elif code != 0:
            failure_summary = failed_fixture_summary(log)
            if failure_summary is not None:
                report.update(failure_summary)
        report["complete"] = bool(code == 0 and exact_import and summary is not None)
        if not report["complete"]:
            raise RuntimeError("archive-fixture-suite-failed")
        return report
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        report["failure"] = type(exc).__name__
        raise
    finally:
        record()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--test", action="append", help="Exact test module from the archived fixture suite; repeat as needed")
    args = parser.parse_args()
    print(json.dumps(verify(args.revision, args.output, tuple(args.test) if args.test else DEFAULT_TESTS), indent=2))


if __name__ == "__main__":
    main()
