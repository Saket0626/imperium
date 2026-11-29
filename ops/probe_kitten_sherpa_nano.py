"""Isolated exact stock Kitten 0.2 complete-phrase timing, not PCM streaming.

Reuse verified local sherpa CPU runtime and public assets. Synthetic strings
only. No account, model reasoning, network, runtime/default change or human
listener. Whole-phrase bytes stay transient for a local Vosk word screen.
"""

from __future__ import annotations

import argparse
import base64
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import threading
import time

from fetch_kitten_sherpa_nano import DIGEST, NAME, SIZE, file_digest


ROOT = Path(__file__).resolve().parents[1]
RATE = 24000
MAX_SAMPLES = 480000
PREFIX = "VANCE_KITTEN\t"
STOCK_ID = 0  # official expr-voice-2-m, not a Pocket voice identity
LITERALS = {
    "warmup": "Ready.",
    "short": "The copper telescope mount is sturdy.",
    "long": "The copper telescope mount is sturdy, with a smooth fine adjustment that lets you keep a distant star centered while the sky slowly changes.",
    "time": "The observation starts at 2:30 p.m. Central time.",
    "decimal": "The reading is 3.14.",
    "cancel": "The copper telescope mount is sturdy, with a smooth fine adjustment that lets you keep a distant star centered while the sky slowly changes.",
}
EXPECTED = {
    "short": (LITERALS["short"],),
    "long": (LITERALS["long"],),
    "time": (
        "the observation starts at two thirty p m central time",
        "the observation starts at two thirty pm central time",
    ),
    "decimal": ("the reading is three point one four", "the reading is three point fourteen"),
}


def verify_bundle(folder):
    root = folder.resolve()
    archive = root / f"{NAME}.tar.bz2"
    manifest = json.loads((root / "verified.json").read_text(encoding="utf8"))
    if (
        archive.stat().st_size != SIZE
        or file_digest(archive) != DIGEST
        or manifest["archive"]["sha256"] != DIGEST
    ):
        raise ValueError("archive-unverified")
    bundle = root / "bundle"
    files = {path.relative_to(bundle).as_posix(): path for path in bundle.rglob("*") if path.is_file()}
    if set(files) != set(manifest["files"]):
        raise ValueError("bundle-file-set")
    for relative, path in files.items():
        entry = manifest["files"][relative]
        if (
            path.is_symlink()
            or not path.resolve().is_relative_to(bundle.resolve())
            or path.stat().st_size != entry["size"]
            or file_digest(path) != entry["sha256"]
        ):
            raise ValueError("bundle-file-changed")
    return bundle, manifest


def native_pins():
    deps = ROOT / ".vance/kokoro-voice-env/Lib/site-packages"
    names = (
        "sherpa_onnx/__init__.py",
        "sherpa_onnx/lib/_sherpa_onnx.cp311-win_amd64.pyd",
        "sherpa_onnx/lib/onnxruntime.dll",
        "sherpa_onnx/lib/sherpa-onnx-c-api.dll",
        "sherpa_onnx/lib/sherpa-onnx-cxx-api.dll",
        "sherpa_onnx-1.12.40.dist-info/METADATA",
        "sherpa_onnx_core-1.12.40.dist-info/METADATA",
    )
    return {name: file_digest(deps / name) for name in names}


def emit(value):
    print(PREFIX + json.dumps(value, separators=(",", ":")), flush=True)


