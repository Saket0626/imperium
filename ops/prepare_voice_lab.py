"""Fetch the official free Vosk lab asset, verify pinned bytes, extract safely."""

import argparse
import hashlib
from pathlib import Path
import zipfile

import requests

MODEL = "vosk-model-small-en-us-0.15"
SHA256 = "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
URL = "https://alphacephei.com/vosk/models/" + MODEL + ".zip"


def prepare(directory):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / (MODEL + ".zip")
    if not archive.exists():
        partial = archive.with_suffix(".download")
        owned = False
        try:
            with requests.get(URL, timeout=(10, 60), stream=True, allow_redirects=False) as response:
                response.raise_for_status()
                if response.status_code != 200:
                    raise ValueError("asset-redirect-not-allowed")
                count = 0
                with partial.open("xb") as output:
                    owned = True
                    for chunk in response.iter_content(1048576):
                        count += len(chunk)
                        if count > 50_000_000:
                            raise ValueError("asset-too-large")
                        output.write(chunk)
            if hashlib.sha256(partial.read_bytes()).hexdigest() != SHA256:
                raise ValueError("asset-hash-mismatch")
            partial.replace(archive)
        finally:
            if owned:
                partial.unlink(missing_ok=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("asset-hash-mismatch")
    with zipfile.ZipFile(archive) as source:
        total = 0
        for member in source.infolist():
            destination = (directory / member.filename).resolve()
            total += member.file_size
            if (
                not destination.is_relative_to(directory / MODEL)
                or total > 150_000_000
                or (member.external_attr >> 16) & 0o170000 == 0o120000
            ):
                raise ValueError("unsafe-asset-archive")
        source.extractall(directory)
    return {"model": MODEL, "sha256": SHA256, "source": URL, "license": "Apache-2.0"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(".vance/assets"))
    print(prepare(parser.parse_args().directory))
