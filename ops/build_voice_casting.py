"""Render VANCE's portable, offline listening room using installed stock voices."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import wave

import numpy as np
import sherpa_onnx

from voice_casting_catalog import GROUPS, LINES, MATCH, SCENES


def write_pcm(path, samples, rate, texture):
    sound = np.asarray(samples, dtype=np.float32)
    if not np.isfinite(sound).all():
        raise ValueError(f"Invalid samples in {path}")
    active = np.flatnonzero(abs(sound) > .008)
    if not len(active):
        raise ValueError(f"Silent recording in {path}")
    sound = sound[max(0, active[0] - rate // 15):active[-1] + rate // 7 + 1].copy()
    if texture:
        sound *= 1 - texture + texture * np.cos(2 * np.pi * 38 * np.arange(len(sound)) / rate)
    rms = np.sqrt(np.mean(sound[abs(sound) > .008] ** 2))
    sound *= min(.10 / rms, .91 / max(abs(sound)))
    fade = min(rate // 150, len(sound) // 2)
    sound[:fade] *= np.linspace(0, 1, fade)
    sound[-fade:] *= np.linspace(1, 0, fade)
    pcm = (sound * 32767).round().astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm.tobytes())
    return {"seconds": round(len(pcm) / rate, 2), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def render(assets, output):
    output.mkdir(parents=True, exist_ok=True)
    audio = output / "audio"
    audio.mkdir(exist_ok=True)
    voice_bytes = (assets / "voices.bin").read_bytes()
    if hashlib.sha256(voice_bytes).hexdigest() != "a372c67b056ef0b695c375d39b99630d23fb07ad4c8d87aa32a19a62fca523ad":
        raise ValueError("The casting recipes require the v0.19 stock speaker bank")
    stock = np.frombuffer(voice_bytes, "<f4").reshape(11, 511, 256)
    if not np.isfinite(stock).all():
        raise ValueError("Invalid stock voice bank")
    manifest = {"version": 1, "engine": f"Kokoro v0.19 / sherpa-onnx {sherpa_onnx.__version__}",
                "scenes": SCENES, "groups": []}
    with tempfile.TemporaryDirectory() as tmp:
        bank = Path(tmp) / "voices.bin"
        for key, style, register, candidates in GROUPS:
            group = {"id": key, "style": style, "register": register, "voices": []}
            manifest["groups"].append(group)
            for index, (name, direction, weights, speed) in enumerate(candidates):
                if abs(sum(weights.values()) - 1) > 1e-6:
                    raise ValueError(name)
                # Stock IDs 7 through 10 are British. Match the phonemizer
                # to the recording direction as well as the speaker timbre.
                slot = max(weights, key=weights.get)
                mixed = stock.copy()
                mixed[slot] = sum(stock[speaker] * fraction for speaker, fraction in weights.items())
                mixed.tofile(bank)
                kokoro = sherpa_onnx.OfflineTtsKokoroModelConfig(
                    model=str(assets / "model.onnx"), voices=str(bank), tokens=str(assets / "tokens.txt"),
                    data_dir=str(assets / "espeak-ng-data"), lang="en" if slot >= 7 else "")
                config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
                    kokoro=kokoro, num_threads=2, provider="cpu"), max_num_sentences=1)
                engine = sherpa_onnx.OfflineTts(config)
                identity = f"{key}-{index + 1}"
                voice = {"id": identity, "name": name, "direction": direction, "takes": {}}
                group["voices"].append(voice)
                texture = (0, .025, .05)[index] if style == "Robotic" else 0
                for scene, line in zip(SCENES, [MATCH, *LINES[style]], strict=True):
                    spoken = line.replace("at 12 and 2:30", "at twelve and two thirty")
                    result = engine.generate(spoken, sid=slot, speed=speed)
                    filename = f"{identity}-{scene}.wav"
                    stats = write_pcm(audio / filename, result.samples, result.sample_rate, texture)
                    voice["takes"][scene] = {"file": f"audio/{filename}", "text": line, **stats}
                del engine
                print(f"Rendered {style} {register} / {name}", flush=True)
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def page(output):
    manifest = (output / "manifest.json").read_text(encoding="utf-8")
    template = Path(__file__).with_name("voice_casting.html").read_text(encoding="utf-8")
    comparison = output / "engine-comparison" / "VANCE — Voice Lab 02.html"
    comparison_link = ""
    if comparison.is_file():
        comparison_link = ('<p style="margin-top:18px"><a href="engine-comparison/VANCE%20%E2%80%94%20Voice%20Lab%2002.html">'
                           'Compare two other voice engines blind</a> · 9 recordings</p>')
    page_text = template.replace("__CATALOG__", manifest.replace("<", r"\u003c"))
    (output / "index.html").write_text(page_text.replace("__COMPARISON__", comparison_link), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path(__file__).resolve().parents[1] /
                        ".vance/kokoro-voice-assets/kokoro-en-v0_19")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--page-only", action="store_true")
    args = parser.parse_args()
    if not args.page_only:
        render(args.assets, args.output)
    page(args.output)
