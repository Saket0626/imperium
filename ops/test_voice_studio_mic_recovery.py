"""Real muted Chromium mic lifecycle, scripted faults and synthetic MediaStreams.

Production browser, AudioWorklet, WebSocket and local recognition worker. The
device permission and one failed activation are scripted at the browser API;
no physical mic, actual permission prompt, speech model or external effect.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from websockets.sync.server import serve
import threading


SCRIPT = r"""(()=>{
  const Native=window.AudioContext, originalSend=WebSocket.prototype.send;
  const fixture=window.micFixture={mode:'denied',requests:0,sources:[],contexts:[],events:[]};
  WebSocket.prototype.send=function(data){
    if(typeof data==='string'){
      const value=JSON.parse(data);
      if(['mic-start','mic-cancel','mic-finish','cancel-reply','interrupt'].includes(value.type))
        fixture.events.push(value.type);
    }
    return originalSend.call(this,data);
  };
  navigator.mediaDevices.getUserMedia=async()=>{
    fixture.requests++;
    if(fixture.mode==='denied')throw new DOMException('fixture denied','NotAllowedError');
    if(fixture.mode==='missing')throw new DOMException('fixture missing','NotFoundError');
    if(fixture.mode==='busy')throw new DOMException('fixture busy','NotReadableError');
    const context=new Native();
    const destination=context.createMediaStreamDestination();
    // Real synthetic silent track; never invokes native microphone permission.
    await context.resume();
    const stream=destination.stream,track=stream.getAudioTracks()[0];
    fixture.sources.push({context,track});return stream;
  };
  window.AudioContext=class FixtureContext extends Native{
    constructor(...args){super(...args);this.blocked=fixture.mode==='blocked';this.fixtureClosed=false;fixture.contexts.push(this);}
    get state(){return this.blocked&&!this.fixtureClosed?'suspended':super.state;}
    resume(){return this.blocked?new Promise(()=>{}):super.resume();}
    async close(){await super.close();this.fixtureClosed=true;}
  };
  return true;
})()"""


class SilentDecoder:
    def __init__(self, _model):
        pass

    def reset(self):
        pass

    def feed(self, pcm):
        assert type(pcm) is bytes
        return False, ""

    def flush(self):
        return ""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    with TemporaryDirectory(prefix="vance-mic-recovery-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        pilot = Pilot(store, reasoner=None, sms_adapter=None, daily_model_calls=0)
        lab = BrowserVoiceLab(pilot, "owner", port=0, lifetime=240, model=object())
        try:
            with (
                patch("imperium.pilot.local_voice.OfflineRecognizer", SilentDecoder),
                patch("requests.Session.send", side_effect=AssertionError("external request")) as outbound,
                serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
            ):
                lab.port = server.socket.getsockname()[1]
                lab.origin = f"http://127.0.0.1:{lab.port}"
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    with browser(chrome, output, profile_prefix="vance-mic-recovery-chrome-") as (
                        rpc,
                        js,
                        click,
                        screenshot,
                    ):
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            )
                        )
                        click("#setup-skip")
                        until(lambda: js("recognitionAvailable&&!el('mic').disabled"))
                        # Disable speech playback; this is a capture-only fixture.
                        js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
                        assert js(SCRIPT)

                        def start(mode):
                            js(f"micFixture.mode={json.dumps(mode)}")
                            rpc(
                                "Runtime.evaluate",
                                expression="el('mic').click()",
                                userGesture=True,
                                returnByValue=True,
                            )

                        def idle_status(phrase):
                            until(
                                lambda: js(
                                    f"el('status').textContent.includes({json.dumps(phrase)})&&el('mic').textContent==='Start microphone'&&el('finish').disabled&&!wireCapture&&!stream"
                                ),
                                seconds=8,
                            )
                            until(lambda: lab.recognition.capture is None, seconds=5)

                        def listening():
                            until(
                                lambda: js(
                                    "el('status').textContent.includes('Listening')&&el('mic').textContent==='Stop microphone'&&!el('finish').disabled&&transcribing&&!!wireCapture&&audio.state==='running'"
                                ),
                                seconds=8,
                            )
                            until(lambda: lab.recognition.capture is not None, seconds=5)
                            assert js("micFixture.sources.at(-1).track.readyState==='live'")

                        assert js("micFixture.requests===0&&!wireCapture")
                        for mode, phrase in [
                            ("denied", "denied"),
                            ("missing", "No microphone"),
                            ("busy", "another app"),
                            ("blocked", "could not start microphone audio"),
                        ]:
                            start(mode)
                            idle_status(phrase)
                            assert js("!micFixture.events.includes('mic-start')")
                            rows.append(mode)
                        until(
                            lambda: js(
                                "micFixture.sources[0].track.readyState==='ended'&&micFixture.contexts.some(c=>c.blocked&&c.fixtureClosed)"
                            )
                        )
                        screenshot("actionable-activation-failure")

                        start("allowed")
                        listening()
                        rows.append("actual-worklet-retry")
                        screenshot("listening-after-retry")
                        js(
                            "micFixture.old=micFixture.sources.at(-1).track;micFixture.old.stop();micFixture.old.dispatchEvent(new Event('ended'))"
                        )
                        idle_status("disconnected")
                        assert js("micFixture.events.join(',')==='mic-start,mic-cancel'")
                        rows.append("device-loss-capture-only")
                        screenshot("device-loss-retry-available")

                        start("allowed")
                        listening()
                        js("micFixture.old.dispatchEvent(new Event('ended'))")
                        assert js(
                            "transcribing&&micFixture.events.join(',')==='mic-start,mic-cancel,mic-start'"
                        )
                        rows.append("late-owned-device-event-fenced")
                        js("audio.suspend()")
                        idle_status("audio stopped")
                        assert js("micFixture.events.join(',')==='mic-start,mic-cancel,mic-start,mic-cancel'")
                        rows.append("actual-context-suspend-capture-only")
                        start("allowed")
                        listening()
                        rows.append("second-recovery")

                        # Close only the fixture-owned silent producer contexts.
                        js("Promise.all(micFixture.sources.map(s=>s.context.close()))")
                        click("#leave")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state').textContent==='Session ended'"
                            )
                        )
                        assert js("micFixture.sources.every(s=>s.track.readyState==='ended')")
                    assert lab.idle.wait(5)
                finally:
                    server.shutdown()
                    thread.join(5)
                assert not outbound.called
            with store.read_db() as db:
                assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
                assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
            assert not lab.recognition.thread.is_alive()
            markers = [
                json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")
            ]
            assert len(markers) == 1 and markers[0]["verified_closed"]
            source = Path(__file__).resolve().parents[1] / "prototype/imperium/pilot/voice_lab/voice.js"
            report = dict(
                passed=rows,
                voice_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                actual_worklet=True,
                silent_fixture_decoder=True,
                physical_microphone=False,
                external_requests=0,
                journal_messages=0,
                tasks=0,
                chrome_owned_closed=True,
                recognition_worker_closed=True,
            )
            (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(report))
        finally:
            pilot.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.out)
