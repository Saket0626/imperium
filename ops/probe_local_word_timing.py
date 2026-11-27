"""Matched local stock synthetic speech timing, not human adaptation benefit.

Uses existing hash-verified synthetic public voice PCM and local Vosk. All
derived PCM/transcript words stay in process RAM. The report contains only
synthetic aggregate timing/decisions and fixture labels. No real audio/personal
rates, provider, model planning, speech output, or runtime change.
"""

import argparse
import audioop
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import random
import struct
from statistics import median
import wave

from imperium.pilot.audio import TurnBinding
from grade_pocket_stock_voices import words as normalized_words
from probe_pocket_stock_voices import PHRASES, STOCK_VOICES
from run_shared_voice_studio import VOSK
from study_local_word_timing import WordTiming, adjustment, measure


RATE = 16000


@dataclass(frozen=True)
class Clip:
    label: str
    voice: str
    phrase: int
    repeat: int
    pcm: bytes


def clips(folder):
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    selected = []
    for row in report["rows"]:
        voice, phrase, repeat = row["voice"], row["phrase"], row["repeat"]
        if (
            voice not in STOCK_VOICES
            or type(phrase) is not int
            or not 0 <= phrase < len(PHRASES)
            or type(repeat) is not int
            or not 0 <= repeat <= 2
        ):
            raise ValueError("invalid-synthetic-stock-fixture")
        filename = f"{voice}-{phrase}-{repeat}.wav"
        if row["file"] != filename:
            raise ValueError("invalid-stock-fixture-filename")
        with wave.open(str(folder / filename), "rb") as audio:
            if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes()) != (
                24000,
                1,
                2,
                row["frames"],
            ):
                raise ValueError("invalid-stock-fixture-format")
            pcm = audio.readframes(audio.getnframes())
        if sha256(pcm).hexdigest() != row["pcm_sha256"]:
            raise ValueError("invalid-stock-fixture-digest")
        # Both longer authored phrases qualify; the 5-word phrase is below
        # the declared timing floor. Keep all voices/repeats of long phrases.
        if len(normalized_words(PHRASES[phrase])) >= 6:
            selected.append(
                Clip(filename, voice, phrase, repeat, audioop.ratecv(pcm, 2, 1, 24000, RATE, None)[0])
            )
    if len(selected) != 16:
        raise ValueError("exact-four-voices-two-phrase-two-repeat-stock-corpus-required")
    return selected


def decode(model, pcm):
    from vosk import KaldiRecognizer

    decoder = KaldiRecognizer(model, RATE)
    decoder.SetWords(True)
    entries = []
    for offset in range(0, len(pcm), 3200):
        if decoder.AcceptWaveform(pcm[offset : offset + 3200]):
            entries.extend(json.loads(decoder.Result()).get("result", []))
    entries.extend(json.loads(decoder.FinalResult()).get("result", []))
    recognized = [item["word"] for item in entries]
    timings = tuple(
        WordTiming(float(item["start"]), float(item["end"]), float(item["conf"])) for item in entries
    )
    return recognized, timings


def silence(seconds):
    return bytes(round(seconds * RATE) * 2)


