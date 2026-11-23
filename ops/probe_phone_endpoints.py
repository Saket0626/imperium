"""Compare signed phone endpoints on matched, synthetic PCMU inputs."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from threading import Event
import time
from typing import Any
from unittest.mock import patch

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.audio import decode_mulaw
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_interruption import words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from grade_voice_render import grade_phone_packets
from probe_voice_interruptions import stats
from test_pilot_bandwidth_voice import BandwidthVoiceTests, paced_carrier, stream_event
from websockets.exceptions import ConnectionClosed


_RATE = 8000
_BLOCK = 160
_GUARD = _BLOCK * 2
_OBSERVATION_SECONDS = 3.6
_VOICES = ("Microsoft Zira Desktop", "Microsoft David Desktop")
_CLOCK = 1796148000.0  # 2026-12-01 12:00 Central Standard Time
_CASE_NAMES = (
    "clock",
    "complete-sounding-prefix-640",
    "complete-sounding-prefix-840",
    "unfinished-prefix-840",
    "hesitation-640",
)


@dataclass(frozen=True)
class Case:
    name: str
    waveform: bytes
    expected: str
    gap_ms: int | None = None


def voiced_bounds(data):
    active = []
    for offset in range(0, len(data), _BLOCK):
        pcm = decode_mulaw(data[offset : offset + _BLOCK])
        if sum(sample * sample for sample in pcm) >= len(pcm) * 300**2:
            active.append((offset, offset + len(pcm)))
    if not active:
        raise ValueError("endpoint-fixture-requires-audible-speech")
    return active[0][0], active[-1][1]


def splice(before, after, gap_ms):
    _, left_end = voiced_bounds(before)
    right_start, _ = voiced_bounds(after)
    left = before[: left_end + _GUARD]
    cut = max(0, right_start - _GUARD)
    padding = gap_ms * 8 - (len(left) - left_end) - (right_start - cut)
    if padding < 0:
        raise ValueError("endpoint-fixture-gap-too-short")
    return left + b"\xff" * padding + after[cut:]


def cases(synthesize, voice):
    def render(text):
        return synthesize({"text": text, "voice": {"voice_id": "sapi:" + voice}}, Cancellation())

    question = render("What time is it?")
    # The completion occurs inside the same owner turn in every paused case.
    location = render("In Chicago.")
    return (
        Case("clock", question, "what time is it"),
        Case(
            "complete-sounding-prefix-640", splice(question, location, 640), "what time is it in chicago", 640
        ),
        Case(
            "complete-sounding-prefix-840", splice(question, location, 840), "what time is it in chicago", 840
        ),
        Case(
            "unfinished-prefix-840",
            splice(render("What time is it in"), render("Chicago."), 840),
            "what time is it in chicago",
            840,
        ),
        Case(
            "hesitation-640",
            splice(render("What time is it, uh"), location, 640),
            "what time is it in chicago",
            640,
        ),
    )


def trial(
    model,
    synthesize,
    case,
    patience,
    *,
    decoder_factory=None,
    use_saved_patience=False,
    reply_voice=_VOICES[1],
):
    fixture = BandwidthVoiceTests()
    fixture.setUp(now=_CLOCK)
    fixture.model.plan = {"reply": "I can check that.", "action": None}
    fixture.store.set_preferences("owner", {"communication": {"voice": {"voice_id": "sapi:" + reply_voice}}})
    if use_saved_patience:
        result = fixture.store.set_preferences("owner", command=f"voice patience {patience}", channel="sms")
        assert result["preferences"]["communication"]["voice"]["patience_ms"] == patience
    stop = Event()
    packets: list[tuple[float, bytes]] = []
    sent_at: list[float] = []
    clears = 0

    def receive(client):
        nonlocal clears
        while not stop.is_set():
            try:
                message = json.loads(client.recv(timeout=0.1))
            except TimeoutError:
                continue
            except ConnectionClosed:
                return
            timestamp = time.monotonic()
            if message["eventType"] == "playAudio":
                data = base64.b64decode(message["media"]["payload"], validate=True)
                packets.append((timestamp, data))
            elif message["eventType"] == "clear":
                clears += 1

    def observe(_):
        sent_at.append(time.monotonic())

    try:
        with (
            nullcontext()
            if use_saved_patience
            else patch.object(bandwidth_speech_host, "_PATIENCE_MS", patience),
            fixture.stream_speech(
                decoder_factory or (lambda: OfflineRecognizer(model, include_word_confidence=True)),
                synthesize,
            ) as (host, client),
            paced_carrier(client, observe=observe) as (play, stop_media),
            ThreadPoolExecutor(1) as pool,
        ):
            reader = pool.submit(receive, client)
            try:
                waveform = case.waveform + b"\xff" * (-len(case.waveform) % _BLOCK)
                play(waveform)
                time.sleep(_OBSERVATION_SECONDS)
                stop_media()
                client.send(json.dumps(stream_event("stop")))
                assert host.done.wait(4), host.report
            finally:
                stop.set()
                reader.result(timeout=4)

        assert host.report["outcome"] == "carrier-stop", host.report
        with fixture.store.db() as db:
            turns = [
                row[0] for row in db.execute("SELECT content FROM messages WHERE role='user' ORDER BY id")
            ]
        assert not fixture.actions() and not fixture.payloads
        (start,) = sent_at
        _, last_voiced = voiced_bounds(waveform)
        estimated_end = start + last_voiced / _RATE
        first_packet_ms = (packets[0][0] - estimated_end) * 1000 if packets else None
        readbacks = sum(row["kind"] == "transcript-readback" for row in host.report["timing"])
        if (
            case.name == "clock"
            and not (clears or readbacks)
            and first_packet_ms is not None
            and first_packet_ms >= 0
        ):
            opening = grade_phone_packets(model, packets, "it's twelve", estimated_end)
        else:
            opening = None
        # Grade fillers separately from the exact recognized words that remain in the journal.
        normalized = [" ".join(word for word in words(turn) if word not in {"uh", "um"}) for turn in turns]
        return {
            "case": case.name,
            "input_sha256": sha256(waveform).hexdigest(),
            "reply_sha256": sha256(b"".join(chunk for _, chunk in packets)).hexdigest(),
            "spliced_gap_ms": case.gap_ms,
            "patience_ms": patience,
            "saved_patience": use_saved_patience,
            "transcript": turns,
            "complete_in_one_turn": normalized == [case.expected],
            "readbacks": readbacks,
            "clear_submissions": clears,
            "first_packet_from_fixture_end_ms": first_packet_ms,
            "received_clock_opening": opening,
            "host_turn_timing": host.report["timing"],
            "recognition_recoveries": host.report["recognition_recoveries"],
            "recognition": host.report["recognition"],
            "max_local_media_lag_ms": host.report["max_local_media_lag_ms"],
            "fixture_dispatches": 0,
        }
    finally:
        fixture.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--compare-model", type=Path, action="append", default=[])
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--patience", choices=(520, 620, 720, 920, 1200), type=int, nargs="+", default=(520, 720, 920)
    )
    parser.add_argument(
        "--use-saved-patience", action="store_true", help="Save the choice via the owner preference path"
    )
    parser.add_argument("--voice", type=int, choices=(0, 1), action="append")
    parser.add_argument("--case", choices=_CASE_NAMES, action="append")
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    if args.output.exists():
        parser.error("use a new output path")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    paths = (args.model, *args.compare_model)
    if len({path.resolve() for path in paths}) != len(paths):
        parser.error("each model must have a distinct path")
    models = [(str(path), Model(str(path))) for path in paths]
    arms = tuple(product(models, args.patience))
    results: list[dict[str, Any]] = []
    reverse = False
    with args.output.open("x", encoding="utf-8") as report, WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        for voice_index in args.voice or range(len(_VOICES)):
            for case in cases(synthesize, _VOICES[voice_index]):
                if args.case and case.name not in args.case:
                    continue
                for (label, model), patience in reversed(arms) if reverse else arms:
                    result = trial(
                        model, synthesize, case, patience, use_saved_patience=args.use_saved_patience
                    ) | {
                        "voice_index": voice_index,
                        "model": label,
                    }
                    results.append(result)
                    report.write(json.dumps(result) + "\n")
                    report.flush()
                reverse = not reverse
    for (label, _), patience in arms:
        rows = [row for row in results if row["patience_ms"] == patience and row["model"] == label]
        clocks = [row["received_clock_opening"] for row in rows if row["case"] == "clock"]
        words = [row["first_word_packet_ms"] for row in clocks if row and row["verified"]]
        print(
            json.dumps(
                {
                    "model": label,
                    "patience_ms": patience,
                    "one_complete_turn": sum(row["complete_in_one_turn"] for row in rows),
                    "total": len(rows),
                    "readbacks": sum(row["readbacks"] for row in rows),
                    "clock_first_word_packet_ms": stats(words) if words else None,
                }
            )
        )


if __name__ == "__main__":
    main()
