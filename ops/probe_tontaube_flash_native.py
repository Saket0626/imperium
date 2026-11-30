"""Bounded actual Flash 24 kHz comparison in an admitted isolated lab child."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time
import wave

from prepare_tontaube_flash_assets import COMMIT, FILES
from probe_tontaube_native_admission import check, NAME
from probe_spoken_clock_readback import CASES, grade
from resume_tontaube_flash_assets import exact_digest


ROOT = Path(__file__).resolve().parents[1]
RATE = 24000
HOP = 3200
HOLD = HOP * 2
MAX_SAMPLES = RATE * 20


def verify_assets(assets):
    source, weights = assets / "source", assets / "weights"
    report = json.loads((assets / "report.json").read_text(encoding="utf8"))
    # Preserve the original terminal failure. An exact successful recovery
    # may admit the next lab stage only after independent byte checks below.
    if report.get("complete") is not True:
        successful = [
            p
            for p in assets.glob("resume-*.json")
            if json.loads(p.read_text(encoding="utf8")).get("complete") is True
        ]
        if successful:
            report = json.loads(successful[-1].read_text(encoding="utf8"))
    if report.get("complete") is not True or not source.is_dir():
        raise ValueError("public-artifact-acquisition-incomplete")
    actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    status = subprocess.check_output(
        ["git", "-C", str(source), "status", "--porcelain", "--untracked-files=all"], text=True
    )
    if actual != COMMIT or status.strip():
        raise ValueError("official-source-drift")
    for name, expected in FILES.items():
        if not exact_digest(weights / name, expected):
            raise ValueError("asset-hash-drift")
    return source, weights


def render(engine, text):
    """Hold only unplayed tail; never accept a native replacement behind it."""
    import numpy as np

    out = np.zeros(0, dtype=np.float32)
    committed, replacements, frames, first, first_signal = 0, 0, 0, None, None
    started = time.perf_counter()

    def boundary():
        return committed

    stream = engine.stream(text, seed=0, boundary=boundary)
    try:
        for start, audio in stream:
            if type(start) is not int or not committed <= start <= len(out):
                raise ValueError("native-replacement-or-gap-behind-committed-boundary")
            audio = np.asarray(audio, dtype=np.float32)
            if audio.ndim != 1 or not len(audio) or len(audio) > RATE * 3 or not np.isfinite(audio).all():
                raise ValueError("invalid-native-audio")
            if start < len(out):
                replacements += 1
            out = np.concatenate((out[:start], audio))
            if len(out) > MAX_SAMPLES:
                raise ValueError("native-output-bound")
            frames += 1
            committed = max(committed, len(out) - HOLD)
            if committed and first is None:
                first = (time.perf_counter() - started) * 1000
            if committed and first_signal is None and (np.abs(out[:committed]) >= 300 / 32768).any():
                first_signal = (time.perf_counter() - started) * 1000
    finally:
        stream.close()
    if not len(out):
        raise ValueError("empty-native-audio")
    # A very short result may not fill the hold-back until successful terminal.
    committed = len(out)
    elapsed = (time.perf_counter() - started) * 1000
    if first is None:
        first = elapsed
    if first_signal is None and (np.abs(out) >= 300 / 32768).any():
        first_signal = elapsed
    pcm = (np.clip(out, -1, 1) * 32767).astype("<i2").tobytes()
    return pcm, {
        "frames": frames,
        "replacements": replacements,
        "samples": committed,
        "first_appendable_ms": first,
        "first_significant_appendable_ms": first_signal,
        "complete_ms": elapsed,
        "audio_seconds": committed / RATE,
        "pcm_sha256": sha256(pcm).hexdigest(),
    }


def run(assets, dll_dir, output):
    import audioop
    from vosk import KaldiRecognizer, Model, SetLogLevel

    output = output.resolve()
    if not output.is_relative_to((ROOT / ".vance").resolve()):
        raise ValueError("private-output-required")
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "provider_calls": 0,
        "physical_hearing": False,
        "source_commit": COMMIT,
        "sample_rate": RATE,
        "hold_samples": HOLD,
        "rows": [],
    }
    engine = None
    started = time.perf_counter()
    try:
        source, weights = verify_assets(assets.resolve())
        dll = check(dll_dir.resolve())
        # Import only exact checked source. Explicit verified weights and exact
        # DLL; never invoke the project's auto-download or compiler fallback.
        sys.path.insert(0, str(source))
        from flash.cpu import engine as native
        from flash.common import build

        if build.library_name(*build.engine_units()) != NAME:
            raise ValueError("source-derived-native-library-name-mismatch")
        native.engine_library = lambda: dll
        engine = native.Engine(threads=4, cpus="none", weights=str(weights), sample_rate=RATE, verbose=False)
        report["actual_engine_ready_ms"] = (time.perf_counter() - started) * 1000
        if engine.sample_rate != RATE:
            raise ValueError("wrong-native-output-rate")
        for case, text, _, _ in CASES:
            pcm, row = render(engine, text)
            path = output / (case + ".wav")
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                wav.writeframes(pcm)
            report["rows"].append(row | {"case": case, "file": path.name})
            print(case, row["first_appendable_ms"], row["complete_ms"], flush=True)
        # Cancel a real started native stream, then test fresh synthesis.
        cancelled = engine.stream(
            "A separate synthetic interruption test can stop this reply. We can begin again.",
            seed=0,
            boundary=lambda: 0,
        )
        next(cancelled)
        cancel_started = time.perf_counter()
        cancelled.close()
        report["cancel_to_native_release_ms"] = (time.perf_counter() - cancel_started) * 1000
        recovery, recovery_stats = render(engine, "Ready when you are.")
        report["successful_recovery"] = bool(recovery and recovery_stats["samples"])
        engine.close()
        engine = None
        report["engine_closed"] = True
        SetLogLevel(-1)
        model = Model(str(ROOT / ".vance/assets/vosk-model-small-en-us-0.15"))
        expectations = {case: (expected, anchors) for case, _, expected, anchors in CASES}
        for row in report["rows"]:
            with wave.open(str(output / row["file"]), "rb") as wav:
                pcm = wav.readframes(wav.getnframes())
            if sha256(pcm).hexdigest() != row["pcm_sha256"]:
                raise ValueError("wav-digest-drift")
            decoded = audioop.ratecv(pcm, 2, 1, RATE, 16000, None)[0]
            recognizer = KaldiRecognizer(model, 16000)
            parts = []
            for offset in range(0, len(decoded), 3200):
                if recognizer.AcceptWaveform(decoded[offset : offset + 3200]):
                    parts.append(json.loads(recognizer.Result())["text"])
            parts.append(json.loads(recognizer.FinalResult())["text"])
            row["transcript"] = " ".join(part for part in parts if part)
            row.update(grade(row["transcript"], *expectations[row["case"]]))
        report["complete"] = True
        report["clock_only_exact_count"] = sum(r["times_exact"] for r in report["rows"])
        report["joint_exact_count"] = sum(r["times_exact"] and r["anchors_exact"] for r in report["rows"])
    except Exception as error:
        report["failure_type"] = type(error).__name__
        if isinstance(error, ValueError):
            report["failure_code"] = str(error)[:180]
    finally:
        if engine is not None:
            try:
                engine.close()
                report["engine_closed"] = True
            except Exception:
                report["engine_closed"] = False
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--dll-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = run(args.assets, args.dll_dir, args.output)
    print(
        json.dumps(
            {
                k: result.get(k)
                for k in (
                    "complete",
                    "failure_type",
                    "failure_code",
                    "clock_only_exact_count",
                    "joint_exact_count",
                    "cancel_to_native_release_ms",
                    "engine_closed",
                )
            },
            indent=2,
        )
    )
    assert result["complete"] and result.get("successful_recovery") and result.get("engine_closed")
