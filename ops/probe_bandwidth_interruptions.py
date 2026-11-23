"""Replay the preserved synthetic interruption cases through Bandwidth phone audio."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
from queue import Empty, SimpleQueue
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


_JITTER_SECONDS = (0.0, 0.005, 0.017, -0.004)
_MATCHED_ECHO_LEAD_BYTES = 1920
_ECHO_PACKET_BYTES = 160
_REPLACEMENT_REPLY = "I heard your correction. The next step is to check the new date."


def _schedule_echo(prefix, mode):
    """Insert a 20 ms gap and skip a packet at fixed points in submitted audio."""
    packet = _ECHO_PACKET_BYTES
    silence = b"\xff" * packet
    early, late = 8 * packet, 22 * packet
    if mode == "lag-then-catch-up":
        return prefix[:early] + silence + prefix[early : late - packet] + prefix[late:]
    if mode == "jump-then-hold":
        return prefix[:early] + prefix[early + packet : late + packet] + silence + prefix[late + packet :]
    if mode != "steady":
        raise ValueError("fixed-echo-schedule")
    return prefix


def reply_boundary(original, replacement, before_clear, after_clear, clears):
    """Identify the ordered audio received across a local carrier boundary."""
    if original and replacement and (original.startswith(replacement) or replacement.startswith(original)):
        raise ValueError("fixture-replies-must-have-distinct-audio")
    if (
        clears == 1
        and before_clear
        and original.startswith(before_clear)
        and replacement
        and after_clear == replacement
    ):
        return "cleared-after-submission", len(before_clear)
    if not clears and replacement and before_clear == replacement and not after_clear:
        return "cancelled-before-submission", 0
    if not clears and original and not replacement and before_clear == original and not after_clear:
        return "original-reply-complete", len(before_clear)
    return "unverified-reply-boundary", None


def trial(
    model,
    synthesize,
    opening,
    case,
    stimulus,
    *,
    during_render=False,
    return_echo=False,
    fixed_echo=None,
    finish_reply=False,
    jitter=False,
    matched_prefix=False,
    decoder_factory=None,
    readback_decoder=None,
    compare_readback_opening=False,
    restatement=None,
    second_restatement=None,
    return_readback_ms=None,
    overlap_readback_ms=None,
    clip_returned_readback=False,
    before_stimulus=None,
    should_restate=None,
    track_admission=False,
    expected_first_reply=None,
    capture_followup=False,
    replacement_reply=None,
    playback_observer=None,
    playback_lead_packets=0,
    reply_text=REPLY,
):
    from probe_phone_echo import mixed
    from websockets.exceptions import ConnectionClosed

    if second_restatement is not None and (restatement is None or should_restate is None):
        raise ValueError("second-restatement-requires-first-and-prompt-gate")

    fixture = BandwidthVoiceTests()
    fixture.setUp()
    fixture.model.plan = {"reply": reply_text, "action": None}
    first_audio, audio_after_clear, stop = Event(), Event(), Event()
    first_rendered, release_render = Event(), Event()
    events = {"audio": 0, "clear": 0}
    clips: list[tuple[str, str]] = []
    first_clip = b""
    next_clip = b""
    next_reply = None
    followup_clips = []
    restatement_attempts = []
    capture_readback = (
        capture_followup
        or replacement_reply is not None
        or readback_decoder is not None
        or restatement is not None
        or return_readback_ms is not None
    )
    received_first = bytearray()
    received_after_clear = bytearray()
    first_reply_packets = []
    clear_receipts = []
    returned: SimpleQueue[bytes] = SimpleQueue()
    fixed_return = b""
    fixed_prefix = b""
    returned_samples = 0
    presented_stimulus = sha256()
    resumed_input_at = None
    restatement_sent_at = None
    readback_complete_at = None
    restatement_reply_at = None
    returned_readback = None
    receive_frame = bandwidth_speech_host._Call.receive

    def release_at_speech(call, frame):
        receive_frame(call, frame)
        if first_rendered.is_set() and call.capture is not None and call.capture.watch:
            release_render.set()

    def render(reply, token):
        nonlocal first_clip, next_clip, next_reply
        clip = synthesize(reply, token)
        if not clips:
            first_clip = clip
            if replacement_reply is not None:
                fixture.model.plan = {"reply": replacement_reply, "action": None}
        elif capture_readback and not next_clip:
            next_clip = clip
            next_reply = reply["text"]
        if clips and capture_readback:
            followup_clips.append((reply["text"], clip))
        clips.append((reply["text"], sha256(clip).hexdigest()))
        if during_render and len(clips) == 1:
            first_rendered.set()
            if not release_render.wait(6):
                raise TimeoutError("fixture-caller-onset-timeout")
        return clip

    def receive(client):
        nonlocal readback_complete_at, restatement_reply_at
        while not stop.is_set():
            try:
                message = json.loads(client.recv(timeout=0.1))
            except TimeoutError:
                continue
            except ConnectionClosed:
                return
            if message["eventType"] == "playAudio":
                payload = base64.b64decode(message["media"]["payload"], validate=True)
                if playback_observer is not None:
                    playback_observer("audio", payload)
                if not events["clear"]:
                    received_first.extend(payload)
                    if "resume_byte" in case:
                        first_reply_packets.append(time.monotonic())
                    if return_echo and "resume_byte" in case:
                        for offset in range(0, len(payload), 160):
                            returned.put(payload[offset : offset + 160])
                else:
                    if capture_readback:
                        received_after_clear.extend(payload)
                        if next_clip and len(received_after_clear) == len(next_clip):
                            readback_complete_at = time.monotonic()
                        if restatement_sent_at is not None and restatement_reply_at is None:
                            restatement_reply_at = time.monotonic()
                    audio_after_clear.set()
                events["audio"] += 1
                first_audio.set()
            elif message["eventType"] == "clear":
                clear_receipts.append(time.monotonic())
                if playback_observer is not None:
                    playback_observer("clear", None)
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
            fixture.stream_speech(
                decoder_factory or (lambda: OfflineRecognizer(model, include_word_confidence=True)),
                render,
                readback_decoder=readback_decoder,
                compare_readback_opening=compare_readback_opening,
            ) as (
                host,
                client,
            ),
            ThreadPoolExecutor(1) as pool,
        ):
            began = time.monotonic()

            def send(pcmu, *, resume_byte=None, verify_return=False, track_stimulus=False):
                nonlocal supplied, sequence, resumed_input_at, returned_samples
                for offset in range(0, len(pcmu), 160):
                    packet = pcmu[offset : offset + 160]
                    if verify_return:
                        assert received_first[offset : offset + len(packet)] == packet
                    sequence += 1
                    if track_stimulus and offset < len(fixed_return):
                        echo = fixed_return[offset : offset + 160]
                        returned_samples += len(echo)
                        packet = mixed(echo, packet, fixed_echo[1])
                    elif resume_byte is not None and return_echo and not events["clear"]:
                        try:
                            echo = returned.get_nowait().ljust(160, b"\xff")
                        except Empty:
                            pass
                        else:
                            returned_samples += len(echo)
                            packet = mixed(echo, packet, 0.35)
                    if offset == resume_byte:
                        resumed_input_at = time.monotonic()
                        if playback_observer is not None:
                            playback_observer("caller-onset", None)
                    if track_stimulus:
                        presented_stimulus.update(packet)
                    client.send(media_frame(sequence, packet))
                    supplied += len(packet)
                    offset_seconds = _JITTER_SECONDS[sequence % len(_JITTER_SECONDS)] if jitter else 0
                    time.sleep(max(0, began + supplied / 8000 + offset_seconds - time.monotonic()))

            def send_restatement(pcmu, prompt_audio, prompt_text):
                restatement_attempts.append(
                    {
                        "first_sample": supplied * 2,
                        "end_sample": (supplied + len(pcmu)) * 2,
                        "pcmu_sha256": sha256(pcmu).hexdigest(),
                        "prompt_received_sha256": sha256(prompt_audio).hexdigest(),
                        "prompt_text": prompt_text,
                    }
                )
                send(pcmu)

            reader = pool.submit(receive, client)
            try:
                send(quiet * 18 + opening + quiet * 35)
                ready = first_rendered if during_render else first_audio
                while not ready.is_set() and time.monotonic() - began < 7:
                    send(quiet)
                assert ready.is_set(), host.report
                send(quiet * playback_lead_packets)
                if fixed_echo:
                    echo_bytes = fixed_echo[0] * 8
                    while len(received_first) < echo_bytes and time.monotonic() - began < 8:
                        send(quiet)
                    fixed_prefix = bytes(received_first[:echo_bytes])
                    assert len(fixed_prefix) == echo_bytes
                    fixed_return = _schedule_echo(fixed_prefix, fixed_echo[2])
                if matched_prefix:
                    assert first_clip.startswith(stimulus)
                    if not during_render:
                        while len(received_first) < _MATCHED_ECHO_LEAD_BYTES and time.monotonic() - began < 7:
                            send(quiet)
                        assert len(received_first) >= _MATCHED_ECHO_LEAD_BYTES
                    sent_before_stimulus = len(received_first)
                    assert bool(sent_before_stimulus) != during_render
                if before_stimulus is not None:
                    before_stimulus(supplied)
                send(
                    stimulus,
                    resume_byte=case.get("resume_byte"),
                    verify_return=matched_prefix and not during_render,
                    track_stimulus=True,
                )
                released_with_capture = release_render.is_set()
                release_render.set()
                send(quiet * (150 if matched_prefix else 60))
                if finish_reply:
                    deadline = time.monotonic() + len(first_clip) / 8000 + 1
                    while not events["clear"] and len(received_first) < len(
                        next_clip if replacement_reply is not None and next_clip else first_clip
                    ):
                        assert time.monotonic() < deadline, "uncleared first reply did not finish"
                        send(quiet)
                if capture_readback and events["clear"]:
                    deadline = time.monotonic() + 3
                    while not audio_after_clear.is_set() and time.monotonic() < deadline:
                        send(quiet)
                    deadline = time.monotonic() + len(next_clip) / 8000 + 1
                    while len(received_after_clear) < len(next_clip) and time.monotonic() < deadline:
                        send(quiet)
                    delivered = next_clip and received_after_clear == next_clip
                    if return_readback_ms is not None and delivered:
                        send(quiet * ((return_readback_ms + 19) // 20))
                        echo = bytes(received_after_clear)
                        caller = b""
                        if overlap_readback_ms is not None:
                            offset = overlap_readback_ms * 8
                            assert offset < len(echo) and restatement is not None
                            caller = b"\xff" * offset + restatement
                            echo = echo.ljust(len(caller), b"\xff")
                        returned_readback = mixed(echo, caller, 0.55, clipped=clip_returned_readback)
                        if overlap_readback_ms is None:
                            send(returned_readback)
                        else:
                            send(returned_readback[:offset])
                            restatement_sent_at = time.monotonic()
                            send_restatement(returned_readback[offset:], next_clip, next_reply)
                        send(quiet * 62)
                    if (
                        restatement is not None
                        and delivered
                        and overlap_readback_ms is None
                        and (should_restate is None or should_restate(next_reply))
                    ):
                        # Separate the fresh caller turn from the readback's echo tail.
                        send(quiet * 24)
                        restatement_sent_at = time.monotonic()
                        send_restatement(restatement, next_clip, next_reply)
                    if restatement_sent_at is not None:
                        deadline = time.monotonic() + 3
                        while restatement_reply_at is None and time.monotonic() < deadline:
                            send(quiet)
                    if second_restatement is not None and len(restatement_attempts) == 1:
                        # A second input must follow another complete repeat request.
                        if len(followup_clips) >= 2 and should_restate(followup_clips[1][0]):
                            second_prompt = followup_clips[1][1]
                            expected = next_clip + second_prompt
                            deadline = time.monotonic() + len(second_prompt) / 8000 + 1
                            while len(received_after_clear) < len(expected) and time.monotonic() < deadline:
                                send(quiet)
                            if received_after_clear == expected:
                                send(quiet * 24)
                                send_restatement(second_restatement, second_prompt, followup_clips[1][0])
                                deadline = time.monotonic() + 3
                                while (
                                    len(received_after_clear) == len(expected) and time.monotonic() < deadline
                                ):
                                    send(quiet)
                client.send(json.dumps(stream_event("stop")))
                assert host.done.wait(4)
            finally:
                release_render.set()
                stop.set()
                reader.result(timeout=4)
        assert host.report["outcome"] == "carrier-stop", host.report
        assert clips[0][0] == reply_text, f"fixture-opening-response: {clips[0][0]}"
        assert fixture.actions() == [] and fixture.payloads == []
        expected_audio = first_clip if expected_first_reply is None else expected_first_reply(first_clip)
        assert len(expected_audio) == len(first_clip)
        if replacement_reply is None:
            assert expected_audio.startswith(received_first), (
                "first reply changed order or repeated before clear"
            )
        with fixture.store.db() as db:
            rows = db.execute("SELECT role,content,event_id FROM messages ORDER BY id").fetchall()
        assert all(row["role"] == "user" for row in rows)
        overlap: dict[str, object] = {}
        if matched_prefix:
            overlap["actual_reply_samples_received_before_stimulus"] = sent_before_stimulus
        first = host.report["timing"][0]
        if during_render:
            overlap.update(
                {
                    "render_released_with_capture": released_with_capture,
                    "first_reply_submitted_samples": first["submitted_samples"],
                    "first_audio_hold_ms": first.get("first_audio_hold_ms"),
                    "released_after_backchannel": first.get("released_after_backchannel", False),
                }
            )
        if resumed_input_at is not None:
            after = [at for at in first_reply_packets if at >= resumed_input_at]
            gaps = [(right - left) * 1000 for left, right in zip(after, after[1:])]
            overlap.update(
                first_reply_packets_received_after_continuation=len(after),
                largest_reply_packet_gap_ms=max(gaps, default=None),
                last_old_packet_after_continuation_ms=(after[-1] - resumed_input_at) * 1000
                if after
                else None,
                continuation_send_to_clear_received_ms=(clear_receipts[0] - resumed_input_at) * 1000
                if clear_receipts
                else None,
                returned_samples=returned_samples,
                yielded_after_backchannel=first.get("yielded_after_backchannel", False),
            )
        evidence = {
            "case": case["case"],
            "expected_interrupt": case["expected_interrupt"],
            "diagnostic": case.get("diagnostic", False),
            "input_pcm16_sha256": case["sha256"],
            "phone_pcmu_sha256": sha256(stimulus).hexdigest(),
            "presented_stimulus_sha256": presented_stimulus.hexdigest(),
            "fixed_echo_sha256": sha256(fixed_return).hexdigest() if fixed_return else None,
            "fixed_echo_prefix_sha256": sha256(fixed_prefix).hexdigest() if fixed_prefix else None,
            "reply_audio_sha256": clips[0][1],
            "received_before_clear_samples": len(received_first),
            "received_before_clear_sha256": sha256(received_first).hexdigest(),
            "first_reply_complete": received_first == expected_audio,
            "observed_interrupt": events["clear"] > 0,
            "clear_events": events["clear"],
            "submitted_audio_chunks": events["audio"],
            "owner_turns": len(rows),
            "fixture_transcripts": [row["content"] for row in rows],
            "transcript_readbacks": sum(
                row["kind"] in {"transcript-readback", "candidate-readback"} and row["submitted_samples"] > 0
                for row in host.report["timing"]
            ),
            "clearer_restatement_prompts": sum(
                row["kind"] == "transcript-readback"
                and row.get("unclear_restatement", False)
                and row["submitted_samples"] > 0
                for row in host.report["timing"]
            ),
            "candidate_readbacks": [
                {
                    name: row.get(name)
                    for name in ("readback_check_ms", "first_submission_ms", "submitted_samples")
                }
                for row in host.report["timing"]
                if row["kind"] == "candidate-readback"
            ],
            "opening_comparisons": [
                {
                    name: row.get(name)
                    for name in ("opening_comparison", "readback_check_ms", "kind", "submitted_samples")
                }
                for row in host.report["timing"]
                if "opening_comparison" in row
            ],
            "readback_audio_complete": bool(next_clip and received_after_clear[: len(next_clip)] == next_clip)
            if capture_readback
            else None,
            "readback_audio_ms": len(next_clip) / 8 if next_clip else None,
            "returned_readback_sha256": sha256(returned_readback).hexdigest() if returned_readback else None,
            "overlap_readback_ms": overlap_readback_ms,
            "restatement_sent": restatement_sent_at is not None,
            "restatement_attempts": restatement_attempts,
            "readback_end_to_fresh_reply_ms": (restatement_reply_at - readback_complete_at) * 1000
            if restatement_reply_at is not None and readback_complete_at is not None
            else None,
            "recognition_recoveries": host.report["recognition_recoveries"],
            "echo": host.report.get("echo"),
            "interruptions": host.report["interruptions"],
        } | overlap
        if replacement_reply is not None:
            grade, original_samples = reply_boundary(
                expected_audio, next_clip, received_first, received_after_clear, events["clear"]
            )
            interrupted = grade in {"cancelled-before-submission", "cleared-after-submission"}
            evidence.update(
                reply_boundary=grade,
                original_audio_samples=original_samples,
                replacement_audio_sha256=sha256(next_clip).hexdigest() if next_clip else None,
                replacement_audio_complete=interrupted,
                observed_interrupt=interrupted,
            )
        if track_admission:
            evidence["fixture_event_ids"] = [row["event_id"] for row in rows]
        return evidence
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


def matched_origins(model, repeat, *, jitter):
    """Play identical PCMU before any reply or after those bytes actually arrived."""
    with WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        prefix = synthesize({"text": REPLY, "voice": {}}, Cancellation())[:8000]
        assert len(prefix) == 8000
        records = []
        for _ in range(repeat):
            for name, during_render in (("returned-playback", False), ("independent-before-playback", True)):
                case = {"case": name, "expected_interrupt": during_render, "sha256": None}
                records.append(
                    trial(
                        model,
                        synthesize,
                        opening,
                        case,
                        prefix,
                        during_render=during_render,
                        finish_reply=True,
                        jitter=jitter,
                        matched_prefix=True,
                    )
                )
    assert {row["phone_pcmu_sha256"] for row in records} == {sha256(prefix).hexdigest()}
    assert len({row["reply_audio_sha256"] for row in records}) == 1
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path)
    parser.add_argument(
        "--matched-origins", action="store_true", help="Use identical reply bytes before and after playback"
    )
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
    parser.add_argument(
        "--verify-render-replacement",
        action="store_true",
        help="Use distinct replies to verify cancellation or a carrier clear",
    )
    parser.add_argument(
        "--playing-onset",
        action="store_true",
        help="Time the first voiced input frame while the first reply is already playing",
    )
    parser.add_argument(
        "--finish-reply",
        action="store_true",
        help="Let an uncleared first reply finish and verify its complete audio",
    )
    parser.add_argument("--return-echo", action="store_true", help="Return a quiet copy of received packets")
    parser.add_argument(
        "--jitter", action="store_true", help="Vary packet arrival timing while preserving order"
    )
    parser.add_argument(
        "--backchannel-impulse", action="store_true", help="Add a short click after a backchannel"
    )
    args = parser.parse_args()
    if (args.backchannel_gap or args.backchannel_impulse) and not args.during_render:
        parser.error("Backchannel continuations require --during-render")
    if args.playing_onset and args.during_render:
        parser.error("--playing-onset requires an already playing reply")
    if args.verify_render_replacement and not (args.during_render and args.finish_reply):
        parser.error("--verify-render-replacement requires --during-render and --finish-reply")
    if args.matched_origins:
        if (
            args.waveforms
            or args.case
            or args.decode_ms != 100
            or args.during_render
            or args.playing_onset
            or args.backchannel_gap
            or args.backchannel_impulse
            or args.return_echo
            or args.finish_reply
        ):
            parser.error("--matched-origins uses its own waveforms and playback setup")
    elif args.waveforms is None:
        parser.error("--waveforms is required outside the matched comparison")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    if args.matched_origins:
        print(
            json.dumps(
                {
                    "evidence": "identical synthetic PCMU, actual loopback carrier boundary, real Vosk and SAPI",
                    "implementation": "wheel" if ".whl" in bandwidth_speech_host.__file__ else "source",
                    "jitter_seconds": _JITTER_SECONDS if args.jitter else (),
                    "trials": matched_origins(model, args.repeat, jitter=args.jitter),
                    "spending_usd": 0,
                    "live_requests": 0,
                }
            )
        )
        return
    preserved = [(case, phone(data)) for case, data in load_cases(args.waveforms)]
    rows = [(case, data) for case, data in preserved if not args.case or case["case"] in args.case]
    if not rows or args.case and {case["case"] for case, _ in rows} != set(args.case):
        parser.error("Supply case names from the preserved synthetic waveform manifest")
    if args.playing_onset:
        rows = [(case | {"resume_byte": voiced_extent(data)[0]}, data) for case, data in rows]
    with (
        WindowsPhoneSynthesizer() as synthesize,
        patch.object(bandwidth_speech_host, "_FRAME_SAMPLES", args.decode_ms * 16),
    ):
        synthesize.prepare()
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        if args.backchannel_gap or args.backchannel_impulse:
            backchannel = next(data for case, data in preserved if case["case"] == "backchannel")
            correction = synthesize(
                {
                    "text": "Actually, Friday this week, same time.",
                    "voice": {"voice_id": "sapi:Microsoft Zira Desktop"},
                },
                Cancellation(),
            )
            rows.extend(backchannel_continuations(backchannel, correction, args.backchannel_gap or ()))
            if args.backchannel_impulse:
                _, end = voiced_extent(backchannel)
                resume_byte = end + 600 * 8
                click = (b"\x4f\xcf" * 40).ljust(160, b"\xff")
                rows.append(
                    (
                        {
                            "case": "backchannel-then-impulse",
                            "expected_interrupt": False,
                            "sha256": None,
                            "resume_byte": resume_byte,
                        },
                        backchannel[:end] + b"\xff" * (600 * 8) + click + b"\xff" * (8000 // 2),
                    )
                )
        records = [
            trial(
                model,
                synthesize,
                opening,
                case,
                stimulus,
                during_render=args.during_render,
                return_echo=args.return_echo,
                finish_reply=args.finish_reply,
                jitter=args.jitter,
                replacement_reply=_REPLACEMENT_REPLY if args.verify_render_replacement else None,
            )
            for _ in range(args.repeat)
            for case, stimulus in rows
        ]
    scored = [row for row in records if not row["diagnostic"]]
    stability_samples = getattr(bandwidth_speech_host, "_BACKCHANNEL_STABILITY_SAMPLES", args.decode_ms * 16)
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
                "backchannel_stability_ms": stability_samples / 16,
                "during_render": args.during_render,
                "playing_onset": args.playing_onset,
                "finish_reply": args.finish_reply,
                "return_echo": args.return_echo,
                "jitter_seconds": _JITTER_SECONDS if args.jitter else (),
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
    if args.verify_render_replacement and any(
        row["reply_boundary"] == "unverified-reply-boundary"
        or row["expected_interrupt"] != row["observed_interrupt"]
        or row["owner_turns"] != 1 + int(row["expected_interrupt"])
        for row in scored
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
