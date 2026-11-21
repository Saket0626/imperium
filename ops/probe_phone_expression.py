"""Compare matched phone-audio turns with only synthetic, non-network expression cues."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import wave

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_voice_faults import phone
from probe_voice_interruptions import stats
from test_pilot_bandwidth_voice import BandwidthVoiceTests


_CASES = (
    ("no-sidecar", None, {}),
    ("disabled-profile", "confusion", {"enabled": False}),
    ("mid-capture-opt-out", "confusion", {"opt_out_during_capture": True}),
    ("confusion", "confusion", {"expected_speed": 0.9}),
    ("explicit-speed", "confusion", {"explicit_speed": True}),
    ("lag", "lag", {}),
    ("loss", "loss", {}),
    ("throttle", "throttle", {}),
    ("overlap", "overlap", {}),
    ("blocked-settings", "confusion", {"blocked_reader": True}),
)


def trial(model, synthesize, pcmu, name, mode, options):
    case = BandwidthVoiceTests()
    case.setUp()
    try:
        try:
            result = case.stream_analysis_trial(
                mode,
                native_decoder=OfflineRecognizer(model),
                native_synthesizer=synthesize,
                native_audio=pcmu,
                **options,
            )
        except AssertionError as error:
            raise AssertionError(f"{name}: {error}") from None
        return {
            "case": name,
            "analysis_frames": result["analysis_frames"],
            "reply_sha256": sha256(result["reply"].encode()).hexdigest(),
            "spoken_pcmu_sha256": sha256(result["pcm_audio"]).hexdigest(),
            "spoken_pcmu_samples": len(result["pcm_audio"]),
            "speed": result["speed"],
            "timing": result["timing"][0],
        }
    finally:
        case.doCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True, help="Synthetic mono 16 kHz PCM time question")
    parser.add_argument("--repeat", type=int, choices=range(1, 4), default=1)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    with wave.open(str(args.input), "rb") as source:
        assert (source.getnchannels(), source.getsampwidth(), source.getframerate()) == (1, 2, 16000)
        pcmu = phone(source.readframes(source.getnframes()))
    with WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        rows = [
            trial(model, synthesize, pcmu, name, mode, options)
            for run in range(args.repeat)
            for name, mode, options in (_CASES if run % 2 == 0 else reversed(_CASES))
        ]
    reply = {row["reply_sha256"] for row in rows}
    unchanged = {row["spoken_pcmu_sha256"] for row in rows if row["case"] != "confusion"}
    adapted = {row["spoken_pcmu_sha256"] for row in rows if row["case"] == "confusion"}
    assert len(reply) == len(unchanged) == len(adapted) == 1 and unchanged != adapted
    print(
        json.dumps(
            {
                "source": args.source,
                "input_pcmu_sha256": sha256(pcmu).hexdigest(),
                "evidence": "actual Vosk, SAPI and loopback carrier boundary; synthetic expression scores",
                "trials": rows,
                "neutral_first_submission_ms": stats(
                    [row["timing"]["first_submission_ms"] for row in rows if row["speed"] == 1.0]
                ),
                "adapted_first_submission_ms": stats(
                    [row["timing"]["first_submission_ms"] for row in rows if row["speed"] != 1.0]
                ),
                "provider_requests": 0,
                "spending_usd": 0,
            }
        )
    )


if __name__ == "__main__":
    main()
