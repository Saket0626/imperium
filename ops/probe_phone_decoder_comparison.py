"""Compare local decoders through the signed phone host using synthetic PCMU."""

import argparse
from hashlib import sha256
from pathlib import Path
import json

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_bandwidth_interruptions import trial as interruption_trial, voiced_extent
from probe_phone_endpoints import cases, trial as endpoint_trial
from probe_streaming_recognizers import Zipformer, transducer
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases, stats
from websockets.exceptions import ConnectionClosed


_PAUSED_CASES = {"clock", "complete-sounding-prefix-840", "unfinished-prefix-840", "hesitation-640"}
_INTERRUPTION_CASES = {
    "quiet",
    "correction",
    "backchannel",
    "injected-assistant-echo",
    "continuous-noise",
}
_VOICES = ("Microsoft Zira Desktop", "Microsoft David Desktop")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vosk-model", type=Path, required=True)
    parser.add_argument("--zipformer-model", type=Path, required=True)
    parser.add_argument("--waveforms", type=Path, required=True)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--suite", choices=("all", "pauses", "interruptions"), default="all")
    parser.add_argument("--case", action="append", help="Replay only a named fixture from the selected suite")
    parser.add_argument("--voice", type=int, choices=(0, 1), action="append")
    parser.add_argument("--zipformer-final-context-ms", type=int, choices=(0, 500), default=500)
    args = parser.parse_args()
    allowed = set()
    if args.suite != "interruptions":
        allowed |= _PAUSED_CASES
    if args.suite != "pauses":
        allowed |= _INTERRUPTION_CASES
    selected = set(args.case) if args.case else allowed
    if selected - allowed:
        parser.error("unknown case for the selected suite")
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    if args.output.exists():
        parser.error("use a new output path")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    vosk = Model(str(args.vosk_model))
    zipformer = transducer(args.zipformer_model)
    factories = (
        ("vosk", lambda: OfflineRecognizer(vosk, include_word_confidence=True)),
        ("zipformer", lambda: Zipformer(zipformer, final_context_ms=args.zipformer_final_context_ms)),
    )
    results: list[dict] = []

    with args.output.open("x", encoding="utf-8") as output, WindowsPhoneSynthesizer() as synthesize:
        synthesize.prepare()

        def pair(suite, case, waveform, run, *, voice=None):
            input_hash = sha256(waveform).hexdigest()
            order = reversed(factories) if len(results) // 2 % 2 else factories
            for label, factory in order:
                try:
                    result = run(factory)
                except (AssertionError, TimeoutError, ConnectionClosed) as error:
                    result = {"fixture_failure": str(error), "failure_type": type(error).__name__}
                row = {
                    "suite": suite,
                    "case": case,
                    "voice": voice,
                    "engine": label,
                    "fixture_input_sha256": input_hash,
                    "zipformer_final_context_ms": args.zipformer_final_context_ms,
                    **result,
                }
                results.append(row)
                output.write(json.dumps(row) + "\n")
                output.flush()

        if selected & _PAUSED_CASES:
            for voice_index in args.voice or range(len(_VOICES)):
                voice = _VOICES[voice_index]
                for case in cases(synthesize, voice):
                    if case.name in selected:
                        pair(
                            "pauses",
                            case.name,
                            case.waveform,
                            lambda factory: endpoint_trial(
                                vosk, synthesize, case, 720, decoder_factory=factory
                            ),
                            voice=voice,
                        )
        if selected & _INTERRUPTION_CASES:
            opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
            preserved = [(case, phone(pcm)) for case, pcm in load_cases(args.waveforms)]
            assert (selected & _INTERRUPTION_CASES) <= {case["case"] for case, _ in preserved}
            for case, stimulus in preserved:
                if case["case"] not in selected:
                    continue
                case = case | {"resume_byte": voiced_extent(stimulus)[0]}
                pair(
                    "interruptions",
                    case["case"],
                    stimulus,
                    lambda factory: interruption_trial(
                        vosk,
                        synthesize,
                        opening,
                        case,
                        stimulus,
                        return_echo=True,
                        finish_reply=True,
                        jitter=True,
                        decoder_factory=factory,
                    ),
                )

    for label, _ in factories:
        rows = [row for row in results if row["engine"] == label]
        pauses = [row for row in rows if row["suite"] == "pauses"]
        interruptions = [
            row for row in rows if row["suite"] == "interruptions" and "fixture_failure" not in row
        ]
        marks = [
            row["interruptions"][0]["estimated_onset_to_clear_ms"]
            for row in interruptions
            if row["expected_interrupt"] and row["interruptions"]
        ]
        print(
            json.dumps(
                {
                    "engine": label,
                    "paused_and_clean_inputs": len(pauses),
                    "exact_one_turn": sum(bool(row.get("complete_in_one_turn")) for row in pauses),
                    "recoveries": sum(row.get("recognition_recoveries", 0) for row in pauses),
                    "interruption_inputs_scored": len(interruptions),
                    "false_clears": sum(
                        row["observed_interrupt"] and not row["expected_interrupt"] for row in interruptions
                    ),
                    "missed_clears": sum(
                        row["expected_interrupt"] and not row["observed_interrupt"] for row in interruptions
                    ),
                    "correct_clear_ms": stats(marks) if marks else None,
                    "fixture_failures": sum("fixture_failure" in row for row in rows),
                }
            )
        )


if __name__ == "__main__":
    main()
