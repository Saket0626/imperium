"""Replay one whole synthetic Calendar conversation over signed local phone audio."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import struct
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

from benchmark_voice_replies import ObservedReasoner
from imperium.pilot import bandwidth_speech_host, voice_evaluation
from imperium.pilot.audio import decode_mulaw
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.reasoning import Cancellation, ChatReasoner
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from grade_voice_render import grade_phone_packets
from probe_bandwidth_interruptions import backchannel_continuations
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases
from test_pilot_bandwidth_voice import BandwidthVoiceTests


_INPUTS = {
    b"\xa0": "Schedule radio practice Thursday this week from three P M to four P M.",
    b"\x83": "Wait.",
    b"\x90": "Actually, Friday this week, same time.",
    b"\x86": "What time is it?",
    b"\x84": "Any update on radio practice?",
}
_TRANSCRIPTS = (
    "schedule radio practice thursday this week from three pm to four pm",
    "wait actually friday this week same time",
    "what time is it",
    "any update on radio practice",
)
_OPENINGS = (
    ("original-review", "i've saved the proposal"),
    ("replacement-review", "here's the proposed action"),
    ("work-progress", "i'm still working"),
    ("clock-during-work", "it's twelve"),
    ("verified-status", "google calendar last confirmed"),
)
_PENDING_INPUT = "Preview style Butler."
_PENDING_CORRECTION = "Wait, actually, Friday of that week."


def trial(
    model,
    synthesize,
    input_audio,
    analysis,
    *,
    acknowledged_correction=False,
    resume_during_reply=False,
    progress_audio_ms=0,
    before_review=False,
    clock_before_progress=False,
    reasoner=None,
):
    case = BandwidthVoiceTests()
    case.setUp(now=datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp())
    try:
        if reasoner is not None:
            case.pilot.reasoner = reasoner
        case.store.set_preferences(
            "owner",
            {
                "communication": {
                    "voice": {"voice_id": "sapi:Microsoft David Desktop"},
                    "analysis": {"enabled": True, "provider": "hume-expression"},
                }
            },
        )
        transcripts = _TRANSCRIPTS
        if before_review:
            transcripts = ("preview style butler", "wait actually friday of that week", *_TRANSCRIPTS[2:])
        elif acknowledged_correction:
            transcripts = (_TRANSCRIPTS[0], "mmm actually friday this week same time", *_TRANSCRIPTS[2:])
        return case.stream_calendar_work(
            acknowledged_correction=acknowledged_correction,
            resume_during_reply=resume_during_reply,
            before_review=before_review,
            clock_before_progress=clock_before_progress,
            rcs_review=before_review,
            native=SimpleNamespace(
                analysis=analysis,
                decoder=OfflineRecognizer(model, include_word_confidence=True),
                synthesize=synthesize,
                audio=input_audio,
                transcripts=transcripts,
                progress_audio_samples=progress_audio_ms * 8,
                reasoning_timeout=70 if reasoner is not None else 5,
            ),
        )
    finally:
        case.doCleanups()


def reconstruct(wire):
    """Rebuild an illustrative client mix from the saved send/receipt times."""
    origin, first_kind, first_input = wire[0]
    assert first_kind == "inbound"
    caller: list[int] = []
    assistant: list[int] = []

    def place(track, index, data):
        assert len(track) <= index
        track.extend([0] * (index - len(track)))
        track.extend(
            sample
            for offset in range(0, len(data), 8000)
            for sample in decode_mulaw(data[offset : offset + 8000])
        )

    for when, event, data in wire:
        at = round((when - origin) * 8000)
        if event == "inbound":
            place(caller, max(at, len(caller)), data)
        elif event == "playAudio":
            place(assistant, max(at, len(assistant)), data)
        elif event == "clear":
            del assistant[at:]
        else:
            raise ValueError("unknown-work-audio-event")
    assert assistant[: len(first_input)] == [0] * len(first_input)
    length = max(len(caller), len(assistant))
    caller.extend([0] * (length - len(caller)))
    assistant.extend([0] * (length - len(assistant)))
    mono = [(a + b) // 2 for a, b in zip(caller, assistant, strict=True)]
    pcm = struct.pack(
        "<" + "h" * (length * 2),
        *[
            value
            for index, sample in enumerate(mono)
            for value in (sample, (sample + mono[min(index + 1, length - 1)]) // 2)
        ],
    )
    boundary = len(first_input) * 4
    return pcm[:boundary], pcm[boundary:]


def contract(result):
    receipt = result["receipt"]
    record = receipt["data"]
    return {
        "replies": [row["text"] for row in result["replies"]],
        "follow_up": result["follow_up"],
        "verified": receipt["verified"],
        "event": {key: record[key] for key in ("summary", "calendar_id", "start", "end", "attendees")},
        "writes_to_fixture": result["calendar_writes"],
    }


def complete_waveforms(result):
    starts, wire = result["reply_starts"], result["wire"]
    return [
        None
        if reply["cleared"]
        else b"".join(data for _, kind, data in wire[begin:end] if kind == "playAudio")
        for begin, end, reply in zip(starts, starts[1:] + [len(wire)], result["replies"], strict=True)
    ]


def inspect_pair(results, *, expected_clears):
    off, adjusted = (results[key] for key in ("analysis-off", "fixture-analysis"))
    assert contract(off) == contract(adjusted)
    assert off["clear_submissions"] == adjusted["clear_submissions"] == expected_clears
    assert off["playback_evidence"] == adjusted["playback_evidence"] == "unavailable"
    assert off["replies"][-1]["speed"] == adjusted["replies"][-1]["speed"] == 1.0
    saved_receipt_waveform = complete_waveforms(off)[-1]
    assert saved_receipt_waveform and saved_receipt_waveform == complete_waveforms(adjusted)[-1]
    for neutral, active in zip(off["replies"], adjusted["replies"], strict=True):
        intended_ratio = active["samples"] / neutral["samples"]
        assert neutral["speed"] == 1 and active["speed"] in {0.9, 1.0}
        assert neutral["cleared"] == active["cleared"]
        if not active["cleared"]:
            if active["speed"] == 0.9:
                assert 1.02 <= intended_ratio <= 1.35
            else:
                assert intended_ratio == 1
    assert any(reply["speed"] == 0.9 and not reply["cleared"] for reply in adjusted["replies"])


def inspect_faults(results, *, expected_clears):
    neutral = results["analysis-off"]
    waveforms = complete_waveforms(neutral)
    for result in results.values():
        assert contract(result) == contract(neutral)
        assert result["clear_submissions"] == expected_clears
        assert result["playback_evidence"] == "unavailable"
        assert all(reply["speed"] == 1.0 for reply in result["replies"])
        assert complete_waveforms(result) == waveforms


def listening_bundle(root, results, *, expected_clears):
    inspect_pair(results, expected_clears=expected_clears)
    pair = secrets.token_hex(12)
    variants: list[dict[str, str]] = []
    pair_spec = {
        "id": pair,
        "title": "Calendar correction and follow-up",
        "task": "Move Radio practice from Thursday to Friday. A fresh SMS review is approved off-mic.",
        "variants": variants,
    }
    order = list(results)
    secrets.SystemRandom().shuffle(order)
    captures = []
    for condition, label in zip(order, ("A", "B"), strict=True):
        trial_result = results[condition]
        prefix, remainder = reconstruct(trial_result["wire"])
        clip_id = secrets.token_hex(12)
        variants.append({"id": clip_id, "label": label})
        row = {
            "id": clip_id,
            "pair": pair,
            "condition": condition,
            "clip_format": "wire-timeline",
            "contract_sha256": sha256(voice_evaluation.encode(contract(trial_result)).encode()).hexdigest(),
            "assistant_voice": "Microsoft David Desktop",
            "delivery": {"speed_factors": [r["speed"] for r in trial_result["replies"]]},
        }
        captures.append((row, prefix, remainder, 0))
    (root / "listener").mkdir()
    (root / "media").mkdir()
    output = voice_evaluation.seal_bundle(
        root,
        secrets.token_hex(12),
        [pair_spec],
        captures,
        evidence="local WebSocket reconstruction; Vosk and SAPI, simulated Hume, Google and SMS",
        coverage_pending=[
            "independent human ratings",
            "heard carrier playback and verification",
            "live Hume",
        ],
    )
    voice_evaluation.verify(root)
    return output


def fixture_signal_end(waveform):
    last_offset = ((len(waveform) - 1) // 160) * 160
    for offset in range(last_offset, -1, -160):
        block = decode_mulaw(waveform[offset : offset + 160])
        if sum(sample * sample for sample in block) >= len(block) * 300**2:
            return (offset + len(block)) / 8000
    raise ValueError("expected-a-voiced-fixture-input")


def grade_openings(model, result, *, before_review=False, clock_before_progress=False):
    wire = result["wire"]
    starts = result["reply_starts"]
    observations = {}
    openings = _OPENINGS
    if before_review:
        openings = (
            ("style-preview", "you're free on thursday"),
            ("corrected-review", "here's the proposed action"),
            *_OPENINGS[2:],
        )
    if clock_before_progress:
        openings = (*openings[:2], openings[3], openings[2], openings[4])
    ranges = zip(starts, starts[1:] + [len(wire)], result["reply_sources"], openings, strict=True)
    for begin, end, source, (label, expected) in ranges:
        if label == "work-progress":
            origin = result["verification_started_at"]
            basis = "fixture-verification-start"
        else:
            assert source is not None and source < begin
            stamp, event, waveform = wire[source]
            assert event == "inbound"
            origin = stamp + fixture_signal_end(waveform)
            basis = "fixture-signal-end-estimate"
        packets = ((stamp, data) for stamp, event, data in wire[begin:end] if event == "playAudio")
        observations[label] = {"origin": basis, **grade_phone_packets(model, packets, expected, origin)}
    return observations


def report(result):
    internal = {"wire", "reply_starts", "reply_sources", "verification_started_at"}
    return {key: value for key, value in result.items() if key not in internal} | {
        "wire_events": len(result["wire"]),
        "duration_s": result["wire"][-1][0] - result["wire"][0][0],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument(
        "--chat-endpoint",
        help="Use an isolated IPv4 loopback model with alias vance-local and VANCE_LOCAL_MODEL_KEY",
    )
    parser.add_argument("--decode-ms", choices=(40, 100), type=int, default=100)
    parser.add_argument(
        "--endpoint-ms",
        choices=(520, 620, 720, 920),
        type=int,
        default=bandwidth_speech_host._PATIENCE_MS,
        help="Base phone end-of-turn silence for this synthetic replay",
    )
    parser.add_argument(
        "--grade-openings",
        action="store_true",
        help="Recognize and time synthetic speech on the local client",
    )
    parser.add_argument(
        "--progress-audio-ms",
        type=int,
        default=0,
        help="Wait for this much synthetic progress audio at the client before asking the clock question",
    )
    parser.add_argument(
        "--clock-before-progress",
        action="store_true",
        help="Ask the clock question before the first Calendar progress update",
    )
    parser.add_argument(
        "--acknowledged-correction",
        type=Path,
        help="Synthetic waveform manifest for a backchannel leading into the correction",
    )
    parser.add_argument(
        "--resume-during-reply",
        action="store_true",
        help="Resume after a 600 ms gap while the first reply plays",
    )
    parser.add_argument(
        "--before-review",
        action="store_true",
        help="Interrupt a style preview to correct a pending Calendar request in the bound RCS fixture",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--analysis", choices=("off", "fixture"))
    mode.add_argument("--listener-output", type=Path, help="New offline A/B bundle using both conditions")
    mode.add_argument(
        "--compare-analysis-faults",
        action="store_true",
        help="Compare neutral audio with delayed, lost and throttled local analysis",
    )
    args = parser.parse_args()
    chat = None
    if args.chat_endpoint:
        endpoint = urlsplit(args.chat_endpoint)
        if (
            endpoint.scheme != "http"
            or endpoint.hostname != "127.0.0.1"
            or not endpoint.port
            or endpoint.path != "/v1/chat/completions"
            or endpoint.username
            or endpoint.password
            or endpoint.query
            or endpoint.fragment
        ):
            parser.error("--chat-endpoint requires an explicit IPv4 loopback Chat Completions endpoint")
        if args.analysis != "off" or args.before_review:
            parser.error("--chat-endpoint requires the standard Calendar conversation with --analysis off")
        if not os.environ.get("VANCE_LOCAL_MODEL_KEY"):
            parser.error("the isolated runtime key must be present in VANCE_LOCAL_MODEL_KEY")
    stability_samples = getattr(bandwidth_speech_host, "_BACKCHANNEL_STABILITY_SAMPLES", args.decode_ms * 16)
    if args.resume_during_reply and not args.acknowledged_correction:
        parser.error("--resume-during-reply requires --acknowledged-correction")
    if args.before_review and (args.acknowledged_correction or args.listener_output):
        parser.error("--before-review uses its own correction clip and standalone report")
    if not 0 <= args.progress_audio_ms <= 2400:
        parser.error("--progress-audio-ms must be between 0 and 2400")
    if args.clock_before_progress and args.progress_audio_ms:
        parser.error("--clock-before-progress cannot wait for progress audio")
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    output = args.listener_output
    if output:
        output.mkdir(parents=True, exist_ok=False)
    if args.chat_endpoint:
        chat = ChatReasoner(
            args.chat_endpoint,
            "vance-local",
            api_key=os.environ["VANCE_LOCAL_MODEL_KEY"],
            timeout=60,
            max_tokens=384,
        )
    observed = ObservedReasoner(chat, stage_metrics=True) if chat is not None else None
    try:
        with (
            WindowsPhoneSynthesizer() as synthesize,
            patch.object(bandwidth_speech_host, "_FRAME_SAMPLES", args.decode_ms * 16),
            patch.object(bandwidth_speech_host, "_PATIENCE_MS", args.endpoint_ms),
        ):
            synthesize.prepare()
            inputs_text = (
                _INPUTS | {b"\xa0": _PENDING_INPUT, b"\x90": _PENDING_CORRECTION}
                if args.before_review
                else _INPUTS
            )
            inputs = {
                code: synthesize(
                    {"text": wording, "voice": {"voice_id": "sapi:Microsoft Zira Desktop"}}, Cancellation()
                )
                for code, wording in inputs_text.items()
            }
            if args.acknowledged_correction:
                backchannel = next(
                    phone(data)
                    for case, data in load_cases(args.acknowledged_correction)
                    if case["case"] == "backchannel"
                )
                gap = 600 if args.resume_during_reply else 120
                _, inputs[b"\x90"] = next(backchannel_continuations(backchannel, inputs[b"\x90"], (gap,)))
            conditions = {"analysis-off": None, "fixture-analysis": "confusion"}
            if args.compare_analysis_faults:
                conditions = {"analysis-off": None, "lag": "lag", "loss": "loss", "throttle": "throttle"}
            results = {
                label: trial(
                    model,
                    synthesize,
                    inputs,
                    stimulus,
                    acknowledged_correction=bool(args.acknowledged_correction),
                    resume_during_reply=args.resume_during_reply,
                    progress_audio_ms=args.progress_audio_ms,
                    before_review=args.before_review,
                    clock_before_progress=args.clock_before_progress,
                    reasoner=observed,
                )
                for label, stimulus in conditions.items()
                if output or args.compare_analysis_faults or (args.analysis == "off") == (stimulus is None)
            }
        expected_clears = 1 if args.clock_before_progress else 2
        if args.compare_analysis_faults:
            inspect_faults(results, expected_clears=expected_clears)
        reports = {label: report(result) for label, result in results.items()}
        if args.grade_openings:
            for label, result in results.items():
                reports[label]["received_openings"] = grade_openings(
                    model,
                    result,
                    before_review=args.before_review,
                    clock_before_progress=args.clock_before_progress,
                )
        payload = {
            "source": args.source,
            "decode_ms": args.decode_ms,
            "endpoint_ms": args.endpoint_ms,
            "backchannel_stability_ms": stability_samples / 16,
            "acknowledged_correction": bool(args.acknowledged_correction),
            "resume_during_reply": args.resume_during_reply,
            "before_review": args.before_review,
            "clock_before_progress": args.clock_before_progress,
            "compare_analysis_faults": args.compare_analysis_faults,
            "progress_audio_ms": args.progress_audio_ms,
            "input_sha256": [sha256(data).hexdigest() for data in inputs.values()],
            "trials": reports,
            "real_provider_requests": 0,
            "spending_usd": 0,
        }
        if output:
            payload["bundle"] = listening_bundle(output, results, expected_clears=expected_clears)
            (output / "probe-report.json").write_text(voice_evaluation.encode(payload), encoding="utf-8")
        if observed is not None:
            payload["model_observations"] = observed.observations
    except BaseException:
        if observed is not None:
            print(json.dumps({"state": "failed", "model_observations": observed.observations}), flush=True)
        if output:
            (output / "journal.json").write_text(
                voice_evaluation.encode({"version": voice_evaluation.VERSION, "state": "failed"}),
                encoding="utf-8",
            )
        raise
    finally:
        if chat is not None:
            chat.close()
    print(json.dumps(payload))


if __name__ == "__main__":
    main()