def worker(bundle):
    # Exact already-installed dependency path, no dynamic package or model
    # discovery or remote URLs. The parent verified every archive file.
    deps = (ROOT / ".vance/kokoro-voice-env/Lib/site-packages").resolve()
    sys.path.insert(0, str(deps))
    import numpy as np
    import sherpa_onnx

    assert sherpa_onnx.__version__ == "1.12.40" and np.__version__ == "2.4.6"
    assert Path(sherpa_onnx.__file__).resolve().is_relative_to(deps) and Path(
        np.__file__
    ).resolve().is_relative_to(deps)
    conf = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            kitten=sherpa_onnx.OfflineTtsKittenModelConfig(
                model=str(bundle / "model.fp16.onnx"),
                voices=str(bundle / "voices.bin"),
                tokens=str(bundle / "tokens.txt"),
                data_dir=str(bundle / "espeak-ng-data"),
            ),
            num_threads=2,
            provider="cpu",
        ),
        max_num_sentences=1,
    )
    assert conf.validate()
    loaded = time.perf_counter()
    engine = sherpa_onnx.OfflineTts(conf)
    assert engine.sample_rate == RATE
    emit(
        {
            "type": "ready",
            "load_ms": (time.perf_counter() - loaded) * 1000,
            "model": "kitten-nano-en-v0_2-fp16",
            "sample_rate": engine.sample_rate,
            "sherpa": sherpa_onnx.__version__,
            "numpy": np.__version__,
            "stock_id": STOCK_ID,
            "threads": 2,
        }
    )
    for line in sys.stdin:
        case = line.strip()
        if case == "end":
            break
        if case not in LITERALS:
            raise ValueError("unknown synthetic case")
        text = LITERALS[case]
        emit({"type": "started", "case": case})
        started = time.perf_counter()
        audio = engine.generate(text=text, sid=STOCK_ID, speed=1.0)
        available = (time.perf_counter() - started) * 1000
        samples = np.asarray(audio.samples, dtype=np.float32)
        assert samples.ndim == 1 and 0 < len(samples) <= MAX_SAMPLES
        assert audio.sample_rate == RATE and np.isfinite(samples).all()
        assert float(np.max(np.abs(samples))) <= 1.0
        pcm = np.rint(samples * 32767).astype("<i2").tobytes()
        peak = int(np.max(np.abs(np.frombuffer(pcm, dtype="<i2").astype(np.int32))))
        assert peak >= 300
        emit(
            {
                "type": "complete",
                "case": case,
                "text": text,
                "sample_rate": RATE,
                "samples": len(samples),
                "peak": peak,
                "pcm_sha256": sha256(pcm).hexdigest(),
                "first_available_complete_pcm_ms": available,
                "render_and_pack_ms": (time.perf_counter() - started) * 1000,
                "audio_ms": len(samples) / 24,
                "audio_to_generate_wall_ratio": len(samples) / 24 / max(available, 0.001),
                "pcm_b64": base64.b64encode(pcm).decode("ascii"),
            }
        )


class OwnedWorker:
    def __init__(self, bundle, environment):
        self.child = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--worker", str(bundle)],
            cwd=ROOT,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf8",
            bufsize=1,
            close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.queue = Queue(maxsize=8)
        self.reader = threading.Thread(target=self.read, name="kitten-synthetic-reply-reader", daemon=True)
        self.reader.start()
        self.retired = False
        self.closed = None

    def read(self):
        assert self.child.stdout is not None
        try:
            for line in self.child.stdout:
                if len(line) > 1_350_000:
                    self.queue.put({"type": "oversize"}, timeout=1)
                    return
                if line.startswith(PREFIX):
                    self.queue.put(json.loads(line[len(PREFIX) :]), timeout=1)
        except Exception:
            self.queue.put({"type": "protocol-error"}, timeout=1)

    def take(self, kind, *, case=None, timeout=45):
        if self.retired:
            raise ValueError("worker-retired")
        try:
            item = self.queue.get(timeout=timeout)
        except Empty:
            raise TimeoutError("kitten-worker-response") from None
        assert item["type"] == kind and (case is None or item["case"] == case)
        return item

    def send(self, case):
        assert not self.retired and self.child.poll() is None and self.child.stdin is not None
        self.child.stdin.write(case + "\n")
        self.child.stdin.flush()

    def synthesize(self, case):
        sent = time.perf_counter()
        self.send(case)
        self.take("started", case=case, timeout=5)
        row = self.take("complete", case=case, timeout=35)
        row["pipe_to_complete_ms"] = (time.perf_counter() - sent) * 1000
        pcm = bytearray(base64.b64decode(row.pop("pcm_b64"), validate=True))
        assert len(pcm) == row["samples"] * 2 and sha256(pcm).hexdigest() == row["pcm_sha256"]
        assert row["text"] == LITERALS[case] and row["sample_rate"] == RATE
        return row, pcm

    def close(self, *, force=False):
        if self.closed is not None:
            return self.closed
        self.retired = True
        start = time.perf_counter()
        if self.child.stdin is not None and not self.child.stdin.closed:
            if not force and self.child.poll() is None:
                self.child.stdin.write("end\n")
                self.child.stdin.flush()
            self.child.stdin.close()
        forced = force and self.child.poll() is None
        if forced:
            self.child.terminate()
        try:
            self.child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            forced = True
            self.child.kill()
            self.child.wait(timeout=5)
        self.reader.join(3)
        assert not self.reader.is_alive() and self.child.poll() is not None
        # Late completed PCM is discarded, never published after retirement.
        late_complete = False
        while not self.queue.empty():
            late_complete |= self.queue.get_nowait().get("type") == "complete"
        if self.child.stdout is not None:
            self.child.stdout.close()
        self.closed = {
            "child_exited": True,
            "reader_closed": True,
            "returncode": self.child.returncode,
            "forced": forced,
            "close_ms": (time.perf_counter() - start) * 1000,
            "late_complete_discarded": late_complete,
        }
        return self.closed


