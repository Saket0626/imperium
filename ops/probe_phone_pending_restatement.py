"""Replay a pending Calendar correction after a generic phone readback."""

import argparse
from contextlib import nullcontext
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_activity import SileroActivity
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_bandwidth_interruptions import _schedule_echo
from probe_phone_echo import mixed
from probe_phone_opening_words import _ECHO
from probe_phone_playback_pause import observe_first_reply
from probe_phone_work_conversation import fixture_signal_end
from test_pilot_bandwidth_voice import BandwidthVoiceTests


def trial(model, synthesize, fault, *, activity=None, condition=None, echo=None):
    def caller(text, voice="Zira"):
        return synthesize(
            {"text": text, "voice": {"voice_id": f"sapi:Microsoft {voice} Desktop"}}, Cancellation()
        )

    weak = caller("Actually, Friday of that week.")
    audio = {
        b"\xa0": caller("Preview style Butler."),
    }
    if fault == "split":
        audio[b"\x90"] = caller("Wait.") + b"\xff" * 3840 + weak
        audio[b"\x85"] = caller("Yes.")
        audio[b"\x84"] = caller("Wait, actually, Friday of that week.")
        audio[b"\x87"] = caller("Actually, Friday of that week.", voice="David")
    else:
        audio[b"\x90"] = weak[: round(fixture_signal_end(weak) * 8000) - 960]
        audio[b"\x84"] = caller("Schedule radio practice Friday this week from three P M to four P M.")

    def returned_preview(prefix, speech):
        duration_ms, gain, schedule = _ECHO[echo]
        assert len(prefix) == duration_ms * 8 and len(speech) >= len(prefix)
        echo_waveform = _schedule_echo(prefix, schedule)
        return mixed(echo_waveform, speech[: len(prefix)], gain) + speech[len(prefix) :]

    case = BandwidthVoiceTests()
    case.setUp(now=datetime.fromisoformat("2026-12-01T18:00:00+00:00").timestamp())
    try:
        case.store.set_preferences(
            "owner", {"communication": {"voice": {"voice_id": "sapi:Microsoft David Desktop"}}}
        )
        with (
            observe_first_reply(activity, condition, hold_seconds=0.24)
            if activity is not None
            else nullcontext({})
        ) as observed:
            result = case.stream_pending_restatement(
                SimpleNamespace(
                    synthesize=synthesize,
                    decoder=OfflineRecognizer(model, include_word_confidence=True),
                    audio=audio,
                    clipped=fault == "clipped",
                    returned_preview=returned_preview if echo else None,
                )
            )
    finally:
        case.doCleanups()
    return {
        "fault": fault,
        "echo": echo,
        "input_sha256": [sha256(clip).hexdigest() for clip in audio.values()],
        "result": result,
        "playback": observed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--fault", choices=("split", "clipped"), required=True)
    parser.add_argument("--activity-model", type=Path)
    parser.add_argument("--playback-pause", choices=("shadow", "activity", "sustained"))
    parser.add_argument("--returned-preview", choices=tuple(_ECHO))
    args = parser.parse_args()
    if bool(args.activity_model) != bool(args.playback_pause):
        parser.error("--activity-model and --playback-pause must be used together")
    if args.returned_preview and args.fault != "split":
        parser.error("--returned-preview uses the split correction fixture")
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    activity = SileroActivity(args.activity_model) if args.activity_model else None
    with WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        result = trial(
            model,
            synthesize,
            args.fault,
            activity=activity,
            condition=args.playback_pause,
            echo=args.returned_preview,
        )
    print(json.dumps({"source": args.source, **result, "real_provider_calls": 0, "spending_usd": 0}))


if __name__ == "__main__":
    main()
