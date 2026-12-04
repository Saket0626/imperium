"""Pinned local Silero VAD + synthetic Pocket clips, no user audio or upload.

The experiment measures timing and reversible output decisions, not emotional
accuracy, speaker identity, comfort, or deployment readiness. Input files are
previously generated synthetic public-voice fixture WAVs. No PCM is saved.
"""

from __future__ import annotations

import argparse
import audioop
from hashlib import sha256
import json
import math
from pathlib import Path
import random
from statistics import median
import struct
import time
import wave

from imperium.pilot.audio import PcmFrame, TurnBinding
from imperium.pilot.local_cadence import LocalAcousticCadence
from imperium.pilot.profiles import validate_communication
from imperium.pilot.voice_activity import SileroActivity


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_RATE = 16000
SOURCE = ROOT / ".vance/pocket-tts-v4.0.1/loopback"
COMMUNICATION = validate_communication({})


def pcm16(path):
    with wave.open(str(path), "rb") as source:
        if source.getnchannels() != 1 or source.getsampwidth() != 2:
            raise ValueError("fixture-mono-pcm16-required")
        data = source.readframes(source.getnframes())
        return audioop.ratecv(data, 2, 1, source.getframerate(), SAMPLE_RATE, None)[0]


def trim(pcm):
    frames = [pcm[i : i + 640] for i in range(0, len(pcm) - 639, 640)]
    voiced = [i for i, frame in enumerate(frames) if audioop.rms(frame, 2) >= 180]
    if not voiced:
        raise ValueError("fixture-no-signal")
    return b"".join(frames[max(0, voiced[0] - 1) : min(len(frames), voiced[-1] + 2)])


def silence(seconds):
    return bytes(round(seconds * SAMPLE_RATE) * 2)


def noise(pcm, level, seed):
    rng = random.Random(seed)
    return b"".join(
        struct.pack("<h", max(-32768, min(32767, v + rng.randint(-level, level))))
        for (v,) in struct.iter_unpack("<h", pcm)
    )


def mix(first, second, scale=0.7):
    a, b = first, audioop.mul(second, 2, scale)
    length = max(len(a), len(b))
    return audioop.add(a.ljust(length, b"\0"), b.ljust(length, b"\0"), 2)


def corpus(source, repeat):
    normal = pcm16(source / f"calendar-{repeat + 1}.wav")
    other = pcm16(source / f"clock-{repeat + 1}.wav")
    phrase = trim(pcm16(source / "warmup.wav"))
    hesitant = silence(0.12) + silence(0.58).join([phrase] * 4) + silence(0.1)
    quick = silence(0.12) + silence(0.04).join([phrase] * 4) + silence(0.1)
    # Two synthetic voices are not proof of speaker identity. Here the
    # known-mixed gate is a supplied fixture condition, not ASR inference.
    overlap = mix(normal, silence(0.2) + other)
    synchronized_mix = mix(phrase, trim(other)[: len(phrase)], scale=0.45)
    ambiguous_overlap = silence(0.12) + silence(0.58).join([synchronized_mix] * 4) + silence(0.1)
    return (
        ("normal", normal, False, True),
        ("quiet-normal", audioop.mul(normal, 2, 0.2), False, True),
        ("quick-speech", quick, False, True),
        ("repeated-pauses", hesitant, True, True),
        ("quiet-repeated-pauses", audioop.mul(hesitant, 2, 0.35), True, True),
        ("noisy-pauses", noise(hesitant, 2200, repeat + 19), False, True),
        ("known-overlap", overlap, False, False),
        ("unflagged-overlap", overlap, False, True),
        ("unflagged-synchronized-overlap", ambiguous_overlap, False, True),
        ("trailing-silence", other + silence(1.1), False, True),
    )


def stats(samples):
    values = sorted(samples)
    return {
        "n": len(values),
        "median_ms": round(median(values), 3) if values else None,
        "p95_ms": round(values[math.ceil(0.95 * len(values)) - 1], 3) if values else None,
    }


