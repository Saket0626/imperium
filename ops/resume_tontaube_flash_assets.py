"""Resume a terminal failed, immutable public asset acquisition by exact ranges."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin

import requests

from prepare_tontaube_flash_assets import ROOT, REPO, TAG, COMMIT, MODEL, FILES, HF, public_origin


SEGMENT = 8 * 1024 * 1024
START_SEGMENT = 2 * 1024 * 1024
MIN_SEGMENT = 512 * 1024
MAX_RANGE_ATTEMPTS = 6
_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)\Z")


def exact_digest(path, expected):
    size, method, digest = expected
    if not path.is_file() or path.stat().st_size != size:
        return False
    h = sha256() if method == "sha256" else sha1(usedforsecurity=False)
    if method == "git-blob-sha1":
        h.update(f"blob {size}\0".encode("ascii"))
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest() == digest


def segment(session, name, start, end, total):
    """Only append a complete range with the exact immutable byte coordinates."""
    url = HF + name
    for _ in range(5):
        if not public_origin(url):
            raise ValueError("unapproved-public-download-origin")
        session.cookies.clear()
        response = session.get(
            url,
            allow_redirects=False,
            timeout=(15, 60),
            stream=True,
            headers={
                "Range": f"bytes={start}-{end}",
                "Accept-Encoding": "identity",
                "User-Agent": "VANCE-local-voice-lab/1.0",
            },
        )
        if response.is_redirect:
            url = urljoin(url, response.headers.get("Location", ""))
            response.close()
            continue
        break
    else:
        raise ValueError("public-download-redirect-bound")
    with response:
        content_range = _RANGE.fullmatch(response.headers.get("Content-Range", ""))
        expected_bytes = end - start + 1
        exact_partial = (
            response.status_code == 206
            and content_range is not None
            and tuple(map(int, content_range.groups())) == (start, end, total)
        )
        exact_whole = (
            response.status_code == 200 and start == 0 and end + 1 == total and content_range is None
        )
        if (
            not (exact_partial or exact_whole)
            or response.headers.get("Content-Encoding", "identity").lower() != "identity"
        ):
            raise ValueError("public-server-range-not-exact:" + name)
        if response.headers.get("Content-Length") not in (None, str(expected_bytes)):
            raise ValueError("public-range-size-header-mismatch:" + name)
        data = bytearray()
        for block in response.iter_content(256 * 1024):
            data.extend(block)
            if len(data) > expected_bytes:
                raise ValueError("public-range-size-bound:" + name)
        if len(data) != expected_bytes:
            # Exact coordinates and headers already passed. A short body is
            # a transport failure, never a publishable fragment.
            raise requests.ConnectionError("public-range-truncated:" + name)
        return data


def resume_file(root, name, expected):
    size, _, _ = expected
    path = root / name
    partial = path.with_suffix(path.suffix + ".partial")
    if path.exists():
        if not exact_digest(path, expected):
            raise ValueError("existing-published-asset-drift:" + name)
        return {"path": name, "bytes": size, "reused_exact": True, "verified": True}
    path.parent.mkdir(parents=True, exist_ok=True)
    initial_bytes = partial.stat().st_size if partial.exists() else 0
    if initial_bytes > size:
        raise ValueError("partial-exceeds-pinned-size:" + name)
    # The initial prefix is not trusted; its final full-file digest must match.
    prefix = sha256()
    if partial.exists():
        with partial.open("rb") as file:
            for block in iter(lambda: file.read(1024 * 1024), b""):
                prefix.update(block)
    else:
        partial.touch(exist_ok=False)
    offset, requests_sent = initial_bytes, 0
    window, reductions, successes = START_SEGMENT, 0, 0
    smallest_completed_range = None
    with requests.Session() as session:
        session.trust_env = False
        while offset < size:
            data = None
            min_failures = 0
            for attempt in range(MAX_RANGE_ATTEMPTS):
                end = min(size - 1, offset + window - 1)
                requests_sent += 1
                try:
                    data = segment(session, name, offset, end, size)
                    break
                except requests.RequestException:
                    # Public transfer failures have repeatedly interrupted
                    # large ranges. Retry the same offset with fewer bytes,
                    # not a different revision or unverified prefix. At the
                    # minimum, allow one final retry of the exact range.
                    successes = 0
                    length = end - offset + 1
                    if attempt + 1 == MAX_RANGE_ATTEMPTS:
                        raise
                    if length > MIN_SEGMENT:
                        window = max(MIN_SEGMENT, length // 2)
                        reductions += 1
                    else:
                        min_failures += 1
                        if min_failures >= 2:
                            raise
            if data is None or partial.stat().st_size != offset:
                raise ValueError("partial-concurrent-change:" + name)
            with partial.open("ab") as file:
                file.write(data)
            smallest_completed_range = (
                len(data) if smallest_completed_range is None else min(smallest_completed_range, len(data))
            )
            offset = end + 1
            successes += 1
            if successes >= 8 and window < SEGMENT:
                window = min(SEGMENT, window * 2)
                successes = 0
            print(f"{name}: verified-range bytes {offset}/{size}", flush=True)
    if not exact_digest(partial, expected):
        raise ValueError("final-pinned-digest-mismatch:" + name)
    if path.exists():
        raise ValueError("published-target-appeared:" + name)
    os.replace(partial, path)
    return {
        "path": name,
        "bytes": size,
        "initial_partial_bytes": initial_bytes,
        "initial_partial_sha256": prefix.hexdigest(),
        "range_attempts": requests_sent,
        "range_reductions": reductions,
        "smallest_completed_range_bytes": smallest_completed_range,
        "verified": True,
    }


def run(directory, name):
    directory = directory.resolve()
    if not directory.is_relative_to((ROOT / ".vance").resolve()) or not re.fullmatch(
        r"resume-[a-zA-Z0-9-]+\.json", name
    ):
        raise ValueError("private-resume-evidence-required")
    original = json.loads((directory / "report.json").read_text(encoding="utf8"))
    if original.get("complete") is not False:
        raise ValueError("original-terminal-failed-acquisition-required")
    output = directory / name
    if output.exists():
        raise ValueError("preserve-existing-resume-report")
    report = {
        "complete": False,
        "spend": 0,
        "executed_downloaded_code": False,
        "model_revision": MODEL,
        "source_commit": COMMIT,
        "files": [],
        "failures": [],
    }
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = {
                pool.submit(resume_file, directory / "weights", path, expected): path
                for path, expected in FILES.items()
            }
            for future in as_completed(futures):
                try:
                    report["files"].append(future.result())
                except Exception as error:
                    report["failures"].append(
                        {
                            "path": futures[future],
                            "failure_type": type(error).__name__,
                            "failure_code": str(error)[:100] if isinstance(error, ValueError) else None,
                        }
                    )
        if report["failures"]:
            return report
        source = directory / "source"
        if not source.exists():
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in {
                    "SYSTEMROOT",
                    "WINDIR",
                    "SYSTEMDRIVE",
                    "COMSPEC",
                    "TEMP",
                    "TMP",
                    "PATH",
                    "PATHEXT",
                }
            } | {"GIT_TERMINAL_PROMPT": "0"}
            subprocess.run(
                [
                    "git",
                    "-c",
                    "credential.helper=",
                    "clone",
                    "--no-recurse-submodules",
                    "--depth",
                    "1",
                    "--branch",
                    TAG,
                    REPO,
                    str(source),
                ],
                check=True,
                timeout=100,
                capture_output=True,
                env=env,
            )
        commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        dirty = subprocess.check_output(
            ["git", "-C", str(source), "status", "--porcelain", "--untracked-files=all"], text=True
        )
        if commit != COMMIT or dirty.strip():
            raise ValueError("release-source-commit-drift")
        report["complete"] = len(report["files"]) == len(FILES)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        report["failure_type"] = type(error).__name__
    finally:
        output.write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-directory", required=True, type=Path)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    result = run(args.asset_directory, args.report)
    print(
        json.dumps(
            {
                "complete": result["complete"],
                "verified_files": len(result["files"]),
                "failures": result["failures"],
            },
            indent=2,
        )
    )
    assert result["complete"]
