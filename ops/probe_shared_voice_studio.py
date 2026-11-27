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

    def click(self, selector):
        rect = self.evaluate(
            "(()=>{const e=document.querySelector("
            + json.dumps(selector)
            + ");e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()"
        )
        for event in ("mousePressed", "mouseReleased"):
            self.rpc("Input.dispatchMouseEvent", type=event, button="left", clickCount=1, **rect)


def prepare_audio(source, destination):
    with wave.open(str(source), "rb") as wav:
        if wav.getsampwidth() != 2 or wav.getnchannels() != 1:
            raise ValueError("use mono PCM16 fixture")
        audio = audioop.ratecv(wav.readframes(wav.getnframes()), 2, 1, wav.getframerate(), 16000, None)[0]
    with wave.open(str(destination), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(16000) + audio + bytes(48000))


def run_streaming_mixed(cdp, proof, output, fake):
    """Actual Vosk -> exact spoken arithmetic -> model context correction."""
    evaluate = cdp.evaluate

    def current_sample():
        return evaluate("JSON.parse(document.querySelector('#metrics').textContent).at(-1)")

    def wait_reply(pattern):
        return wait_for(
            lambda: evaluate(
                "Array.from(document.querySelectorAll('#thread .entry')).map(x=>x.textContent).find(x=>new RegExp("
                + json.dumps(pattern)
                + ",'i').test(x))"
            ),
            85,
            "Expected shared assistant reply",
        )

    def submit(text=None):
        if text is not None:
            evaluate(f"document.querySelector('#text').value={json.dumps(text)};true")
        cdp.click("#send")

    def wait_full(previous):
        wait_for(
            lambda: evaluate(
                f"qa.finished>{previous['finished']} && qa.signal>{previous['signal']} && document.querySelector('#status').textContent==='Ready.'"
            ),
            35,
            "Streaming playback did not finish",
        )
        wait_for(lambda: evaluate("qa.closedSockets===qa.mediaSockets"), 8, "Streaming socket not closed")
        result = evaluate("qa")
        sample = current_sample()
        if result["speechWav"] or result["installed"] or sample["stream_first_rendered_signal_ms"] is None:
            raise RuntimeError("Unexpected nonstreaming renderer")
        return result, sample

    # Microphone capture itself activates the real streaming audio context;
    # no test-only prepare call or synthetic playback acknowledgment.
    cdp.click("#mic")
    wait_for(lambda: evaluate("!document.querySelector('#finish').disabled"), 20, "Microphone not started")
    capture_start = time.monotonic()
    with wave.open(str(fake), "rb") as fixture:
        time.sleep(fixture.getnframes() / fixture.getframerate() + 0.75)
    proof["partial_transcript"] = evaluate("document.querySelector('#partial').textContent")
    cdp.click("#finish")
    transcript = wait_for(
        lambda: evaluate(
            "document.querySelector('#status').textContent.includes('Review the transcript') && document.querySelector('#text').value"
        ),
        15,
        "Vosk final transcript",
    )
    proof["recognized_text"] = transcript
    proof["capture_to_review_ms"] = round((time.monotonic() - capture_start) * 1000)
    cdp.screenshot(output / "spoken-arithmetic-review.png")
    if transcript.strip().lower().rstrip(".") != "eight plus three":
        raise RuntimeError("Known synthetic arithmetic phrase was not recognized exactly")
    proof["arithmetic_recognized_exactly"] = True
    previous = evaluate("qa")
    submit()
    proof["arithmetic_reply"] = wait_reply(r"VANCE.*(?:11|eleven)")
    after_math, arithmetic = wait_full(previous)
    proof["arithmetic_timing"] = arithmetic
    proof["arithmetic_audio"] = after_math
    # Host timing distinguishes a true no-model deterministic path from a
    # model-generated fast response. Some hosts omit the field for no work.
    if arithmetic.get("model_ms") not in (None, 0):
        raise RuntimeError("Arithmetic unexpectedly called the local model")
    proof["arithmetic_zero_model_call_timing"] = True
    cdp.screenshot(output / "spoken-arithmetic-reply.png")

    submit("What is the capital of France?")
    proof["actual_model_reply"] = wait_reply(r"VANCE.*Paris")
    after_question, question = wait_full(after_math)
    proof["question_timing"] = question
    proof["question_audio"] = after_question
    if not question.get("model_ms"):
        raise RuntimeError("Ordinary question did not expose actual model timing")
    cdp.screenshot(output / "model-question-reply.png")

    submit("I meant Italy instead. What is its capital?")
    proof["actual_model_corrected_reply"] = wait_reply(r"VANCE.*Rome")
    wait_for(
        lambda: evaluate(
            f"qa.signal>{after_question['signal']} && qa.playing>{after_question['playing']} && neuralStream!==null"
        ),
        30,
        "Corrected reply never rendered PCM",
    )
    proof["correction_stop"] = evaluate(
        """(()=>{const before={...qa},started=performance.now();document.querySelector('#stop').click();return {before,after:{...qa},command_ms:performance.now()-started,retired:neuralStream===null};})()"""
    )
    stopped = proof["correction_stop"]
    if (
        not stopped["retired"]
        or stopped["after"]["workletDisconnects"] <= stopped["before"]["workletDisconnects"]
        or stopped["after"]["stopMessages"] <= stopped["before"]["stopMessages"]
    ):
        raise RuntimeError("Active streaming renderer was not disconnected synchronously")
    wait_for(lambda: evaluate("qa.closedSockets===qa.mediaSockets"), 8, "Interrupted stream did not close")
    time.sleep(0.5)
    proof["after_stop"] = evaluate("qa")
    if proof["after_stop"]["finished"] != after_question["finished"]:
        raise RuntimeError("Interrupted stream incorrectly finished")
    correction = current_sample()
    proof["correction_timing"] = correction
    if (
        not correction.get("model_ms")
        or correction.get("stream_first_rendered_signal_ms") is None
        or not correction.get("interrupted")
    ):
        raise RuntimeError("Correction lacks actual model and interruption timings")
    proof["browser_timings"] = evaluate("JSON.parse(document.querySelector('#metrics').textContent)")
    proof["evidence"] = (
        "Actual Vosk and Qwen, real Pocket PCM WebSocket and muted Chromium AudioWorklet; first rendered signal and synchronous disconnect, not intelligibility or acoustic stop."
    )
    cdp.screenshot(output / "model-correction-stopped.png")
    cdp.click("#leave")
    wait_for(
        lambda: evaluate("document.querySelector('#studio-header-state').textContent==='Session ended'"),
        8,
        "Private session did not end",
    )
    proof["session_ended"] = True


