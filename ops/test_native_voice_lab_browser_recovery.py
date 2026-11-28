"""Actual isolated audio-native lab, muted Chromium and synthetic realtime peer.

Production page, local relay, auth, capture worklet, and WebAudio playback.
Synthetic browser MediaStreams and a disposable loopback model protocol peer
exercise failure/retry/cancel without actual microphone or native inference.
"""

from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from functools import partial
import hashlib
import json
from pathlib import Path
import secrets
import socket
import threading

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from vance_native_voice_lab import session, static
from probe_native_voice import send


SCRIPT = r"""(()=>{
  const Native=window.AudioContext, NativeNode=window.AudioWorkletNode;
  const fixture=window.nativeFixture={mode:'blocked',requests:0,sources:[],contexts:[],scheduled:0};
  navigator.mediaDevices.getUserMedia=async()=>{
    fixture.requests++;
    if(fixture.mode==='denied')throw new DOMException('fixture denied','NotAllowedError');
    const sourceContext=new Native(), destination=sourceContext.createMediaStreamDestination();
    const tone=sourceContext.createOscillator(), gain=sourceContext.createGain();tone.frequency.value=330;gain.gain.value=0;
    tone.connect(gain).connect(destination);tone.start();await sourceContext.resume();
    const stream=destination.stream,track=stream.getAudioTracks()[0];
    fixture.sources.push({context:sourceContext,track,gain,tone});
    if(fixture.mode==='delayed')return new Promise(resolve=>{fixture.deliver=()=>resolve(stream);});
    return stream;
  };
  window.AudioContext=class FixtureContext extends Native{
    constructor(...args){super(...args);this.blocked=fixture.mode==='blocked';this.fixtureClosed=false;fixture.contexts.push(this);}
    get state(){return this.blocked&&!this.fixtureClosed?'suspended':super.state;}
    resume(){return this.blocked?new Promise(()=>{}):super.resume();}
    async close(){await super.close();this.fixtureClosed=true;}
    createBufferSource(){fixture.scheduled++;return super.createBufferSource();}
  };
  window.AudioWorkletNode=class FixtureNode extends NativeNode{
    constructor(...args){super(...args);if(fixture.mode==='no-pcm')Object.defineProperty(this.port,'onmessage',{set(){},get(){return null;}});}
  };
  return true;
})()"""


class ModelPeer:
    """No model, no accounts: closed realtime wire fixture and aggregate counts."""

    def __init__(self, key):
        self.key = key
        self.sessions = self.active = self.input_frames = self.responses = self.cancels = 0
        self.updates = 0
        self.errors = []

    def handle(self, ws):
        self.sessions += 1
        self.active += 1
        response = None
        try:
            assert (
                ws.request.path == "/v1/realtime"
                and ws.request.headers["Authorization"] == f"Bearer {self.key}"
            )
            send(ws, "session.created")
            update = json.loads(ws.recv(timeout=5))
            assert update["type"] == "session.update" and update["session"]["tool_choice"] == "none"
            assert "no connected apps" in update["session"]["instructions"]
            self.updates += 1
            send(
                ws,
                "session.updated",
                session={
                    "audio": {"input": {"format": {"rate": 16000}}, "output": {"format": {"rate": 24000}}}
                },
            )
            for message in ws:
                value = json.loads(message)
                kind = value["type"]
                if kind == "input_audio_buffer.append":
                    pcm = base64.b64decode(value["audio"], validate=True)
                    assert 0 < len(pcm) <= 3200 and len(pcm) % 2 == 0
                    self.input_frames += 1
                elif kind == "response.create":
                    assert response is None
                    self.responses += 1
                    response = f"fixture-{self.responses}"
                    send(ws, "response.created", response={"id": response})
                    send(
                        ws, "response.output_text.delta", response_id=response, delta="Fixture native reply."
                    )
                    send(
                        ws,
                        "response.output_audio.delta",
                        response_id=response,
                        delta=base64.b64encode(b"\x20\x04" * 24000).decode("ascii"),
                    )
                elif kind == "response.cancel":
                    assert response is not None
                    self.cancels += 1
                    send(
                        ws,
                        "response.output_audio.delta",
                        response_id=response,
                        delta=base64.b64encode(b"\x20\x04" * 1600).decode("ascii"),
                    )
                    send(ws, "response.done", response={"id": response, "status": "cancelled"})
                    response = None
                else:
                    raise AssertionError("unexpected realtime event")
        except ConnectionClosed:
            pass
        except Exception as error:
            self.errors.append(type(error).__name__)
        finally:
            self.active -= 1


