"""Actual isolated lab/browser sample-clock attribution against a known signal.

The local realtime peer and microphone are synthetic. Same sample ranges
with ahead-of-time vs delayed packet arrival, then deliberate cancellation.
No native model, physical mic, account, external provider or raw data log.
"""

from __future__ import annotations

import argparse
import base64
from functools import partial
import hashlib
import json
from pathlib import Path
import secrets
import socket
import struct
import threading
import time

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from native_timing_attribution import attribute
from probe_native_voice import send
from test_native_voice_lab_browser_recovery import running
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from vance_native_voice_lab import session, static


COUNTS = (1440, 1920, 2400, 1920, 2880, 2400, 1920, 2880, 2400, 3360)
ONSET = 14400


def packet(start, count):
    return b"".join(
        struct.pack("<h", 20 if sample < ONSET else 1000) for sample in range(start, start + count)
    )


class Peer:
    def __init__(self, key):
        self.key = key
        self.responses = 0
        self.active = 0
        self.errors = []
        self.cancelled = 0

    def handle(self, ws):
        self.active += 1
        try:
            assert (
                ws.request.path == "/v1/realtime"
                and ws.request.headers["Authorization"] == f"Bearer {self.key}"
            )
            send(ws, "session.created")
            update = json.loads(ws.recv(timeout=5))
            assert update["type"] == "session.update" and update["session"]["tool_choice"] == "none"
            send(
                ws,
                "session.updated",
                session={
                    "audio": {"input": {"format": {"rate": 16000}}, "output": {"format": {"rate": 24000}}}
                },
            )
            for raw in ws:
                value = json.loads(raw)
                if value["type"] == "input_audio_buffer.append":
                    assert 0 < len(base64.b64decode(value["audio"], validate=True)) <= 3200
                elif value["type"] == "response.create":
                    self.responses += 1
                    response = f"fixture-{self.responses}"
                    send(ws, "response.created", response={"id": response})
                    send(
                        ws,
                        "response.output_text.delta",
                        response_id=response,
                        delta="Synthetic timing fixture.",
                    )
                    cursor = 0
                    if self.responses <= 2:
                        for index, count in enumerate(COUNTS):
                            if self.responses == 2 and index == 6:
                                time.sleep(0.7)
                            pcm = packet(cursor, count)
                            cursor += count
                            send(
                                ws,
                                "response.output_audio.delta",
                                response_id=response,
                                delta=base64.b64encode(pcm).decode("ascii"),
                            )
                            time.sleep(0.01)
                        send(ws, "response.done", response={"id": response, "status": "completed"})
                    elif self.responses == 3:
                        for count in COUNTS[:2]:
                            pcm = packet(cursor, count)
                            cursor += count
                            send(
                                ws,
                                "response.output_audio.delta",
                                response_id=response,
                                delta=base64.b64encode(pcm).decode("ascii"),
                            )
                        while True:
                            event = json.loads(ws.recv(timeout=5))
                            if event["type"] == "response.cancel":
                                break
                            assert event["type"] == "input_audio_buffer.append"
                        self.cancelled += 1
                        # A deliberately late packet is counted, not played.
                        send(
                            ws,
                            "response.output_audio.delta",
                            response_id=response,
                            delta=base64.b64encode(packet(cursor, COUNTS[2])).decode("ascii"),
                        )
                        send(ws, "response.done", response={"id": response, "status": "cancelled"})
                    else:
                        raise AssertionError("unexpected additional response")
                else:
                    raise AssertionError("unexpected fixture event")
        except ConnectionClosed:
            pass
        except Exception as error:
            self.errors.append(type(error).__name__)
        finally:
            self.active -= 1


