"""Compare local Kokoro and SAPI over signed phone loopback transport."""

import argparse
import audioop
from hashlib import sha256
import json
from pathlib import Path
import time
from unittest.mock import patch
import wave

from imperium.pilot.bandwidth_speech import pronunciation_preview
from imperium.pilot.profiles import validate_communication
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_bandwidth_interruptions import trial as interruption_trial, voiced_extent
from probe_phone_endpoints import Case, trial as clock_trial
from probe_voice_faults import phone
from probe_voice_interruptions import load_cases


class KokoroPhone:
    """Lab adapter for the phone renderer contract and synthetic input only."""

    def __init__(self, assets, speaker):
        import sherpa_onnx

        paths = {
            name: assets / filename
            for name, filename in {
                "model": "model.onnx",
                "tokens": "tokens.txt",
                "voices": "voices.bin",
                "data_dir": "espeak-ng-data",
            }.items()
        }
        if not all(path.exists() for path in paths.values()):
            raise ValueError("missing-neural-voice-assets")
        voice = sherpa_onnx.OfflineTtsKokoroModelConfig(**{k: str(v) for k, v in paths.items()})
        config = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(kokoro=voice, num_threads=4, provider="cpu"),
            max_num_sentences=1,
        )
        if not config.validate():
            raise ValueError("invalid-neural-voice-assets")
        self.engine = sherpa_onnx.OfflineTts(config)
        self.speaker = speaker
        self.calls = []

    def __call__(self, reply, cancellation):
        import numpy as np

        text = reply["text"]
        voice = validate_communication({"voice": reply["voice"]})["voice"]
        if reply.get("apply_pronunciations") is True:
            text = pronunciation_preview(text, voice["pronunciations"])
        cancellation.check()
        started = time.perf_counter()
        first = None

        def receive(samples, _progress):
            nonlocal first
            if len(samples) and first is None:
                first = (time.perf_counter() - started) * 1000
            return int(not cancellation.event.is_set())

        audio = self.engine.generate(text, sid=self.speaker, speed=voice["speed"], callback=receive)
        cancellation.check()
        samples = np.asarray(audio.samples)
        if not 0 < len(samples) <= 45 * audio.sample_rate or not np.isfinite(samples).all():
            raise ValueError("invalid-neural-voice-output")
        pcm = np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
        phone_pcm, _ = audioop.ratecv(pcm, 2, 1, audio.sample_rate, 8000, None)
        self.calls.append({"first_callback_ms": first, "total_ms": (time.perf_counter() - started) * 1000})
        return audioop.lin2ulaw(phone_pcm, 2)


def write_received(path, pcmu):
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        output.writeframes(audioop.ulaw2lin(pcmu, 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="Existing local Vosk model")
    parser.add_argument("--assets", type=Path, required=True, help="Existing Kokoro English assets")
    parser.add_argument(
        "--waveforms", type=Path, required=True, help="Preserved synthetic interruption inputs"
    )
    parser.add_argument("--output", type=Path, required=True, help="New private directory for evidence")
    parser.add_argument("--repeat", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    args.output.mkdir()

    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    recognizer = Model(str(args.model))
    stimuli = [
        (case, phone(audio))
        for case, audio in load_cases(args.waveforms)
        if case["case"] in {"correction", "backchannel"}
    ]
    assert {case["case"] for case, _ in stimuli} == {"correction", "backchannel"}
    calls = 0
    with (args.output / "calls.jsonl").open("x", encoding="utf-8") as output:
        with (
            WindowsPhoneSynthesizer(trim_trailing_padding=True) as sapi,
            patch("probe_phone_endpoints._OBSERVATION_SECONDS", 6.5),
        ):
            sapi.prepare()
            neural = KokoroPhone(args.assets.resolve(), speaker=9)
            neural({"text": "Ready.", "voice": {}}, Cancellation())
            opening = sapi({"text": "How are you today?", "voice": {}}, Cancellation())
            controls = {
                name: sapi(
                    {"text": "What time is it?", "voice": {"voice_id": "sapi:" + name}}, Cancellation()
                )
                for name in ("Microsoft David Desktop", "Microsoft Zira Desktop")
            }
            arms = {"sapi": sapi, "kokoro-george": neural}
            for repetition in range(args.repeat):
                input_voice = list(controls)[repetition]
                for name in list(arms)[:: 1 if repetition == 0 else -1]:
                    captured = []

                    def capture(reply, cancellation):
                        audio = arms[name](reply, cancellation)
                        captured.append(audio)
                        return audio

                    case = Case("clock", controls[input_voice], "what time is it")
                    row = clock_trial(recognizer, capture, case, 720, use_saved_patience=True)
                    full_reply = len(captured) == 1 and row["reply_sha256"] == sha256(captured[0]).hexdigest()
                    row.update(
                        arm=name, input_voice=input_voice, repetition=repetition + 1, full_reply=full_reply
                    )
                    if full_reply:
                        clip = args.output / f"{name}-clock-{repetition + 1}.wav"
                        write_received(clip, captured[0])
                        row["clip"] = clip.name
                    output.write(json.dumps(row) + "\n")
                    output.flush()
                    assert full_reply and row["complete_in_one_turn"] and not row["clear_submissions"], row
                    calls += 1
                    for stimulus, audio in stimuli:
                        selected = stimulus | {"resume_byte": voiced_extent(audio)[0]}
                        row = interruption_trial(
                            recognizer,
                            arms[name],
                            opening,
                            selected,
                            audio,
                            finish_reply=True,
                        )
                        row.update(arm=name, repetition=repetition + 1)
                        output.write(json.dumps(row) + "\n")
                        output.flush()
                        calls += 1
    (args.output / "neural-render.json").write_text(
        json.dumps(neural.calls, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"calls": calls, "live_provider_requests": 0, "spending_usd": 0}))


if __name__ == "__main__":
    main()
