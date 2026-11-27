"""Grade only the known synthetic stock-voice probe phrases with local Vosk."""

import argparse
import audioop
from hashlib import sha256
import json
from pathlib import Path
import re
import wave

from probe_pocket_stock_voices import PHRASES, STOCK_VOICES
from run_shared_voice_studio import VOSK


def words(value):
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", value.lower())


def edit_distance(expected, observed):
    row = list(range(len(observed) + 1))
    for index, word in enumerate(expected, 1):
        next_row = [index]
        for offset, spoken in enumerate(observed, 1):
            next_row.append(min(row[offset] + 1, next_row[-1] + 1, row[offset - 1] + (word != spoken)))
        row = next_row
    return row[-1]


def grade(folder):
    from vosk import KaldiRecognizer, Model, SetLogLevel

    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    rows = report["rows"]
    if not 12 <= len(rows) <= 36:
        raise ValueError("stock-voice-probe-required")
    SetLogLevel(-1)
    model = Model(str(VOSK))
    results = []
    for row in rows:
        voice, phrase, repeat = row["voice"], row["phrase"], row["repeat"]
        if (
            voice not in STOCK_VOICES
            or type(phrase) is not int
            or not 0 <= phrase < len(PHRASES)
            or type(repeat) is not int
            or not 0 <= repeat <= 2
        ):
            raise ValueError("stock-voice-probe-row-invalid")
        filename = f"{voice}-{phrase}-{repeat}.wav"
        if row["file"] != filename:
            raise ValueError("stock-voice-probe-filename-invalid")
        with wave.open(str(folder / filename), "rb") as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) != (
                24000,
                1,
                2,
                row["frames"],
            ):
                raise ValueError("stock-voice-probe-pcm-invalid")
            pcm = wav.readframes(wav.getnframes())
        if sha256(pcm).hexdigest() != row["pcm_sha256"]:
            raise ValueError("stock-voice-probe-digest-invalid")
        pcm16 = audioop.ratecv(pcm, 2, 1, 24000, 16000, None)[0]
        decoder = KaldiRecognizer(model, 16000)
        parts = []
        for offset in range(0, len(pcm16), 3200):
            if decoder.AcceptWaveform(pcm16[offset : offset + 3200]):
                parts.append(json.loads(decoder.Result())["text"])
        parts.append(json.loads(decoder.FinalResult())["text"])
        transcript = " ".join(part for part in parts if part).strip()
        expected = words(PHRASES[phrase])
        edits = edit_distance(expected, words(transcript))
        results.append(
            {
                "voice": voice,
                "phrase": phrase,
                "repeat": repeat,
                "transcript": transcript,
                "words": len(expected),
                "errors": edits,
                "exact": edits == 0,
            }
        )
    summary = {}
    for voice in STOCK_VOICES:
        selected = [row for row in results if row["voice"] == voice]
        if not selected:
            raise ValueError("stock-voice-probe-coverage-incomplete")
        summary[voice] = {
            "n": len(selected),
            "exact_count": sum(row["exact"] for row in selected),
            "word_error_rate": round(
                sum(row["errors"] for row in selected) / sum(row["words"] for row in selected), 3
            ),
        }
    return {"machine_only": True, "summary": summary, "rows": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = grade(args.input)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(result["summary"]))
