"""Independent pinned local Whisper readback of existing public clock WAVs.

No resynthesis, no model/provider/owner audio. Reuses the existing strict
clock/anchor grader unchanged and keeps the original Vosk observations.
"""

import argparse
import audioop
from hashlib import sha256
import json
from pathlib import Path
import time
import wave

from imperium.pilot.asr_final_review import PinnedWhisperFinal
from probe_spoken_clock_readback import CASES, grade
from run_shared_voice_studio import PRIVATE, WHISPER_FINAL


def run(output):
    output = output.resolve()
    if not output.is_relative_to(PRIVATE.resolve()) or output.exists():
        raise ValueError("new-private-output-required")
    output.mkdir(parents=True)
    sources = (
        ("native-flash", PRIVATE / "tontaube-flash-native-20261202-a"),
        ("pocket", PRIVATE / "spoken-clock-readback-20261202"),
    )
    expected = {case: (times, anchors) for case, _text, times, anchors in CASES}
    report = {
        "complete": False,
        "owner_audio": False,
        "physical_hearing": False,
        "spend": 0,
        "new_synthesis": False,
        "source_reports": {},
        "rows": [],
    }
    try:
        review = PinnedWhisperFinal(WHISPER_FINAL)
        for engine, folder in sources:
            source = folder / "report.json"
            raw = source.read_bytes()
            proof = json.loads(raw)
            if proof.get("complete") is not True:
                raise ValueError("source-probe-not-complete")
            report["source_reports"][engine] = sha256(raw).hexdigest()
            for row in proof["rows"]:
                if engine == "pocket" and row.get("mode") != "baseline":
                    continue
                path = folder / row["file"]
                if not path.resolve().is_relative_to(folder.resolve()):
                    raise ValueError("invalid-fixed-audio-path")
                with wave.open(str(path), "rb") as clip:
                    if (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) != (1, 2, 24000):
                        raise ValueError("unexpected-audio-format")
                    pcm = clip.readframes(clip.getnframes())
                if sha256(pcm).hexdigest() != row["pcm_sha256"]:
                    raise ValueError("existing-pcm-digest-drift")
                decoded = audioop.ratecv(pcm, 2, 1, 24000, 16000, None)[0]
                started = time.monotonic()
                result = review.transcribe(decoded)
                scored = grade(result, *expected[row["case"]])
                report["rows"].append(
                    {
                        "engine": engine,
                        "voice": row.get("voice", "marcus"),
                        "case": row["case"],
                        "pcm_sha256": row["pcm_sha256"],
                        "vosk": {key: row[key] for key in ("transcript", "times_exact", "anchors_exact")},
                        "whisper": {"transcript": result, **scored},
                        "whisper_ms": round((time.monotonic() - started) * 1000, 1),
                    }
                )
        if len(report["rows"]) != 12:
            raise ValueError("expected-twelve-matched-source-rows")
        report["counts"] = {}
        for voice in ("marcus", "pocket-george", "pocket-alba"):
            rows = [row for row in report["rows"] if row["voice"] == voice]
            report["counts"][voice] = {
                kind: {
                    "times": sum(x[kind]["times_exact"] for x in rows),
                    "joint": sum(x[kind]["times_exact"] and x[kind]["anchors_exact"] for x in rows),
                }
                for kind in ("vosk", "whisper")
            }
        report["complete"] = True
    finally:
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["counts"], indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    run(p.parse_args().output)
