"""Compare causal, full-vocabulary Vosk prefixes with the streaming control path."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import struct
from threading import Barrier
from time import perf_counter, sleep

from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.voice_interruption import InterruptionGate, words
from probe_early_voice_controls import PAUSE_WORDS, corpus, decode_stream
from probe_voice_interruptions import stats
from vosk import KaldiRecognizer, Model, SetLogLevel


CHECKPOINTS_MS = (300, 450, 600, 750)
MODES = ("streaming", "fresh-prefix", "warm-prefix")
PACED_MODES = ("streaming", "warm-prefix")
PACED_LIMIT_MS = 1500


class ReplayClock:
    """Release both preinitialized workers onto the same simulated input clock."""

    def __init__(self):
        self.started = 0.0
        self.ready = Barrier(2, action=self.start, timeout=10)

    def start(self):
        self.started = perf_counter()

    def elapsed_ms(self):
        return (perf_counter() - self.started) * 1000

    def until(self, source_ms):
        remaining = source_ms - self.elapsed_ms()
        if remaining > 0:
            sleep(remaining / 1000)


def first_energy_ms(audio):
    for offset in range(0, len(audio), 640):
        data = audio[offset : offset + 640]
        energy = sum(sample**2 for (sample,) in struct.iter_unpack("<h", data))
        if energy >= len(data) // 2 * 300**2:
            return offset / 32
    return None


def warm_decoder(model):
    decoder = KaldiRecognizer(model, 16000)
    decoder.AcceptWaveform(bytes(3200))
    decoder.FinalResult()
    decoder.Reset()
    return decoder


def finalize_prefix(decoder, pcm):
    final = decoder.AcceptWaveform(pcm)
    raw = decoder.Result() if final else decoder.FinalResult()
    return json.loads(raw).get("text", ""), final


def prefix_observations(model, audio, warm, before_decode):
    for checkpoint in CHECKPOINTS_MS:
        size = checkpoint * 32
        if size > len(audio):
            break
        if before_decode is not None:
            before_decode(checkpoint)
        start = perf_counter()
        decoder = warm if warm is not None else KaldiRecognizer(model, 16000)
        text, final = finalize_prefix(decoder, audio[:size])
        if warm is not None:
            warm.Reset()
        yield text, final, checkpoint, (perf_counter() - start) * 1000


def decision(model, audio, reply, mode, clock=None):
    setup_started = perf_counter()
    before_decode = clock.until if clock else None
    if mode == "streaming":
        observations = decode_stream(OfflineRecognizer(model), audio, 3200, "production", before_decode)
    else:
        decoder = warm_decoder(model) if mode == "warm-prefix" else None
        observations = prefix_observations(model, audio, decoder, before_decode)
    setup_ms = (perf_counter() - setup_started) * 1000
    if clock:
        clock.ready.wait()
    gate = InterruptionGate()
    steps = []
    available = 0.0
    candidate = None
    for text, final, source_ms, compute_ms in observations:
        # One worker cannot start a checkpoint until its prefix has arrived and
        # any previous check is done. This timeline uses measured compute costs.
        available = clock.elapsed_ms() if clock else max(source_ms, available) + compute_ms
        tokens = words(text)
        steps.append({"source_ms": source_ms, "decode_ms": compute_ms, "worker_ready_ms": available})
        if mode == "streaming" or tokens and tokens[0] in PAUSE_WORDS:
            if gate.offer(text, final=final, reply=reply):
                candidate = {"word": tokens[0], "source_ms": source_ms, "worker_ready_ms": available}
                break
    return candidate, steps, setup_ms


def summarize(rows):
    positives = [row for row in rows if row["expected_control"]]
    correct = [row for row in positives if row["observed_control"] == row["expected_control"]]
    false = [row["case"] for row in rows if not row["expected_control"] and row["observed_control"]]
    elapsed = [row["worker_ready_from_onset_ms"] for row in correct if row["onset_ms"] is not None]
    return {
        "expected": len(positives),
        "correct": len(correct),
        "false_controls": false,
        "negative_cases": len(rows) - len(positives),
        "ready_by_300ms_from_onset": sum(0 <= value <= 300 for value in elapsed),
        "source_from_onset_ms": stats(
            [
                row["candidate"]["source_ms"] - row["onset_ms"]
                for row in correct
                if row["onset_ms"] is not None
            ]
        )
        if elapsed
        else None,
        "worker_ready_from_onset_ms": stats(elapsed) if elapsed else None,
    }


def compare_case(model, name, audio, expected, reply, wire_hash, onset, modes, *, paced=False):
    if paced:
        clock = ReplayClock()
        with ThreadPoolExecutor(max_workers=2) as workers:
            jobs = [workers.submit(decision, model, audio, reply, mode, clock) for mode in modes]
            outcomes = [job.result(timeout=15) for job in jobs]
    else:
        outcomes = [decision(model, audio, reply, mode) for mode in modes]
    for mode, (candidate, steps, setup) in zip(modes, outcomes, strict=True):
        observed = candidate["word"] if candidate and candidate["word"] in PAUSE_WORDS else None
        yield {
            "case": name,
            "mode": mode,
            "input_sha256": sha256(audio).hexdigest(),
            "phone_wire_sha256": wire_hash,
            "onset_ms": onset,
            "expected_control": expected,
            "observed_control": observed,
            "candidate": candidate,
            "setup_ms": setup,
            "worker_ready_from_onset_ms": candidate["worker_ready_ms"] - onset
            if observed and onset is not None
            else None,
            "steps": steps,
        }


def signed_overlap(model, waveforms, *, paced):
    """Evaluate the candidate after a synthetic call, using its actual echo residual."""
    from imperium.pilot.reasoning import Cancellation
    from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
    from probe_bandwidth_interruptions import voiced_extent
    from probe_phone_decoder_holdout import Holdout, inputs, run_case, stimulus
    from probe_phone_interruptions_shadow import ShadowCapture, shadow_capture
    from probe_voice_faults import phone
    from probe_voice_interruptions import REPLY, load_cases

    noise = next(phone(pcm) for row, pcm in load_cases(waveforms) if row["case"] == "continuous-noise")
    with WindowsPhoneSynthesizer() as synthesize:
        fixtures = inputs(synthesize, waveforms) + [
            Holdout("returned-audio-only", b"\xff" * 8000, None),
            Holdout("continuous-noise", noise, None),
        ]
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        for case in fixtures:
            capture = ShadowCapture()
            with shadow_capture(capture):
                result = run_case(model, synthesize, opening, case, before_stimulus=capture.begin)
            if result["grade"] == "fixture-failure":
                yield {"case": case.name, "signed_grade": result["grade"], "error": result["error"]}
                continue
            assert len(capture.raw) == len(capture.residual) >= 640, "signed-capture-alignment"
            onset = voiced_extent(stimulus(case))[0] / 8 if case.expected else None
            expected = "wait" if case.name.startswith("friday-") else None
            residual = bytes(capture.residual)
            for row in compare_case(
                model,
                case.name,
                residual[: PACED_LIMIT_MS * 32] if paced else residual,
                expected,
                REPLY,
                result["presented_stimulus_sha256"],
                onset,
                PACED_MODES,
                paced=paced,
            ):
                yield row | {
                    "signed_grade": result["grade"],
                    "signed_clear": result["observed_interrupt"],
                    "raw_pcm_sha256": sha256(capture.raw).hexdigest(),
                    "residual_sha256": sha256(residual).hexdigest(),
                }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    lane = parser.add_mutually_exclusive_group(required=True)
    lane.add_argument("--keywords", type=Path)
    lane.add_argument("--signed-overlap", action="store_true")
    parser.add_argument(
        "--paced", action="store_true", help="Run the streaming and warm workers concurrently"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new report path")
    SetLogLevel(-1)
    model = Model(str(args.model))
    modes: tuple[str, ...]
    if args.signed_overlap:
        modes = PACED_MODES
        rows = list(signed_overlap(model, args.waveforms, paced=args.paced))
    else:
        modes = PACED_MODES if args.paced else MODES
        rows = []
        fixtures = corpus(args.waveforms, args.keywords)
        for index, (name, audio, expected, reply, wire_hash) in enumerate(fixtures):
            order = modes if index % 2 == 0 else modes[::-1]
            if args.paced:
                audio = audio[: PACED_LIMIT_MS * 32]
            rows.extend(
                compare_case(
                    model,
                    name,
                    audio,
                    expected,
                    reply,
                    wire_hash,
                    first_energy_ms(audio),
                    order,
                    paced=args.paced,
                )
            )
    report = {
        "evidence": "offline Vosk timing on signed phone echo residual"
        if args.signed_overlap
        else "synthetic PCM and PCMU, measured local Vosk work",
        "model_config_sha256": sha256((args.model / "conf/model.conf").read_bytes()).hexdigest(),
        "pacing": "concurrent workers on one paced source clock"
        if args.paced
        else "modeled single worker per arm",
        "input_limit_ms": PACED_LIMIT_MS if args.paced else None,
        "checkpoints_ms": CHECKPOINTS_MS,
        "summary": {mode: summarize([row for row in rows if row.get("mode") == mode]) for mode in modes},
        "cases": rows,
    }
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2)
    print(json.dumps(report["summary"], indent=2))
    if any(row.get("signed_grade") == "fixture-failure" for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