@contextmanager
def running(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.socket.getsockname()[1]
    finally:
        server.shutdown()
        thread.join(5)
        assert not thread.is_alive()


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    token, key = secrets.token_urlsafe(24), secrets.token_urlsafe(32)
    peer = ModelPeer(key)
    slot = threading.Lock()
    rows = []
    with (
        serve(peer.handle, "127.0.0.1", 0, close_timeout=0.2) as model,
        running(model) as model_port,
        socket.socket() as listener,
    ):
        # Same isolated loopback listener, origin and ephemeral token as production.
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        with serve(
            partial(session, model_port, key, token, slot, None),
            sock=listener,
            origins=[origin],
            process_request=partial(static, origin),
            compression=None,
            max_size=4096,
            close_timeout=0.2,
        ) as lab:
            with (
                running(lab),
                browser(chrome, output, profile_prefix="vance-native-recovery-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                rpc("Page.navigate", url=f"{origin}/#{token}")
                until(lambda: js("typeof start==='function'&&document.getElementById('setup-skip')!==null"))
                click("#setup-skip")
                assert js(SCRIPT)

                def start(mode):
                    js(f"nativeFixture.mode={json.dumps(mode)}")
                    rpc(
                        "Runtime.evaluate",
                        expression="byId('start').click()",
                        userGesture=True,
                        returnByValue=True,
                    )

                def idle(phrase):
                    until(
                        lambda: js(
                            f"byId('status').textContent.includes({json.dumps(phrase)})&&!byId('start').disabled&&byId('end').disabled&&!socket&&!context&&!microphone"
                        ),
                        seconds=8,
                    )
                    until(lambda: peer.active == 0 and not slot.locked(), seconds=6)

                def listening():
                    until(
                        lambda: js(
                            "byId('status').textContent==='Listening…'&&micFrames>0&&context.state==='running'&&!!microphone"
                        ),
                        seconds=10,
                    )
                    assert peer.active == 1

                assert peer.sessions == 0 and js("nativeFixture.requests===0")
                start("blocked")
                idle("could not start")
                assert peer.sessions == 0 and js("nativeFixture.requests===0")
                rows.append("blocked-activation-no-model-or-mic")
                screenshot("activation-retry")

                start("denied")
                idle("denied")
                assert peer.sessions == 1 and peer.input_frames == 0
                rows.append("denied-device-releases-relay")

                start("no-pcm")
                idle("No microphone audio")
                assert peer.input_frames == 0 and js(
                    "nativeFixture.sources.at(-1).track.readyState==='ended'"
                )
                rows.append("no-pcm-deadline-releases-device")

                start("allowed")
                listening()
                assert peer.input_frames == 0
                rows.append("actual-worklet-first-pcm-readiness")
                screenshot("first-real-pcm-listening")
                js(
                    "nativeFixture.old=nativeFixture.sources.at(-1).track;nativeFixture.old.stop();nativeFixture.old.dispatchEvent(new Event('ended'))"
                )
                idle("disconnected")
                rows.append("device-removal-releases-relay")

                start("allowed")
                listening()
                js("nativeFixture.old.dispatchEvent(new Event('ended'))")
                assert js("micFrames>0&&!!microphone")
                js("context.suspend()")
                idle("Browser audio stopped")
                rows.append("context-loss-stale-device-fenced")

                start("delayed")
                until(
                    lambda: js(
                        "typeof nativeFixture.deliver==='function'&&byId('status').textContent.includes('Waiting')"
                    )
                )
                click("#end")
                idle("Microphone off")
                js("nativeFixture.deliver()")
                until(lambda: js("nativeFixture.sources.at(-1).track.readyState==='ended'"))
                rows.append("late-permission-after-end-retired")

                start("allowed")
                listening()
                js("nativeFixture.sources.at(-1).gain.gain.value=.18")
                until(lambda: js("utterance&&!byId('finish').disabled"), seconds=5)
                js("nativeFixture.sources.at(-1).gain.gain.value=0")
                click("#finish")
                until(
                    lambda: (
                        peer.responses == 1
                        and js("playing.size>0&&byId('thread').textContent.includes('Fixture native reply')")
                    ),
                    seconds=8,
                )
                scheduled = js("nativeFixture.scheduled")
                assert peer.input_frames > 0 and scheduled > 0
                click("#interrupt")
                until(lambda: peer.cancels == 1 and js("!busy&&playing.size===0"), seconds=8)
                assert js("nativeFixture.scheduled") == scheduled
                rows.append("actual-turn-playback-interrupt-late-output-discarded")
                click("#end")
                idle("Microphone off")
                assert js(
                    "byId('thread').childElementCount===0&&nativeFixture.sources.every(s=>s.track.readyState==='ended')"
                )
                js("Promise.all(nativeFixture.sources.map(s=>{s.tone.stop();return s.context.close();}))")
                rows.append("end-clears-ephemeral-conversation")
            assert peer.active == 0 and not peer.errors and not slot.locked()

    markers = [
        json.loads(path.read_text(encoding="utf-8")) for path in output.glob("browser-ownership-*.json")
    ]
    assert len(markers) == 1 and markers[0]["verified_closed"]
    root = Path(__file__).resolve().parent
    source = {
        path: hashlib.sha256((root / path).read_bytes()).hexdigest()
        for path in ("native_voice_lab/voice.js", "native_voice_lab/index.html", "vance_native_voice_lab.py")
    }
    report = dict(
        passed=rows,
        source_sha256=source,
        loopback_model_sessions=peer.sessions,
        fixture_input_frames=peer.input_frames,
        fixture_responses=peer.responses,
        fixture_cancels=peer.cancels,
        actual_model=False,
        physical_mic=False,
        chrome_owned_closed=True,
        loopback_peer_closed=True,
    )
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.out)
