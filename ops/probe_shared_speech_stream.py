"""Actual shared Studio and genuine local Pocket PCM playback, no user data.

This uses a synthetic reasoner and disposable account, production browser,
WebSockets, audio worklet and Pocket sidecar. It proves complete-range
history and interruption, not physical hearing or recognition performance.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import threading
import time
from urllib.parse import urlencode

from websockets.sync.server import serve as browser_server

from probe_pocket_voice import serve as pocket_server
from run_shared_voice_studio import POCKET_CONFIG, POCKET_EXE, POCKET_VOICE
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import PocketSpeech
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store


PREFIX = "You're free at noon. "
REPLY = PREFIX + "We could go through the checklist slowly together when you are ready."


class Reasoner:
    def respond(self, **_context):
        return {"reply": REPLY, "action": None}, {"total_tokens": 12}


OBSERVATION = """
window.qa={mediaSockets:0,closedSockets:0,pcmFrames:0,playing:0,signal:0,finished:0,buffered:0,installed:0};
const OriginalSocket=WebSocket;
window.WebSocket=class extends OriginalSocket {
  constructor(url,...args){super(url,...args);if(String(url).endsWith('/speech-stream')){
    qa.mediaSockets++;this.addEventListener('close',()=>qa.closedSockets++);
    this.addEventListener('message',e=>{if(e.data instanceof ArrayBuffer)qa.pcmFrames++;});
  }}
};
const OriginalNode=AudioWorkletNode;
window.AudioWorkletNode=class extends OriginalNode {
  constructor(context,name,options){super(context,name,options);if(name==='vance-pcm-speech'){
    this.port.addEventListener('message',({data})=>{if(['playing','signal','finished'].includes(data.type))qa[data.type]++;});this.port.start();
  }}
};
const originalFetch=window.fetch;window.fetch=function(url,...args){if(String(url).startsWith('/speech?'))qa.buffered++;return originalFetch.call(this,url,...args);};
const originalSpeak=speechSynthesis.speak.bind(speechSynthesis);speechSynthesis.speak=function(...args){qa.installed++;return originalSpeak(...args);};
"""


def sidecar_framing(port):
    """Capture the actual pinned HTTP termination contract, not guessed WAV sizes."""
    with closing(HTTPConnection("127.0.0.1", port, timeout=8)) as connection:
        body = urlencode({"text": "Ready."}).encode("ascii")
        connection.request("POST", "/tts", body, {"Content-Type": "application/x-www-form-urlencoded"})
        with connection.getresponse() as response:
            assert response.status == 200 and response.getheader("Content-Type") == "audio/wav"
            header = response.read(44)
            assert len(header) == 44 and header[:4] == b"RIFF"
            result = {
                "http_version": response.version,
                "transfer_encoding": response.getheader("Transfer-Encoding"),
                "chunked": response.chunked,
                "content_length": response.getheader("Content-Length"),
                "riff_size": struct.unpack_from("<I", header, 4)[0],
                "wav_declared_data_size": struct.unpack_from("<I", header, 40)[0],
            }
            total = 0
            while True:
                data = response.read1(4096)
                if not data:
                    break
                total += len(data)
                assert total <= 960000
            result["actual_pcm_bytes"] = total
            result["complete_http_framing"] = response.isclosed() and (
                response.chunked or response.length == 0 or total == result["wav_declared_data_size"]
            )
            assert result["complete_http_framing"], result
            return result


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    with (
        TemporaryDirectory(prefix="vance-stream-fixture-") as directory,
        pocket_server(POCKET_EXE, POCKET_CONFIG, POCKET_VOICE, output / "sidecar.log") as port,
    ):
        framing = sidecar_framing(port)
        renderer = PocketSpeech(port)
        renderer.render("Ready.", current=lambda: True)
        store = Store(Path(directory) / "pilot.sqlite3")
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        pilot = Pilot(store, reasoner=Reasoner(), sms_adapter=None, daily_model_calls=20, capabilities={})
        lab = BrowserVoiceLab(pilot, "owner", port=0, lifetime=120, speech_renderer=renderer)

        def turns():
            with store.read_db() as db:
                return [
                    dict(row)
                    for row in db.execute("SELECT heard,state FROM local_voice_turns ORDER BY created")
                ]

        with browser_server(
            lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2
        ) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with browser(chrome, output) as (rpc, js, click, screenshot):
                    rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVATION)
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        )
                    )
                    click("#setup-skip")

                    def trusted_click(selector):
                        rect = js(
                            "(()=>{const e=document.querySelector("
                            + json.dumps(selector)
                            + ");e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()"
                        )
                        rpc(
                            "Input.dispatchMouseEvent",
                            type="mousePressed",
                            button="left",
                            clickCount=1,
                            **rect,
                        )
                        rpc(
                            "Input.dispatchMouseEvent",
                            type="mouseReleased",
                            button="left",
                            clickCount=1,
                            **rect,
                        )

                    def submit(text):
                        js(f"document.getElementById('text').value={json.dumps(text)}")
                        trusted_click("#send")

                    submit("Tell me something about the practice schedule.")
                    until(lambda: js("qa.mediaSockets>=1&&qa.playing>=1&&qa.signal>=1"), seconds=12)
                    until(
                        lambda: turns() and turns()[-1] == {"heard": len(REPLY), "state": "played"},
                        seconds=20,
                    )
                    complete = js("qa")
                    assert complete["mediaSockets"] == 2 and complete["finished"] == 2, complete
                    assert (
                        complete["playing"] == 2 and complete["signal"] == 2 and complete["pcmFrames"] > 2
                    ), complete
                    assert complete["buffered"] == complete["installed"] == 0, complete
                    first_metrics = js("samples.at(-1)")
                    assert first_metrics["stream_first_rendered_signal_ms"] is not None, first_metrics

                    submit("Let's talk a little more about the practice schedule.")
                    until(lambda: js("qa.playing>=4&&qa.finished===3"), seconds=16)
                    assert turns()[-1]["heard"] == len(PREFIX), turns()
                    trusted_click("#stop")
                    until(lambda: turns()[-1] == {"heard": len(PREFIX), "state": "interrupted"}, seconds=8)
                    time.sleep(1.0)
                    interrupted = js("qa")
                    assert interrupted["finished"] == 3 and interrupted["mediaSockets"] == 4, interrupted
                    assert interrupted["closedSockets"] == 4, interrupted
                    assert interrupted["buffered"] == interrupted["installed"] == 0, interrupted
                    assert turns()[-1]["heard"] == len(PREFIX), turns()
                    screenshot("interrupted-exact-stream")
                    report = {
                        "sidecar_framing": framing,
                        "complete": complete,
                        "interrupted": interrupted,
                        "turns": turns(),
                        "complete_turn_timing": first_metrics,
                        "interrupted_turn_timing": js("samples.at(-1)"),
                        "evidence": "Actual muted Chromium AudioWorklet and real pinned local Pocket synthesis; fixture reasoner and no external work; no physical hearing proof.",
                    }
                    (output / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                    print(json.dumps(report, indent=2), flush=True)
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        )
                    )
            finally:
                lab.idle.wait(5)
                server.shutdown()
                thread.join(3)
                pilot.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.out)
