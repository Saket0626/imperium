"""Small matched actual LFM3 first-word packet attribution, synthetic only.

Two fresh identical plain-question sessions in one pinned native process;
exact browser PCM sample metadata plus offline word alignment after closure.
Explicit synthetic output artifacts only, no user microphone or account.
"""

from __future__ import annotations

import argparse
import audioop
import base64
from functools import partial
import hashlib
import json
from pathlib import Path
import secrets
import socket
import threading
import wave

from websockets.sync.server import serve

from grade_pocket_stock_voices import edit_distance, words
from grade_voice_render import grade_prefix
from native_timing_attribution import attribute
from probe_native_conversation import OBSERVATION, ROOT, artifacts, model_process, wav_write
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from vance_native_voice_lab import session, static
import run_shared_voice_studio as studio


INPUT = ROOT / ".vance/native-voice-inputs/plain.wav"
INPUT_SHA = "eb7a0603023db745ac566ef1bc0fedd0e7b6e2852a975bbd90f8475452f1ec0a"


def input_pcm():
    assert hashlib.sha256(INPUT.read_bytes()).hexdigest() == INPUT_SHA
    with wave.open(str(INPUT), "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (
            1,
            2,
            8000,
            28787,
        )
        return audioop.ratecv(wav.readframes(wav.getnframes()), 2, 1, 8000, 16000, None)[0]


def arm(index, url, pcm, rpc, js, click, output):
    rpc("Page.navigate", url="about:blank")
    until(lambda: js("location.href==='about:blank'"))
    rpc("Page.navigate", url=url)
    until(lambda: js("typeof start==='function'&&document.getElementById('room')!==null"))
    if js("!byId('onboarding').hidden"):
        click("#setup-skip")
    js("byId('pace').value='patient';byId('pace').dispatchEvent(new Event('change'))")
    rpc("Runtime.evaluate", expression="byId('start').click()", userGesture=True, returnByValue=True)
    until(lambda: js("micFrames>0&&byId('status').textContent==='Listening…'"), seconds=45)
    try:
        js(f"playFixture('question',{json.dumps(base64.b64encode(pcm).decode('ascii'))})")
        until(
            lambda: js(
                "timing.snapshot().length===1&&timing.snapshot()[0].response_status==='completed'&&!busy&&!playing.size&&!utterance"
            ),
            seconds=25,
        )
        turn = js("timing.snapshot()[0]")
        raw = js("qa.responses[0]")
        frames = [base64.b64decode(chunk, validate=True) for chunk in raw.pop("chunks")]
        native_pcm = b"".join(frames)
        assert 0 < len(native_pcm) <= 8 * 24000 * 2 and len(native_pcm) % 2 == 0
        assert [len(frame) // 2 for frame in frames] == [row["end"] - row["start"] for row in turn["ranges"]]
        assert turn["total_arrived_samples"] == len(native_pcm) // 2
        assert raw["status"] == "completed" and "paris" in raw["text"].casefold()
        clip = output / f"reply-{index}.wav"
        wav_write(clip, native_pcm, 24000)
        result = {
            "arm": index,
            "turn": turn,
            "raw_model_text": raw["text"],
            "clip_sha256": hashlib.sha256(clip.read_bytes()).hexdigest(),
            "packet_parity": True,
        }
        (output / f"arm-{index}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    finally:
        if js("!byId('end').disabled"):
            click("#end")
        until(lambda: js("timing.snapshot().length===0&&!socket&&!context"))
        js("qa.input.track.stop();qa.input.ctx.close()")
    return result


def align(output, arms):
    from vosk import Model, KaldiRecognizer, SetLogLevel

    assert studio.VOSK.is_dir()
    SetLogLevel(-1)
    model = Model(str(studio.VOSK))
    for row in arms:
        path = output / f"reply-{row['arm']}.wav"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["clip_sha256"]
        with wave.open(str(path), "rb") as wav:
            pcm = audioop.ratecv(wav.readframes(wav.getnframes()), 2, 1, 24000, 16000, None)[0]
        decoder = KaldiRecognizer(model, 16000)
        decoder.SetWords(True)
        records = []
        for offset in range(0, len(pcm), 3200):
            if decoder.AcceptWaveform(pcm[offset : offset + 3200]):
                records.extend(json.loads(decoder.Result()).get("result", []))
        records.extend(json.loads(decoder.FinalResult()).get("result", []))
        actual = words(" ".join(str(word.get("word", "")) for word in records))
        expected = words(row["raw_model_text"])
        row["word_screen"] = {"words": len(expected), "errors": edit_distance(expected, actual)}
        opening = (
            grade_prefix(records, " ".join(expected[:3]), len(pcm) / 32000)
            if len(expected) >= 3 and all(word.isalpha() for word in expected[:3])
            else {"verified": False, "reason": "unavailable-exact-opening"}
        )
        row["opening_alignment"] = opening
        if opening["verified"]:
            row["attribution"] = attribute(row["turn"], round(opening["opening_start_ms"] * 24))


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    pcm = input_pcm()
    report = {
        "artifact_hashes": artifacts(),
        "input_sha256": INPUT_SHA,
        "physical_mic": False,
        "physical_listener": False,
        "arms": [],
    }
    relay_port = None
    try:
        with model_process(output, report) as (port, key), socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            relay_port = listener.getsockname()[1]
            origin = f"http://127.0.0.1:{relay_port}"
            token = secrets.token_urlsafe(24)
            slot = threading.Lock()
            with serve(
                partial(session, port, key, token, slot, None),
                sock=listener,
                origins=[origin],
                process_request=partial(static, origin),
                compression=None,
                max_size=4096,
                close_timeout=1,
            ) as lab:
                thread = threading.Thread(target=lab.serve_forever, daemon=True)
                thread.start()
                try:
                    with browser(chrome, output, profile_prefix="vance-lfm3-timing-chrome-") as (
                        rpc,
                        js,
                        click,
                        _screenshot,
                    ):
                        rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVATION)
                        for index in (1, 2):
                            report["arms"].append(
                                arm(index, f"{origin}/#{token}", pcm, rpc, js, click, output)
                            )
                            until(lambda: not slot.locked(), seconds=8)
                finally:
                    lab.shutdown()
                    thread.join(5)
                    assert not thread.is_alive() and not slot.locked()
        report["relay_cleanup"] = studio.confirm_port_cleanup({"relay": relay_port})
        markers = [
            json.loads(path.read_text(encoding="utf-8")) for path in output.glob("browser-ownership-*.json")
        ]
        report["chrome_owned_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        assert report["relay_cleanup"]["closed"] and report["chrome_owned_closed"]
        align(output, report["arms"])
    except Exception as error:
        report["error_type"] = type(error).__name__
        raise
    finally:
        if "relay_cleanup" not in report:
            report["relay_cleanup"] = studio.confirm_port_cleanup({"relay": relay_port})
        report["source_sha256"] = {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                "ops/native_voice_lab/timing.js",
                "ops/native_voice_lab/voice.js",
                "ops/vance_native_voice_lab.py",
            )
        }
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "arms": [
                    {
                        "arm": row["arm"],
                        "raw_model_text": row["raw_model_text"],
                        "word_screen": row["word_screen"],
                        "opening_alignment": row["opening_alignment"],
                        "attribution": row.get("attribution"),
                    }
                    for row in report["arms"]
                ],
                "native_child_reaped": report["native_child_reaped"],
                "chrome_owned_closed": report["chrome_owned_closed"],
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(args.chrome, args.out)