def insert_gaps(pcm, timings, count):
    if len(timings) < 6:
        return None
    indices = (
        [len(timings) // 2] if count == 1 else [len(timings) // 4, len(timings) // 2, 3 * len(timings) // 4]
    )
    positions = []
    for index in indices:
        left, right = timings[index - 1].end, timings[index].start
        center = round((left + right) * RATE / 2)
        # Choose the quietest 10 ms around the recognized boundary, not a
        # scripted timing value fed into the actual timing assessment.
        candidates = range(max(80, center - 320), min(len(pcm) // 2 - 80, center + 321), 40)
        if not candidates:
            return None
        position = min(
            candidates, key=lambda sample: audioop.rms(pcm[(sample - 80) * 2 : (sample + 80) * 2], 2)
        )
        positions.append(position * 2)
    if positions != sorted(set(positions)):
        return None
    offset = 0
    parts = []
    for position in positions:
        parts.extend((pcm[offset:position], silence(0.56)))
        offset = position
    parts.append(pcm[offset:])
    return b"".join(parts)


def noise(pcm, seed):
    rng = random.Random(seed)
    # Mild deterministic additive noise. Amplitude is fixture construction,
    # not a cue input or claimed acoustic SNR in a real environment.
    level = max(1, round(audioop.rms(pcm, 2) * 0.24))
    return b"".join(
        struct.pack("<h", max(-32768, min(32767, value + rng.randint(-level, level))))
        for (value,) in struct.iter_unpack("<h", pcm)
    )


def mix(a, b, scale=0.18):
    b = audioop.mul(b, 2, scale)
    size = max(len(a), len(b))
    return audioop.add(a.ljust(size, b"\0"), b.ljust(size, b"\0"), 2)


def sample(clip, timing, *, generation, observed, reliable=True):
    binding = TurnBinding("synthetic-study", clip.voice, f"fixture-{generation}", generation)
    return measure(
        timing,
        binding=binding,
        context=1,
        transport_epoch=1,
        observed_at=observed,
        capture_duration=len(clip.pcm) / (RATE * 2),
        accepted_final=True,
        reliable_source=reliable,
        opt_in=True,
    )


def evaluate(folder):
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(VOSK))
    corpus = clips(folder)
    clean = {c.label: decode(model, c.pcm) for c in corpus}
    baseline = {
        c.label: sample(c, clean[c.label][1], generation=i + 1, observed=80.0 + i)[0]
        for i, c in enumerate(corpus)
    }
    results = []
    for index, clip in enumerate(corpus):
        original_words, original_timing = clean[clip.label]
        slow = insert_gaps(clip.pcm, original_timing, 3)
        single = insert_gaps(clip.pcm, original_timing, 1)
        other = next(
            c for c in corpus if c.voice != clip.voice and c.phrase != clip.phrase and c.repeat == clip.repeat
        )
        other_same = next(
            c for c in corpus if c.voice != clip.voice and c.phrase == clip.phrase and c.repeat == clip.repeat
        )
        references = tuple(
            baseline[c.label]
            for c in corpus
            if c.voice == clip.voice and c.label != clip.label and baseline[c.label] is not None
        )
        mixed = mix(slow, silence(0.1) + other.pcm) if slow else None
        echo = mix(slow, silence(0.14) + slow, 0.45) if slow else None
        cases = (
            ("normal", clip.pcm, False, True),
            ("quiet-normal", audioop.mul(clip.pcm, 2, 0.2), False, True),
            ("noisy-normal", noise(clip.pcm, index), False, True),
            ("one-hesitation", single, False, True),
            ("three-gaps", slow, True, True),
            ("quiet-three-gaps", audioop.mul(slow, 2, 0.2) if slow else None, True, True),
            ("noisy-three-gaps", noise(slow, index + 100) if slow else None, True, True),
            ("known-mixed", mixed, False, False),
            ("mislabeled-mixed", mixed, False, True),
            ("known-echo", echo, False, False),
            ("mislabeled-echo", echo, False, True),
            ("mislabeled-speaker-change", other_same.pcm, False, True),
        )
        for case, pcm, target, reliable in cases:
            if pcm is None:
                results.append(
                    {
                        "voice": clip.voice,
                        "phrase": clip.phrase,
                        "repeat": clip.repeat,
                        "case": case,
                        "target": target,
                        "changed": False,
                        "exact": False,
                        "reason": "fixture-boundary-unavailable",
                        "baseline_count": len(references),
                    }
                )
                continue
            if pcm == clip.pcm:
                recognized, timing = original_words, original_timing
            else:
                recognized, timing = decode(model, pcm)
            binding = TurnBinding("synthetic-study", clip.voice, f"held-out-{index}", 100 + index)
            measured, reason = measure(
                timing,
                binding=binding,
                context=1,
                transport_epoch=1,
                observed_at=100.0,
                capture_duration=len(pcm) / (RATE * 2),
                accepted_final=True,
                reliable_source=reliable,
                opt_in=True,
            )
            args = dict(
                current=binding,
                context=1,
                transport_epoch=1,
                now=100.2,
                opt_in=True,
                reliable_source=reliable,
                speed_explicit=False,
                user_override=False,
            )
            cue, cue_reason = adjustment(measured, references, **args)
            delayed = adjustment(measured, references, **(args | {"now": 105.0}))[0]
            explicit = adjustment(measured, references, **(args | {"speed_explicit": True}))[0]
            changed = cue.speed_factor != 1.0
            results.append(
                {
                    "voice": clip.voice,
                    "phrase": clip.phrase,
                    "repeat": clip.repeat,
                    "case": case,
                    "target": target,
                    "changed": changed,
                    "exact": recognized == normalized_words(PHRASES[clip.phrase]),
                    "reason": reason if measured is None else cue_reason,
                    "baseline_count": len(references),
                    "rate": round(measured.words_per_minute, 1) if measured else None,
                    "gaps": measured.internal_gaps if measured else None,
                    "baseline_rate": round(median(ref.words_per_minute for ref in references), 1)
                    if len(references) >= 3
                    else None,
                    "delayed_changed": delayed.speed_factor != 1.0,
                    "explicit_changed": explicit.speed_factor != 1.0,
                }
            )
    summary = {}
    for name in sorted({row["case"] for row in results}):
        rows = [row for row in results if row["case"] == name]
        summary[name] = {
            "n": len(rows),
            "changed": sum(row["changed"] for row in rows),
            "changed_exact": sum(row["changed"] and row["exact"] for row in rows),
            "exact": sum(row["exact"] for row in rows),
            "calibrated": sum(row["baseline_count"] >= 3 for row in rows),
        }
    by_voice = {}
    for voice in STOCK_VOICES:
        rows = [row for row in results if row["voice"] == voice]
        by_voice[voice] = {
            "baseline_samples": sum(baseline[c.label] is not None for c in corpus if c.voice == voice),
            "positive_changed": sum(row["changed"] and row["target"] for row in rows),
            "positive_exact_changed": sum(row["changed"] and row["target"] and row["exact"] for row in rows),
            "negative_changed": sum(row["changed"] and not row["target"] for row in rows),
        }
    return {
        "study_only": True,
        "synthetic_stock_voices": True,
        "candidate": "final-word-timing-v1",
        "original_clips": len(corpus),
        "matched_cases": len(results),
        "summary": summary,
        "by_voice": by_voice,
        "delayed_changed": sum(row.get("delayed_changed", False) for row in results),
        "explicit_changed": sum(row.get("explicit_changed", False) for row in results),
        "real_audio_or_provider": False,
        "human_benefit_verified": False,
        "single_source_gate_available_in_mono_runtime": False,
        "spend": 0,
        "rows": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.input)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    print(
        json.dumps(
            {
                "summary": report["summary"],
                "by_voice": report["by_voice"],
                "delayed_changed": report["delayed_changed"],
                "explicit_changed": report["explicit_changed"],
            },
            indent=2,
        )
    )
