"""Replay the preserved synthetic interruption cases through Bandwidth phone audio."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
from threading import Event
import time
from unittest.mock import patch

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.audio import decode_mulaw
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_voice_faults import phone
from probe_voice_interruptions import REPLY, load_cases, stats
from test_pilot_bandwidth_voice import BandwidthVoiceTests, media_frame, stream_event


def trial(model, synthesize, opening, case, stimulus, *, during_render=False):
    from websockets.exceptions import ConnectionClosed

    fixture = BandwidthVoiceTests()
    fixture.setUp()
    fixture.model.plan = {"reply": REPLY, "action": None}
    first_audio, stop = Event(), Event()
    first_rendered, release_render = Event(), Event()
    events = {"audio": 0, "clear": 0}
    clips = []
    first_reply_packets = []
    resumed_input_at = None
    receive_frame = bandwidth_speech_host._Call.receive

    def release_at_speech(call, frame):
        receive_frame(call, frame)
        if first_rendered.is_set() and call.capture is not None and call.capture.watch:
            release_render.set()

    def render(reply, token):
        clip = synthesize(reply, token)
        clips.append((reply["text"], sha256(clip).hexdigest()))
        if during_render and len(clips) == 1:
            first_rendered.set()
            if not release_render.wait(6):
                raise TimeoutError("fixture-caller-onset-timeout")
        return clip

    def receive(client):
        while not stop.is_set():
            try:
                message = json.loads(client.recv(timeout=0.1))
            except TimeoutError:
                continue
            except ConnectionClosed:
                return
            if message["eventType"] == "playAudio":
                if not events["clear"] and "resume_byte" in case:
                    first_reply_packets.append(time.monotonic())
                events["audio"] += 1
                first_audio.set()
            elif message["eventType"] == "clear":
                events["clear"] += 1

    quiet = b"\xff" * 160
    supplied = sequence = 0
    boundary = (
        patch.object(bandwidth_speech_host._Call, "receive", release_at_speech)
        if during_render
        else nullcontext()
    )
    try:
        with (
            boundary,
            fixture.stream_speech(lambda: OfflineRecognizer(model), render) as (host, client),
            ThreadPoolExecutor(1) as pool,
        ):
            began = time.monotonic()

            def send(pcmu, *, resume_byte=None):
                nonlocal supplied, sequence, resumed_input_at
                for offset in range(0, len(pcmu), 160):
                    packet = pcmu[offset : offset + 160]
                    sequence += 1
                    if offset == resume_byte:
                        resumed_input_at = time.monotonic()
                    client.send(media_frame(sequence, packet))
                    supplied += len(packet)
                    time.sleep(max(0, began + supplied / 8000 - time.monotonic()))

            reader = pool.submit(receive, client)
            try:
                send(quiet * 18 + opening + quiet * 35)
                ready = first_rendered if during_render else first_audio
                while not ready.is_set() and time.monotonic() - began < 7:
                    send(quiet)
                assert ready.is_set(), host.report
                send(stimulus, resume_byte=case.get("resume_byte"))
                released_with_capture = release_render.is_set()
                release_render.set()
                send(quiet * 60)
                client.send(json.dumps(stream_event("stop")))
                assert host.done.wait(4)
            finally:
                release_render.set()
                stop.set()
                reader.result(timeout=4)
        assert host.report["outcome"] == "carrier-stop", host.report
        assert clips[0][0] == REPLY, clips[0][0]
        assert fixture.actions() == [] and fixture.payloads == []
        with fixture.store.db() as db:
            rows = db.execute("SELECT role,content FROM messages ORDER BY id").fetchall()
        assert all(row["role"] == "user" for row in rows)
        overlap = {}
        if during_render:
            first = host.report["timing"][0]
            overlap = {
                "render_released_with_capture": released_with_capture,
                "first_reply_submitted_samples": first["submitted_samples"],
                "first_audio_hold_ms": first.get("first_audio_hold_ms"),
                "released_after_backchannel": first.get("released_after_backchannel", False),
            }
        if resumed_input_at is not None:
            overlap["first_reply_packets_received_after_continuation"] = sum(
                at >= resumed_input_at for at in first_reply_packets
            )
        return {
            "case": case["case"],
            "expected_interrupt": case["expected_interrupt"],
            "diagnostic": case.get("diagnostic", False),
            "input_pcm16_sha256": case["sha256"],
            "phone_pcmu_sha256": sha256(stimulus).hexdigest(),
            "reply_audio_sha256": clips[0][1],
            "observed_interrupt": events["clear"] > 0,
            "clear_events": events["clear"],
            "submitted_audio_chunks": events["audio"],
            "owner_turns": len(rows),
            "fixture_transcripts": [row["content"] for row in rows],
            "echo": host.report.get("echo"),
            "interruptions": host.report["interruptions"],
        } | overlap
    finally:
        fixture.doCleanups()


def voiced_extent(pcmu):
    voiced = []
    for start in range(0, len(pcmu), 160):
        chunk = decode_mulaw(pcmu[start : start + 160])
        if sum(sample**2 for sample in chunk) >= len(chunk) * 300**2:
            voiced.append(start)
    return voiced[0], voiced[-1] + 160


def backchannel_continuations(backchannel, correction, gaps):
    _, end = voiced_extent(backchannel)
    start, _ = voiced_extent(correction)
    for gap_ms in gaps:
        stimulus = backchannel[:end] + b"\xff" * (gap_ms * 8) + correction[start:]
        yield (
            {
                "case": f"backchannel-then-friday-{gap_ms}ms",
                "expected_interrupt": True,
                "sha256": None,
                "resume_byte": end + gap_ms * 8,
            },
            stimulus,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--case", action="append", help="Replay only a named case; repeatable")
    parser.add_argument("--decode-ms", choices=(40, 100), type=int, default=100)
    parser.add_argument("--repeat", choices=range(1, 4), type=int, default=1)
    parser.add_argument(
        "--backchannel-gap",
        type=int,
        choices=range(120, 681, 120),
        action="append",
        help="Add synthetic backchannel followed by a Friday correction at this gap in ms",
    )
    parser.add_argument(
        "--during-render",
        action="store_true",
        help="Release the already rendered first reply at caller onset",
    )
    args = parser.parse_args()
    if args.backchannel_gap and not args.during_render:
        parser.error("--backchannel-gap requires --during-render")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    preserved = [(case, phone(data)) for case, data in load_cases(args.waveforms)]
    rows = [(case, data) for case, data in preserved if not args.case or case["case"] in args.case]
    if not rows or args.case and {case["case"] for case, _ in rows} != set(args.case):
        parser.error("Supply case names from the preserved synthetic waveform manifest")
    with (
        WindowsPhoneSynthesizer() as synthesize,
        patch.object(bandwidth_speech_host, "_FRAME_SAMPLES", args.decode_ms * 16),
    ):
        synthesize.prepare()
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        if args.backchannel_gap:
            backchannel = next(data for case, data in preserved if case["case"] == "backchannel")
            correction = synthesize(
                {
                    "text": "Actually, Friday this week, same time.",
                    "voice": {"voice_id": "sapi:Microsoft Zira Desktop"},
                },
                Cancellation(),
            )
            rows.extend(backchannel_continuations(backchannel, correction, args.backchannel_gap))
        records = [
            trial(model, synthesize, opening, case, stimulus, during_render=args.during_render)
            for _ in range(args.repeat)
            for case, stimulus in rows
        ]
    scored = [row for row in records if not row["diagnostic"]]
    times = [
        row["interruptions"][0]["estimated_onset_to_clear_ms"]
        for row in scored
        if row["expected_interrupt"] and row["interruptions"]
    ]
    print(
        json.dumps(
            {
                "evidence": "synthetic PCMU, actual loopback carrier boundary, real Vosk and SAPI",
                "implementation": "wheel" if ".whl" in bandwidth_speech_host.__file__ else "source",
                "decode_ms": args.decode_ms,
                "during_render": args.during_render,
                "positive": sum(row["expected_interrupt"] for row in scored),
                "negative": sum(not row["expected_interrupt"] for row in scored),
                "missed": sum(row["expected_interrupt"] and not row["observed_interrupt"] for row in scored),
                "false": sum(not row["expected_interrupt"] and row["observed_interrupt"] for row in scored),
                "correct_onset_to_clear_ms": stats(times) if times else None,
                "trials": records,
                "spending_usd": 0,
                "live_requests": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
