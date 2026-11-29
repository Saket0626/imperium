"""Bounded resumable public acquisition for the pinned MOSS Nano trial.

One owned process, one curl HTTPS request at a time. Partial bytes are never
executed or treated as verified model weights. No account/key/API billing.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
from urllib.parse import urlsplit

from probe_moss_nano_assets import assets, verify, ROOT, SOURCE, TTS_REV, CODEC_REV
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.supervision import RuntimeLock


CHUNK = 1024 * 1024
MAX_ATTEMPTS = 3
RANGE_SECONDS = 35
MAX_ASSET = 500 * 1024 * 1024


def allowed_url(value):
    target = urlsplit(value)
    host = target.hostname or ""
    return target.scheme == "https" and (
        host in {"huggingface.co", "raw.githubusercontent.com", "files.pythonhosted.org"}
        or host.endswith(".hf.co")
        or host.endswith(".huggingface.co")
    )


def atomic_json(path, value):
    staging = path.with_suffix(".tmp")
    staging.write_text(json.dumps(value, indent=2), encoding="utf8")
    staging.replace(path)


def final_content_range(headers, start, end, size):
    """Validate final 206 response only (curl also writes redirect headers)."""
    blocks = re.split(r"\r?\n\r?\n", headers.strip())
    last = next((block for block in reversed(blocks) if block.startswith("HTTP/")), "")
    lines = last.splitlines()
    if not lines or not re.fullmatch(r"HTTP/\S+ 206(?:\s.*)?", lines[0]):
        return False
    fields = [
        line.split(":", 1)[1].strip() for line in lines[1:] if line.lower().startswith("content-range:")
    ]
    return fields == [f"bytes {start}-{end}/{size}"]


def get_chunk(curl, url, destination, start, end, size):
    count = end - start + 1
    if not allowed_url(url) or not 0 < count <= CHUNK:
        raise ValueError("range-request-bound")
    # Never inherit user curlrc or netrc credentials. URL metadata stays in
    # transient memory: a CDN redirect may contain an expiring signature.
    args = [
        curl,
        "-q",
        "--fail",
        "--silent",
        "--show-error",
        "--location",
        "--max-redirs",
        "4",
        "--proto",
        "=https",
        "--proto-redir",
        "=https",
        "--connect-timeout",
        "12",
        "--max-time",
        str(RANGE_SECONDS),
        "--max-filesize",
        str(count),
        "--range",
        f"{start}-{end}",
        "--dump-header",
        "-",
        "--output",
        str(destination),
        "--write-out",
        "\nVANCE-RANGE-RESULT\n%{http_code}\n%{url_effective}",
        url,
    ]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=RANGE_SECONDS + 5, check=False)
        headers, marker, tail = result.stdout.rpartition("\nVANCE-RANGE-RESULT\n")
        lines = tail.strip().splitlines()
        if result.returncode != 0 or not marker or len(lines) != 2:
            return f"curl-{result.returncode}"
        if lines[0] != "206" or not allowed_url(lines[1]):
            return "range-status-or-target"
        if not destination.is_file() or destination.stat().st_size != count:
            return "range-size-mismatch"
        if not final_content_range(headers, start, end, size):
            return "content-range-mismatch"
        return None
    except subprocess.TimeoutExpired:
        return "range-process-timeout"
    except OSError:
        return "range-io-error"


def run(output: Path, budget: int):
    curl = shutil.which("curl.exe")
    if curl is None:
        raise RuntimeError("existing-windows-curl-unavailable")
    expected = assets()
    total = sum(row[2] for row in expected)
    stop_file = output / "stop-acquisition"
    progress = output / "progress.json"
    checkpoint = output / "range-checkpoint.json"
    state = {"version": 1, "verified_final": {}, "range_bytes": {}, "chunk_sha256": {}}
    if checkpoint.is_file():
        state = json.loads(checkpoint.read_text(encoding="utf8"))
        if state.get("version") != 1:
            raise RuntimeError("checkpoint-version")
    deadline = time.monotonic() + budget
    started = time.monotonic()
    transferred = 0
    failures = []
    current = None
    status = "running"

    def record():
        nonlocal current
        size = sum(row["size"] for row in state["verified_final"].values())
        partial = sum(state["range_bytes"].values())
        elapsed = time.monotonic() - started
        atomic_json(
            progress,
            {
                "status": status,
                "spend": 0,
                "current_file": current,
                "verified_final_bytes": size,
                "checkpoint_range_bytes": partial,
                "total_expected_bytes": total,
                "remaining_bytes": max(0, total - size - partial),
                "verified_final_files": len(state["verified_final"]),
                "expected_files": len(expected),
                "transferred_this_run_bytes": transferred,
                "elapsed_this_run_seconds": round(elapsed, 2),
                "observed_this_run_bytes_per_second": round(transferred / max(elapsed, 1), 1),
                "last_update_utc_epoch": time.time(),
                "failures": failures[-5:],
            },
        )

    try:
        for name, url, size, digest in expected:
            current = name
            if stop_file.is_file() or time.monotonic() >= deadline:
                status = "stopped" if stop_file.is_file() else "budget-exhausted"
                break
            if not 0 < size <= MAX_ASSET:
                raise ValueError("asset-size-bound")
            path = output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_file():
                state["verified_final"][name] = verify(path, size, digest)
                state["range_bytes"].pop(name, None)
                state["chunk_sha256"].pop(name, None)
                atomic_json(checkpoint, state)
                record()
                continue
            part = path.with_suffix(path.suffix + ".part")
            physical = part.stat().st_size if part.is_file() else 0
            offset = state["range_bytes"].get(name, 0)
            if not 0 <= offset <= physical <= size:
                raise ValueError("partial-checkpoint-mismatch")
            hashes = state["chunk_sha256"].setdefault(name, [])
            if offset:
                # Verify the completed checkpoint chunks before appending.
                with part.open("rb") as old:
                    for item in hashes:
                        raw = old.read(item["size"])
                        if len(raw) != item["size"] or sha256(raw).hexdigest() != item["sha256"]:
                            raise ValueError("partial-chunk-changed")
                    if sum(item["size"] for item in hashes) != offset:
                        raise ValueError("partial-chunk-length")
            # A crash between append and atomic checkpoint may leave an
            # uncommitted tail. Only keep the exact verified checkpoint prefix.
            if physical > offset:
                with part.open("r+b") as owned_partial:
                    owned_partial.truncate(offset)
            if not part.is_file():
                part.touch(exist_ok=False)
            while offset < size:
                if stop_file.is_file() or time.monotonic() >= deadline:
                    status = "stopped" if stop_file.is_file() else "budget-exhausted"
                    break
                end = min(offset + CHUNK, size) - 1
                temp = path.with_suffix(path.suffix + ".range")
                header = path.with_suffix(path.suffix + ".headers")
                # The exact exclusive acquisition lock protects these owned
                # transient files. A previous interrupted curl may have left
                # them uncheckpointed; neither is ever appended or executed.
                for stale in (temp, header):
                    if stale.is_file():
                        stale.unlink()
                record()
                error = None
                for attempt in range(MAX_ATTEMPTS):
                    if stop_file.is_file() or time.monotonic() >= deadline:
                        status = "stopped" if stop_file.is_file() else "budget-exhausted"
                        break
                    error = get_chunk(curl, url, temp, offset, end, size)
                    if error is None:
                        break
                    if temp.is_file():
                        temp.unlink()
                    failures.append({"file": name, "offset": offset, "attempt": attempt + 1, "error": error})
                    record()
                    time.sleep(min(attempt + 1, 3))
                if status != "running":
                    if temp.is_file():
                        temp.unlink()
                    break
                if error is not None:
                    status = "range-blocked"
                    break
                raw = temp.read_bytes()
                if len(raw) != end - offset + 1:
                    raise RuntimeError("range-read-changed")
                with part.open("ab") as stream:
                    stream.write(raw)
                    stream.flush()
                hashes.append({"size": len(raw), "sha256": sha256(raw).hexdigest()})
                offset += len(raw)
                transferred += len(raw)
                state["range_bytes"][name] = offset
                atomic_json(checkpoint, state)
                temp.unlink()
                record()
            if status != "running":
                break
            evidence = verify(part, size, digest)
            part.replace(path)
            state["verified_final"][name] = evidence
            state["range_bytes"].pop(name, None)
            state["chunk_sha256"].pop(name, None)
            atomic_json(checkpoint, state)
            record()
        if status == "running" and len(state["verified_final"]) == len(expected):
            status = "complete"
            atomic_json(
                output / "acquisition.json",
                {
                    "complete": True,
                    "spend": 0,
                    "source_revision": SOURCE,
                    "tts_revision": TTS_REV,
                    "codec_revision": CODEC_REV,
                    "verified_assets": state["verified_final"],
                    "failed": [],
                },
            )
    except BaseException as error:
        status = "failed"
        failures.append({"file": current, "error": type(error).__name__})
        raise
    finally:
        record()
    return 0 if status == "complete" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--budget-seconds", type=int, default=14400)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / ".vance").resolve()) or not output.is_dir():
        raise ValueError("existing-private-output-required")
    if not 1 <= args.budget_seconds <= 14400:
        raise ValueError("runtime-budget-bound")
    with ExitStack() as stack:
        lock = RuntimeLock(output / "acquisition.lock")
        if not lock.claim():
            raise RuntimeError("another-owned-acquisition")
        stack.callback(lock.close)
        lifetime = WindowsLifetime()
        stack.callback(lifetime.close)
        outcome = run(output, args.budget_seconds)
    raise SystemExit(outcome)
