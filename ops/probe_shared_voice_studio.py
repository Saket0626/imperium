"""Exercise the owned local Studio in real muted Chrome with a synthetic microphone.

Only run against an isolated local profile intentionally launched for QA. The
one-time local session URL is read privately and never included in the report.
"""

from __future__ import annotations

import argparse
import audioop
import base64
import itertools
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from typing import Any
from urllib.request import build_opener, ProxyHandler
import wave

from websockets.sync.client import connect


ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".vance"
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def wait_for(action, timeout, label):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = action()
        if result:
            return result
        time.sleep(0.15)
    raise TimeoutError(label)


class CDP:
    def __init__(self, client):
        self.client = client
        self.ids = itertools.count(1)

    def rpc(self, command, **params):
        request = next(self.ids)
        self.client.send(json.dumps({"id": request, "method": command, "params": params}))
        while True:
            reply = json.loads(self.client.recv(timeout=20))
            if reply.get("id") == request:
                if "error" in reply:
                    raise RuntimeError(command)
                return reply["result"]

    def evaluate(self, expression):
        reply = self.rpc("Runtime.evaluate", expression=expression, returnByValue=True)
        if reply.get("exceptionDetails"):
            raise RuntimeError("browser-script-error")
        return reply["result"].get("value")

    def screenshot(self, path):
        path.write_bytes(base64.b64decode(self.rpc("Page.captureScreenshot")["data"]))


def prepare_audio(source, destination):
    with wave.open(str(source), "rb") as wav:
        if wav.getsampwidth() != 2 or wav.getnchannels() != 1:
            raise ValueError("use mono PCM16 fixture")
        audio = audioop.ratecv(wav.readframes(wav.getnframes()), 2, 1, wav.getframerate(), 16000, None)[0]
    with wave.open(str(destination), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(16000) + audio + bytes(48000))


