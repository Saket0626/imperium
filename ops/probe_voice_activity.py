"""Synthetic-only local speech timing comparison; no live microphone or providers."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import statistics
import inspect
import time

from imperium.pilot.voice_activity import SileroActivity, MODEL_COMMIT, MODEL_SHA256
from probe_voice_interruptions import load_cases, run


def stats(values):
    return {
        "n": len(values),
        "median_ms": statistics.median(values),
        "p95_ms": sorted(values)[math.ceil(0.95 * len(values)) - 1],
    }


def benchmark(model, manifest):
    cases = load_cases(manifest)[:7]
    before = time.perf_counter()
    provider = SileroActivity(model)
    load_ms = (time.perf_counter() - before) * 1000
    rows, times = [], []
    for row, pcm in cases:
        stream = provider.stream()
        probabilities = []
        for offset in range(0, len(pcm) - 1023, 1024):
            before = time.perf_counter()
            probabilities.append(stream.probability(pcm[offset : offset + 1024]))
            times.append((time.perf_counter() - before) * 1000)
        stream.close()
        settings = []
        for threshold in (0.5, 0.8):
            for sustain in (96, 160):
                consecutive, detected = 0, None
                for i, probability in enumerate(probabilities):
                    consecutive = consecutive + 32 if probability >= threshold else 0
                    if consecutive >= sustain:
                        detected = (i + 1) * 32
                        break
                settings.append(
                    {
                        "threshold": threshold,
                        "sustain_ms": sustain,
                        "source_detection_ms": detected,
                        "matches_interruption_intent": (detected is not None) == row["expected_interrupt"],
                    }
                )
        rows.append(
            {
                "case": row["case"],
                "sha256": hashlib.sha256(pcm).hexdigest(),
                "expected_interrupt": row["expected_interrupt"],
                "settings": settings,
                "unused_tail_samples": len(pcm) // 2 % 512,
            }
        )
    first, second = provider.stream(), provider.stream()
    a, b = first.probability(bytes(1024)), second.probability(bytes(1024))
    assert a == b and 0 <= a <= 1
    rejected = False
    try:
        first.probability(bytes(2))
    except ValueError:
        rejected = True
    assert rejected
    first.close()
    second.close()
    assert not first.state.any() and not first.context.any()
    return provider, {
        "evidence": "real pinned local ONNX CPU, same hashed synthetic PCM; speech activity is not interruption intent",
        "model_commit": MODEL_COMMIT,
        "model_sha256": MODEL_SHA256,
        "component_sha256": hashlib.sha256(Path(inspect.getfile(SileroActivity)).read_bytes()).hexdigest(),
        "model_load_ms_n1": load_ms,
        "first_inference_ms_n1": times[0],
        "warm_window_inference": stats(times[1:]),
        "local_vad_inferences": len(times),
        "contract_inferences": 2,
        "contract_checks": {
            "independent_fresh_state": True,
            "short_window_rejected_without_padding": True,
            "closed_recurrent_state_zeroed": True,
        },
        "cases": rows,
        "automatic_voice_accepted": False,
        "language_model_calls": 0,
        "provider_calls": 0,
        "spend": "$0",
        "human_listening": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activity-model", required=True, type=Path)
    parser.add_argument("--synthetic-waveforms", required=True, type=Path)
    parser.add_argument(
        "--asr-model", type=Path, help="Also run real loopback ASR + shadow activity on PCM and phone cases"
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new evidence output path")
    provider, report = benchmark(args.activity_model, args.synthetic_waveforms)
    if args.asr_model:
        report["loopback_pcm"] = run(
            args.asr_model, args.synthetic_waveforms, activity_factory=provider.stream
        )
        report["loopback_phone"] = run(
            args.asr_model, args.synthetic_waveforms, phone_only=True, activity_factory=provider.stream
        )
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2)
    print(
        "Saved local speech timing comparison, including speech-versus-intent failures; no voice acceptance."
    )
