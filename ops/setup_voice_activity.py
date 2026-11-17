"""Explicit download/verification of the pinned optional local speech-timing asset.

Runtime never downloads it. No account, API key, paid service or real audio.
Existing files are verified and reused; mismatches are never overwritten.
"""

import argparse
import hashlib
import json
from pathlib import Path

from imperium.pilot.voice_activity import MODEL_COMMIT, MODEL_SHA256


ASSETS = (
    ("silero_vad.onnx", "src/silero_vad/data/silero_vad.onnx", 2327524, MODEL_SHA256),
    ("LICENSE", "LICENSE", 1075, "2e63e9a38b6e8fc0c7bc37ce174caca1862870856c6daf5697cfb785e925520b"),
)


def setup(directory, *, verify_only=False):
    records = []
    for name, source, size, expected in ASSETS:
        target = directory / name
        url = f"https://raw.githubusercontent.com/snakers4/silero-vad/{MODEL_COMMIT}/{source}"
        if target.exists():
            data = target.read_bytes()
        elif verify_only:
            raise ValueError("activity-asset-missing")
        else:
            import requests

            with requests.get(url, stream=True, timeout=30) as response:
                response.raise_for_status()
                chunks, count = [], 0
                for chunk in response.iter_content(65536):
                    count += len(chunk)
                    if count > size:
                        raise ValueError("activity-asset-size")
                    chunks.append(chunk)
                data = b"".join(chunks)
        if len(data) != size or hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("activity-asset-integrity")
        if not target.exists():
            directory.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(data)
        records.append({"name": name, "url": url, "bytes": size, "sha256": expected})
    return {"commit": MODEL_COMMIT, "license": "MIT", "assets": records, "network_permitted": not verify_only}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(".vance/assets/silero-vad-066409f"))
    parser.add_argument("--verify-only", action="store_true", help="Never use the network")
    args = parser.parse_args()
    print(json.dumps(setup(args.directory, verify_only=args.verify_only), indent=2))