def run_case(factory, name, pcm, expected, reliable, repeat):
    binding = TurnBinding("synthetic-cadence", "unverified-input", f"{name}-{repeat}", repeat)
    now = [1000.0]
    adapter = LocalAcousticCadence(
        binding,
        factory,
        opt_in=True,
        current=lambda value: value == binding,
        reliable_source=lambda _: reliable,
        clock=lambda: now[0],
    )
    offer_times = []
    processing = []
    observed = []
    try:
        for start in range(0, len(pcm), 3200):
            part = pcm[start : start + 3200]
            now[0] = 1000 + (start + len(part)) / 32000
            frame = PcmFrame(binding, start // 2, 1000 + start / 32000, part)
            began = time.perf_counter()
            accepted = adapter.offer(frame, source_reliable=reliable)
            offer_times.append((time.perf_counter() - began) * 1000)
            if not accepted:
                break
            deadline = time.perf_counter() + 2
            while adapter.counts["processed"] < adapter.counts["offered"] and time.perf_counter() < deadline:
                time.sleep(0.0005)
            processing.append((time.perf_counter() - began) * 1000)
            adjustment = adapter.delivery(binding, COMMUNICATION)
            if adjustment.extra_silence_ms or adjustment.speed_factor != 1:
                observed.append(
                    {
                        "source_ms": round((now[0] - 1000) * 1000, 1),
                        "extra_silence_ms": adjustment.extra_silence_ms,
                        "speed_factor": adjustment.speed_factor,
                    }
                )
        row = {
            "case": name,
            "repeat": repeat,
            "expected_adaptation": expected,
            "source_gate_allows": reliable,
            "synthetic_mixed_source": "overlap" in name,
            "adapted": bool(observed),
            "first": observed[0] if observed else None,
            "adapted_checks": len(observed),
            "pace_adjusted_checks": sum(item["speed_factor"] != 1.0 for item in observed),
            "offer": stats(offer_times),
            "worker_ready_observation": stats(processing),
            "operational": adapter.snapshot(),
        }
        # No raw audio, feature values, transcript or cue scores in evidence.
        return row
    finally:
        if not adapter.close(timeout=1):
            raise RuntimeError("local-cadence-cleanup-unverified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--activity-model", type=Path, default=ROOT / ".vance/assets/silero-vad-066409f/silero_vad.onnx"
    )
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=3)
    args = parser.parse_args()
    factory = SileroActivity(args.activity_model)
    rows = []
    for repeat in range(args.repeats):
        for name, pcm, expected, reliable in corpus(args.source, repeat):
            row = run_case(factory, name, pcm, expected, reliable, repeat)
            rows.append(row)
            print(
                json.dumps(
                    {
                        "case": name,
                        "repeat": repeat,
                        "adapted": row["adapted"],
                        "expected": expected,
                        "first": row["first"],
                    }
                ),
                flush=True,
            )
    report = {
        "evidence": "Pinned local Silero VAD on synthetic Pocket-generated PCM and artificial pauses/noise/mixes, no human listening or expression inference.",
        "source_sha256": {
            path.name: sha256(path.read_bytes()).hexdigest() for path in args.source.glob("*.wav")
        },
        "rows": rows,
        "summary": {
            "n": len(rows),
            "expected_adaptations": sum(r["expected_adaptation"] for r in rows),
            "correct_adaptations": sum(r["expected_adaptation"] and r["adapted"] for r in rows),
            "worst_case_offer_p95_ms": max(r["offer"]["p95_ms"] or 0 for r in rows),
            "worst_case_worker_ready_p95_ms": max(r["worker_ready_observation"]["p95_ms"] or 0 for r in rows),
            "median_first_expected_cue_source_ms": median(
                r["first"]["source_ms"] for r in rows if r["expected_adaptation"] and r["first"]
            ),
            "pace_adjustment_cases": [(r["case"], r["repeat"]) for r in rows if r["pace_adjusted_checks"]],
            "false_adaptations": [
                (r["case"], r["repeat"]) for r in rows if not r["expected_adaptation"] and r["adapted"]
            ],
            "missed_adaptations": [
                (r["case"], r["repeat"]) for r in rows if r["expected_adaptation"] and not r["adapted"]
            ],
        },
        "spend": 0,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2)
    print(json.dumps(report["summary"], indent=2), flush=True)


if __name__ == "__main__":
    main()
