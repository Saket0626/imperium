"""Real owned Chromium V8 worklet source replay on verified archived PCM.

No audio output, renderer/startup, speech provider, microphone or inference.
The browser executes the exact source with a deterministic AudioWorklet
processor harness; frame arrival/quantum metrics are simulated, not acoustic.
"""

from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import wave

from build_stock_voice_listening import REPORT_HASH
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "prototype/imperium/pilot/voice_lab/speech-worklet.js"
CANDIDATE = ROOT / "ops/pocket_zero_tail_candidate.mjs"
STUDY = ROOT / "ops/study_pocket_zero_tail.mjs"
VOICES = ("pocket-george", "pocket-alba", "pocket-anna", "pocket-marius")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def sources():
    return {
        str(path.relative_to(ROOT)): digest(path) for path in (BASELINE, CANDIDATE, STUDY, Path(__file__))
    }


def corpus(folder):
    assert digest(folder / "report.json") == REPORT_HASH
    rows = json.loads((folder / "report.json").read_bytes())["rows"]
    assert len(rows) == 24
    fixtures, evidence, seen = [], [], set()
    for row in rows:
        voice, phase, repeat = row["voice"], row["phrase"], row["repeat"]
        assert voice in VOICES and phase in (0, 1, 2) and repeat in (0, 1)
        filename = f"{voice}-{phase}-{repeat}.wav"
        assert row["file"] == filename and filename not in seen
        seen.add(filename)
        with wave.open(str(folder / filename), "rb") as wav:
            assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (
                1,
                2,
                24000,
                row["frames"],
            )
            pcm = wav.readframes(wav.getnframes())
        assert sha256(pcm).hexdigest() == row["pcm_sha256"]
        samples = [value for (value,) in struct.iter_unpack("<h", pcm)]
        lead = tail = 0
        for value in samples:
            if value:
                break
            lead += 1
        for value in reversed(samples):
            if value:
                break
            tail += 1
        evidence.append(
            {
                "voice": voice,
                "phase": phase,
                "repeat": repeat,
                "samples": len(samples),
                "leading_zero_samples": lead,
                "trailing_zero_samples": tail,
                "pcm_sha256": row["pcm_sha256"],
            }
        )
        if phase in (1, 2) and repeat == 1:
            fixtures.append({"id": filename, "voice": voice, "base64": base64.b64encode(pcm).decode("ascii")})
    assert len(fixtures) == 8 and all(row["trailing_zero_samples"] == 4800 for row in evidence)
    return fixtures, evidence


def expression(fixtures):
    candidate = re.sub(r"^export ", "", CANDIDATE.read_text(encoding="utf-8"), flags=re.MULTILINE)
    study = STUDY.read_text(encoding="utf-8").split("async function main(){", 1)[0]
    study = re.sub(r"^import .*;\n", "", study, flags=re.MULTILINE)
    study = re.sub(r"^export ", "", study, flags=re.MULTILINE)
    return (
        """(()=>{'use strict';const assert={
        equal(a,b,why){if(a!==b)throw Error((why||'assertion')+': '+a+' !== '+b);}
        };"""
        + candidate
        + "\n"
        + study
        + "const fixtures="
        + json.dumps(fixtures)
        + ".map(row=>{const raw=atob(row.base64),pcm=new Int16Array(raw.length/2);"
        + "for(let i=0;i<pcm.length;i++){const v=raw.charCodeAt(2*i)|(raw.charCodeAt(2*i+1)<<8);pcm[i]=v>=32768?v-65536:v;}return {id:row.id,voice:row.voice,pcm};});"
        + "return evaluate("
        + json.dumps(BASELINE.read_text(encoding="utf-8"))
        + ",fixtures);})()"
    )


def run(chrome, folder, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "completed": False,
        "source_sha256": sources(),
        "raw_new_audio_stored": False,
        "actual_audio_output": False,
    }
    try:
        fixtures, evidence = corpus(folder)
        report["corpus_tail_evidence"] = evidence
        with browser(chrome, output, profile_prefix="vance-pocket-zero-tail-chrome-") as (
            rpc,
            _js,
            _click,
            _screenshot,
        ):
            rpc("Page.navigate", url="about:blank")
            result = rpc(
                "Runtime.evaluate", expression=expression(fixtures), returnByValue=True, awaitPromise=True
            )
            if "exceptionDetails" in result:
                report["error_type"] = "chromium-replay-exception"
                report["error_text"] = result["exceptionDetails"].get("exception", {}).get("description", "")
                raise RuntimeError("replay-js-failed")
            report["study"] = result["result"]["value"]
            report["completed"] = True
    finally:
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        report["sources_unchanged"] = sources() == report["source_sha256"]
        report["completed"] = report["completed"] and report["chrome_closed"] and report["sources_unchanged"]
        report["candidate_pass"] = report["completed"] and report["study"]["passed"]
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "completed": report["completed"],
                "candidate_pass": report["candidate_pass"],
                "chrome_closed": report["chrome_closed"],
                "sources_unchanged": report["sources_unchanged"],
                "schedules": report["study"]["schedules"],
                "gates": report["study"]["gates"],
                "controls": report["study"]["controls"],
            },
            indent=2,
        )
    )
    raise SystemExit(0 if report["candidate_pass"] else 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(args.chrome, args.corpus, args.out)
