"""One bounded resumable acquisition of the official Sherpa Kitten 0.2 export.

Only public GitHub release bytes, exact pinned archive digest and owned local
output. Never execute archive contents or modify the installed speech env.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import time
from urllib.parse import urlsplit

from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.supervision import RuntimeLock


ROOT = Path(__file__).resolve().parents[1]
NAME = "kitten-nano-en-v0_2-fp16"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{NAME}.tar.bz2"
SIZE = 26586708
DIGEST = "0345a8a2f4a710cb8f7912c9a731ded8b3e1e69b33a871efa95c2e64651518fe"
ETAG = '"0x8DEAFFB222D5F73"'
CHUNK = 1024 * 1024
MAX_EXPANDED = 100 * 1024 * 1024 - SIZE
MAX_MEMBERS = 4096
REQUIRED = {"model.fp16.onnx", "voices.bin", "tokens.txt"}
ROOT_FILES = REQUIRED | {"README.md", "LICENSE", "LICENSE.txt", "LICENSE.md", "NOTICE", "NOTICE.txt"}
EXECUTABLE_SUFFIXES = {
    ".exe",
    ".dll",
    ".pyd",
    ".so",
    ".dylib",
    ".bat",
    ".cmd",
    ".com",
    ".scr",
    ".ps1",
    ".msi",
    ".lnk",
    ".py",
    ".js",
    ".sh",
}


def atomic_json(path, value):
    staging = path.with_suffix(".tmp")
    staging.write_text(json.dumps(value, indent=2), encoding="utf8")
    staging.replace(path)


def file_digest(path):
    digest = sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def permitted_target(url):
    target = urlsplit(url)
    return (
        target.scheme == "https"
        and target.hostname
        in {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
        and target.username is None
        and target.password is None
        and target.port in (None, 443)
    )


def range_headers(headers, start, end):
    blocks = re.split(r"\r?\n\r?\n", headers.strip())
    last = next((block for block in reversed(blocks) if block.startswith("HTTP/")), "")
    lines = last.splitlines()
    if not lines or not re.fullmatch(r"HTTP/\S+ 206(?:\s.*)?", lines[0]):
        return False
    fields = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            fields.setdefault(key.lower(), []).append(value.strip())
    return (
        fields.get("content-range") == [f"bytes {start}-{end}/{SIZE}"]
        and fields.get("content-length") == [str(end - start + 1)]
        and fields.get("etag") == [ETAG]
        and fields.get("content-encoding", ["identity"]) == ["identity"]
    )


def request_chunk(curl, path, start, end, deadline):
    seconds = min(40, int(deadline - time.monotonic()))
    if seconds < 1:
        return "budget-exhausted"
    count = end - start + 1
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
        str(seconds),
        "--max-filesize",
        str(count),
        "--range",
        f"{start}-{end}",
        "--header",
        f"If-Range: {ETAG}",
        "--dump-header",
        "-",
        "--output",
        str(path),
        "--write-out",
        "\nVANCE-RANGE\n%{http_code}\n%{url_effective}",
        URL,
    ]
    try:
        response = subprocess.run(args, capture_output=True, text=True, timeout=seconds + 3, check=False)
        headers, marker, tail = response.stdout.rpartition("\nVANCE-RANGE\n")
        fields = tail.strip().splitlines()
        # Signed redirect URL and arbitrary response headers remain transient.
        if response.returncode or not marker or len(fields) != 2:
            return f"curl-{response.returncode}"
        if fields[0] != "206" or not permitted_target(fields[1]) or not range_headers(headers, start, end):
            return "range-or-etag-mismatch"
        if not path.is_file() or path.stat().st_size != count:
            return "range-size-mismatch"
        return None
    except subprocess.TimeoutExpired:
        return "range-process-timeout"
    except (OSError, ValueError):
        return "range-io-error"


def relative_member(name):
    if "\\" in name or "\x00" in name or name.startswith("/"):
        raise ValueError("archive-path")
    path = PurePosixPath(name)
    parts = path.parts
    if not parts or parts[0] != NAME or len(parts) > 12:
        raise ValueError("archive-root")
    for part in parts:
        if (
            part in {"", ".", ".."}
            or ":" in part
            or part.endswith((".", " "))
            or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", part)
        ):
            raise ValueError("archive-path")
        if len(part) > 160:
            raise ValueError("archive-path-length")
    return parts[1:]


def archive_manifest(archive):
    entries = []
    seen = set()
    required = set()
    total = 0
    for member in archive:
        if len(entries) >= MAX_MEMBERS or not (member.isdir() or member.isreg()) or member.issparse():
            raise ValueError("archive-type-or-count")
        parts = relative_member(member.name)
        identity = "/".join(parts).casefold()
        if identity in seen:
            raise ValueError("archive-duplicate")
        seen.add(identity)
        if not parts:
            if not member.isdir():
                raise ValueError("archive-root-type")
        elif parts[0] == "espeak-ng-data":
            if member.isreg() and (len(parts) < 2 or Path(parts[-1]).suffix.lower() in EXECUTABLE_SUFFIXES):
                raise ValueError("archive-executable-or-data-root")
        elif len(parts) != 1 or parts[0] not in ROOT_FILES or not member.isreg():
            raise ValueError("archive-allowlist")
        elif parts[0] in REQUIRED:
            if member.size <= 0:
                raise ValueError("archive-empty-model-file")
            required.add(parts[0])
        if member.size < 0 or total + member.size > MAX_EXPANDED:
            raise ValueError("archive-expanded-bound")
        total += member.size
        entries.append((member, parts))
    if required != REQUIRED or not any(
        parts and parts[0] == "espeak-ng-data" and member.isreg() for member, parts in entries
    ):
        raise ValueError("archive-required-assets")
    return entries, total


def extract(archive_path, folder):
    if archive_path.stat().st_size != SIZE or file_digest(archive_path) != DIGEST:
        raise ValueError("archive-digest")
    if folder.exists():
        raise ValueError("extraction-folder-exists")
    with tarfile.open(archive_path, "r:bz2") as archive:
        entries, total = archive_manifest(archive)
        folder.mkdir()
        files = {}
        for member, parts in entries:
            path = folder.joinpath(*parts)
            if not path.resolve().is_relative_to(folder.resolve()):
                raise ValueError("archive-path-resolved")
            if member.isdir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise ValueError("archive-missing-file")
            digest = sha256()
            with source, path.open("xb") as output:
                prefix = source.read(min(4, member.size))
                if prefix.startswith((b"MZ", b"\x7fELF", b"#!")):
                    raise ValueError("archive-executable-magic")
                output.write(prefix)
                digest.update(prefix)
                copied = len(prefix)
                while block := source.read(1024 * 1024):
                    copied += len(block)
                    if copied > member.size:
                        raise ValueError("archive-file-overrun")
                    digest.update(block)
                    output.write(block)
                if copied != member.size:
                    raise ValueError("archive-file-short")
            files["/".join(parts)] = {"size": member.size, "sha256": digest.hexdigest()}
        if sum(item["size"] for item in files.values()) != total:
            raise ValueError("archive-total-mismatch")
    return {"expanded_bytes": total, "files": files}


def acquire(output, budget):
    curl = shutil.which("curl.exe")
    if curl is None:
        raise RuntimeError("curl-unavailable")
    checkpoint = output / "range-checkpoint.json"
    partial = output / f"{NAME}.tar.bz2.part"
    final = output / f"{NAME}.tar.bz2"
    template = {"version": 1, "url": URL, "size": SIZE, "sha256": DIGEST, "etag": ETAG, "chunks": []}
    state = json.loads(checkpoint.read_text(encoding="utf8")) if checkpoint.is_file() else template
    if any(state.get(key) != template[key] for key in ("version", "url", "size", "sha256", "etag")):
        raise ValueError("checkpoint-identity")
    offset = 0
    if state["chunks"]:
        with partial.open("rb") as old:
            for entry in state["chunks"]:
                count = entry["size"]
                if count != min(CHUNK, SIZE - offset):
                    raise ValueError("checkpoint-chunk-size")
                raw = old.read(count)
                if len(raw) != count or sha256(raw).hexdigest() != entry["sha256"]:
                    raise ValueError("checkpoint-chunk-digest")
                offset += count
        if partial.stat().st_size != offset:
            raise ValueError("checkpoint-uncommitted-tail")
    elif partial.exists():
        if partial.stat().st_size != 0:
            raise ValueError("uncheckpointed-partial")
    else:
        partial.touch(exist_ok=False)
    started = time.monotonic()
    deadline = started + budget
    status = "running"
    failures = []

    def progress():
        atomic_json(
            output / "progress.json",
            {
                "status": status,
                "spend": 0,
                "size": SIZE,
                "checkpoint_bytes": offset,
                "verified_chunks": len(state["chunks"]),
                "elapsed_seconds": round(time.monotonic() - started, 2),
                "failures": failures[-5:],
            },
        )

    try:
        while offset < SIZE:
            if (output / "stop-acquisition").exists() or time.monotonic() >= deadline:
                status = "stopped" if (output / "stop-acquisition").exists() else "budget-exhausted"
                break
            end = min(offset + CHUNK, SIZE) - 1
            progress()
            error = None
            for attempt in range(1, 3):
                if (output / "stop-acquisition").exists() or time.monotonic() >= deadline:
                    status = "stopped" if (output / "stop-acquisition").exists() else "budget-exhausted"
                    break
                piece = output / f"chunk-{offset}-{attempt}.part"
                if piece.exists():
                    raise ValueError("uncheckpointed-chunk-exists")
                error = request_chunk(curl, piece, offset, end, deadline)
                if error is None:
                    break
                failures.append(
                    {
                        "offset": offset,
                        "attempt": attempt,
                        "error": error,
                        "unverified_bytes": piece.stat().st_size if piece.is_file() else 0,
                    }
                )
                progress()
            if status != "running":
                break
            if error is not None:
                status = "range-blocked"
                break
            raw = piece.read_bytes()
            if len(raw) != end - offset + 1:
                raise ValueError("chunk-changed")
            with partial.open("ab") as target:
                target.write(raw)
                target.flush()
            state["chunks"].append({"size": len(raw), "sha256": sha256(raw).hexdigest()})
            offset += len(raw)
            atomic_json(checkpoint, state)
            piece.unlink()
            progress()
        if status == "running" and offset == SIZE:
            if partial.stat().st_size != SIZE or file_digest(partial) != DIGEST:
                raise ValueError("final-archive-digest")
            partial.rename(final)
            evidence = extract(final, output / "bundle")
            atomic_json(
                output / "verified.json",
                {"archive": {"size": SIZE, "sha256": DIGEST, "etag": ETAG}, **evidence},
            )
            status = "complete"
    except BaseException as error:
        status = "failed"
        failures.append({"error": type(error).__name__})
        raise
    finally:
        progress()
    return 0 if status == "complete" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--budget-seconds", type=int, default=1200)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / ".vance").resolve()) or not 60 <= args.budget_seconds <= 1200:
        raise ValueError("private-output-or-budget")
    output.mkdir(parents=True, exist_ok=True)
    lock = RuntimeLock(output / "acquisition.lock")
    if not lock.claim():
        raise RuntimeError("acquisition-in-progress")
    lifetime = WindowsLifetime()
    try:
        raise SystemExit(acquire(output, args.budget_seconds))
    finally:
        lifetime.close()
        lock.close()
