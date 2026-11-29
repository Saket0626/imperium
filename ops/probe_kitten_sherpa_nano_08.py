"""Exact isolated newer Kitten Sherpa 0.8 CPU complete-phrase benchmark.

Uses only the independently pinned official archive and privately extracted
1.13.2 CP311 wheels. Same literal/PCM/Stop/ASR contract as the 0.2 trial;
two repeated warm short/long runs. No production backend or host upgrade.
"""

from __future__ import annotations

import argparse
import base64
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from queue import Queue
import subprocess
import sys
import threading
import time

import probe_kitten_sherpa_nano as prior
from fetch_kitten_sherpa_nano_08 import ASSETS, MAX_EXPANDED, NAME, TOTAL, verify
from fetch_kitten_sherpa_nano import file_digest


ROOT = Path(__file__).resolve().parents[1]
ORDER = (("short", 1), ("long", 1), ("long", 2), ("short", 2), ("time", 1), ("decimal", 1))


def verify_tree(folder, entries):
    files = {path.relative_to(folder).as_posix(): path for path in folder.rglob("*") if path.is_file()}
    if set(files) != set(entries):
        raise ValueError("exact-tree-file-set")
    for name, path in files.items():
        entry = entries[name]
        if (
            path.is_symlink()
            or not path.resolve().is_relative_to(folder.resolve())
            or path.stat().st_size != entry["size"]
            or file_digest(path) != entry["sha256"]
        ):
            raise ValueError("exact-tree-file-digest")


def verified(folder):
    value = json.loads((folder / "verified.json").read_text(encoding="utf8"))
    if value["new_download_bytes"] != TOTAL or value["wheels"]["combined_expanded_bytes"] > MAX_EXPANDED:
        raise ValueError("asset-cap")
    if set(value["assets"]) != {item.name for item in ASSETS}:
        raise ValueError("exact-asset-set")
    for item in ASSETS:
        if value["assets"][item.name] != {"size": item.size, "sha256": item.digest, "etag": item.etag}:
            raise ValueError("asset-identity")
        verify(folder / item.name, item)
    verify_tree(folder / "bundle", value["model"]["files"])
    verify_tree(folder / "deps", value["wheels"]["files"])
    return value


