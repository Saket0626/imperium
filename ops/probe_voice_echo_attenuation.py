"""Measure an output-reference candidate on deterministic synthetic audio overlap."""

import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
from time import perf_counter
import wave

from imperium.pilot.voice_activity import SileroActivity, WINDOW_SAMPLES
from probe_voice_interruptions import load_cases, stats


RATE = 16000
ECHO_LOOKBACK = 2560  # 160 ms at 16 kHz.
REFERENCE_WINDOW = WINDOW_SAMPLES * 4


def read_reference(bundle, numpy):
    jobs = json.loads(bundle.read_text(encoding="utf-8-sig"))
    if not 1 <= len(jobs) <= 8:
        raise ValueError("Expected a bounded synthetic output bundle")
    with wave.open(io.BytesIO(base64.b64decode(jobs[0]["wav"], validate=True)), "rb") as clip:
        rate, frames = clip.getframerate(), clip.getnframes()
        if clip.getnchannels() != 1 or clip.getsampwidth() != 2 or not 8000 <= rate <= 48000:
            raise ValueError("Expected a bounded mono synthetic WAV")
        if not 1 <= frames <= rate * 4:
            raise ValueError("Reference must fit the synthetic overlap timeline")
        pcm = clip.readframes(frames)
        if len(pcm) != frames * 2:
            raise ValueError("Truncated synthetic reference")
        samples = numpy.frombuffer(pcm, dtype="<i2").astype(numpy.float32) / 32768
    times = numpy.arange(0, len(samples) * RATE // rate) * rate / RATE
    return numpy.interp(times, numpy.arange(len(samples)), samples).astype(numpy.float32)


def waveform_cases(reference, fixtures, numpy):
    # Pad both signals so a causal analysis window can begin with silence.
    lead = RATE // 5
    count = RATE * 5
    output = numpy.zeros(count, dtype=numpy.float32)
    output[lead : lead + len(reference)] = reference
    rng = numpy.random.default_rng(47)

    def echo(*paths):
        mixed = numpy.zeros_like(output)
        for delay_ms, gain in paths:
            samples = delay_ms * 16
            mixed[samples:] += output[:-samples] * gain
        return mixed

    def speech(name, offset_ms):
        wav = numpy.frombuffer(fixtures[name], dtype="<i2").astype(numpy.float32) / 32768
        signal = numpy.zeros_like(output)
        offset = offset_ms * 16
        signal[offset : offset + len(wav)] = wav[: len(signal) - offset]
        for index in range(0, len(wav) - 319, 320):
            window = wav[index : index + 320]
            if float(window @ window) >= 320 * (100 / 32768) ** 2:
                return signal, offset_ms + index / 16
        raise ValueError(f"Missing speech threshold in {name} fixture")

    # The single-tap, reflected, clipped and late cases exercise distinct
    # assumptions. The residual is for gain experiments, never recognition.
    direct = echo((76, 0.75))
    reflected = echo((53, 0.63), (92, 0.21), (126, 0.16))
    noise = rng.normal(0, 0.002, size=count).astype(numpy.float32)
    quiet, quiet_start = speech("quiet", 450)
    correction, correction_start = speech("correction", 450)
    late_correction, late_correction_start = speech("correction", 850)
    return output, (
        ("direct-echo", direct, None),
        ("reflected-echo-with-noise", reflected + noise, None),
        ("clipped-echo", numpy.clip(direct * 2.4, -0.10, 0.10), None),
        ("late-echo-outside-window", echo((215, 0.65)), None),
        ("unrelated-echo-waveform", speech("injected-assistant-echo", 0)[0], None),
        ("noise", noise, None),
        ("quiet-alone", quiet, quiet_start),
        ("correction-alone", correction, correction_start),
        ("quiet-over-direct-echo", quiet + direct, quiet_start),
        ("correction-over-reflections", late_correction + reflected + noise, late_correction_start),
        ("backchannel-over-direct-echo", speech("backchannel", 450)[0] + direct, None),
    )


def residual_block(mix, aligned_ref, stop, numpy):
    """Fit one delayed copy of the emitted waveform using only available samples."""
    current = mix[stop - WINDOW_SAMPLES : stop]
    history = mix[max(0, stop - REFERENCE_WINDOW) : stop]
    count = len(history)
    power = float(history @ history)
    if power < 1e-5:
        return current, None
    reference_end = ECHO_LOOKBACK + stop
    candidates = aligned_ref[reference_end - count - ECHO_LOOKBACK : reference_end]
    dots = numpy.correlate(candidates, history, mode="valid")
    prefix = numpy.cumsum(numpy.pad(candidates**2, (1, 0)), dtype=numpy.float64)
    power_at_delay = prefix[count:] - prefix[:-count]
    similarity = dots / numpy.sqrt(numpy.maximum(power_at_delay * power, 1e-12))
    fit = int(numpy.argmax(similarity))
    if similarity[fit] < 0.63 or power_at_delay[fit] < 1e-5:
        return current, None
    gain = float(numpy.clip(dots[fit] / power_at_delay[fit], 0, 3))
    echo = candidates[fit + count - WINDOW_SAMPLES : fit + count] * gain
    return current - echo, ECHO_LOOKBACK - fit


def observe(mix, model, numpy, reference=None):
    stream = model.stream()
    voiced = 0
    first = None
    high_windows = 0
    compute_ms = []
    delayed_windows = 0
    try:
        for stop in range(WINDOW_SAMPLES, len(mix) + 1, WINDOW_SAMPLES):
            started = perf_counter()
            if reference is None:
                audio = mix[stop - WINDOW_SAMPLES : stop]
            else:
                audio, fitted_delay = residual_block(mix, reference, stop, numpy)
                delayed_windows += fitted_delay is not None
            pcm = (numpy.clip(audio, -1, 32767 / 32768) * 32768).astype("<i2").tobytes()
            probability = stream.probability(pcm)
            voiced = voiced + 1 if probability >= 0.5 else 0
            high_windows += probability >= 0.5
            if first is None and voiced >= 3:
                first = stop / 16
            compute_ms.append((perf_counter() - started) * 1000)
    finally:
        stream.close()
    return {
        "would_attenuate_at_source_ms": first,
        "sustained_candidate": first is not None,
        "speech_windows": high_windows,
        "reference_fit_windows": delayed_windows,
        "compute_ms": stats(compute_ms),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activity-model", required=True, type=Path)
    parser.add_argument("--synthetic-waveforms", required=True, type=Path)
    parser.add_argument("--synthetic-output", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Choose a fresh path to preserve previous evidence")
    if args.synthetic_output.stat().st_size > 2_000_000:
        parser.error("Synthetic output bundle exceeds the replay bound")

    import numpy

    model = SileroActivity(args.activity_model)
    fixture_audio = {row["case"]: pcm for row, pcm in load_cases(args.synthetic_waveforms)}
    reference = read_reference(args.synthetic_output, numpy)
    output, fixtures = waveform_cases(reference, fixture_audio, numpy)
    aligned_ref = numpy.pad(output, (ECHO_LOOKBACK, 0))
    rows = []
    for name, mix, onset in fixtures:
        raw = observe(mix, model, numpy)
        filtered = observe(mix, model, numpy, aligned_ref)
        for path in (raw, filtered):
            boundary = path["would_attenuate_at_source_ms"]
            path["matched"] = (
                boundary is None if onset is None else boundary is not None and boundary >= onset
            )
        rows.append(
            {
                "case": name,
                "mixed_float32_sha256": hashlib.sha256(mix.astype("<f4").tobytes()).hexdigest(),
                "intended_input_onset_ms": onset,
                "control": raw,
                "residual": filtered,
            }
        )
    report = {
        "scope": "synthetic causal per-window single-tap echo subtraction; gain decisions only",
        "output_reference_sha256": hashlib.sha256(output.astype("<f4").tobytes()).hexdigest(),
        "results": rows,
    }
    with args.report.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    for row in rows:
        print(
            row["case"],
            row["intended_input_onset_ms"],
            *(row[mode]["would_attenuate_at_source_ms"] for mode in ("control", "residual")),
        )


if __name__ == "__main__":
    main()
