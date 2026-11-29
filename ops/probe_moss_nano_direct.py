"""Bounded true codec-step stream probe using exact official MOSS Nano ONNX core.

Research only, one existing Python/ORT CPU environment, no arbitrary text or
voice input, no owner data, no provider, no synthesis network, no stored PCM.
"""

import argparse
from contextlib import ExitStack
import gc
from hashlib import sha256
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch
from zipfile import ZipFile

from probe_moss_nano_assets import assets, verify, ROOT, TTS, WHEEL


VOICE = "Nathan"
LITERALS = (
    "The copper telescope mount is sturdy.",
    "It's 9:15 PM Central Standard Time.",
    "The copper telescope mount is sturdy, with a smooth fine adjustment that lets you keep a distant star centered while the sky slowly changes.",
)
RATE = 48000
MAX_FRAMES = 250
MAX_SAMPLES = RATE * 20
EXPECTED_RUNTIME = {
    "onnxruntime": {
        "version": "1.32.0",
        "file_count": 326,
        "record_content_sha256": "208c87e97344c6ee8c0793547c6d6f966ef881fbc000caaaca1fdc813a3aad84",
    },
    "numpy": {
        "version": "2.4.6",
        "file_count": 1064,
        "record_content_sha256": "3708f71ba30d0c8b68ea254991903045fe71f6ff6514b036a5d7d4518378a478",
    },
}


class ProbeCancelled(Exception):
    pass


def verify_local(output):
    acquired = json.loads((output / "acquisition.json").read_text(encoding="utf8"))
    if not acquired.get("complete") or acquired.get("spend") != 0:
        raise RuntimeError("incomplete-verified-assets")
    actual = {name: verify(output / name, size, digest) for name, _url, size, digest in assets()}
    if actual != acquired.get("verified_assets"):
        raise RuntimeError("asset-pin-changed")
    # The one newly installed dependency is an exact wheel in a private
    # --target directory, not a change to the existing shared environment.
    with ZipFile(output / WHEEL) as wheel:
        for name in wheel.namelist():
            if name.startswith("sentencepiece/") and not name.endswith("/"):
                if (output / "deps" / name).read_bytes() != wheel.read(name):
                    raise RuntimeError("sentencepiece-installed-file-changed")
    return actual


def distribution_pins():
    result = {}
    for name in ("onnxruntime", "numpy"):
        dist = metadata.distribution(name)
        paths = [file for file in dist.files if file.hash and file.hash.mode == "sha256"]
        # Existing installed RECORD is an environment continuity check, not
        # an additional upstream download or independent signing claim.
        import base64

        digest = sha256()
        for file in sorted(paths, key=str):
            binary = Path(dist.locate_file(file)).read_bytes()
            observed = base64.urlsafe_b64encode(sha256(binary).digest()).decode().rstrip("=")
            if observed != file.hash.value:
                raise RuntimeError("existing-runtime-package-changed")
            digest.update(str(file).encode() + b"\0" + observed.encode() + b"\n")
        result[name] = {
            "version": dist.version,
            "file_count": len(paths),
            "record_content_sha256": digest.hexdigest(),
        }
    return result


