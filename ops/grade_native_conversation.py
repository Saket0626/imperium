"""Local word/first-waveform alignment screen of the synthetic native study.

The stored raw model text is not proof that the generated audio contained
those words. This grades only the two completed, explicitly synthetic final
WAVs using the existing offline Vosk asset; no actual listener or download.
"""

from __future__ import annotations

import argparse
import audioop
import hashlib
import json
from pathlib import Path
import wave

from grade_pocket_stock_voices import edit_distance, words
from grade_voice_render import grade_prefix
import run_shared_voice_studio as studio


FINAL = "We settled on Saturday at three in the afternoon."


def grade(directory):
    from vosk import KaldiRecognizer, Model, SetLogLevel

    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    assert report["physical_mic"] is report["physical_listener"] is False
    assert report["native_child_reaped"] and report["chrome_owned_closed"] and studio.VOSK.is_dir()
    SetLogLevel(-1)
    model = Model(str(studio.VOSK))
    rows = []
    for arm in report["arms"]:
        assert arm["mode"] in {"patient", "quick"} and arm["arm_status"] == "completed"
        final = arm["responses"][-1]
        assert final["status"] == "completed"
        name = f"{arm['mode']}-response-{len(arm['responses'])}.wav"
        path = directory / name
        with wave.open(str(path), "rb") as clip:
            assert (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) == (1, 2, 24000)
            assert clip.getnframes() == final["acoustics"]["samples"] and 0 < clip.getnframes() <= 8 * 24000
            pcm = audioop.ratecv(clip.readframes(clip.getnframes()), 2, 1, 24000, 16000, None)[0]
        decoder = KaldiRecognizer(model, 16000)
        decoder.SetWords(True)
        records = []
        for offset in range(0, len(pcm), 3200):
            if decoder.AcceptWaveform(pcm[offset : offset + 3200]):
                records.extend(json.loads(decoder.Result()).get("result", []))
        records.extend(json.loads(decoder.FinalResult()).get("result", []))
        transcript_words = words(" ".join(str(row.get("word", "")) for row in records))
        expected = words(FINAL)
        rows.append(
            {
                "mode": arm["mode"],
                "fixture_wav_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "expected_words": len(expected),
                "audio_word_errors": edit_distance(expected, transcript_words),
                "matches_raw_model_text": transcript_words == words(final["text"]),
                "opening_waveform_alignment": grade_prefix(records, "we settled on", len(pcm) / 32000),
            }
        )
    result = {
        "rows": rows,
        "stored_decoded_text": False,
        "physical_listener": False,
        "evidence": "one offline ASR word screen and waveform-relative alignment, not human intelligibility or actual audible timing",
    }
    (directory / "final-audio-word-screen.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    grade(parser.parse_args().directory)
