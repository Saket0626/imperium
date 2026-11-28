"""Offline, research-only leading-PCM trim screen on synthetic LFM3 outputs.

No runtime option or generated speech changes. Compare exact digital-zero
trim and a bounded low-energy research cut; do not infer that nonzero quiet
audio is silence, a breath, or safely removable from one recognizer.
"""

from __future__ import annotations

import argparse
import audioop
import hashlib
import json
from pathlib import Path
import struct
import wave

from grade_pocket_stock_voices import edit_distance, words
from grade_voice_render import grade_prefix
import run_shared_voice_studio as studio


RATE = 24000
MAX_CUT_MS = 500
QUIET_GUARD_MS = 150
BLOCK_MS = 20
EXPECTED = "We settled on Saturday at three in the afternoon."


def samples(pcm):
    if not isinstance(pcm, bytes) or not 0 < len(pcm) <= 8 * RATE * 2 or len(pcm) % 2:
        raise ValueError("bounded mono PCM16 required")
    return tuple(value[0] for value in struct.iter_unpack("<h", pcm))


def exact_zero_cut(pcm):
    """Only leading digital zeros; never remove any nonzero sample."""
    values = samples(pcm)
    limit = min(len(values) - 1, RATE * MAX_CUT_MS // 1000)
    cut = 0
    while cut < limit and values[cut] == 0:
        cut += 1
    return cut


def quiet_research_cut(pcm):
    """A test-only bounded low-energy candidate with no claim of silence."""
    values = samples(pcm)
    block = RATE * BLOCK_MS // 1000
    quiet = 0
    for offset in range(0, len(values) - block + 1, block):
        data = pcm[offset * 2 : (offset + block) * 2]
        if audioop.max(data, 2) > 128 or audioop.rms(data, 2) > 100:
            break
        quiet += block
    guard = RATE * QUIET_GUARD_MS // 1000
    cap = RATE * MAX_CUT_MS // 1000
    # Cut only an entire measured quiet block and retain at least the full
    # guard window before the first nonquiet block. No fade or resampling.
    cut = min(cap, max(0, quiet - guard)) // block * block
    return min(cut, len(values) - 1), quiet


def describe(pcm, cut):
    values = samples(pcm)
    if type(cut) is not int or not 0 <= cut < len(values):
        raise ValueError("invalid sample cut")
    prefix, suffix = pcm[: cut * 2], pcm[cut * 2 :]
    removed = values[:cut]
    retained = samples(suffix)
    assert retained == values[cut:] and prefix + suffix == pcm
    return {
        "cut_samples": cut,
        "cut_ms": round(cut / RATE * 1000, 3),
        "removed_nonzero_samples": sum(value != 0 for value in removed),
        "removed_peak": max((abs(value) for value in removed), default=0),
        "removed_rms": audioop.rms(prefix, 2) if prefix else 0,
        "first_retained_sample": retained[0],
        "retained_samples": len(retained),
        "retained_exact_suffix": True,
        "suffix_sha256": hashlib.sha256(suffix).hexdigest(),
    }, suffix


def source_metrics(pcm):
    values = samples(pcm)
    onset = {}
    for threshold in [0, 32, 64, 128, 300, 1000]:
        index = next((i for i, value in enumerate(values) if abs(value) > threshold), None)
        onset[str(threshold)] = round(index / RATE * 1000, 3) if index is not None else None
    block = RATE * BLOCK_MS // 1000
    lead = [
        audioop.rms(pcm[i * 2 : (i + block) * 2], 2)
        for i in range(0, min(RATE, len(values) - block + 1), block)
    ]
    return {
        "samples": len(values),
        "first_sample": values[0],
        "first_abs_above_ms": onset,
        "first_second_rms_20ms": lead,
    }


def decode(model, pcm):
    from vosk import KaldiRecognizer

    converted = audioop.ratecv(pcm, 2, 1, RATE, 16000, None)[0]
    decoder = KaldiRecognizer(model, 16000)
    decoder.SetWords(True)
    records = []
    for offset in range(0, len(converted), 3200):
        if decoder.AcceptWaveform(converted[offset : offset + 3200]):
            records.extend(json.loads(decoder.Result()).get("result", []))
    records.extend(json.loads(decoder.FinalResult()).get("result", []))
    actual = words(" ".join(str(row.get("word", "")) for row in records))
    expected = words(EXPECTED)
    return {
        "expected_words": len(expected),
        "word_errors": edit_distance(expected, actual),
        "opening_alignment": grade_prefix(records, "we settled on", len(converted) / 32000),
    }


def run(source, output):
    from vosk import Model, SetLogLevel

    output.mkdir(parents=True, exist_ok=False)
    report = json.loads((source / "report.json").read_text(encoding="utf-8"))
    screen = json.loads((source / "final-audio-word-screen.json").read_text(encoding="utf-8"))
    assert report["physical_mic"] is report["physical_listener"] is False
    assert report["native_child_reaped"] and report["chrome_owned_closed"] and studio.VOSK.is_dir()
    SetLogLevel(-1)
    decoder = Model(str(studio.VOSK))
    rows = []
    for arm in report["arms"]:
        mode = arm["mode"]
        assert mode in {"patient", "quick"} and arm["arm_status"] == "completed"
        final = arm["responses"][-1]
        assert final["status"] == "completed" and final["text"] == EXPECTED
        path = source / f"{mode}-response-{len(arm['responses'])}.wav"
        prior = next(row for row in screen["rows"] if row["mode"] == mode)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == prior["fixture_wav_sha256"]
        with wave.open(str(path), "rb") as clip:
            assert (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) == (1, 2, RATE)
            pcm = clip.readframes(clip.getnframes())
        metrics = source_metrics(pcm)
        exact, exact_pcm = describe(pcm, exact_zero_cut(pcm))
        cut, quiet = quiet_research_cut(pcm)
        candidate, candidate_pcm = describe(pcm, cut)
        original_grade = decode(decoder, pcm)
        # Exact same PCM gets the same evidence; a nonzero exact cut would
        # be independently decoded and never inferred from the original.
        exact_grade = original_grade if exact_pcm == pcm else decode(decoder, exact_pcm)
        candidate_grade = original_grade if candidate_pcm == pcm else decode(decoder, candidate_pcm)
        assert exact["removed_nonzero_samples"] == 0
        assert exact_pcm == pcm[exact["cut_samples"] * 2 :]
        assert candidate_pcm == pcm[cut * 2 :]
        with wave.open(str(output / f"{mode}-research-cut.wav"), "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            wav.writeframes(candidate_pcm)
        schedule = final["schedules"]
        rows.append(
            {
                "mode": mode,
                "source_sha256": digest,
                "source": metrics,
                "original_grade": original_grade,
                "exact_zero": exact | {"grade": exact_grade},
                "quiet_research": candidate
                | {"quiet_prefix_ms": quiet / RATE * 1000, "grade": candidate_grade},
                "observed_schedule_delay_min_ms": round(
                    min(event["planned_delay_ms"] for event in schedule), 3
                ),
                "per_frame_sample_offsets_recorded": False,
            }
        )
    result = {
        "rows": rows,
        "decision": "no runtime trim promotion",
        "stored_decoded_text": False,
        "native_rerun": False,
        "physical_listener": False,
        "candidate_is_research_only": True,
    }
    (output / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "rows": [
                    {
                        "mode": row["mode"],
                        "exact_zero_cut_ms": row["exact_zero"]["cut_ms"],
                        "quiet_cut_ms": row["quiet_research"]["cut_ms"],
                        "removed_nonzero_samples": row["quiet_research"]["removed_nonzero_samples"],
                        "original_grade": row["original_grade"],
                        "quiet_grade": row["quiet_research"]["grade"],
                    }
                    for row in rows
                ],
                "decision": result["decision"],
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.source, args.out)
