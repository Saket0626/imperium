"""Exact isolated official Kitten 0.8 Sherpa export and 1.13.2 wheels.

Public immutable digests only; no credential, global install, existing env
upgrade or model execution. Range checkpoints preserve actual progress.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from email.parser import BytesParser
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import time
from urllib.parse import urlsplit
import zipfile

import fetch_kitten_sherpa_nano as previous
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.supervision import RuntimeLock


ROOT = Path(__file__).resolve().parents[1]
CHUNK = 1024 * 1024
MAX_EXPANDED = 100 * 1024 * 1024
NAME = "kitten-nano-en-v0_8-int8"


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int
    digest: str
    etag: str


ASSETS = (
    Asset(
        f"{NAME}.tar.bz2",
        f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{NAME}.tar.bz2",
        31220690,
        "6fa5be852612ce761094ba74ee6123b4fc4acfefa79bf64dc63acae4a83af2fd",
        '"0x8DEAFFE96442545"',
    ),
    Asset(
        "sherpa_onnx-1.13.2-cp311-cp311-win_amd64.whl",
        "https://files.pythonhosted.org/packages/0e/e4/dacaadc1c1b326914cddb3d0d9f377812b0f864b03ef3c8ba131dc71a48f/sherpa_onnx-1.13.2-cp311-cp311-win_amd64.whl",
        2183415,
        "38e3fb0ded228d46eecd3d34c78bf7ee200c0c2220a58ea621449cdcf606a819",
        '"11051376b06ba4ba943dfeff2c80de1a"',
    ),
    Asset(
        "sherpa_onnx_core-1.13.2-py3-none-win_amd64.whl",
        "https://files.pythonhosted.org/packages/7e/0c/3f35f89e94e2fec3d48655e3f3c91f5bc970cf470cac795181e64d490ccb/sherpa_onnx_core-1.13.2-py3-none-win_amd64.whl",
        15665357,
        "34a97701ce754a83cb9c3dee1fe760064e3b65b3c973c9eb51f6fda06f995659",
        '"36d6db420d80b7c8b5383d0edec5a216"',
    ),
)
TOTAL = sum(item.size for item in ASSETS)


def endpoint(asset, value):
    parsed = urlsplit(value)
    expected = (
        {"files.pythonhosted.org"}
        if asset.name.endswith(".whl")
        else {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
    )
    return (
        parsed.scheme == "https"
        and parsed.hostname in expected
        and parsed.username is None
        and parsed.password is None
        and parsed.port in (None, 443)
    )


def headers_valid(asset, headers, start, end):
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
        fields.get("content-range") == [f"bytes {start}-{end}/{asset.size}"]
        and fields.get("content-length") == [str(end - start + 1)]
        and fields.get("etag") == [asset.etag]
        and fields.get("content-encoding", ["identity"]) == ["identity"]
    )


def chunk(curl, asset, piece, start, end, deadline):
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
        f"If-Range: {asset.etag}",
        "--dump-header",
        "-",
        "--output",
        str(piece),
        "--write-out",
        "\nVANCE-RANGE\n%{http_code}\n%{url_effective}",
        asset.url,
    ]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=seconds + 3, check=False)
        headers, marker, tail = result.stdout.rpartition("\nVANCE-RANGE\n")
        fields = tail.strip().splitlines()
        if result.returncode or not marker or len(fields) != 2:
            return f"curl-{result.returncode}"
        if (
            fields[0] != "206"
            or not endpoint(asset, fields[1])
            or not headers_valid(asset, headers, start, end)
        ):
            return "range-or-etag-mismatch"
        if not piece.is_file() or piece.stat().st_size != count:
            return "range-size-mismatch"
        return None
    except subprocess.TimeoutExpired:
        return "range-process-timeout"
    except (OSError, ValueError):
        return "range-io-error"


def verify(path, asset):
    if path.stat().st_size != asset.size or previous.file_digest(path) != asset.digest:
        raise ValueError("asset-digest")


@contextmanager
def archive_contract():
    # Reuse the exact previously tested closed tar extraction in this
    # acquisition process only, with new independently pinned asset values.
    asset = ASSETS[0]
    required = {"model.int8.onnx", "voices.bin", "tokens.txt"}
    updates = {
        "NAME": NAME,
        "SIZE": asset.size,
        "DIGEST": asset.digest,
        "ETAG": asset.etag,
        "MAX_EXPANDED": MAX_EXPANDED,
        "REQUIRED": required,
        "ROOT_FILES": required
        | {"README.md", "LICENSE", "LICENSE.txt", "LICENSE.md", "NOTICE", "NOTICE.txt"},
    }
    saved = {key: getattr(previous, key) for key in updates}
    try:
        for key, value in updates.items():
            setattr(previous, key, value)
        yield
    finally:
        for key, value in saved.items():
            setattr(previous, key, value)


def wheel_entries(path, asset):
    verify(path, asset)
    is_core = "_core-" in asset.name
    distinfo = ("sherpa_onnx_core" if is_core else "sherpa_onnx") + "-1.13.2.dist-info"
    expected_name = "sherpa-onnx-core" if is_core else "sherpa-onnx"
    expected_tag = "py3-none-win_amd64" if is_core else "cp311-cp311-win_amd64"
    with zipfile.ZipFile(path) as archive:
        metadata = BytesParser().parsebytes(archive.read(f"{distinfo}/METADATA"))
        wheel = BytesParser().parsebytes(archive.read(f"{distinfo}/WHEEL"))
        if (
            metadata.get("Name").replace("_", "-").lower() != expected_name
            or metadata.get("Version") != "1.13.2"
            or wheel.get_all("Tag") != [expected_tag]
        ):
            raise ValueError("wheel-abi-or-version")
        requires = metadata.get_all("Requires-Dist", [])
        if [re.sub(r"[\s()]", "", item).lower().replace("_", "-") for item in requires] != (
            [] if is_core else ["sherpa-onnx-core==1.13.2"]
        ):
            raise ValueError("wheel-extra-dependency")
        entries = {}
        expanded = 0
        for item in archive.infolist():
            raw = item.filename
            parts = PurePosixPath(raw).parts
            kind = (item.external_attr >> 16) & 0o170000
            if (
                not parts
                or parts[0] not in {"sherpa_onnx", distinfo}
                or raw.startswith("/")
                or "\\" in raw
                or "\x00" in raw
                or any(part in {"..", "."} or ":" in part or part.endswith((".", " ")) for part in parts)
                or kind not in {0, stat.S_IFREG, stat.S_IFDIR}
                or item.flag_bits & 1
                or Path(raw).suffix.lower() in {".pth", ".lnk", ".exe", ".bat", ".cmd", ".ps1", ".sh"}
            ):
                raise ValueError("wheel-entry-outside-layout")
            if item.is_dir():
                continue
            name = "/".join(parts)
            if (
                name.casefold() in entries
                or len(entries) >= 4096
                or item.file_size < 0
                or expanded + item.file_size > MAX_EXPANDED
            ):
                raise ValueError("wheel-entry-bound")
            entries[name.casefold()] = (name, item.file_size)
            expanded += item.file_size
    return entries, expanded


def extract_wheels(output, model_expanded):
    target = output / "deps"
    if target.exists():
        raise ValueError("private-dependency-target-exists")
    manifests = []
    total = model_expanded
    seen = set()
    for asset in ASSETS[1:]:
        entries, expanded = wheel_entries(output / asset.name, asset)
        if seen.intersection(entries) or total + expanded > MAX_EXPANDED:
            raise ValueError("wheel-overlap-or-expanded-cap")
        seen.update(entries)
        total += expanded
        manifests.append((asset, entries))
    target.mkdir()
    evidence = {}
    for asset, entries in manifests:
        with zipfile.ZipFile(output / asset.name) as archive:
            for name, count in entries.values():
                path = target.joinpath(*PurePosixPath(name).parts)
                if not path.resolve().is_relative_to(target.resolve()):
                    raise ValueError("wheel-resolved-path")
                path.parent.mkdir(parents=True, exist_ok=True)
                digest = sha256()
                written = 0
                with archive.open(name) as source, path.open("xb") as destination:
                    while raw := source.read(CHUNK):
                        written += len(raw)
                        if written > count:
                            raise ValueError("wheel-overrun")
                        digest.update(raw)
                        destination.write(raw)
                if written != count:
                    raise ValueError("wheel-size")
                evidence[name] = {"size": count, "sha256": digest.hexdigest()}
    return {"expanded_bytes": total - model_expanded, "files": evidence, "combined_expanded_bytes": total}


def acquire(output, budget):
    curl = shutil.which("curl.exe")
    if curl is None:
        raise RuntimeError("curl-unavailable")
    started = time.monotonic()
    deadline = started + budget
    status = "running"
    failures = []
    checkpoint = output / "range-checkpoint.json"
    template = {
        "version": 1,
        "assets": {
            item.name: {
                "size": item.size,
                "sha256": item.digest,
                "etag": item.etag,
                "chunks": [],
                "final": False,
            }
            for item in ASSETS
        },
    }
    state = json.loads(checkpoint.read_text(encoding="utf8")) if checkpoint.exists() else template
    if state.get("version") != 1 or set(state["assets"]) != set(template["assets"]):
        raise ValueError("checkpoint-identity")
    current = None

    def record():
        checkpoint_bytes = sum(
            sum(entry["size"] for entry in value["chunks"]) for value in state["assets"].values()
        )
        previous.atomic_json(
            output / "progress.json",
            {
                "status": status,
                "spend": 0,
                "total_expected_bytes": TOTAL,
                "checkpoint_bytes": checkpoint_bytes,
                "current": current,
                "elapsed_seconds": round(time.monotonic() - started, 2),
                "failures": failures[-5:],
            },
        )

    try:
        for asset in ASSETS:
            current = asset.name
            item = state["assets"][current]
            base = template["assets"][current]
            if any(item[key] != base[key] for key in ("size", "sha256", "etag")):
                raise ValueError("checkpoint-identity")
            final = output / asset.name
            partial = output / (asset.name + ".part")
            if item["final"]:
                verify(final, asset)
                record()
                continue
            offset = 0
            if item["chunks"]:
                with partial.open("rb") as source:
                    for entry in item["chunks"]:
                        count = entry["size"]
                        if count != min(CHUNK, asset.size - offset):
                            raise ValueError("checkpoint-chunk-size")
                        raw = source.read(count)
                        if len(raw) != count or sha256(raw).hexdigest() != entry["sha256"]:
                            raise ValueError("checkpoint-chunk-digest")
                        offset += count
            if partial.exists():
                if partial.stat().st_size != offset:
                    raise ValueError("uncheckpointed-tail")
            else:
                partial.touch(exist_ok=False)
            while offset < asset.size:
                if (output / "stop-acquisition").exists() or time.monotonic() >= deadline:
                    status = "stopped" if (output / "stop-acquisition").exists() else "budget-exhausted"
                    break
                end = min(offset + CHUNK, asset.size) - 1
                record()
                error = None
                for attempt in (1, 2):
                    if (output / "stop-acquisition").exists() or time.monotonic() >= deadline:
                        status = "stopped" if (output / "stop-acquisition").exists() else "budget-exhausted"
                        break
                    piece = output / f"{asset.name}.{offset}.{attempt}.range"
                    if piece.exists():
                        raise ValueError("uncheckpointed-chunk-exists")
                    error = chunk(curl, asset, piece, offset, end, deadline)
                    if error is None:
                        break
                    failures.append(
                        {
                            "asset": asset.name,
                            "offset": offset,
                            "attempt": attempt,
                            "error": error,
                            "unverified_bytes": piece.stat().st_size if piece.exists() else 0,
                        }
                    )
                    record()
                if status != "running":
                    break
                if error is not None:
                    status = "range-blocked"
                    break
                raw = piece.read_bytes()
                if len(raw) != end - offset + 1:
                    raise ValueError("chunk-changed")
                with partial.open("ab") as destination:
                    destination.write(raw)
                    destination.flush()
                item["chunks"].append({"size": len(raw), "sha256": sha256(raw).hexdigest()})
                offset += len(raw)
                previous.atomic_json(checkpoint, state)
                piece.unlink()
                record()
            if status != "running":
                break
            verify(partial, asset)
            partial.rename(final)
            item["final"] = True
            previous.atomic_json(checkpoint, state)
            record()
        if status == "running" and all(item["final"] for item in state["assets"].values()):
            with archive_contract():
                model = previous.extract(output / ASSETS[0].name, output / "bundle")
            wheels = extract_wheels(output, model["expanded_bytes"])
            previous.atomic_json(
                output / "verified.json",
                {
                    "assets": {
                        item.name: {"size": item.size, "sha256": item.digest, "etag": item.etag}
                        for item in ASSETS
                    },
                    "model": model,
                    "wheels": wheels,
                    "new_download_bytes": TOTAL,
                },
            )
            status = "complete"
    except BaseException as error:
        status = "failed"
        failures.append({"error": type(error).__name__})
        raise
    finally:
        record()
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
    life = WindowsLifetime()
    try:
        raise SystemExit(acquire(output, args.budget_seconds))
    finally:
        life.close()
        lock.close()