def run_shadow_review(cdp, proof, output, fake):
    """Actual primary/alternate recognition with an explicit user edit."""
    evaluate = cdp.evaluate
    if not evaluate("transcriptShadowEnabled===true"):
        raise RuntimeError("Optional shadow review not negotiated")
    cdp.click("#mic")
    wait_for(lambda: evaluate("!document.querySelector('#finish').disabled"), 20, "Microphone not started")
    with wave.open(str(fake), "rb") as fixture:
        time.sleep(fixture.getnframes() / fixture.getframerate() + 0.75)
    proof["partial_transcript"] = evaluate("document.querySelector('#partial').textContent")
    started = time.monotonic()
    cdp.click("#finish")
    primary = wait_for(
        lambda: evaluate(
            "document.querySelector('#status').textContent.includes('Review the transcript') && document.querySelector('#text').value"
        ),
        15,
        "Missing primary Vosk review",
    )
    proof["primary_transcript"] = primary
    proof["primary_review_ms"] = round((time.monotonic() - started) * 1000)
    alternate = wait_for(
        lambda: evaluate(
            "!document.querySelector('#transcript-shadow').hidden && document.querySelector('#transcript-shadow-text').textContent"
        ),
        5,
        "Optional local final suggestion unavailable",
    )
    proof["alternate_transcript"] = alternate
    proof["alternate_visible_ms_after_finish"] = round((time.monotonic() - started) * 1000)
    if "france" not in alternate.lower() or "france" in primary.lower():
        raise RuntimeError("Preserved France misrecognition fixture did not demonstrate correction")
    proof["primary_not_replaced"] = evaluate(
        f"document.querySelector('#text').value==={json.dumps(primary)} && document.querySelectorAll('#thread .entry').length===0"
    )
    if not proof["primary_not_replaced"]:
        raise RuntimeError("Alternate unexpectedly replaced or submitted original transcript")
    cdp.screenshot(output / "alternate-offered.png")
    cdp.click("#transcript-shadow-use")
    proof["explicit_selection_only"] = evaluate(
        f"document.querySelector('#text').value==={json.dumps(alternate)} && document.querySelector('#transcript-shadow').hidden && document.querySelectorAll('#thread .entry').length===0"
    )
    if not proof["explicit_selection_only"]:
        raise RuntimeError("Alternate selection did not remain an unsubmitted edit")
    cdp.screenshot(output / "alternate-selected.png")
    cdp.click("#send")
    answer = wait_for(
        lambda: evaluate(
            "Array.from(document.querySelectorAll('#thread .entry')).map(x=>x.textContent).find(x=>/VANCE.*Paris/i.test(x))"
        ),
        85,
        "Actual model did not answer reviewed correction",
    )
    proof["explicitly_submitted_model_reply"] = answer
    wait_for(lambda: evaluate("qa.finished>0 || qa.mediaEnded>0"), 35, "Local speech reply did not finish")
    proof["model_timing"] = evaluate("JSON.parse(document.querySelector('#metrics').textContent).at(-1)")
    if not proof["model_timing"].get("model_ms"):
        raise RuntimeError("Actual model timing absent")
    cdp.screenshot(output / "reviewed-model-reply.png")
    cdp.click("#leave")
    wait_for(
        lambda: evaluate("document.querySelector('#studio-header-state').textContent==='Session ended'"),
        8,
        "Private session did not end",
    )
    proof["session_ended"] = True
    proof["evidence"] = (
        "Actual local Vosk and pinned Whisper final review, explicit browser selection and submission to actual Qwen; synthetic microphone only, no external provider or automatic replacement."
    )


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
                    window.qa={speech:0,speechWav:0,mediaPlaying:0,mediaEnded:0,mediaPaused:0,mediaSockets:0,closedSockets:0,pcmFrames:0,playing:0,signal:0,finished:0,workletDisconnects:0,stopMessages:0,installed:0};
                    window.qaPlayers=[];
                    const OriginalSocket=WebSocket;
                    window.WebSocket=class extends OriginalSocket {constructor(url,...args){super(url,...args);if(String(url).endsWith('/speech-stream')){qa.mediaSockets++;this.addEventListener('close',()=>qa.closedSockets++);this.addEventListener('message',e=>{if(e.data instanceof ArrayBuffer)qa.pcmFrames++;});}}};
                    const OriginalNode=AudioWorkletNode;
                    window.AudioWorkletNode=class extends OriginalNode {constructor(context,name,options){super(context,name,options);this.qaSpeech=name==='vance-pcm-speech';if(this.qaSpeech){this.port.addEventListener('message',({data})=>{if(['playing','signal','finished'].includes(data.type))qa[data.type]++;});this.port.start();const post=this.port.postMessage.bind(this.port);this.port.postMessage=(...args)=>{if(args[0]?.type==='stop')qa.stopMessages++;return post(...args);};}} disconnect(...args){if(this.qaSpeech)qa.workletDisconnects++;return super.disconnect(...args);}};
                    const originalSpeak=speechSynthesis.speak.bind(speechSynthesis);speechSynthesis.speak=(...args)=>{qa.installed++;return originalSpeak(...args);};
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
                if args.scenario == "mixed-streaming":
                    run_streaming_mixed(cdp, proof, output, fake)
                    return proof
                if args.scenario == "shadow-review":
                    run_shadow_review(cdp, proof, output, fake)
                    return proof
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
                        "(qa.mediaEnded>0 || qa.finished>0) && document.querySelector('#status').textContent==='Ready.'"
                    ),
                    35,
                    "Expressive speech did not finish",
                )
                proof["text_audio"] = evaluate("qa")
                if proof["text_audio"]["speechWav"] < 1 and proof["text_audio"]["finished"] < 1:
                    raise RuntimeError("Pocket media was not observed")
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
                    lambda: evaluate(
                        f"qa.mediaPlaying>{proof['text_audio']['mediaPlaying']} || qa.signal>{proof['text_audio']['signal']}"
                    ),
                    30,
                    "Voice playback did not start",
                )
                if evaluate("typeof neuralStream!=='undefined' && neuralStream!==null"):
                    proof["voice_stop"] = evaluate(
                        """(()=>{const before={...qa},started=performance.now();document.querySelector('#stop').click();return {before,after:{...qa},command_ms:performance.now()-started,retired:neuralStream===null};})()"""
                    )
                    observed = proof["voice_stop"]
                    if (
                        not observed["retired"]
                        or observed["after"]["workletDisconnects"] <= observed["before"]["workletDisconnects"]
                    ):
                        raise RuntimeError("Active streaming renderer was not disconnected")
                    wait_for(
                        lambda: evaluate("qa.closedSockets===qa.mediaSockets"),
                        8,
                        "Streaming socket not closed",
                    )
                else:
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
    cli.add_argument(
        "--scenario",
        choices=("buffered-review", "mixed-streaming", "shadow-review"),
        default="buffered-review",
    )
    print(json.dumps(run(cli.parse_args()), indent=2))
