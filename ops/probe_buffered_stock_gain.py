"""Verified stock corpus plus fresh native Marius complete-WAV gain study.

Only fixed synthetic speech, same waveform before/after a constant gain.
No real owner volume, microphone, provider, model or streaming changes.
"""

from __future__ import annotations

import argparse
import audioop
from dataclasses import asdict
from hashlib import sha256
import json
import math
from pathlib import Path
import statistics
import threading
import time

import buffered_stock_gain as gain
from build_stock_voice_listening import REPORT_HASH
from grade_pocket_stock_voices import words, edit_distance
from probe_pocket_stock_voices import PHRASES
from probe_sealed_dialogue_prefetch import serve_pocket
from imperium.pilot.local_speech import PocketSpeech
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, STOCK_VOICES, installed_voices
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
import run_shared_voice_studio as studio


ROOT = Path(__file__).resolve().parents[1]
FRESH = (
    "Quiet is fine. We can take a moment.",
    "The blue telescope is beside the window.",
    "I couldn't verify the calendar change. Nothing has been sent.",
    "The garden lights turn on at noon, not at midnight.",
    "Why do the seasons change as the Earth travels around the Sun?",
    "Please read the details before sending anything.",
)


def evaluate(pcm, voice, row):
    start = time.perf_counter()
    result = gain.apply(pcm, voice)
    elapsed = (time.perf_counter() - start) * 1000
    source, target = gain.samples(pcm), gain.samples(result.pcm)
    exact = len(source) == len(target) and all(
        y == round(x * result.gain) for x, y in zip(source, target, strict=True)
    )
    row.update(
        gain=result.gain,
        reason=result.reason,
        before=asdict(result.before),
        after=asdict(result.after),
        pcm_sha256=sha256(pcm).hexdigest(),
        adjusted_pcm_sha256=sha256(result.pcm).hexdigest(),
        exact_constant_linear=exact,
        delta_rms_db=20 * math.log10(result.after.rms / result.before.rms) if result.before.rms > 0 else 0.0,
        processing_ms=elapsed,
        clipping_added=result.gain > 1 and result.after.peak > gain.PEAK_CEILING,
        original_unchanged=result.pcm == pcm,
    )
    assert exact and not row["clipping_added"]
    return result


def corpus(folder, report, retained):
    data = (folder / "report.json").read_bytes()
    assert sha256(data).hexdigest() == REPORT_HASH, "existing-stock-report-digest-mismatch"
    original = json.loads(data)
    assert len(original["rows"]) == 24
    identities = set()
    for row in original["rows"]:
        voice, phrase, repeat = row["voice"], row["phrase"], row["repeat"]
        filename = f"{voice}-{phrase}-{repeat}.wav"
        assert (
            voice in STOCK_VOICES and type(phrase) is int and 0 <= phrase < len(PHRASES) and repeat in (0, 1)
        )
        assert filename == row["file"] and (voice, phrase, repeat) not in identities
        identities.add((voice, phrase, repeat))
        pcm = gain.read_wav((folder / filename).read_bytes())
        assert len(pcm) == row["frames"] * 2 and sha256(pcm).hexdigest() == row["pcm_sha256"]
        record = {
            "id": f"prior-{voice}-{phrase}-{repeat}",
            "voice": voice,
            "phrase": PHRASES[phrase],
            "partition": "calibration" if repeat == 0 else "heldout-existing",
        }
        result = evaluate(pcm, voice, record)
        report["rows"].append(record)
        if voice == gain.SELECTED and repeat == 1:
            retained.append((record, pcm, result.pcm))
    assert len(identities) == 24


def fresh(report, retained):
    stop = threading.Event()
    assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE, current=lambda: not stop.is_set())
    assert set(assets) == set(STOCK_VOICES)
    with StockVoiceBank(assets) as bank:
        bank_port = bank._server.server_port
        with serve_pocket(stop) as port:
            renderer = PocketSpeech(port, stock_bank=bank)
            renderer.select_stock_voice(gain.SELECTED)
            for index, phrase in enumerate(FRESH):
                started = time.perf_counter()
                pcm = gain.read_wav(renderer.render(phrase, current=lambda: not stop.is_set()))
                record = {
                    "id": f"fresh-{index}",
                    "voice": gain.SELECTED,
                    "phrase": phrase,
                    "partition": "heldout-fresh",
                    "native_render_ms": (time.perf_counter() - started) * 1000,
                }
                result = evaluate(pcm, gain.SELECTED, record)
                report["rows"].append(record)
                retained.append((record, pcm, result.pcm))
        report["native_closed"] = studio.socket_closed(port)
        report["bank_counts"] = bank.served_counts()
    report["bank_closed"] = studio.socket_closed(bank_port)
    assert report["native_closed"] and report["bank_closed"]


