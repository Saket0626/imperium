"""Measure Vosk's native decode stages on the pinned synthetic phone inputs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

from imperium.pilot.audio import Mulaw16k
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_phone_endpoints import Case, cases
from probe_phone_work_conversation import _TRANSCRIPTS
from probe_voice_interruptions import stats


def calendar_cases(root):
    for code, name, expected in (
        ("a0", "calendar-proposal", _TRANSCRIPTS[0]),
        ("83", "calendar-wait", "wait"),
        ("90", "calendar-correction", "actually friday this week same time"),
        ("86", "calendar-clock", _TRANSCRIPTS[2]),
        ("84", "calendar-status", _TRANSCRIPTS[3]),
    ):
        yield Case(name, (root / f"{code}.pcmu").read_bytes(), expected)
    wait, correction = ((root / f"{code}.pcmu").read_bytes() for code in ("83", "90"))
    yield Case("calendar-paused-correction", wait + b"\xff" * 3840 + correction, _TRANSCRIPTS[1])


def replay(model, case, frame_ms):
    from vosk import KaldiRecognizer

    source = case.waveform + b"\xff" * (-len(case.waveform) % 160)
    payload = b"\xff" * 960 + source + b"\xff" * 10000
    converter = Mulaw16k()
    pcm = converter.feed(payload, source_start=0) + converter.flush()
    decoder = KaldiRecognizer(model, 16000)
    decoder.SetWords(True)
    stages, segments = [], []
    for start in range(0, len(pcm), frame_ms * 32):
        cpu_began = process_time()
        began = perf_counter()
        final = decoder.AcceptWaveform(pcm[start : start + frame_ms * 32])
        accepted = perf_counter()
        accept_cpu_ms = (process_time() - cpu_began) * 1000
        raw = decoder.Result() if final else decoder.PartialResult()
        ended = perf_counter()
        result = json.loads(raw)
        if final and result.get("text"):
            segments.append(result["text"])
        stages.append(
            {
                "source_ms": start / 32,
                "accept_ms": (accepted - began) * 1000,
                "accept_process_cpu_ms": accept_cpu_ms,
                "result_ms": (ended - accepted) * 1000,
                "final": bool(final),
            }
        )
    text = json.loads(decoder.FinalResult()).get("text")
    if text:
        segments.append(text)
    transcript = " ".join(segments)
    return {
        "case": case.name,
        "input_sha256": sha256(source).hexdigest(),
        "frame_ms": frame_ms,
        "transcript": transcript,
        "matches_expected": transcript == case.expected,
        "stages": stages,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, action="append", required=True)
    parser.add_argument("--decode-ms", type=int, choices=(40, 100), action="append")
    parser.add_argument("--calendar-pcmu", type=Path)
    parser.add_argument("--case", action="append", help="Replay only fixtures with this name")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("use a new output path")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    profiles = [
        (str(path), sha256((path / "conf/model.conf").read_bytes()).hexdigest(), Model(str(path)))
        for path in args.model
    ]
    with WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        fixtures = tuple(
            (str(index), case)
            for index, voice in enumerate(("Microsoft Zira Desktop", "Microsoft David Desktop"))
            for case in cases(synthesize, voice)
        )
    if args.calendar_pcmu:
        fixtures += tuple(("calendar", case) for case in calendar_cases(args.calendar_pcmu))
    if args.case:
        if set(args.case) - {case.name for _, case in fixtures}:
            parser.error("unknown decoder fixture name")
        fixtures = tuple((voice, case) for voice, case in fixtures if case.name in args.case)
    rows = []
    with args.output.open("x", encoding="utf-8") as report:
        for index, (voice, case) in enumerate(fixtures):
            for label, config_sha, model in profiles if index % 2 == 0 else reversed(profiles):
                for duration in args.decode_ms or (100,):
                    result = replay(model, case, duration) | {
                        "model": label,
                        "config_sha256": config_sha,
                        "fixture_voice": voice,
                    }
                    rows.append(result)
                    report.write(json.dumps(result) + "\n")
                    report.flush()
    for label, _, _ in profiles:
        for duration in args.decode_ms or (100,):
            outcomes = [row for row in rows if row["model"] == label and row["frame_ms"] == duration]
            stages = [stage for row in outcomes for stage in row["stages"]]
            print(
                json.dumps(
                    {
                        "model": label,
                        "frame_ms": duration,
                        "fixture_matches": sum(row["matches_expected"] for row in outcomes),
                        "fixtures": len(outcomes),
                        "accept_ms": stats([row["accept_ms"] for row in stages]),
                        "result_ms": stats([row["result_ms"] for row in stages]),
                        "peak_accept_ms": max(row["accept_ms"] for row in stages),
                        "peak_result_ms": max(row["result_ms"] for row in stages),
                    }
                )
            )


if __name__ == "__main__":
    main()