def grade(retained):
    import audioop
    from grade_pocket_stock_voices import edit_distance, words
    from vosk import KaldiRecognizer, Model, SetLogLevel
    import run_shared_voice_studio as studio

    assert studio.VOSK.is_dir(), "existing local Vosk required"
    SetLogLevel(-1)
    model = Model(str(studio.VOSK))
    rows = []
    for case, pcm in retained:
        resampled = audioop.ratecv(pcm, 2, 1, RATE, 16000, None)[0]
        decoder = KaldiRecognizer(model, 16000)
        parts = []
        for offset in range(0, len(resampled), 3200):
            if decoder.AcceptWaveform(resampled[offset : offset + 3200]):
                parts.append(json.loads(decoder.Result())["text"])
        parts.append(json.loads(decoder.FinalResult())["text"])
        observed = " ".join(part for part in parts if part)
        options = [words(value) for value in EXPECTED[case]]
        errors = min(edit_distance(expected, words(observed)) for expected in options)
        rows.append(
            {
                "case": case,
                "synthetic_transcript": observed[:250],
                "min_words_errors": errors,
                "exact_semantic_screen": errors == 0,
            }
        )
        pcm.clear()
    return rows


def run(folder, output):
    from imperium.pilot.model_runtime import WindowsLifetime
    from imperium.pilot.studio_warm_model import warm_host_active
    from imperium.pilot.supervision import RuntimeLock
    import run_shared_voice_studio as studio

    bundle, manifest = verify_bundle(folder)
    report = {
        "complete": False,
        "source_sha256": file_digest(Path(__file__)),
        "native_package_sha256": native_pins(),
        "archive_sha256": DIGEST,
        "asset_manifest": manifest["files"],
        "physical_listener": False,
        "raw_pcm_stored": False,
        "spend": 0,
        "provider_calls": 0,
        "model_inference": False,
        "streaming_claim": False,
        "rows": [],
        "workers": [],
    }
    retained = []
    first_worker = None
    recovery = None
    try:
        with ExitStack() as guards:
            lock = RuntimeLock(studio.STUDIO / "studio.lock")
            if not lock.claim():
                raise RuntimeError("another-owned-studio-is-running")
            guards.callback(lock.close)
            if warm_host_active(studio.STUDIO / "warm-model"):
                raise RuntimeError("warm-model-running")
            life = WindowsLifetime()
            env = studio.isolated_environment()
            env["PYTHONPATH"] = str(ROOT / "prototype")
            try:
                first_worker = OwnedWorker(bundle, env)
                report["ready"] = first_worker.take("ready")
                _, warmup = first_worker.synthesize("warmup")
                warmup.clear()
                for case in ("short", "long", "time", "decimal"):
                    row, pcm = first_worker.synthesize(case)
                    report["rows"].append(row)
                    retained.append((case, pcm))
                    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
                    print(json.dumps(row), flush=True)
                first_worker.send("cancel")
                first_worker.take("started", case="cancel", timeout=5)
                report["stop"] = first_worker.close(force=True)
                report["stop"]["cancel_requested_before_complete_consumed"] = True
                report["workers"].append(report["stop"])
                first_worker = None
                recovery = OwnedWorker(bundle, env)
                report["recovery_ready"] = recovery.take("ready")
                row, pcm = recovery.synthesize("short")
                report["recovery"] = row
                retained.append(("short", pcm))
                report["workers"].append(recovery.close())
                recovery = None
            finally:
                for owned in (first_worker, recovery):
                    if owned is not None:
                        report["workers"].append(owned.close(force=True))
                # Only disarm the job after all exact children have reaped.
                life.close()
        # All native speech child processes have been reaped before local ASR.
        report["local_word_screen"] = grade(retained)
        report["source_unchanged"] = (
            report["source_sha256"] == file_digest(Path(__file__))
            and report["native_package_sha256"] == native_pins()
        )
        report["complete"] = bool(
            len(report["rows"]) == 4
            and report["source_unchanged"]
            and all(w["child_exited"] and w["reader_closed"] for w in report["workers"])
        )
        report["all_exact_word_screens"] = all(
            row["exact_semantic_screen"] for row in report["local_word_screen"]
        )
    except BaseException as error:
        report["failure_type"] = type(error).__name__
        raise
    finally:
        for _, pcm in retained:
            pcm.clear()
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.worker:
        bundle = args.worker.resolve()
        if not bundle.is_relative_to((ROOT / ".vance").resolve()) or bundle.name != "bundle":
            raise ValueError("private-verified-bundle-required")
        verified, _ = verify_bundle(bundle.parent)
        if verified.resolve() != bundle:
            raise ValueError("bundle-identity")
        worker(bundle)
    elif args.assets and args.output:
        output = args.output.resolve()
        assets = args.assets.resolve()
        private = (ROOT / ".vance").resolve()
        if not output.is_relative_to(private) or not assets.is_relative_to(private):
            raise ValueError("private-path-required")
        output.mkdir()
        run(assets, output)
    else:
        parser.error("--assets and --output required")
