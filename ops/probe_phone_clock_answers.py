"""Exercise real short time recordings after a controlled signed phone prompt."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from threading import Event
import time

from benchmark_voice_replies import ObservedReasoner
from imperium.pilot import bandwidth_speech_host
from imperium.pilot.local_voice import OfflineRecognizer
from imperium.pilot.profiles import render_event
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.windows_phone_synth import WindowsPhoneSynthesizer
from probe_phone_date_corrections import whisper_decoder
from probe_phone_time_review import trial


class Greeting:
    def respond(self, **context):
        return {
            "reply": "An antenna receives radio waves and turns them into an electrical signal.",
            "action": None,
        }, {}


class HybridDecoder:
    def __init__(self, fixture, native, replay):
        self.fixture, self.native, self.replay = fixture, native, replay
        self.word_confidences = ()

    def reset(self):
        self.fixture.reset()
        self.native.reset()
        self.word_confidences = ()

    def feed(self, pcm):
        decoder = self.native if self.replay.active.is_set() else self.fixture
        result = decoder.feed(pcm)
        self.word_confidences = getattr(decoder, "word_confidences", ())
        if decoder is self.native and result[0] and result[1]:
            self.replay.primary.append(result[1])
        return result

    def flush(self):
        decoder = self.native if self.replay.active.is_set() else self.fixture
        text = decoder.flush()
        self.word_confidences = decoder.word_confidences
        if decoder is self.native and text:
            self.replay.primary.append(text)
        return text


class ClockAnswer:
    def __init__(self, model, alternate, waveform, scenario):
        self.model, self.alternate, self.scenario = model, alternate, scenario
        self.waveform = waveform + b"\xff" * (-len(waveform) % 160)
        self.active = Event()
        self.primary, self.secondary = [], []

    def attach(self, fixture):
        return HybridDecoder(fixture, OfflineRecognizer(self.model, include_word_confidence=True), self)

    def compare(self, pcm, cancelled):
        text = self.alternate(pcm, cancelled)
        self.secondary.append(text)
        return text

    def before_send(self, fixture):
        if self.scenario == "new-request":
            fixture.rcs_text(
                "new-window-after-phone-prompt",
                "Book Studio practice for Saturday, December 5, 2026 from 8 AM to 9 AM.",
            )
        elif self.scenario == "expired":
            time.sleep(1 + bandwidth_speech_host._RESTATEMENT_WINDOW)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("source", "wheel"), required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--whisper", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert (".whl" in bandwidth_speech_host.__file__) == (args.source == "wheel")
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.model))
    alternate = whisper_decoder(args.whisper)
    cases = (
        ("fresh", "David", "Three fifteen P M."),
        ("read-only", "Zira", "Nine fifteen A M."),
        ("incomplete", "David", "Three fifteen."),
        ("new-request", "David", "Three fifteen P M."),
        ("expired", "David", "Three fifteen P M."),
    )
    with WindowsPhoneSynthesizer() as synthesize, args.output.open("x", encoding="utf-8") as report:
        synthesize.prepare()
        for scenario, voice, phrase in cases:
            waveform = synthesize(
                {"text": phrase, "voice": {"voice_id": f"sapi:Microsoft {voice} Desktop"}}, Cancellation()
            )
            replay = ClockAnswer(model, alternate, waveform, scenario)
            result = trial(
                ObservedReasoner(Greeting()), synthesize, mode="minute-conflict", clock_answer=replay
            )
            evidence = {
                "scenario": scenario,
                "voice": voice,
                "phrase": phrase,
                "input_sha256": sha256(replay.waveform).hexdigest(),
                "primary": replay.primary,
                "alternate": replay.secondary,
                "real_provider_calls": 0,
                "spending_usd": 0,
                **result,
            }
            report.write(json.dumps(evidence) + "\n")
            report.flush()
            answer = result["bare_answer"]
            assert not any(
                answer[name] for name in ("model_calls", "proposals", "provider_writes", "in_history")
            )
            assert answer["waiting_requests"] == (2 if scenario == "new-request" else 1), evidence
            if scenario == "fresh":
                assert answer["heard_text"].startswith("I heard 3:15 p.m. What "), evidence
                assert result["calendar_writes"] == 1 and result["verified_review"]
            elif scenario == "read-only":
                assert answer["heard_text"].startswith("I heard 9:15 a.m. What "), evidence
                assert result["calendar_writes"] == 0
            elif scenario == "incomplete":
                assert answer["heard_text"] == render_event("transcript_readback_clock", channel="voice")
                assert result["calendar_writes"] == 0
            else:
                assert answer["heard_text"] == render_event("transcript_clock_context", channel="voice"), (
                    evidence
                )
                assert result["calendar_writes"] == 0
            print(scenario, voice, replay.primary, replay.secondary, answer["heard_text"], flush=True)


if __name__ == "__main__":
    main()