def synthesize(runtime, tokenizer, preset, literal, *, cancel=False):
    import numpy as np
    from ort_cpu_runtime import _resolve_stream_decode_frame_budget

    token_ids = [int(token) for token in tokenizer.encode(literal, out_type=int)]
    if not 0 < len(token_ids) <= 75:
        raise ValueError("synthetic-text-token-bound")
    request = runtime.build_voice_clone_request_rows(preset["prompt_audio_codes"], token_ids)
    row = {
        "literal": literal,
        "cancel_trial": cancel,
        "text_tokens": len(token_ids),
        "sample_rate": RATE,
        "channels": 2,
        "chunks": 0,
        "samples_per_channel": 0,
        "generation_frames": 0,
        "peak": 0.0,
        "complete": False,
    }
    pending = []
    chunks = []
    arrivals = []
    first = None
    started = time.perf_counter()
    runtime.codec_streaming_session.reset()

    def decode(force=False):
        nonlocal first
        budget = _resolve_stream_decode_frame_budget(row["samples_per_channel"], RATE, first)
        if not pending or (not force and len(pending) < budget):
            return
        count = len(pending) if force else min(len(pending), budget)
        frames = pending[:count]
        del pending[:count]
        result = runtime.codec_streaming_session.run_frames(frames)
        if result is None:
            return
        audio, length = result
        if not length:
            return
        if audio.ndim != 3 or audio.shape[0:2] != (1, 2) or not 0 < length <= audio.shape[2]:
            raise RuntimeError("invalid-native-codec-shape")
        fresh = np.asarray(audio[0, :, :length], dtype=np.float32)
        if not np.isfinite(fresh).all() or row["samples_per_channel"] + length > MAX_SAMPLES:
            raise RuntimeError("invalid-native-codec-samples")
        stamp = time.perf_counter()
        if first is None:
            first = stamp
            row["first_pcm_ms"] = (stamp - started) * 1000
        peak = float(np.max(np.abs(fresh)))
        if peak >= 300 / 32768 and "first_significant_pcm_ms" not in row:
            row["first_significant_pcm_ms"] = (stamp - started) * 1000
        row["peak"] = max(row["peak"], peak)
        row["chunks"] += 1
        row["samples_per_channel"] += length
        arrivals.append((stamp, length))
        # Retain only bounded synthetic concatenation in RAM for optional
        # local recognition. The timestamps precede this local copy.
        chunks.append(fresh.mean(axis=0, dtype=np.float32))
        if cancel and peak >= 300 / 32768:
            row["cancel_requested_ms"] = (time.perf_counter() - started) * 1000
            raise ProbeCancelled

    def on_frame(_generated, index, frame):
        row["generation_frames"] = index + 1
        if time.perf_counter() - started > 45:
            raise TimeoutError("bounded-native-turn")
        pending.append(frame)
        decode()

    try:
        generated = runtime.generate_audio_frames(request, on_frame=on_frame)
        if cancel:
            raise RuntimeError("cancel-trial-did-not-cancel")
        decode(force=True)
        row["complete"] = 0 < len(generated) < MAX_FRAMES and row["samples_per_channel"] > 0
        if not row["complete"]:
            raise RuntimeError("native-frame-bound-or-empty")
    except ProbeCancelled:
        row["cancelled"] = True
        row["cancel_return_ms"] = (time.perf_counter() - started) * 1000 - row["cancel_requested_ms"]
    finally:
        row["full_ms"] = (time.perf_counter() - started) * 1000
        runtime.codec_streaming_session.reset()
    row["audio_ms"] = row["samples_per_channel"] / RATE * 1000
    row["rtf"] = row["full_ms"] / row["audio_ms"] if row["audio_ms"] else None
    if len(arrivals) > 1:
        elapsed = arrivals[-1][0] - arrivals[0][0]
        row["sustained_ratio"] = ((row["samples_per_channel"] - arrivals[0][1]) / RATE) / elapsed
        row["max_interchunk_gap_ms"] = max(b[0] - a[0] for a, b in zip(arrivals, arrivals[1:])) * 1000
    assert row["chunks"] > 0 and row["peak"] >= 300 / 32768
    return row, np.concatenate(chunks)


def grade(rows, retained):
    import audioop
    import numpy as np
    from vosk import Model, KaldiRecognizer, SetLogLevel
    from grade_pocket_stock_voices import words, edit_distance

    SetLogLevel(-1)
    decoder = Model(str(ROOT / ".vance/assets/vosk-model-small-en-us-0.15"))
    for row, mono in zip(rows, retained, strict=True):
        pcm = np.rint(np.clip(mono, -1, 32767 / 32768) * 32768).astype("<i2").tobytes()
        converted, _ = audioop.ratecv(pcm, 2, 1, RATE, 16000, None)
        recognizer = KaldiRecognizer(decoder, 16000)
        segments = []
        for offset in range(0, len(converted), 3200):
            if recognizer.AcceptWaveform(converted[offset : offset + 3200]):
                segments.append(json.loads(recognizer.Result()))
        segments.append(json.loads(recognizer.FinalResult()))
        recognized = " ".join(value.get("text", "") for value in segments).strip()
        row["vosk"] = {
            "synthetic_transcript": recognized,
            "expected_words": len(words(row["literal"])),
            "errors": edit_distance(words(row["literal"]), words(recognized)),
            "machine_only": True,
        }