def worker(folder):
    # Keep the new native package ahead of the previously verified isolated
    # NumPy location. Verify actual import paths; no fall back to old Sherpa.
    new = (folder / "deps").resolve()
    old = (ROOT / ".vance/kokoro-voice-env/Lib/site-packages").resolve()
    bundle = folder / "bundle"
    sys.path.insert(0, str(old))
    sys.path.insert(0, str(new))
    import numpy as np
    import sherpa_onnx

    assert sherpa_onnx.__version__ == "1.13.2" and np.__version__ == "2.4.6"
    assert Path(sherpa_onnx.__file__).resolve().is_relative_to(new) and Path(
        np.__file__
    ).resolve().is_relative_to(old)
    conf = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            kitten=sherpa_onnx.OfflineTtsKittenModelConfig(
                model=str(bundle / "model.int8.onnx"),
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
    assert engine.sample_rate == prior.RATE
    prior.emit(
        {
            "type": "ready",
            "load_ms": (time.perf_counter() - loaded) * 1000,
            "model": NAME,
            "sample_rate": engine.sample_rate,
            "sherpa": sherpa_onnx.__version__,
            "numpy": np.__version__,
            "stock_id": prior.STOCK_ID,
            "threads": 2,
            "isolated_new_package": True,
        }
    )
    for line in sys.stdin:
        case = line.strip()
        if case == "end":
            break
        if case not in prior.LITERALS:
            raise ValueError("unknown-synthetic-case")
        text = prior.LITERALS[case]
        prior.emit({"type": "started", "case": case})
        started = time.perf_counter()
        audio = engine.generate(text=text, sid=prior.STOCK_ID, speed=1.0)
        available = (time.perf_counter() - started) * 1000
        samples = np.asarray(audio.samples, dtype=np.float32)
        assert (
            samples.ndim == 1
            and 0 < len(samples) <= prior.MAX_SAMPLES
            and audio.sample_rate == prior.RATE
            and np.isfinite(samples).all()
            and float(np.max(np.abs(samples))) <= 1.0
        )
        pcm = np.rint(samples * 32767).astype("<i2").tobytes()
        peak = int(np.max(np.abs(np.frombuffer(pcm, dtype="<i2").astype(np.int32))))
        assert peak >= 300
        prior.emit(
            {
                "type": "complete",
                "case": case,
                "text": text,
                "sample_rate": prior.RATE,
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


class Worker08(prior.OwnedWorker):
    def __init__(self, folder, env):
        self.child = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--worker", str(folder)],
            cwd=ROOT,
            env=env,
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
        self.reader = threading.Thread(target=self.read, name="kitten08-synthetic-reply-reader", daemon=True)
        self.reader.start()
        self.retired = False
        self.closed = None


def pins():
    files = (
        Path(__file__),
        ROOT / "ops/probe_kitten_sherpa_nano.py",
        ROOT / "ops/fetch_kitten_sherpa_nano_08.py",
        ROOT / "ops/fetch_kitten_sherpa_nano.py",
    )
    return {path.name: file_digest(path) for path in files}


def run(folder, output):
    from imperium.pilot.model_runtime import WindowsLifetime
    from imperium.pilot.studio_warm_model import warm_host_active
    from imperium.pilot.supervision import RuntimeLock
    import run_shared_voice_studio as studio

    manifest = verified(folder)
    source = pins()
    report = {
        "complete": False,
        "source_sha256": source,
        "verified_manifest_sha256": file_digest(folder / "verified.json"),
        "assets": manifest["assets"],
        "spend": 0,
        "provider_calls": 0,
        "model_inference": False,
        "raw_pcm_stored": False,
        "physical_listener": False,
        "streaming_claim": False,
        "rows": [],
        "workers": [],
        "gate": "All exact Vosk word screens; both warm repeats of short and long >1x producer ratio and complete phrase <=1500ms short / <=3000ms long; actual pre-complete owned Stop, fresh recovery; no automatic promotion.",
    }
    retained = []
    first = None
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
                first = Worker08(folder, env)
                report["ready"] = first.take("ready")
                _, warm = first.synthesize("warmup")
                warm.clear()
                for case, round_ in ORDER:
                    row, pcm = first.synthesize(case)
                    row["round"] = round_
                    report["rows"].append(row)
                    retained.append((case, pcm))
                    print(json.dumps(row), flush=True)
                    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
                first.send("cancel")
                first.take("started", case="cancel", timeout=5)
                report["stop"] = first.close(force=True)
                report["stop"]["cancel_requested_before_complete_consumed"] = True
                report["workers"].append(report["stop"])
                first = None
                recovery = Worker08(folder, env)
                report["recovery_ready"] = recovery.take("ready")
                row, pcm = recovery.synthesize("short")
                report["recovery"] = row
                retained.append(("short", pcm))
                report["workers"].append(recovery.close())
                recovery = None
            finally:
                for owned in (first, recovery):
                    if owned is not None:
                        report["workers"].append(owned.close(force=True))
                life.close()
        report["local_word_screen"] = prior.grade(retained)
        report["source_unchanged"] = source == pins() and manifest == verified(folder)
        report["complete"] = bool(
            len(report["rows"]) == len(ORDER)
            and report["source_unchanged"]
            and all(w["child_exited"] and w["reader_closed"] for w in report["workers"])
        )
        report["strict_word_gate"] = all(row["exact_semantic_screen"] for row in report["local_word_screen"])
        report["latency_gate"] = all(
            row["audio_to_generate_wall_ratio"] > 1
            and row["first_available_complete_pcm_ms"] <= (1500 if row["case"] == "short" else 3000)
            for row in report["rows"]
            if row["case"] in {"short", "long"}
        )
        report["stop_gate"] = bool(report["stop"]["forced"] and not report["stop"]["late_complete_discarded"])
        report["eligible_for_further_lab_review"] = bool(
            report["complete"]
            and report["strict_word_gate"]
            and report["latency_gate"]
            and report["stop_gate"]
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
    private = (ROOT / ".vance").resolve()
    if args.worker:
        folder = args.worker.resolve()
        if not folder.is_relative_to(private):
            raise ValueError("private-path-required")
        verified(folder)
        worker(folder)
    elif args.assets and args.output:
        folder = args.assets.resolve()
        output = args.output.resolve()
        if not folder.is_relative_to(private) or not output.is_relative_to(private):
            raise ValueError("private-path-required")
        output.mkdir()
        run(folder, output)
    else:
        parser.error("--assets and --output required")
