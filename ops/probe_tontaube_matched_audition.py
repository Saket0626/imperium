"""Actual same public phrase audition of native Marcus and current Pocket voices.

Synthetic public speech only; no owner audio, desired voice activation,
provider/model network, or human listening claim. Engines run sequentially.
"""

from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import wave

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_speech import STOCK_PREVIEW_TEXT
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from probe_tontaube_flash_native import render, verify_assets
from probe_tontaube_native_admission import check, NAME
from test_voice_studio_smooth_native import MeasuredPocket
import probe_pocket_smoothness as pocket
import run_shared_voice_studio as studio


def description(path):
    raw = path.read_bytes()
    with wave.open(BytesIO(raw), "rb") as clip:
        if (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) != (1, 2, 24000):
            raise ValueError("unexpected-audition-wav")
        pcm = clip.readframes(clip.getnframes())
    return {
        "file": path.name,
        "wav_sha256": sha256(raw).hexdigest(),
        "pcm_sha256": sha256(pcm).hexdigest(),
        "audio_seconds": len(pcm) / 48000,
    }


def run(output, stop):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "physical_hearing": False,
        "owner_audio": False,
        "provider_calls": 0,
        "phrase": STOCK_PREVIEW_TEXT,
        "rows": [],
        "native_close": {},
    }
    engine = None
    try:
        source, weights = verify_assets(studio.PRIVATE / "tontaube-flash-pinned-20261202")
        dll = check(studio.PRIVATE / "tontaube-public-assets-20261202")
        sys.path.insert(0, str(source))
        from flash.cpu import engine as native
        from flash.common import build

        if build.library_name(*build.engine_units()) != NAME:
            raise ValueError("native-library-name-mismatch")
        native.engine_library = lambda: dll
        engine = native.Engine(threads=4, cpus="none", weights=str(weights), sample_rate=24000, verbose=False)
        pcm, row = render(engine, STOCK_PREVIEW_TEXT)
        path = output / "marcus-flash.wav"
        with wave.open(str(path), "wb") as clip:
            clip.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            clip.writeframes(pcm)
        report["rows"].append(
            {
                "voice": "marcus-flash",
                **description(path),
                "first_appendable_ms": row["first_appendable_ms"],
                "render_ms": row["complete_ms"],
            }
        )
        engine.close()
        engine = None
        report["flash_engine_closed"] = True
        if stop.is_set():
            raise RuntimeError("stopped")
        with StockVoiceBank(installed_voices(studio.PRIVATE, studio.POCKET_VOICE)) as bank:
            bank_port = bank._server.server_port
            with pocket.native("float32-default", stop, report["native_close"]) as port:
                renderer = MeasuredPocket(port, stock_bank=bank)
                for voice in ("pocket-george", "pocket-alba"):
                    raw = renderer.preview(voice, current=lambda: not stop.is_set())
                    row = renderer.rows[-1]
                    assert row["complete"] and row["text"] == STOCK_PREVIEW_TEXT and row["voice"] == voice
                    path = output / (voice + ".wav")
                    path.write_bytes(raw)
                    report["rows"].append(
                        {
                            "voice": voice,
                            **description(path),
                            "first_pcm_ms": row["first_pcm_ms"],
                            "render_ms": row["complete_ms"],
                        }
                    )
        report["bank_closed"] = studio.socket_closed(bank_port)
        report["complete"] = (
            len(report["rows"]) == 3
            and report["flash_engine_closed"]
            and report["bank_closed"]
            and report["native_close"].get("port_closed")
            and report["native_close"].get("child_exited")
        )
    finally:
        if engine is not None:
            engine.close()
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["complete"]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    output = studio.private_file(args.output)
    with ExitStack() as guards:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        lifetime = WindowsLifetime()
        guards.callback(lifetime.close)
        with stop_event() as stop:
            run(output, stop)
