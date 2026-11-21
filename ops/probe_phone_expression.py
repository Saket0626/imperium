"""Compare matched phone-audio turns with only synthetic, non-network expression cues."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import secrets
import wave

from imperium.pilot import bandwidth_speech_host, voice_evaluation
from imperium.pilot.audio import Mulaw16k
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
_SYNTHETIC_INPUT_SHA = "17b0eadf1f0b5fa163b14f6ecf7a2c0b67d37cb98b75464c38a30901ba3a765b"
_LISTENER_VOICE = "Microsoft David Desktop"
_LISTENER_CASES = (
    ("none", "confusion", {"expected_speed": 0.9}),
    ("quiet", "confusion", {"expected_speed": 0.9}),
    ("noise", "confusion", {"expected_speed": 0.9}),
    ("noise", "lag", {}),
    ("none", "loss", {}),
    ("none", "confusion", {"explicit_speed": True}),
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
        }, result["pcm_audio"]
    finally:
        case.doCleanups()


def mulaw_pcm(data):
    decoder = Mulaw16k()
    return (
        b"".join(
            decoder.feed(data[offset : offset + 8000], source_start=offset)
            for offset in range(0, len(data), 8000)
        )
        + decoder.flush()
    )


def listening_bundle(output, model, synthesize, source, package_source):
    root = output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    journal = root / "journal.json"

    def write_journal(state):
        journal.write_text(
            voice_evaluation.encode({"version": voice_evaluation.VERSION, "state": state}), encoding="utf-8"
        )

    write_journal("capturing")
    try:
        (root / "listener").mkdir()
        (root / "media").mkdir()
        pairs, captures = [], []
        sides = [0, 1] * (len(_LISTENER_CASES) // 2)
        secrets.SystemRandom().shuffle(sides)
        for index, (effect, mode, options) in enumerate(_LISTENER_CASES):
            case_name = f"{effect}-{mode}-{index + 1}"
            pcmu = phone(voice_evaluation.input_effect(source, effect, "phone-listening"))
            source_pcm = mulaw_pcm(pcmu)
            pair_id = secrets.token_hex(12)
            variants, rows = [], []
            for side, label in enumerate(("A", "B")):
                active = side == sides[index]
                condition = "fixture-analysis" if active else "analysis-off"
                row, received = trial(
                    model,
                    synthesize,
                    pcmu,
                    f"{case_name}-{condition}",
                    mode if active else None,
                    (options if active else {}) | {"voice_id": "sapi:" + _LISTENER_VOICE},
                )
                clip_id = secrets.token_hex(12)
                variants.append({"id": clip_id, "label": label})
                contract = voice_evaluation.encode(
                    {"reply_sha256": row["reply_sha256"], "state": "local-clock", "external_writes": 0}
                )
                clip = row | {
                    "id": clip_id,
                    "pair": pair_id,
                    "condition": condition,
                    "contract_sha256": sha256(contract.encode()).hexdigest(),
                    "input_pcmu_sha256": sha256(pcmu).hexdigest(),
                    "assistant_voice": _LISTENER_VOICE,
                    "delivery": {"extra_silence_ms": 0, "speed_factor": row["speed"]},
                }
                rows.append(clip)
                captures.append((clip, source_pcm, mulaw_pcm(received), 600))
            a, b = rows
            if a["reply_sha256"] != b["reply_sha256"] or (
                a["spoken_pcmu_sha256"] == b["spoken_pcmu_sha256"]
            ) != (a["speed"] == b["speed"]):
                raise ValueError(f"phone-playback-comparison-mismatch:{case_name}")
            pairs.append(
                {
                    "id": pair_id,
                    "title": f"Conversation {index + 1}",
                    "task": "Ask for the local time.",
                    "variants": variants,
                }
            )
        result = voice_evaluation.seal_bundle(
            root,
            secrets.token_hex(12),
            pairs,
            captures,
            evidence="synthetic input and analysis cues; complete loopback WebSocket audio from Vosk and Windows SAPI",
            coverage_pending=[
                "human ratings and natural speakers",
                "whole conversations and approved work",
                "heard carrier playback",
                "live Hume comparison",
            ],
        )
        voice_evaluation.verify(root)
        return result | {"source": package_source, "provider_requests": 0, "spending_usd": 0}
    except BaseException:
        write_journal("failed")
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True, help="Synthetic mono 16 kHz PCM time question")
    parser.add_argument("--repeat", type=int, choices=range(1, 4), default=1)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument(
        "--listener-output", type=Path, help="New offline listener bundle from the pinned synthetic input"
    )
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    if args.listener_output and sha256(args.input.read_bytes()).hexdigest() != _SYNTHETIC_INPUT_SHA:
        parser.error("listener export requires the pinned synthetic time question")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    with wave.open(str(args.input), "rb") as source:
        assert (source.getnchannels(), source.getsampwidth(), source.getframerate()) == (1, 2, 16000)
        pcm = source.readframes(source.getnframes())
    pcmu = phone(pcm)
    with WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()
        if args.listener_output:
            print(json.dumps(listening_bundle(args.listener_output, model, synthesize, pcm, args.source)))
            return
        rows = [
            trial(model, synthesize, pcmu, name, mode, options)[0]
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
