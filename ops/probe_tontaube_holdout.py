"""Matched held-out public critical-fact readback: native Flash vs Pocket.

No owner audio, model conversation, provider requests or physical hearing.
All engines render identical authored test-only utterances; use independent
Vosk and pinned Whisper with format-only clock typography normalization.
"""

from argparse import ArgumentParser
import audioop
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import wave

from imperium.pilot.asr_final_review import PinnedWhisperFinal
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from probe_spoken_clock_readback import grade
from probe_tontaube_flash_native import render, verify_assets
from probe_tontaube_native_admission import check, NAME
from regrade_tontaube_readback import clock_typography
from test_voice_studio_smooth_native import MeasuredPocket
import probe_pocket_smoothness as pocket
import run_shared_voice_studio as studio

CASES = (
    (
        "appointment",
        "Your appointment with Maya is at 7:15 AM on Monday.",
        ((7, 15, "am"),),
        ("appointment", "maya", "monday"),
    ),
    (
        "alternatives",
        "I can call Alex at 11:50 AM or 3:05 PM.",
        ((11, 50, "am"), (3, 5, "pm")),
        ("call", "alex"),
    ),
    (
        "zone",
        "The meeting begins Tuesday at 4:20 PM Central Time.",
        ((4, 20, "pm"),),
        ("meeting", "tuesday", "central"),
    ),
    (
        "reminder",
        "I have set a local reminder for 6:40 PM on Wednesday.",
        ((6, 40, "pm"),),
        ("local", "reminder", "wednesday"),
    ),
    ("midnight", "Please confirm Friday at 12:00 AM, not noon.", ((12, 0, "am"),), ("friday", "not", "noon")),
    (
        "handoff",
        "Your next check is at 9:25 AM and your handoff is at 1:10 PM.",
        ((9, 25, "am"), (1, 10, "pm")),
        ("check", "handoff"),
    ),
)


def run(output, stop):
    from vosk import Model, KaldiRecognizer, SetLogLevel

    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "physical_hearing": False,
        "owner_audio": False,
        "provider_calls": 0,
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
        for case, text, _, _ in CASES:
            if stop.is_set():
                raise RuntimeError("probe-stopped")
            pcm, row = render(engine, text)
            p = output / ("marcus-" + case + ".wav")
            with wave.open(str(p), "wb") as clip:
                clip.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                clip.writeframes(pcm)
            report["rows"].append(
                {
                    "voice": "marcus",
                    "case": case,
                    "file": p.name,
                    "pcm_sha256": sha256(pcm).hexdigest(),
                    "first_appendable_ms": row["first_appendable_ms"],
                    "render_ms": row["complete_ms"],
                }
            )
        engine.close()
        engine = None
        report["flash_closed"] = True
        with StockVoiceBank(installed_voices(studio.PRIVATE, studio.POCKET_VOICE)) as bank:
            bank_port = bank._server.server_port
            with pocket.native("float32-default", stop, report["native_close"]) as port:
                renderer = MeasuredPocket(port, stock_bank=bank)
                for voice in ("pocket-george", "pocket-alba"):
                    renderer.select_stock_voice(voice)
                    for case, text, _, _ in CASES:
                        if stop.is_set():
                            raise RuntimeError("probe-stopped")
                        raw = renderer.render(text, current=lambda: not stop.is_set())
                        row = renderer.rows[-1]
                        assert row["text"] == text and row["voice"] == voice and row["complete"]
                        p = output / (voice + "-" + case + ".wav")
                        p.write_bytes(raw)
                        with wave.open(BytesIO(raw), "rb") as clip:
                            pcm = clip.readframes(clip.getnframes())
                        report["rows"].append(
                            {
                                "voice": voice,
                                "case": case,
                                "file": p.name,
                                "pcm_sha256": sha256(pcm).hexdigest(),
                                "first_pcm_ms": row["first_pcm_ms"],
                                "render_ms": row["complete_ms"],
                            }
                        )
        report["bank_closed"] = studio.socket_closed(bank_port)
        SetLogLevel(-1)
        model = Model(str(studio.VOSK))
        whisper = PinnedWhisperFinal(studio.WHISPER_FINAL)
        expected = {case: (times, anchors) for case, _, times, anchors in CASES}
        for row in report["rows"]:
            with wave.open(str(output / row["file"]), "rb") as clip:
                assert (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) == (1, 2, 24000)
                pcm = clip.readframes(clip.getnframes())
            assert sha256(pcm).hexdigest() == row["pcm_sha256"]
            data = audioop.ratecv(pcm, 2, 1, 24000, 16000, None)[0]
            rec = KaldiRecognizer(model, 16000)
            parts = []
            for off in range(0, len(data), 3200):
                if rec.AcceptWaveform(data[off : off + 3200]):
                    parts.append(json.loads(rec.Result())["text"])
            parts.append(json.loads(rec.FinalResult())["text"])
            v = " ".join(x for x in parts if x)
            w = whisper.transcribe(data)
            row["vosk"] = {"transcript": v, **grade(v, *expected[row["case"]])}
            row["whisper"] = {
                "transcript": w,
                "normalized": clock_typography(w),
                **grade(clock_typography(w), *expected[row["case"]]),
            }
        report["counts"] = {}
        for voice in ("marcus", "pocket-george", "pocket-alba"):
            rows = [r for r in report["rows"] if r["voice"] == voice]
            report["counts"][voice] = {
                kind: {
                    "times": sum(r[kind]["times_exact"] for r in rows),
                    "joint": sum(r[kind]["times_exact"] and r[kind]["anchors_exact"] for r in rows),
                }
                for kind in ("vosk", "whisper")
            }
        report["complete"] = (
            len(report["rows"]) == 18
            and report["flash_closed"]
            and report["bank_closed"]
            and report["native_close"].get("port_closed")
            and report["native_close"].get("child_exited")
        )
    finally:
        if engine is not None:
            engine.close()
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]
    print(json.dumps(report["counts"], indent=2))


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