def grade(retained, report):
    from vosk import KaldiRecognizer, Model, SetLogLevel

    assert studio.VOSK.is_dir()
    SetLogLevel(-1)
    model = Model(str(studio.VOSK))
    for row, b, c in retained:
        expected = words(row["phrase"])
        for name, pcm in (("baseline", b), ("candidate", c)):
            audio = audioop.ratecv(pcm, 2, 1, 24000, 16000, None)[0]
            recognizer = KaldiRecognizer(model, 16000)
            segments = []
            for offset in range(0, len(audio), 3200):
                if recognizer.AcceptWaveform(audio[offset : offset + 3200]):
                    segments.append(json.loads(recognizer.Result()).get("text", ""))
            segments.append(json.loads(recognizer.FinalResult()).get("text", ""))
            transcript = " ".join(part for part in segments if part)
            row[name + "_vosk"] = {
                "transcript": transcript,
                "word_errors": edit_distance(expected, words(transcript)),
            }
    report["vosk_after_renderer_closed"] = True


def summary(report):
    rows = report["rows"]
    voices = {}
    for voice in STOCK_VOICES:
        subset = [row for row in rows if row["voice"] == voice and row["partition"] != "heldout-fresh"]
        voices[voice] = {
            "n": len(subset),
            "rms_before": [round(row["before"]["rms"]) for row in subset],
            "median_original_rms": statistics.median(row["before"]["rms"] for row in subset),
            "median_adjusted_rms": statistics.median(row["after"]["rms"] for row in subset),
            "maximum_original_peak": max(row["before"]["peak"] for row in subset),
            "maximum_adjusted_peak": max(row["after"]["peak"] for row in subset),
        }
    heldout = [
        row for row in rows if row["voice"] == gain.SELECTED and row["partition"].startswith("heldout")
    ]
    controls = [row for row in rows if row["voice"] != gain.SELECTED]
    return {
        "voices": voices,
        "heldout_n": len(heldout),
        "heldout_median_gain_db": statistics.median(row["delta_rms_db"] for row in heldout),
        "heldout_min_gain_db": min(row["delta_rms_db"] for row in heldout),
        "heldout_median_processing_ms": statistics.median(row["processing_ms"] for row in heldout),
        "heldout_max_processing_ms": max(row["processing_ms"] for row in heldout),
        "gates": {
            "all_exact_constant_linear": all(
                row["exact_constant_linear"] and not row["clipping_added"] for row in rows
            ),
            "all_other_stocks_byte_identical": all(row["original_unchanged"] for row in controls),
            "heldout_median_gain_at_least_6db": statistics.median(row["delta_rms_db"] for row in heldout)
            >= 6,
            "heldout_every_quiet_gain_at_least_3db_or_headroom_abstention": all(
                row["delta_rms_db"] >= 3
                or row["reason"] == "small-or-no-benefit"
                or row["reason"] == "already-loud-or-no-headroom"
                for row in heldout
            ),
            "all_heldout_word_errors_no_worse": report.get("vosk_after_renderer_closed", False)
            and all(
                row["candidate_vosk"]["word_errors"] <= row["baseline_vosk"]["word_errors"] for row in heldout
            ),
        },
    }


def source_hashes():
    paths = (
        "ops/probe_buffered_stock_gain.py",
        "ops/buffered_stock_gain.py",
        "ops/probe_pocket_stock_voices.py",
        "ops/probe_sealed_dialogue_prefetch.py",
        "prototype/imperium/pilot/local_speech.py",
        "prototype/imperium/pilot/pocket_voice_catalog.py",
    )
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


def run(output, folder, *, corpus_only):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "version": gain.VERSION,
        "corpus_only": corpus_only,
        "candidate_pass": False,
        "completed": False,
        "native_closed": False,
        "bank_closed": False,
        "vosk_after_renderer_closed": False,
        "physical_listener": False,
        "audio_stored": False,
        "source_sha256": source_hashes(),
        "rows": [],
    }
    retained = []
    try:
        corpus(folder, report, retained)
        if not corpus_only:
            fresh(report, retained)
            grade(retained, report)
        report["summary"] = summary(report)
        report["completed"] = len(report["rows"]) == (24 if corpus_only else 24 + len(FRESH))
        report["candidate_pass"] = (
            not corpus_only and report["completed"] and all(report["summary"]["gates"].values())
        )
    finally:
        retained.clear()
        report["sources_unchanged"] = source_hashes() == report["source_sha256"]
        report["completed"] = report["completed"] and report["sources_unchanged"]
        report["candidate_pass"] = report["candidate_pass"] and report["completed"]
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                key: report.get(key)
                for key in (
                    "completed",
                    "candidate_pass",
                    "summary",
                    "native_closed",
                    "bank_closed",
                    "sources_unchanged",
                )
            },
            indent=2,
        )
    )
    raise SystemExit(0 if report["completed"] and (corpus_only or report["candidate_pass"]) else 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, default=studio.PRIVATE / "stock-voice-bank-dynamic-1")
    parser.add_argument("--corpus-only", action="store_true")
    args = parser.parse_args()
    output = studio.private_file(args.out)
    if args.corpus_only:
        run(output, args.corpus, corpus_only=True)
    else:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        try:
            if warm_host_active(studio.STUDIO / "warm-model"):
                raise studio.StudioError("warm-model-running")
            run(output, args.corpus, corpus_only=False)
        finally:
            lock.close()
