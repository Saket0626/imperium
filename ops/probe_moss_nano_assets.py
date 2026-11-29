"""Acquire exact public MOSS Nano ONNX research artifacts. No inference.

Public anonymous artifact GETs only; no paid API, credentials, owner data,
unversioned package installation or runtime download. All artifacts remain
inside a new ignored .vance trial directory.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1, sha256
import json
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
SOURCE = "dc75ef90620157bc73cd2950614c79b4eba3ee01"
TTS = "MOSS-TTS-Nano-100M-ONNX"
CODEC = "MOSS-Audio-Tokenizer-Nano-ONNX"
TTS_REV = "1a901c370ea95b087bb36ed0b6e227c51c9801ef"
CODEC_REV = "ceff0d0749bfb3fa2d61149794ec6feef0d1e1ae"
# Exact bytes and LFS SHA-256 or ordinary Git blob ID from official API.
REPOS = {
    TTS: (
        TTS_REV,
        {
            "browser_poc_manifest.json": (503354, "8a04b980c3b9ea2f56747650ea255efe421ada38"),
            "moss_tts_decode_step.onnx": (
                291483,
                "698cbc2fc1c2feca16e5895614ed52bbb32ded10f236c076f477b2e69abf32d8",
            ),
            "moss_tts_global_shared.data": (
                440813568,
                "bce8312c3df6a44545302cae229b61054fe0672e0b252ba59cba47adeed831dc",
            ),
            "moss_tts_local_cached_step.onnx": (
                53685,
                "aa9035fefc1c138a951a8bcfc0374fb03a25f1ece67f7f53bce349b84a1dd5",
            ),
            "moss_tts_local_decoder.onnx": (
                49231,
                "51aa754301b38550a5f9adda0ad93bd3dc95819afb511e6dcabf4a90b345a454",
            ),
            "moss_tts_local_fixed_sampled_frame.onnx": (
                471262,
                "40cdb00efc171c450cf91468e01429caa41b0252222cd308e978f58fe354afa8",
            ),
            "moss_tts_local_shared.data": (
                229678080,
                "bae7782032c0fb12490ab42afe009f87ae6c75a0f0596fc7b5c08e4d5ee93916",
            ),
            "moss_tts_prefill.onnx": (
                283305,
                "d56126dcd0574c2f15d98fc6b35eda68d0386b5bd9c5e38e28548d6f2ea8f3db",
            ),
            "tokenizer.model": (470897, "c353ee1479b536bf414c1b247f5542b6607fb8ae91320e5af1781fee200fddff"),
            "tts_browser_onnx_meta.json": (4487, "883597607ce139b2c4871468396af2c088ed2fe0"),
        },
    ),
    CODEC: (
        CODEC_REV,
        {
            "codec_browser_onnx_meta.json": (17036, "886953a56489516b847b7c1c953bde063eb78faa"),
            "moss_audio_tokenizer_decode_full.onnx": (
                681902,
                "0fbbafe3fd4afa2a019af5c5ced204af6e2d1db044fa40f021525d2aee95b4ac",
            ),
            "moss_audio_tokenizer_decode_shared.data": (
                44198912,
                "e69d52e0f4e84ca27850557ee54face46632d3a5a16c89bd246c7c408466dcad",
            ),
            "moss_audio_tokenizer_decode_step.onnx": (
                351400,
                "9527c86a29e1837edec1f74db57d5eeaadb3a715af3382703566460afed25855",
            ),
            "moss_audio_tokenizer_encode.data": (
                44507136,
                "aa751265b2bab2887eac224484546b194875aa7494b607115439b3dc6b228a2c",
            ),
            "moss_audio_tokenizer_encode.onnx": (
                815775,
                "eadea4a645abdcf98714c7aead122ee2ce7da6e080f9f80b977cd1ca8e19473a",
            ),
        },
    ),
}
WHEEL = "sentencepiece-0.2.1-cp311-cp311-win_amd64.whl"


def assets():
    rows = [
        (
            "ort_cpu_runtime.py",
            f"https://raw.githubusercontent.com/OpenMOSS/MOSS-TTS-Nano/{SOURCE}/ort_cpu_runtime.py",
            40665,
            "0b9e5d2c95b0e20d7044123b2e4515f1a76f96a6",
        ),
        (
            WHEEL,
            "https://files.pythonhosted.org/packages/32/b8/f709977f5fda195ae1ea24f24e7c581163b6f142b1005bc3d0bbfe4d7082/"
            + WHEEL,
            1054617,
            "82d9ead6591015f009cb1be1cb1c015d5e6f04046dbb8c9588b931e869a29728",
        ),
    ]
    for repo, (rev, files) in REPOS.items():
        rows.extend(
            (
                f"models/{repo}/{name}",
                f"https://huggingface.co/OpenMOSS-Team/{repo}/resolve/{rev}/{quote(name)}",
                size,
                digest,
            )
            for name, (size, digest) in files.items()
        )
    return rows


def verify(path, size, expected):
    if not path.is_file() or path.stat().st_size != size:
        raise ValueError("asset-size-mismatch")
    full = sha256()
    git = sha1(f"blob {size}\0".encode())
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            full.update(block)
            if len(expected) == 40:
                git.update(block)
    actual = git.hexdigest() if len(expected) == 40 else full.hexdigest()
    if actual != expected:
        raise ValueError("asset-hash-mismatch")
    return {"size": size, "official_digest": expected, "sha256": full.hexdigest()}


def fetch(row, output):
    name, url, size, digest = row
    path = output / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        temp = path.with_suffix(path.suffix + ".part")
        try:
            req = Request(
                url,
                headers={"User-Agent": "VANCE-public-pinned-local-research/1", "Accept-Encoding": "identity"},
            )
            with urlopen(req, timeout=60) as response, temp.open("xb") as stream:
                target = urlsplit(response.geturl())
                host = target.hostname or ""
                if target.scheme != "https" or not (
                    host in {"huggingface.co", "raw.githubusercontent.com", "files.pythonhosted.org"}
                    or host.endswith(".hf.co")
                    or host.endswith(".huggingface.co")
                ):
                    raise ValueError("unexpected-public-download-target")
                total = 0
                while block := response.read(1024 * 1024):
                    total += len(block)
                    if total > size:
                        raise ValueError("asset-size-bound")
                    stream.write(block)
            verify(temp, size, digest)
            temp.replace(path)
        finally:
            if temp.is_file():
                temp.unlink()
    evidence = verify(path, size, digest)
    print(json.dumps({"file": name, "verified": True, "bytes": size}), flush=True)
    return name, evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / ".vance").resolve()):
        raise ValueError("output-must-be-private")
    output.mkdir()
    results = {}
    failures = []
    try:
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = {executor.submit(fetch, row, output): row[0] for row in assets()}
            for future, name in futures.items():
                try:
                    key, value = future.result()
                    results[key] = value
                except Exception as error:
                    failures.append({"file": name, "error": type(error).__name__})
                    print(json.dumps(failures[-1]), flush=True)
    finally:
        report = {
            "complete": not failures and len(results) == len(assets()),
            "spend": 0,
            "source_revision": SOURCE,
            "tts_revision": TTS_REV,
            "codec_revision": CODEC_REV,
            "verified_assets": results,
            "failed": failures,
        }
        (output / "acquisition.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
