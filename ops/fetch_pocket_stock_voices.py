"""Explicit $0 download of exact official Pocket public stock embeddings."""

import argparse
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import requests

from imperium.pilot.pocket_voice_catalog import STOCK_DIRECTORY, STOCK_VOICES, verified_asset


ROOT = Path(__file__).resolve().parents[1]


def fetch(voice, directory, *, http=requests):
    """Never download or replace an unknown file; no bearer or voice sample."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / voice.filename
    if target.exists():
        if not verified_asset(target, voice):
            raise ValueError("existing-stock-voice-digest-mismatch")
        return "already-verified"
    part = directory / (voice.filename + "." + uuid4().hex + ".part")
    try:
        digest, size = sha256(), 0
        with http.get(voice.source, stream=True, timeout=(10, 30)) as response:
            if response.status_code != 200 or urlsplit(response.url).scheme != "https":
                raise ValueError("stock-voice-download-unavailable")
            with part.open("xb") as stream:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > voice.size:
                        raise ValueError("stock-voice-size-mismatch")
                    digest.update(chunk)
                    stream.write(chunk)
        if size != voice.size or digest.hexdigest() != voice.sha256:
            raise ValueError("stock-voice-digest-mismatch")
        if target.exists():
            if not verified_asset(target, voice):
                raise ValueError("existing-stock-voice-digest-mismatch")
            return "already-verified"
        part.rename(target)
        if not verified_asset(target, voice):
            raise ValueError("stock-voice-install-unverified")
        return "downloaded-verified"
    finally:
        part.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "voices",
        nargs="*",
        choices=tuple(voice_id for voice_id in STOCK_VOICES if voice_id != "pocket-george"),
    )
    args = parser.parse_args()
    directory = ROOT / ".vance" / STOCK_DIRECTORY
    for voice_id in args.voices or [v for v in STOCK_VOICES if v != "pocket-george"]:
        voice = STOCK_VOICES[voice_id]
        print(f"{voice.id}: {fetch(voice, directory)} ({voice.size} bytes)", flush=True)


if __name__ == "__main__":
    main()