def worker(output):
    report = {
        "complete": False,
        "spend": 0,
        "network_during_inference": False,
        "physical_listener": False,
        "actual_owner_data": False,
        "raw_pcm_stored": False,
        "voice": VOICE,
        "rows": [],
    }
    try:
        report["asset_pins"] = verify_local(output)
        report["existing_dependency_pins"] = distribution_pins()
        if report["existing_dependency_pins"] != EXPECTED_RUNTIME:
            raise RuntimeError("current-runtime-pin-mismatch")
        sys.path.insert(0, str(output / "deps"))
        sys.path.insert(0, str(output))
        # Actual imported upstream core has no HTTP/download API; an extra
        # process-local socket connect fence protects the Python worker.
        with (
            patch("socket.socket.connect", side_effect=AssertionError("network forbidden")),
            patch("socket.create_connection", side_effect=AssertionError("network forbidden")),
        ):
            from ort_cpu_runtime import OrtCpuRuntime
            import sentencepiece as spm
            import numpy as np

            started = time.perf_counter()
            runtime = OrtCpuRuntime(
                output / "models",
                thread_count=4,
                max_new_frames=MAX_FRAMES,
                sample_mode="fixed",
                execution_provider="cpu",
            )
            tokenizer = spm.SentencePieceProcessor(
                model_file=str(output / "models" / TTS / "tokenizer.model")
            )
            report["load_ms"] = (time.perf_counter() - started) * 1000
            preset = next(
                v
                for v in runtime.list_builtin_voices()
                if v["voice"] == VOICE and v["group"] == "English Male"
            )
            assert (
                runtime.codec_meta["codec_config"]["sample_rate"] == RATE
                and runtime.codec_meta["codec_config"]["channels"] == 2
            )
            warm_start = time.perf_counter()
            runtime.warmup()
            report["warmup_ms"] = (time.perf_counter() - warm_start) * 1000
            report["runtime"] = {
                "onnxruntime": "1.32.0",
                "numpy": np.__version__,
                "sentencepiece": spm.__version__,
                "cpu_threads": 4,
                "no_torch_import": "torch" not in sys.modules,
            }
            retained = []
            for index, literal in enumerate(LITERALS):
                if index == 2:
                    cancel_row, _ = synthesize(runtime, tokenizer, preset, literal, cancel=True)
                    report["cancel"] = cancel_row
                    assert (
                        cancel_row.get("cancelled")
                        and not cancel_row["complete"]
                        and cancel_row["chunks"] >= 1
                    )
                runtime.rng = np.random.default_rng(1234)
                row, pcm = synthesize(runtime, tokenizer, preset, literal)
                report["rows"].append(row)
                retained.append(pcm)
                print(json.dumps(row), flush=True)
                (output / "native-partial.json").write_text(json.dumps(report, indent=2), encoding="utf8")
            del runtime, tokenizer
            gc.collect()
            try:
                grade(report["rows"], retained)
            except (ImportError, OSError, RuntimeError, ValueError) as error:
                report["vosk_unavailable"] = type(error).__name__
            retained.clear()
            report["complete"] = (
                len(report["rows"]) == 3
                and all(row["complete"] for row in report["rows"])
                and report.get("cancel", {}).get("cancelled", False)
            )
    except BaseException as error:
        report["failure_type"] = type(error).__name__
        raise
    finally:
        (output / "native-result.json").write_text(json.dumps(report, indent=2), encoding="utf8")


def supervise(output):
    from imperium.pilot.model_runtime import WindowsLifetime
    from imperium.pilot.supervision import RuntimeLock, lock_held
    from imperium.pilot.studio_warm_model import warm_host_active
    import run_shared_voice_studio as studio

    for name in ("native-result.json", "native-partial.json", "report.json"):
        if (output / name).exists():
            raise RuntimeError("prior-native-evidence-preserved")
    if lock_held(output / "acquisition.lock") or not (output / "acquisition.json").is_file():
        raise RuntimeError("verified-acquisition-not-terminal")

    def source_pins():
        files = (
            Path(__file__),
            ROOT / "ops/probe_moss_nano_assets.py",
            ROOT / "ops/fetch_moss_nano_resume.py",
            output / "ort_cpu_runtime.py",
        )
        return {file.name: sha256(file.read_bytes()).hexdigest() for file in files}

    before = source_pins()
    with ExitStack() as guards:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise RuntimeError("owned-studio-unavailable")
        guards.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise RuntimeError("owned-studio-unavailable")
        lifetime = WindowsLifetime()
        guards.callback(lifetime.close)
        # Current installed activity runtime; all new files stay private.
        environment = studio.isolated_environment()
        environment["PYTHONPATH"] = str(ROOT / "prototype") + os.pathsep + str(ROOT / "ops")
        environment["HF_HUB_OFFLINE"] = "1"
        environment["TRANSFORMERS_OFFLINE"] = "1"
        python, environment = studio.python_executable(environment)
        child = subprocess.Popen(
            [python, "-u", str(Path(__file__).resolve()), "--output", str(output), "--worker"],
            cwd=ROOT,
            env=environment,
            stdin=subprocess.DEVNULL,
            close_fds=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        timed_out = False
        try:
            child.wait(timeout=180)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            studio.stop_process(child, timeout=5)
            result_path = output / "native-result.json"
            result = (
                json.loads(result_path.read_text(encoding="utf8"))
                if result_path.exists()
                else {"complete": False}
            )
            result.update(
                child_exited=child.poll() is not None,
                child_exit=child.poll(),
                worker_timeout=timed_out,
                probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                source_sha256=before,
                source_unchanged=before == source_pins(),
            )
            result["complete"] = bool(
                result.get("complete")
                and result["child_exited"]
                and child.poll() == 0
                and not timed_out
                and result["source_unchanged"]
            )
            (output / "report.json").write_text(json.dumps(result, indent=2), encoding="utf8")
            print(
                json.dumps(
                    {
                        key: result.get(key)
                        for key in (
                            "complete",
                            "child_exited",
                            "child_exit",
                            "worker_timeout",
                            "failure_type",
                        )
                    }
                ),
                flush=True,
            )
        return 0 if result["complete"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / ".vance").resolve()):
        raise ValueError("output-must-be-private")
    if args.worker:
        worker(output)
        return 0
    return supervise(output)


if __name__ == "__main__":
    raise SystemExit(main())
