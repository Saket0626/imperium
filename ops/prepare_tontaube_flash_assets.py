"""Acquire exact public Flash 24 kHz lab assets, without installing or executing them."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urljoin, urlsplit

import requests


ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/craitech/tontaube.git"
TAG = "v1.2.1"
COMMIT = "1d62aee0470c625f6459b881fc5a86026a41af1e"
MODEL = "7f320ee371f27742afff24ad5216e28287ea5b50"
HF = "https://huggingface.co/TontaubeAI/TontaubeV1.1-Flash/resolve/" + MODEL + "/"
FILES = {
    "web/detector.bin": (
        164612,
        "sha256",
        "a49e83ddc1abf0cf1612c2dfa93d5a386a931bd16bd6fbf0dacc4eb82b46ad20",
    ),
    "web/lm.bin": (249514180, "sha256", "5651426010ba71500201b2084fe2d3ed9954c09710cf37f2cb7046c4cd885653"),
    "web/misc.bin": (57404224, "sha256", "d73cc5a91d286fbcdd50a8ac5f80c8527da6664ed3c39a598171c62bd000c236"),
    "web/vv.bin": (364337348, "sha256", "e24d8742adb53b324c1e57eb83228eb9be70f800dd6f5320827058aadde0a9d4"),
    "config.json": (898, "git-blob-sha1", "0d932515247a07e3bcdaf4a7fc599834ff3adf1c"),
    "LICENSE": (11357, "git-blob-sha1", "261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64"),
    "NOTICE": (63, "git-blob-sha1", "970582ccbca15cec7e4663118103dbc6104ea98b"),
    "THIRD_PARTY_NOTICES.md": (2463, "git-blob-sha1", "7f57f4216f58f59e0083e86ba8f19a2e6b98b367"),
}


def public_origin(url):
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        return bool(
            parts.scheme == "https"
            and not (parts.username or parts.password or parts.fragment)
            and parts.port in (None, 443)
            and (host == "huggingface.co" or host.endswith(".huggingface.co") or host.endswith(".hf.co"))
        )
    except ValueError:
        return False


def fetch(root, name, record):
    size, method, expected = record
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".partial")
    if target.exists() or partial.exists():
        raise ValueError("preserve-existing-asset:" + name)
    sha = sha256()
    blob = sha1(usedforsecurity=False)
    blob.update(f"blob {size}\0".encode("ascii"))
    received = 0
    with requests.Session() as session:
        session.trust_env = False
        url = HF + name
        for _ in range(5):
            if not public_origin(url):
                raise ValueError("unapproved-public-download-origin")
            session.cookies.clear()
            response = session.get(
                url,
                allow_redirects=False,
                timeout=(15, 120),
                stream=True,
                headers={"Accept-Encoding": "identity", "User-Agent": "VANCE-local-voice-lab/1.0"},
            )
            if response.is_redirect:
                url = urljoin(url, response.headers.get("Location", ""))
                response.close()
                continue
            break
        else:
            raise ValueError("public-download-redirect-bound")
        with response:
            if (
                response.status_code != 200
                or response.headers.get("Content-Encoding", "identity").lower() != "identity"
            ):
                raise ValueError("public-asset-download-unavailable:" + name)
            length = response.headers.get("Content-Length")
            if length and int(length) != size:
                raise ValueError("public-asset-size-header-mismatch:" + name)
            with partial.open("xb") as out:
                for chunk in response.iter_content(512 * 1024):
                    received += len(chunk)
                    if received > size:
                        raise ValueError("public-asset-size-bound:" + name)
                    out.write(chunk)
                    sha.update(chunk)
                    blob.update(chunk)
        actual = sha.hexdigest() if method == "sha256" else blob.hexdigest()
        if received != size or actual != expected:
            raise ValueError("public-asset-digest-mismatch:" + name)
        os.replace(partial, target)
    return {"path": name, "bytes": size, "sha256": sha.hexdigest(), "verified_pinned_digest": True}


def run(output):
    output = output.resolve()
    if not output.is_relative_to((ROOT / ".vance").resolve()):
        raise ValueError("private-new-output-required")
    output.mkdir(parents=True, exist_ok=False)
    if shutil.disk_usage(output).free < 2 * 1024**3:
        raise ValueError("insufficient-free-local-disk")
    out = {
        "complete": False,
        "spend": 0,
        "executed_downloaded_code": False,
        "model_revision": MODEL,
        "source_commit": COMMIT,
        "source_tag": TAG,
        "files": [],
    }
    try:
        weights = output / "weights"
        weights.mkdir()
        # Limit the concurrent static asset downloads. No hosted inference,
        # paid service, credential, arbitrary URL, or auto-retry.
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = {pool.submit(fetch, weights, name, record): name for name, record in FILES.items()}
            for future in as_completed(futures):
                row = future.result()
                out["files"].append(row)
                print(json.dumps(row), flush=True)
        source = output / "source"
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
        actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        if actual != COMMIT:
            raise ValueError("release-source-commit-drift")
        out["complete"] = len(out["files"]) == len(FILES)
    except (
        ValueError,
        RuntimeError,
        OSError,
        requests.RequestException,
        subprocess.SubprocessError,
    ) as error:
        out["failure_type"] = type(error).__name__
        # Only our closed exception text; never retain redirect URLs or headers.
        if isinstance(error, ValueError):
            out["failure_code"] = str(error)[:120]
    finally:
        (output / "report.json").write_text(json.dumps(out, indent=2), encoding="utf8")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = run(args.output)
    print(
        json.dumps(
            {
                "complete": result["complete"],
                "verified_files": len(result["files"]),
                "failure_type": result.get("failure_type"),
                "failure_code": result.get("failure_code"),
            },
            indent=2,
        )
    )
    assert result["complete"]
