"""Compare verified public voices in one actual pinned, offline Pocket process."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import threading
import time
import wave

from imperium.pilot.local_speech import PocketSpeech, SAMPLE_RATE
from imperium.pilot.pocket_voice_catalog import STOCK_VOICES, StockVoiceBank, installed_voices
from probe_sealed_dialogue_prefetch import serve_pocket
from run_shared_voice_studio import POCKET_VOICE, PRIVATE


PHRASES = (
    "Good morning. I am here when you need me.",
    "You're free Thursday at twelve and two thirty. Should I offer Joe both?",
    "Of course. Take your time.",
)


def run(output: Path, repeats: int):
    output.mkdir(parents=True, exist_ok=False)
    assets = installed_voices(PRIVATE, POCKET_VOICE)
    if set(assets) != set(STOCK_VOICES):
        raise RuntimeError("complete-four-public-stock-assets-required")
    rows = []
    with StockVoiceBank(assets) as bank, serve_pocket(threading.Event()) as port:
        speech = PocketSpeech(port, stock_bank=bank)
        if set(speech.stock_voices) != set(STOCK_VOICES):
            raise RuntimeError("stock-bank-admission-incomplete")
        # Switch between voices rather than benchmarking four isolated engines.
        for repeat in range(repeats):
            for phrase_index, phrase in enumerate(PHRASES):
                for voice in STOCK_VOICES:
                    speech.select_stock_voice(voice)
                    began = time.monotonic()
                    first = None
                    parts = []
                    for part in speech.stream(phrase, current=lambda: True):
                        if first is None:
                            first = round((time.monotonic() - began) * 1000)
                        parts.append(part)
                    pcm = b"".join(parts)
                    complete = round((time.monotonic() - began) * 1000)
                    frames = len(pcm) // 2
                    if first is None or not 0 < frames <= 20 * SAMPLE_RATE:
                        raise RuntimeError("stock-voice-pcm-unverified")
                    name = f"{voice}-{phrase_index}-{repeat}.wav"
                    with wave.open(str(output / name), "wb") as wav:
                        wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                        wav.writeframes(pcm)
                    rows.append(
                        {
                            "voice": voice,
                            "repeat": repeat,
                            "phrase": phrase_index,
                            "file": name,
                            "frames": frames,
                            "first_pcm_ms": first,
                            "complete_ms": complete,
                            "pcm_sha256": sha256(pcm).hexdigest(),
                        }
                    )
        served = bank.served_counts()
        if served.get("pocket-george") != 0 or any(
            served[voice] < 1 for voice in STOCK_VOICES if voice != "pocket-george"
        ):
            raise RuntimeError("stock-voice-source-not-observed")
    summary = {
        "voices": {
            voice: {
                "samples": len(samples),
                "median_first_pcm_ms": median(row["first_pcm_ms"] for row in samples),
                "median_complete_ms": median(row["complete_ms"] for row in samples),
            }
            for voice in STOCK_VOICES
            if (samples := [row for row in rows if row["voice"] == voice])
        },
        "verified_asset_responses": served,
        "actual_local_pcm": True,
        "single_owned_speech_server": True,
        "listening_or_physical_hearing_verified": False,
        "spend": 0,
        "rows": rows,
    }
    (output / "report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    result = run(args.output, args.repeats)
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}), flush=True)


if __name__ == "__main__":
    main()
