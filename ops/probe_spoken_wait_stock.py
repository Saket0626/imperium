"""Pinned real Pocket stock verification of the exact optional wait phrase.

No owner microphone, speech, provider, money, model generation or browser.
The public synthetic literal is rendered through the same selected stock
PocketSpeech.render used by Studio. PCM is retained only in RAM until a
local Vosk screen after the owned renderer and public asset server close.
"""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import time
import wave

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech
from imperium.pilot.pocket_voice_catalog import STOCK_VOICES, StockVoiceBank, installed_voices
from imperium.pilot.reply_wait import TEXT, valid_wav
from grade_pocket_stock_voices import edit_distance, words
from probe_sealed_dialogue_prefetch import serve_pocket
import run_shared_voice_studio as studio


class TimedRenderer(PocketSpeech):
    def __init__(self, port, bank):
        super().__init__(port, stock_bank=bank)
        self.frames = []

    def stream(self, text, *, current, _preview_voice=None):
        started = time.perf_counter()
        self.frames = []
        for pcm in super().stream(text, current=current, _preview_voice=_preview_voice):
            self.frames.append({"arrival_ms": (time.perf_counter() - started) * 1000, "pcm_bytes": len(pcm)})
            yield pcm


def describe_wav(audio):
    with wave.open(BytesIO(audio), "rb") as source:
        samples = source.getnframes()
        pcm = source.readframes(samples)
        rate, channels, width = source.getframerate(), source.getnchannels(), source.getsampwidth()
    return {
        "wav_bytes": len(audio),
        "wav_sha256": sha256(audio).hexdigest(),
        "pcm_sha256": sha256(pcm).hexdigest(),
        "samples": samples,
        "sample_rate": rate,
        "channels": channels,
        "sample_width": width,
        "audio_ms": samples * 1000 / rate,
        "peak": max((abs(value[0]) for value in struct.iter_unpack("<h", pcm)), default=0)
        if width == 2 and len(pcm) % 2 == 0
        else None,
        "valid_wait_wav": valid_wav(audio),
    }, bytearray(pcm)


def grade(retained, stop):
    import audioop
    from vosk import KaldiRecognizer, Model, SetLogLevel

    if not studio.VOSK.is_dir():
        return False
    SetLogLevel(-1)
    model = Model(str(studio.VOSK))
    expected = words(TEXT)
    for row, pcm in retained:
        if stop.is_set():
            return False
        pcm16 = audioop.ratecv(pcm, 2, 1, 24000, 16000, None)[0]
        recognizer = KaldiRecognizer(model, 16000)
        recognizer.SetWords(True)
        segments = []
        for offset in range(0, len(pcm16), 3200):
            if recognizer.AcceptWaveform(pcm16[offset : offset + 3200]):
                segments.append(json.loads(recognizer.Result()))
        segments.append(json.loads(recognizer.FinalResult()))
        observed = words(" ".join(segment.get("text", "") for segment in segments))
        aligned = [word for segment in segments for word in segment.get("result", [])]
        row["vosk"] = {
            "expected_words": len(expected),
            "observed_words": len(observed),
            "word_errors": edit_distance(expected, observed),
            "exact": observed == expected,
            "first_word_s": aligned[0]["start"] if aligned else None,
            "last_word_end_s": aligned[-1]["end"] if aligned else None,
            "transcript_stored": False,
        }
    return True


def run(output, rounds, stop):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "literal": TEXT,
        "renderer": "pinned-default-float32",
        "rounds": rounds,
        "completed": False,
        "native_renderer_closed": False,
        "bank_closed": False,
        "vosk_after_renderer_closed": False,
        "physical_listener": False,
        "pcm_stored": False,
        "rows": [],
    }
    retained = []
    try:
        assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE, current=lambda: not stop.is_set())
        if set(assets) != set(STOCK_VOICES):
            raise RuntimeError("verified-stock-assets-unavailable")
        bank_port = None
        with StockVoiceBank(assets) as bank:
            # Known loopback-only local contract. Never persist capability URLs.
            bank_port = bank._server.server_port
            with serve_pocket(stop) as port:
                renderer = TimedRenderer(port, bank)
                for repeat in range(rounds):
                    for voice in STOCK_VOICES:
                        row = {"voice": voice, "round": repeat + 1, "valid_wait_wav": False}
                        report["rows"].append(row)
                        if stop.is_set():
                            raise RuntimeError("probe-stopped")
                        renderer.select_stock_voice(voice)
                        renderer.frames = []
                        started = time.perf_counter()
                        try:
                            audio = renderer.render(TEXT, current=lambda: not stop.is_set())
                            row["full_wav_ms"] = (time.perf_counter() - started) * 1000
                            metrics, pcm = describe_wav(audio)
                            row.update(metrics)
                            if row["valid_wait_wav"]:
                                retained.append((row, pcm))
                            else:
                                pcm.clear()
                            del audio
                        except (LocalSpeechError, wave.Error, ValueError, EOFError) as error:
                            row["failure"] = type(error).__name__
                        finally:
                            frames = renderer.frames
                            row["transport_frames"] = len(frames)
                            row["transport_pcm_bytes"] = sum(frame["pcm_bytes"] for frame in frames)
                            row["first_pcm_ms"] = frames[0]["arrival_ms"] if frames else None
                            row["last_pcm_ms"] = frames[-1]["arrival_ms"] if frames else None
                            row["frames_valid"] = bool(frames) and all(
                                0 < frame["pcm_bytes"] <= 4096 and frame["pcm_bytes"] % 2 == 0
                                for frame in frames
                            )
                            row["transport_parity"] = row["transport_pcm_bytes"] == row.get("samples", -1) * 2
            report["native_renderer_closed"] = studio.socket_closed(port)
            report["bank_served_counts"] = bank.served_counts()
        report["bank_closed"] = studio.socket_closed(bank_port)
        report["all_wavs_valid"] = len(report["rows"]) == rounds * len(STOCK_VOICES) and all(
            row["valid_wait_wav"] and row["frames_valid"] and row["transport_parity"]
            for row in report["rows"]
        )
        if report["native_renderer_closed"] and report["bank_closed"]:
            report["vosk_after_renderer_closed"] = grade(retained, stop)
        report["all_vosk_exact"] = report["vosk_after_renderer_closed"] and all(
            row.get("vosk", {}).get("exact") is True for row in report["rows"]
        )
        report["completed"] = all(
            report[key]
            for key in ("native_renderer_closed", "bank_closed", "all_wavs_valid", "all_vosk_exact")
        )
    finally:
        for _, pcm in retained:
            pcm.clear()
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not report["completed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    with stop_event() as stop:
        run(args.out, args.rounds, stop)
