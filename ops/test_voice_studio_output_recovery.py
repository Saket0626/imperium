"""Matched old/current expressive output context loss in muted Chromium.

Production shared Studio, local auth/host, exact media and worklet. Replay an
already-approved cached synthetic speech fixture, not native synthesis. The
old asset is served only by its disposable fixture host, never installed.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import threading
import time
from tempfile import TemporaryDirectory
import wave
from unittest.mock import patch

from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
CLIP = ROOT / ".vance/lfm3-native-run-1/reply-01.wav"
CLIP_SHA = "87b606cb8020c26844f185f63f2b961d8e13bec4b5bd339e8ee6fae1cbf19fb0"
REPLY = "The capital of France is Paris."
QUESTION = "What is the capital of France?"
OBSERVATION = r"""(()=>{
  const qa=window.qa={nodes:[],states:[],media:0,closed:0,wireFrames:0,installed:0,buffered:0};
  const NativeContext=window.AudioContext,NativeNode=window.AudioWorkletNode,NativeSocket=window.WebSocket;
  window.AudioContext=class extends NativeContext{
    constructor(...args){super(...args);if(this.sampleRate===24000){window.outputContext=this;
      this.addEventListener('statechange',()=>qa.states.push({state:this.state,at:performance.now()}));}}
  };
  window.AudioWorkletNode=class extends NativeNode{
    constructor(context,name,...args){super(context,name,...args);if(name==='vance-pcm-speech'){
      this.record={playing:0,signal:0,finished:0,disconnects:0,finishSamples:null,disconnectAt:null};qa.nodes.push(this.record);
      this.port.addEventListener('message',({data})=>{if(['playing','signal','finished'].includes(data.type))this.record[data.type]++;
        if(data.type==='finished')this.record.finishSamples=data.samples;});this.port.start();}}
    disconnect(...args){if(this.record){this.record.disconnects++;this.record.disconnectAt=performance.now();}return super.disconnect(...args);}
  };
  window.WebSocket=class extends NativeSocket{
    constructor(url,...args){super(url,...args);if(String(url).endsWith('/speech-stream')){
      qa.media++;this.addEventListener('close',()=>qa.closed++);this.addEventListener('message',e=>{if(e.data instanceof ArrayBuffer)qa.wireFrames++;});}}
  };
  const originalFetch=window.fetch;window.fetch=(url,...args)=>{if(String(url).startsWith('/speech?'))qa.buffered++;return originalFetch.call(window,url,...args);};
  speechSynthesis.speak=()=>{qa.installed++;};
})()"""


class CachedSpeech:
    def __init__(self, pcm):
        self.pcm = pcm
        self.stream_calls = self.render_calls = 0
        self.completed = 0

    def stream(self, text, *, current):
        assert text == REPLY
        self.stream_calls += 1
        for start in range(0, len(self.pcm), 4096):
            if not current():
                raise LocalSpeechError("stale-local-speech")
            yield self.pcm[start : start + 4096]
            # Bounded fixture arrival pacing leaves a real active stream at
            # context loss; this is not native producer timing evidence.
            time.sleep(0.025)
        self.completed += 1

    def render(self, text, *, current):
        assert text == REPLY
        assert current()
        self.render_calls += 1
        return PocketSpeech._closed_wav(self.pcm)


class Reasoner:
    def respond(self, **_context):
        return {"reply": REPLY, "action": None}, {"total_tokens": 12}


@contextmanager
def room(pcm, *, old_asset=None):
    with TemporaryDirectory(prefix="vance-output-recovery-") as directory:
        store = Store(Path(directory) / "pilot.sqlite3")
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        pilot = Pilot(store, reasoner=Reasoner(), sms_adapter=None, daily_model_calls=20, capabilities={})
        renderer = CachedSpeech(pcm)
        lab = BrowserVoiceLab(pilot, "owner", port=0, lifetime=90, speech_renderer=renderer)

        def request(connection, req):
            response = lab.request(connection, req)
            if old_asset is not None and req.path == "/speech-stream.js" and response.status_code == 200:
                response.body = old_asset
                del response.headers["Content-Length"]
                response.headers["Content-Length"] = str(len(old_asset))
            return response

        try:
            with serve(lab.handle, "127.0.0.1", 0, process_request=request, close_timeout=0.2) as server:
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    yield lab, store, renderer
                finally:
                    if lab.connection is not None:
                        lab.connection.close()
                    assert lab.idle.wait(5)
                    server.shutdown()
                    thread.join(5)
                    assert not thread.is_alive()
        finally:
            pilot.close()


def journal(store):
    with store.read_db() as db:
        return [
            dict(row)
            for row in db.execute("SELECT state,heard FROM local_voice_turns ORDER BY created,generation")
        ]


def run(chrome, output, baseline):
    output.mkdir(parents=True, exist_ok=False)
    old_asset = baseline.read_bytes()
    assert b"activeStreams" not in old_asset and b"function start(" in old_asset
    assert hashlib.sha256(CLIP.read_bytes()).hexdigest() == CLIP_SHA
    with wave.open(str(CLIP), "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (
            1,
            2,
            24000,
            61440,
        )
        pcm = wav.readframes(wav.getnframes())
    report = {
        "cached_synthetic_clip_sha256": CLIP_SHA,
        "audio_samples": len(pcm) // 2,
        "actual_synthesis": False,
        "physical_listener": False,
    }
    with patch(
        "requests.Session.send", side_effect=AssertionError("unexpected external request")
    ) as outbound:
        with browser(chrome, output, profile_prefix="vance-output-recovery-chrome-") as (
            rpc,
            js,
            click,
            screenshot,
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVATION)

            def enter(lab):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                    )
                )
                click("#setup-skip")
                assert js("neuralStreaming&&el('speak').checked&&el('neural').checked")
                prepare()

            def prepare():
                rpc(
                    "Runtime.evaluate",
                    expression="window.VancePcmSpeech.prepare()",
                    userGesture=True,
                    returnByValue=True,
                )
                until(lambda: js("window.VancePcmSpeech.ready()"), seconds=8)

            def ask():
                js(f"el('text').value={json.dumps(QUESTION)}")
                click("#send")

            def suspend_active():
                until(
                    lambda: js(
                        "qa.nodes.length===1&&qa.nodes[0].signal===1&&qa.wireFrames>2&&!!neuralStream"
                    ),
                    seconds=10,
                )
                assert js("qa.nodes[0].finished===0")
                js("window.outputContext.suspend()")
                until(lambda: js("qa.states.some(s=>s.state==='suspended')"), seconds=3)

            with room(pcm, old_asset=old_asset) as (lab, store, renderer):
                enter(lab)
                ask()
                suspend_active()
                # Observe the old source under the same bounded fault window.
                time.sleep(0.35)
                old = js(
                    "({ready:window.VancePcmSpeech.ready(),retained:!!neuralStream,node:qa.nodes[0],media:qa.media,frames:qa.wireFrames})"
                )
                assert old["retained"] and old["node"]["disconnects"] == old["node"]["finished"] == 0
                assert journal(store)[-1] == {"state": "ready", "heard": 0}
                report["baseline"] = {
                    "retained_after_350ms": old["retained"],
                    "node_disconnected": False,
                    "journal": journal(store),
                    "wire_frames": old["frames"],
                }
                click("#stop")
                until(lambda: journal(store)[-1] == {"state": "interrupted", "heard": 0})
                click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )

            with room(pcm) as (lab, store, renderer):
                enter(lab)
                ask()
                suspend_active()
                until(
                    lambda: js(
                        "qa.nodes[0].disconnects===1&&!neuralStream&&el('status').textContent.includes('Expressive speech stopped')"
                    ),
                    seconds=3,
                )
                until(lambda: journal(store)[-1] == {"state": "interrupted", "heard": 0}, seconds=4)
                until(lambda: js("qa.closed===1"), seconds=4)
                time.sleep(0.35)
                stopped = js(
                    "({node:qa.nodes[0],states:qa.states,media:qa.media,frames:qa.wireFrames,closed:qa.closed,installed:qa.installed,buffered:qa.buffered,ready:window.VancePcmSpeech.ready()})"
                )
                assert (
                    stopped["node"]["finished"] == 0
                    and stopped["media"] == 1
                    and stopped["installed"] == stopped["buffered"] == 0
                )
                assert not stopped["ready"] and stopped["closed"] == 1
                suspend_at = next(event["at"] for event in stopped["states"] if event["state"] == "suspended")
                disconnect_ms = stopped["node"]["disconnectAt"] - suspend_at
                assert 0 <= disconnect_ms <= 300, disconnect_ms
                screenshot("expressive-output-stopped-text-retained")
                report["candidate"] = {
                    "state_event_to_disconnect_ms": round(disconnect_ms, 3),
                    "journal_after_loss": journal(store),
                    "wire_frames": stopped["frames"],
                    "no_fallback": True,
                    "no_complete_ack": True,
                }
                prepare()
                ask()
                until(lambda: journal(store)[-1] == {"state": "played", "heard": len(REPLY)}, seconds=12)
                finished = js(
                    "({nodes:qa.nodes,media:qa.media,closed:qa.closed,installed:qa.installed,buffered:qa.buffered})"
                )
                assert finished["media"] == finished["closed"] == 2 and len(finished["nodes"]) == 2
                assert finished["nodes"][0]["finished"] == 0 and finished["nodes"][1]["finished"] == 1
                assert finished["nodes"][1]["finishSamples"] == len(pcm) // 2
                assert finished["installed"] == finished["buffered"] == renderer.render_calls == 0
                report["retry"] = {
                    "journal": journal(store),
                    "exact_drained_samples": finished["nodes"][1]["finishSamples"],
                    "retired_node_no_completion": True,
                    "no_fallback": True,
                }
                click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
        assert not outbound.called
    markers = [
        json.loads(path.read_text(encoding="utf-8")) for path in output.glob("browser-ownership-*.json")
    ]
    assert len(markers) == 1 and markers[0]["verified_closed"]
    report["chrome_owned_closed"] = True
    report["baseline_source_sha256"] = hashlib.sha256(old_asset).hexdigest()
    report["candidate_source_sha256"] = hashlib.sha256(
        (ROOT / "prototype/imperium/pilot/voice_lab/speech-stream.js").read_bytes()
    ).hexdigest()
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--baseline", type=Path, required=True, help="Exact pre-change speech-stream.js fixture only"
    )
    args = parser.parse_args()
    run(args.chrome, args.out, args.baseline)
