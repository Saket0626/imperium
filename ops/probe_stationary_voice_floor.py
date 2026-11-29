"""Matched source-clock acoustic endpoint replay on existing synthetic WAVs.

Current Vosk and server endpoint policy, reconstructed 128-sample/48 kHz
RMS callback clock, no browser scheduling/physical microphone claims.
No model reasoning, provider, stored owner audio or extra waveform output.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import statistics

import numpy as np

from imperium.pilot.voice_endpoint import EndpointPolicy
from imperium.pilot.voice_noise_floor import BASE, INITIAL, StationaryFloor
from probe_asr_endpoint_quality import CASES, VOICES, read_synthetic, trace


ROOT = Path(__file__).resolve().parents[1]
RATE = 16000
WORKLET_RATE = 48000
BLOCK = 128
LEAD = RATE // 2
TAIL = RATE * 4
SELECTED = (
    "ordinary-finished",
    "sentence-ending-please",
    "short-if-gap",
    "long-if-gap",
    "existing-hesitation",
    "existing-correction",
    "complete-sounding-gap",  # known baseline limitation, retained as adversarial control
)
VARIANTS = ("clean", "quiet", "stationary", "quiet-stationary", "no-lead-stationary", "varying")


def source_pins():
    paths = (
        "ops/probe_stationary_voice_floor.py",
        "ops/probe_asr_endpoint_quality.py",
        "prototype/imperium/pilot/voice_noise_floor.py",
        "prototype/imperium/pilot/voice_endpoint.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/voice_lab/capture.js",
        "prototype/imperium/pilot/voice_lab/voice.js",
    )
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


def corpus(path):
    plan = json.loads((path / "render-plan.json").read_text(encoding="utf-8"))
    result = {}
    for job in plan["jobs"]:
        key = (job["voice"], job["parts"][0]["text"])
        wav = path / "corpus" / job["file"]
        result[key] = np.frombuffer(read_synthetic(wav), dtype="<i2").astype(np.int32)
    return result


def signal(parts, case, voice, variant):
    lead = 0 if variant == "no-lead-stationary" else LEAD
    left = parts[voice, case.before]
    right = parts[voice, case.after] if case.after else np.zeros(0, dtype=np.int32)
    gap = RATE * case.gap_ms // 1000
    end = lead + len(left) + gap + len(right)
    right_start = lead + len(left) + gap if len(right) else None
    pcm = np.concatenate(
        (
            np.zeros(lead, dtype=np.int32),
            left,
            np.zeros(gap, dtype=np.int32),
            right,
            np.zeros(TAIL, dtype=np.int32),
        )
    )
    if variant in ("quiet", "quiet-stationary"):
        pcm = np.rint(pcm * 0.25).astype(np.int32)
    if "stationary" in variant or variant == "varying":
        rng = np.random.default_rng(230)
        noise = rng.integers(-200, 201, pcm.size, dtype=np.int32)
        if variant == "varying":
            noise = np.rint(
                noise * (0.35 + 1.4 * np.sin(np.arange(pcm.size) / RATE * 2 * math.pi) ** 2)
            ).astype(np.int32)
        pcm = pcm + noise
    pcm = np.clip(pcm, -32768, 32767).astype("<i2")
    return pcm, right_start, end


def rms_blocks(pcm):
    # Browser worklet reads 128 native samples then area-downsamples to 16k.
    # Repeating each known 16k sample 3x gives exact aligned 48k source
    # energy blocks and a deterministic reconstruction, not real AEC/device.
    samples = np.repeat(pcm.astype(np.float64) / 32768, 3)
    size = samples.size // BLOCK * BLOCK
    values = np.sqrt(np.mean(samples[:size].reshape(-1, BLOCK) ** 2, axis=1))
    return values.tolist()


def replay(observations, rms, speech_end, right_start, *, candidate=False, explicit=False):
    policy = EndpointPolicy()
    floor = StationaryFloor()
    observation = iter(observations)
    next_asr = next(observation, None)
    prior = ""
    recognized = had_speech = False
    silence = voiced = resume = 0.0
    checks = 0
    next_check = 0.0
    ms = BLOCK * 1000 / WORKLET_RATE
    start = None
    for index, value in enumerate(rms):
        now = (index + 1) * ms
        cursor = min(int(now * 16), int((index + 1) * BLOCK / 3))
        while next_asr is not None and next_asr[0] <= cursor:
            position, combined = next_asr
            policy.observe(combined, position)
            if combined and combined != prior:
                if not had_speech:
                    silence = 0.0
                recognized = had_speech = True
            prior = combined
            next_asr = next(observation, None)
        active = (
            floor.observe(value, ms, recognized=recognized, had_speech=had_speech)
            if candidate
            else value > (BASE if recognized else INITIAL)
        )
        # Current voice.js endpointActivity and RMS/silence accumulation.
        # For the source-clock replay endpoint decisions are synchronous;
        # real WS request/decode scheduling is outside this experiment.
        if had_speech and silence >= 250:
            if not active:
                resume = 0.0
            else:
                resume += ms
                if resume < 24:
                    continue
                resume = 0.0
        if active:
            voiced += ms
            silence = 0.0
        else:
            silence += ms
            if silence > 80:
                voiced = 0.0
        if voiced >= 240:
            had_speech = True
        if had_speech and silence > 1100 and now >= next_check and policy.cursor:
            checks += 1
            next_check = now + 200
            decision = policy.check(f"{checks:024x}", policy.cursor, math.floor(silence), 1100, explicit, 0)
            if decision and decision["finish"]:
                start = cursor
                break
    return {
        "finish_sample": start,
        "delay_ms": None if start is None else (start - speech_end) / 16,
        "cutoff": start is not None and start < speech_end,
        "before_continuation": bool(start is not None and right_start is not None and start < right_start),
        "checks": checks,
        "threshold": floor.threshold if candidate else BASE,
        "learned": candidate and floor.threshold > BASE,
    }


def grade(rows):
    summary = {}
    for variant in VARIANTS:
        subset = [r for r in rows if r["variant"] == variant]
        arms = {}
        for arm in ("baseline", "candidate"):
            delays = [
                r[arm]["delay_ms"] for r in subset if r[arm]["delay_ms"] is not None and not r[arm]["cutoff"]
            ]
            arms[arm] = {
                "finished": sum(r[arm]["finish_sample"] is not None for r in subset),
                "cutoffs": sum(r[arm]["cutoff"] for r in subset),
                "median_noncut_ms": statistics.median(delays) if delays else None,
                "learned": sum(r[arm]["learned"] for r in subset),
                "full_transcript_exact": sum(r[arm].get("stopped_text") == r["full_text"] for r in subset),
            }
        summary[variant] = {"n": len(subset), **arms}
    new_cuts = [
        (r["case"], r["voice"], r["variant"])
        for r in rows
        if r["candidate"]["cutoff"] and not r["baseline"]["cutoff"]
    ]
    lost = [
        (r["case"], r["voice"], r["variant"])
        for r in rows
        if r["candidate"]["finish_sample"] is not None
        and r["candidate"].get("stopped_text") != r["full_text"]
        and r["baseline"].get("stopped_text", r["full_text"]) == r["full_text"]
    ]
    changed_controls = [
        (r["case"], r["voice"], r["variant"])
        for r in rows
        if r["variant"] in ("clean", "quiet")
        and r["candidate"]["finish_sample"] != r["baseline"]["finish_sample"]
    ]
    recovered = [
        r
        for r in rows
        if r["variant"] in ("stationary", "quiet-stationary")
        and r["baseline"]["finish_sample"] is None
        and r["candidate"]["finish_sample"] is not None
        and not r["candidate"]["cutoff"]
        and r["candidate"].get("stopped_text") == r["full_text"]
    ]
    # Predeclared strict gate: no new source cutoff, full Vosk transcript
    # unchanged, no clean/quiet changes; >=half impaired stationary cases.
    target = [
        r
        for r in rows
        if r["variant"] in ("stationary", "quiet-stationary") and r["baseline"]["finish_sample"] is None
    ]
    return {
        "variants": summary,
        "new_cutoffs": new_cuts,
        "new_lost_transcripts": lost,
        "changed_clean_quiet_controls": changed_controls,
        "recovered_stationary": len(recovered),
        "impaired_stationary": len(target),
        "candidate_pass": bool(
            target
            and len(recovered) >= math.ceil(len(target) / 2)
            and not new_cuts
            and not lost
            and not changed_controls
        ),
    }


def run(args):
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    pins = source_pins()
    rows = []
    report = {
        "complete": False,
        "source_sha256": pins,
        "rows": rows,
        "physical_listener": False,
        "browser": False,
        "reasoning_model": False,
        "spend": 0,
    }
    try:
        parts = corpus(args.corpus)
        model = Model(str(args.vosk))
        for case in (c for c in CASES if c.name in SELECTED):
            for voice in VOICES:
                for variant in VARIANTS:
                    pcm, right_start, speech_end = signal(parts, case, voice, variant)
                    observations, full, _ = trace(model, pcm.tobytes())
                    values = rms_blocks(pcm)
                    row = {
                        "case": case.name,
                        "voice": voice,
                        "variant": variant,
                        "pcm_sha256": sha256(pcm.tobytes()).hexdigest(),
                        "full_text": full,
                        "speech_end_sample": speech_end,
                        "right_start_sample": right_start,
                    }
                    for arm in ("baseline", "candidate"):
                        result = replay(
                            observations, values, speech_end, right_start, candidate=arm == "candidate"
                        )
                        cursor = result["finish_sample"]
                        if cursor is not None:
                            _, stopped, _ = trace(model, pcm[:cursor].tobytes())
                            result["stopped_text"] = stopped
                        row[arm] = result
                    rows.append(row)
                    print(
                        case.name,
                        voice.split()[1],
                        variant,
                        row["baseline"]["delay_ms"],
                        row["candidate"]["delay_ms"],
                        flush=True,
                    )
                    (output / "partial.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["summary"] = grade(rows)
        report["complete"] = len(rows) == len(SELECTED) * len(VOICES) * len(VARIANTS)
    finally:
        report["source_unchanged"] = source_pins() == pins
        report["complete"] = report["complete"] and report["source_unchanged"]
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    assert report["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=Path(".vance/asr-endpoint-matched-20261126"))
    parser.add_argument("--vosk", type=Path, default=Path(".vance/assets/vosk-model-small-en-us-0.15"))
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args())