SCRIPT = r"""(()=>{
  const Native=window.AudioContext;
  navigator.mediaDevices.getUserMedia=async()=>{
    const ctx=new Native(),dest=ctx.createMediaStreamDestination(),tone=ctx.createOscillator(),gain=ctx.createGain();
    tone.frequency.value=330;gain.gain.value=0;tone.connect(gain).connect(dest);tone.start();await ctx.resume();
    window.fixtureInput={ctx,tone,gain,track:dest.stream.getAudioTracks()[0]};return dest.stream;
  };
})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    token, key = secrets.token_urlsafe(24), secrets.token_urlsafe(32)
    peer = Peer(key)
    slot = threading.Lock()
    report = {
        "known_onset_sample": ONSET,
        "sample_counts": COUNTS,
        "physical_mic": False,
        "native_model": False,
    }
    with (
        serve(peer.handle, "127.0.0.1", 0, close_timeout=0.2) as model,
        running(model) as model_port,
        socket.socket() as listener,
    ):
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
                browser(chrome, output, profile_prefix="vance-native-timing-chrome-") as (
                    rpc,
                    js,
                    click,
                    _screenshot,
                ),
            ):
                rpc("Page.navigate", url=f"{origin}/#{token}")
                until(lambda: js("typeof start==='function'&&document.getElementById('room')!==null"))
                click("#setup-skip")
                js(SCRIPT)
                rpc(
                    "Runtime.evaluate",
                    expression="byId('start').click()",
                    userGesture=True,
                    returnByValue=True,
                )
                until(lambda: js("micFrames>0&&byId('status').textContent==='Listening…'"), seconds=8)
                assert js("timing.snapshot().length===0")

                def ask():
                    js("fixtureInput.gain.gain.value=.18")
                    until(lambda: js("utterance&&!byId('finish').disabled"), seconds=5)
                    js("fixtureInput.gain.gain.value=0")
                    click("#finish")

                arms = []
                for index, mode in enumerate(("ahead", "producer-delay"), 1):
                    ask()
                    until(
                        lambda: js(
                            f"timing.snapshot().length==={index}&&timing.snapshot().at(-1).response_status==='completed'&&!playing.size&&!busy"
                        ),
                        seconds=10,
                    )
                    turn = js("timing.snapshot().at(-1)")
                    assert [r["end"] - r["start"] for r in turn["ranges"]] == list(COUNTS)
                    result = attribute(turn, ONSET)
                    assert (
                        result["packet_sample_range"] == [12960, 14880]
                        and result["source_onset_ms"] == 600
                        and result["onset_within_packet_ms"] == 60
                    )
                    arms.append({"mode": mode, "turn": turn, "attribution": result})
                fast, late = [arm["attribution"] for arm in arms]
                assert (
                    late["onset_availability_after_first_packet_ms"]
                    - fast["onset_availability_after_first_packet_ms"]
                    > 450
                )
                assert (
                    fast["planned_onset_after_availability_ms"] - late["planned_onset_after_availability_ms"]
                    > 200
                )
                report["arms"] = arms

                ask()
                until(lambda: js("timing.snapshot().length===3&&playing.size>0&&busy"), seconds=6)
                click("#interrupt")
                until(
                    lambda: js("timing.snapshot().at(-1).response_status==='cancelled'&&!playing.size"),
                    seconds=5,
                )
                turn = js("timing.snapshot().at(-1)")
                assert turn["cancel_sent_ms"] is not None and turn["interruption_ms"] is not None
                assert any(r["state"] == "retired" for r in turn["ranges"])
                assert (
                    turn["ranges"][-1]["state"] == "discarded"
                    and turn["ranges"][-1]["planned_start_ms"] is None
                )
                report["cancelled"] = turn
                click("#end")
                until(lambda: js("timing.snapshot().length===0&&!context&&!socket"))
                js("fixtureInput.tone.stop();fixtureInput.track.stop();fixtureInput.ctx.close()")
                report["end_erases_metadata"] = True
            assert (
                not peer.errors
                and peer.active == 0
                and not slot.locked()
                and peer.responses == 3
                and peer.cancelled == 1
            )
    markers = [
        json.loads(path.read_text(encoding="utf-8")) for path in output.glob("browser-ownership-*.json")
    ]
    assert len(markers) == 1 and markers[0]["verified_closed"]
    report["chrome_owned_closed"] = True
    root = Path(__file__).resolve().parent
    report["source_sha256"] = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in (
            "native_voice_lab/timing.js",
            "native_voice_lab/voice.js",
            "native_voice_lab/index.html",
            "vance_native_voice_lab.py",
        )
    }
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "arms": [x["attribution"] for x in arms],
                "cancelled": True,
                "end_erases_metadata": True,
                "chrome_owned_closed": True,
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
