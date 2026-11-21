"""Compare offline recognizers on synthetic date repairs and signed phone captures."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from threading import Lock
from time import perf_counter

from websockets.exceptions import ConnectionClosed

from imperium.pilot import bandwidth_speech_host
from imperium.pilot.audio import Mulaw16k
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.voice_interruption import words
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_bandwidth_interruptions import voiced_extent
from probe_phone_echo import mixed
from probe_phone_recognition_repeats import final_replay, provisional_replay, trace_call
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases


_PHRASES = {
    "friday": ("Wait, I meant Friday afternoon.", 1.0),
    "monday": ("Wait, I meant Monday morning.", 1.0),
    "literal": ("Wait, I am in the Friday afternoon session.", 1.0),
    "thursday": ("Actually, make it Thursday at noon.", 1.0),
    "quiet": ("Could you stay while I think?", 0.53),
}
_VOICES = ("Microsoft Zira Desktop", "Microsoft David Desktop")
_CONTROLS = {"backchannel", "injected-assistant-echo", "continuous-noise"}
_ECHO = {"caller-only": None, "steady": (800, 0.35, "steady"), "shifted": (800, 0.46, "jump-then-hold")}


def whisper_decoder(directory):
    import numpy as np
    from sherpa_onnx import OfflineRecognizer as SherpaRecognizer

    recognizer = SherpaRecognizer.from_whisper(
        encoder=str(directory / "tiny.en-encoder.int8.onnx"),
        decoder=str(directory / "tiny.en-decoder.int8.onnx"),
        tokens=str(directory / "tiny.en-tokens.txt"),
        language="en",
        task="transcribe",
        provider="cpu",
        num_threads=2,
    )

    serial = Lock()

    def decode(pcm, cancelled=None):
        with serial:
            if cancelled is not None and cancelled.is_set():
                return None
            stream = recognizer.create_stream()
            stream.accept_waveform(16000, np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768)
            recognizer.decode_stream(stream)
            return stream.result.text

    return decode


def generated_clips(synthesize, selection, voices):
    for case, (phrase, gain) in _PHRASES.items():
        if case not in selection:
            continue
        for voice in voices:
            rendered = synthesize({"text": phrase, "voice": {"voice_id": "sapi:" + voice}}, Cancellation())
            pcmu = b"\xff" * 800 + (mixed(rendered, b"", gain) if gain < 1 else rendered) + b"\xff" * 2400
            yield case, phrase, voice, pcmu


def clean_replay(model, alternate, pcmu, expected):
    converter = Mulaw16k()
    pcm = converter.feed(pcmu, source_start=0) + converter.flush()
    return {
        "pcm_sha256": sha256(pcm).hexdigest(),
        "vosk": provisional_replay(lambda: OfflineRecognizer(model), pcm, set(), expected, 0, 100),
        "whisper": final_replay(alternate, pcm, expected),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--vosk-model", type=Path, required=True)
    parser.add_argument("--whisper-model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--conditions", choices=tuple(_ECHO), nargs="+", default=["caller-only", "steady"])
    parser.add_argument("--case", choices=tuple(_PHRASES), action="append")
    parser.add_argument("--voice", choices=("zira", "david"), action="append")
    parser.add_argument("--clean-only", action="store_true", help="Compare phone-format caller audio offline")
    parser.add_argument(
        "--candidate-readback", action="store_true", help="Enable tentative readback in signed fixtures"
    )
    parser.add_argument("--restate", help="Synthetic caller wording to play after a complete readback")
    parser.add_argument(
        "--restate-voice", choices=("zira", "david"), help="Voice for the fresh synthetic turn"
    )
    parser.add_argument(
        "--return-readback-ms",
        type=int,
        choices=(480, 800, 1600),
        help="Return the received readback at 55 percent gain",
    )
    parser.add_argument("--controls", type=Path, help="Preserved synthetic waveform manifest for controls")
    parser.add_argument(
        "--overlap-readback-ms",
        type=int,
        choices=(0, 800, 1600),
        help="Start the restatement this far into the returned waveform",
    )
    parser.add_argument(
        "--clip-returned-readback", action="store_true", help="Clip the returned readback waveform"
    )
    args = parser.parse_args()
    if args.output.exists() or (
        (args.candidate_readback or args.restate or args.return_readback_ms) and args.clean_only
    ):
        parser.error("use a fresh output and a signed fixture for readback and restatement")
    if (args.restate_voice and not args.restate) or (
        args.clip_returned_readback and not args.return_readback_ms
    ):
        parser.error("the follow-up voice requires a restatement and clipping requires a returned readback")
    if args.overlap_readback_ms is not None and not (args.restate and args.return_readback_ms):
        parser.error("overlap requires a returned readback and a restatement")
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")

    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.vosk_model))
    began = perf_counter()
    alternate = whisper_decoder(args.whisper_model)
    load_ms = (perf_counter() - began) * 1000
    cases = set(args.case or _PHRASES)
    voices = tuple(_VOICES[("zira", "david").index(name)] for name in args.voice) if args.voice else _VOICES
    controls = (
        [
            (row["case"], None, None, phone(pcm))
            for row, pcm in load_cases(args.controls)
            if row["case"] in _CONTROLS
        ]
        if args.controls
        else []
    )

    failures = 0
    with WindowsPhoneSynthesizer() as synthesize, args.output.open("x", encoding="utf-8") as report:
        synthesize.prepare()
        opening = synthesize({"text": "How are you today?", "voice": {}}, Cancellation())
        clips = (*generated_clips(synthesize, cases, voices), *controls)
        for case, phrase, voice, pcmu in clips:
            expected = words(phrase) if phrase else None
            restatement = None
            reply_voice = (
                _VOICES[("zira", "david").index(args.restate_voice)] if args.restate_voice else voice
            )
            if args.restate and phrase:
                restatement = synthesize(
                    {"text": args.restate, "voice": {"voice_id": "sapi:" + reply_voice}}, Cancellation()
                )
            conditions = ("offline",) if args.clean_only else args.conditions
            if phrase is None:
                conditions = (conditions[-1],)
            for condition in conditions:
                info = {
                    "case": case,
                    "source": args.source,
                    "voice": voice,
                    "condition": condition,
                    "expected": phrase,
                    "caller_pcmu_sha256": sha256(pcmu).hexdigest(),
                    "whisper_load_ms": load_ms,
                }
                if args.clean_only:
                    result = clean_replay(model, alternate, pcmu, expected)
                else:
                    stimulus = {
                        "case": case,
                        "expected_interrupt": phrase is not None,
                        "sha256": None,
                        "resume_byte": voiced_extent(pcmu)[0],
                        "expected_words": expected,
                    }
                    try:
                        result = trace_call(
                            model,
                            synthesize,
                            opening,
                            stimulus,
                            pcmu,
                            return_echo=False,
                            fixed_echo=_ECHO[condition],
                            final_decoders=(("whisper", alternate),),
                            readback_decoder=alternate if args.candidate_readback else None,
                            restatement=restatement,
                            return_readback_ms=args.return_readback_ms if phrase else None,
                            overlap_readback_ms=args.overlap_readback_ms if phrase else None,
                            clip_returned_readback=args.clip_returned_readback,
                        )
                    except (AssertionError, TimeoutError, ConnectionClosed) as error:
                        failures += 1
                        result = {"fixture_failure": str(error)}
                    if restatement is not None:
                        result["restatement_expected"] = args.restate
                        result["restatement_voice"] = reply_voice
                        result["restatement_pcmu_sha256"] = sha256(restatement).hexdigest()
                        result["restatement_exact"] = (
                            result.get("transcript_readbacks") == 1
                            and result.get("restatement_sent") is True
                            and [words(text) for text in result["fixture_transcripts"][1:]]
                            == [words(args.restate)]
                        )
                report.write(json.dumps(info | result) + "\n")
                report.flush()
                score = result.get("restatement_exact", result.get("exact_one_turn"))
                if args.clean_only:
                    score = result["whisper"]["exact_utterance"]
                print(case, voice, condition, score, result.get("fixture_failure"), flush=True)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