def run(args):
    from run_shared_voice_studio import private_url

    url_file = args.url_file.resolve()
    if not url_file.is_relative_to(PRIVATE.resolve()):
        raise ValueError("use a private session URL file")
    from urllib.parse import urlsplit

    url = private_url(url_file, urlsplit(url_file.read_text()).port)
    output = args.output.resolve()
    if not output.is_relative_to(PRIVATE.resolve()):
        raise ValueError("put QA evidence in the ignored private workspace")
    output.mkdir(parents=True, exist_ok=False)
    fake = output / "microphone.wav"
    prepare_audio(args.input, fake)
    proof: dict[str, Any] = {
        "local_chrome": True,
        "synthetic_microphone": True,
        "muted_playback": True,
        "spend": 0,
    }
    with TemporaryDirectory(prefix="vance-studio-chrome-", ignore_cleanup_errors=True) as profile:
        args_chrome = [
            str(CHROME),
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--disable-background-networking",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={fake}%noloop",
            "--mute-audio",
            "--autoplay-policy=no-user-gesture-required",
            "--remote-debugging-port=0",
            f"--user-data-dir={profile}",
            "about:blank",
        ]
        browser = subprocess.Popen(
            args_chrome,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            active = Path(profile) / "DevToolsActivePort"
            wait_for(active.exists, 20, "Chrome not ready")
            port = int(active.read_text().splitlines()[0])
            opener = build_opener(ProxyHandler({}))
            pages = json.load(opener.open(f"http://127.0.0.1:{port}/json/list", timeout=3))
            debug_url = next(page["webSocketDebuggerUrl"] for page in pages if page["type"] == "page")
            with connect(debug_url, proxy=None, max_size=8 * 1024 * 1024) as wire:
                cdp = CDP(wire)
                cdp.rpc("Page.enable")
                cdp.rpc("Runtime.enable")
                cdp.rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1240,
                    height=900,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                cdp.rpc(
                    "Page.addScriptToEvaluateOnNewDocument",
                    source="""
                    window.qa={speech:0,speechWav:0,mediaPlaying:0,mediaEnded:0,mediaPaused:0};
                    window.qaPlayers=[];
                    const originalFetch=window.fetch;
                    window.fetch=async function(url,...args){const speech=String(url).startsWith('/speech?');if(speech)qa.speech++;const response=await originalFetch.call(this,url,...args);if(speech&&response.ok&&response.headers.get('Content-Type')==='audio/wav')qa.speechWav++;return response};
                    const play=HTMLMediaElement.prototype.play;
                    HTMLMediaElement.prototype.play=function(...args){qaPlayers.push(this);this.addEventListener('playing',()=>qa.mediaPlaying++,{once:true});this.addEventListener('ended',()=>qa.mediaEnded++,{once:true});this.addEventListener('pause',()=>qa.mediaPaused++,{once:true});return play.apply(this,args)};
                """,
                )
                cdp.rpc("Page.navigate", url=url)

                def evaluate(expression):
                    return cdp.evaluate(expression)

                wait_for(
                    lambda: evaluate(
                        "document.readyState==='complete' && document.querySelector('#send') && !document.querySelector('#send').disabled"
                    ),
                    30,
                    "Studio handshake failed",
                )
                # Refuse to issue any QA turns against an owner's session.
                wait_for(
                    lambda: evaluate(
                        "document.querySelector('#studio-account-note').textContent.startsWith('Local profile') && document.querySelector('#studio-execution').textContent.startsWith('No external execution')"
                    ),
                    8,
                    "Probe requires a verified local-only profile",
                )
                proof["local_only_account"] = True
                cdp.screenshot(output / "welcome.png")
                evaluate("document.querySelector('#setup-next').click();true")
                wait_for(
                    lambda: evaluate("document.querySelector('#step-label').textContent==='Audio'"),
                    5,
                    "Audio setup",
                )
                cdp.screenshot(output / "audio.png")
                evaluate("document.querySelector('#setup-next').click();true")
                wait_for(
                    lambda: evaluate("document.querySelector('#step-label').textContent==='Rhythm'"),
                    5,
                    "Rhythm setup",
                )
                evaluate("document.querySelector('#setup-next').click();true")
                wait_for(
                    lambda: evaluate("!document.querySelector('#studio-room').hidden"), 5, "Workspace setup"
                )
                cdp.screenshot(output / "workspace.png")
                proof["onboarding"] = True
                # The equivalent mobile layout is exercised in the same
                # authenticated session; no reload/reuse of the private URL.
                cdp.rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                time.sleep(0.3)
                proof["mobile_no_horizontal_overflow"] = evaluate(
                    "document.documentElement.scrollWidth<=innerWidth"
                )
                cdp.screenshot(output / "workspace-mobile.png")
                cdp.rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1240,
                    height=900,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                started = time.monotonic()
                evaluate(
                    "document.querySelector('#text').value='What is eight plus three? Answer in one short sentence.';document.querySelector('#send').click();true"
                )
                text = wait_for(
                    lambda: evaluate(
                        "Array.from(document.querySelectorAll('#thread .entry')).map(x=>x.textContent).find(x=>/VANCE.*(?:11|eleven)/i.test(x))"
                    ),
                    85,
                    "Qwen text answer",
                )
                proof["real_model_text"] = text
                proof["text_reply_ms"] = round((time.monotonic() - started) * 1000)
                wait_for(
                    lambda: evaluate(
                        "qa.mediaEnded>0 && document.querySelector('#status').textContent==='Ready.'"
                    ),
                    35,
                    "Expressive speech did not finish",
                )
                proof["text_audio"] = evaluate("qa")
                if proof["text_audio"]["speechWav"] < 1:
                    raise RuntimeError("Pocket WAV was not observed")
                cdp.screenshot(output / "text-reply.png")
                # A synthetic device exercises the actual capture and Vosk path.
                evaluate("document.querySelector('#mic').click();true")
                wait_for(
                    lambda: evaluate("!document.querySelector('#finish').disabled"),
                    20,
                    "Microphone not started",
                )
                capture_start = time.monotonic()
                with wave.open(str(fake), "rb") as fixture:
                    # Capture the entire known clip, including its trailing
                    # silence; do not assume an interim spelling is accurate.
                    time.sleep(fixture.getnframes() / fixture.getframerate() + 0.75)
                proof["partial_transcript"] = evaluate("document.querySelector('#partial').textContent")
                evaluate("document.querySelector('#finish').click();true")
                transcript = wait_for(
                    lambda: evaluate(
                        "document.querySelector('#status').textContent.includes('Review the transcript') && document.querySelector('#text').value"
                    ),
                    15,
                    "Vosk final transcript",
                )
                proof["recognized_text"] = transcript
                proof["capture_to_review_ms"] = round((time.monotonic() - capture_start) * 1000)
                cdp.screenshot(output / "voice-transcript-review.png")
                expected = "What is the capital of France?"
                proof["transcript_correction_required"] = transcript.strip().lower().rstrip(
                    "?"
                ) != expected.lower().rstrip("?")
                # A real user correction, not an invented ASR success: the
                # observed transcript stays in the report, and the corrected
                # message is submitted via the open transcript-review control.
                evaluate(f"document.querySelector('#text').value={json.dumps(expected)};true")
                proof["submitted_reviewed_text"] = expected
                started = time.monotonic()
                evaluate("document.querySelector('#send').click();true")
                spoken = wait_for(
                    lambda: evaluate(
                        "Array.from(document.querySelectorAll('#thread .entry')).map(x=>x.textContent).find(x=>/VANCE.*Paris/i.test(x))"
                    ),
                    85,
                    "Qwen spoken answer",
                )
                proof["real_model_voice"] = spoken
                proof["voice_review_to_reply_ms"] = round((time.monotonic() - started) * 1000)
                wait_for(
                    lambda: evaluate("qa.mediaPlaying>" + str(proof["text_audio"]["mediaPlaying"])),
                    30,
                    "Voice playback did not start",
                )
                proof["voice_stop"] = evaluate(
                    """(()=>{const p=qaPlayers.at(-1);const before={paused:p.paused,position:p.currentTime,duration:p.duration};const started=performance.now();document.querySelector('#stop').click();return {before,after:{paused:p.paused,srcPresent:p.hasAttribute('src')},command_ms:performance.now()-started};})()"""
                )
                if (
                    proof["voice_stop"]["before"]["paused"]
                    or not proof["voice_stop"]["after"]["paused"]
                    or proof["voice_stop"]["after"]["srcPresent"]
                ):
                    raise RuntimeError("Active media was not stopped and detached")
                time.sleep(0.5)
                cdp.screenshot(output / "voice-interrupted.png")
                proof["after_stop"] = evaluate("qa")
                proof["stop_requested"] = True
                proof["browser_timings"] = evaluate(
                    "JSON.parse(document.querySelector('#metrics').textContent)"
                )
                evaluate("document.querySelector('#leave').click();true")
        finally:
            if browser.poll() is None:
                browser.terminate()
                browser.wait(timeout=10)
            (output / "report.json").write_text(json.dumps(proof, indent=2), encoding="utf-8")
    return proof


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--url-file", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--input", type=Path, default=PRIVATE / "smart-turn/fixtures/complete.wav")
    print(json.dumps(run(cli.parse_args()), indent=2))
