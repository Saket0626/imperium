"""Actual local Chromium synthetic media stream -> worklet -> Vosk finish advisory."""

import argparse
import base64
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
import numpy as np
from websockets.sync.server import serve
from vosk import Model, SetLogLevel
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from probe_stationary_voice_floor import CASES, corpus, signal
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def room(pilot, model):
    lab = BrowserVoiceLab(pilot, "owner", port=0, lifetime=180, model=model, local_reviews=False)
    with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield lab
        finally:
            lab.idle.wait(5)
            server.shutdown()
            worker.join(3)
            assert not worker.is_alive()


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    paths = [
        "ops/test_voice_studio_finish_wait.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/voice_endpoint.py",
        "prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/voice_lab/capture.js",
        "prototype/imperium/pilot/voice_lab/studio-finish-wait.js",
        "prototype/imperium/pilot/voice_lab/index.html",
    ]

    def hashes():
        return {x: sha256((ROOT / x).read_bytes()).hexdigest() for x in paths}

    frozen = hashes()
    report = {
        "complete": False,
        "spend": 0,
        "source_sha256": frozen,
        "stages": [],
        "evidence": "actual Chromium generated media stream and worklet, local Vosk, synthetic source only",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    parts = corpus(ROOT / ".vance/asr-endpoint-matched-20261126")
    case = next(x for x in CASES if x.name == "ordinary-finished")
    pcm, _, _ = signal(parts, case, "Microsoft David Desktop", "stationary")
    extended = np.concatenate((pcm, np.random.default_rng(103).integers(-200, 201, 16000 * 8).astype("<i2")))
    original_hash = sha256(pcm.tobytes()).hexdigest()
    raw = np.repeat(extended, 3).astype("<i2").tobytes()
    payload = base64.b64encode(raw).decode()
    script = """window.qaWait={events:[],fixtureAudio:null};
    const Native=WebSocket;window.WebSocket=class extends Native{constructor(...args){super(...args);this.addEventListener('message',e=>{if(typeof e.data==='string'){const v=JSON.parse(e.data);if(['transcript','turn','capture-error','end-decision'].includes(v.type))qaWait.events.push({type:v.type,final:v.final===true,text:typeof v.text==='string'?v.text:null,finish:v.finish===true,code:v.code??null})}})}send(value){if(typeof value==='string'){const v=JSON.parse(value);if(['mic-finish','mic-start','mic-cancel','mic-end-check'].includes(v.type))qaWait.events.push({type:v.type});}return super.send(value)}};
    Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{const ctx=new AudioContext({sampleRate:48000});await ctx.resume();const dest=ctx.createMediaStreamDestination();const b64=PAYLOAD;const raw=atob(b64),view=new DataView(new ArrayBuffer(raw.length));for(let i=0;i<raw.length;i++)view.setUint8(i,raw.charCodeAt(i));const buf=ctx.createBuffer(1,raw.length/2,48000),samples=buf.getChannelData(0);for(let i=0;i<samples.length;i++)samples[i]=view.getInt16(i*2,true)/32768;const source=ctx.createBufferSource();source.buffer=buf;source.connect(dest);source.start(ctx.currentTime+1);qaWait.fixtureAudio={ctx,source,dest};return dest.stream;}});""".replace(
        "PAYLOAD", json.dumps(payload)
    )
    SetLogLevel(-1)
    model = Model(str(ROOT / ".vance/assets/vosk-model-small-en-us-0.15"))
    with TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "pilot.sqlite3")
        store.register("owner", "+12025550101", "+12025550102", "AC" + "1" * 32, "UTC")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        pilot = Pilot(store, reasoner=None, sms_adapter=None)
        with (
            patch("imperium.pilot.local_voice.respond", return_value=("Fixture voice captured.", None)),
            room(pilot, model) as lab,
            browser(chrome, output, profile_prefix="vance-finish-advisory-chrome-") as (rpc, js, click, shot),
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=script)
            rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!document.getElementById('studio-onboarding').hidden"):
                click("#setup-skip")
            until(lambda: js("!document.getElementById('mic').disabled"), seconds=30)
            js(
                "document.getElementById('auto').checked=true;document.getElementById('barge').checked=false;document.getElementById('speak').checked=false"
            )
            js("document.getElementById('mic').scrollIntoView({block:'center'})")
            point = js(
                "(()=>{const r=document.getElementById('mic').getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}})()"
            )
            rpc("Input.dispatchMouseEvent", type="mousePressed", button="left", clickCount=1, **point)
            rpc("Input.dispatchMouseEvent", type="mouseReleased", button="left", clickCount=1, **point)
            try:
                until(
                    lambda: js(
                        "!document.getElementById('studio-finish-wait').hidden||qaWait.events.some(e=>e.type==='capture-error'||e.type==='mic-finish')"
                    ),
                    seconds=25,
                )
            except TimeoutError:
                diagnostics = js(
                    "({status:document.getElementById('status').textContent,mic:document.getElementById('mic').textContent,partial:document.getElementById('partial').textContent,transcribing,finishing,scope:studioCompanyActive,crew:!!crewContact,capture:wireCapture?{auto:wireCapture.auto,recognized:wireCapture.recognized,watch:wireCapture.watch}:null,events:qaWait.events,fixture:!!qaWait.fixtureAudio,context:qaWait.fixtureAudio?.ctx.state})"
                )
                mark("advisory-timeout", diagnostics=diagnostics)
                shot("timeout-diagnostic")
                raise
            events = js("qaWait.events")
            assert js("!document.getElementById('studio-finish-wait').hidden"), events
            assert not any(e["type"] in {"mic-finish", "turn", "capture-error"} for e in events), events
            assert js(
                "!document.getElementById('finish').disabled&&document.getElementById('studio-finish-wait').textContent.includes('Finish my turn')"
            )
            shot("01-waiting-for-manual-finish")
            mark(
                "stationary-active-advisory-without-auto-submit",
                source_pcm_sha256=original_hash,
                browser_pcm_sha256=sha256(raw).hexdigest(),
            )
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("document.getElementById('studio-finish-wait').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("02-mobile-manual-finish")
            click("#finish")
            until(
                lambda: js(
                    "document.getElementById('studio-finish-wait').hidden&&qaWait.events.some(e=>e.type==='mic-finish')"
                ),
                seconds=10,
            )
            until(lambda: js("qaWait.events.some(e=>e.type==='transcript'&&e.final)"), seconds=15)
            events = js("qaWait.events")
            final = [e["text"] for e in events if e["type"] == "transcript" and e["final"]]
            assert len(final) == 1 and "what time is the meeting" in final[0], events
            assert len([e for e in events if e["type"] == "mic-finish"]) == 1
            js("qaWait.fixtureAudio?.ctx.close()")
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
            assert js("document.getElementById('studio-finish-wait').hidden")
            mark("manual-finish-exact-one-transcript-no-autocutoff", final_synthetic_text=final[0])
        pilot.close()
    marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
    assert marker[0]["verified_closed"] and marker[0]["body_state"] == "completed"
    assert hashes() == frozen
    mark("closed", complete=True, source_unchanged=True, owned_browser_closed=True, physical_hearing=False)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))
