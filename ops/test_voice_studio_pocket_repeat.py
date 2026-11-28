"""Actual pinned Pocket + muted Chromium repeat/drain/stop fixture.

Only the ordinary answer is fixture inference. The exact media ranges, local
Pocket PCM, browser WebSocket/worklet drain, host receipts and Stop are real
production paths. The fixture records counts/timing, never raw audio.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch

from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from probe_sealed_dialogue_prefetch import serve_pocket
from run_shared_voice_studio import POCKET_VOICE, PRIVATE, socket_closed
from test_voice_studio_repeat import JOURNALS
from test_voice_studio_ui import until
from test_voice_studio_work_speech import RecordingPocket, histories, room
from test_voice_studio_workflow import browser


QUESTION = "What do you think of a copper telescope mount?"
ANSWER = "The copper telescope mount is sturdy, with a smooth fine adjustment that lets you keep a distant star centered while the sky slowly changes."
ORIGINAL = "VANCE · generated reply: " + ANSWER
REPEATED = "VANCE · repeated reply: " + ANSWER
UNAVAILABLE = "I don't have a completed conversation reply to repeat here."


class Model:
    def __init__(self):
        self.calls = []

    def respond(self, **context):
        self.calls.append(context["history"])
        assert context["history"][-1]["content"] == QUESTION, "repeat must not invoke inference"
        return {"reply": ANSWER, "action": None}, {"total_tokens": 1}


# Observe only public browser media metadata. The subclasses delegate all
# actual I/O/rendering to the native browser APIs and production stream code.
# Do not retain the authorization key, raw PCM, URL credentials or audio.
INSTRUMENT = r"""(()=>{
  window.fixturePcmWires=[];window.fixtureWorklets=[];window.fixtureUnexpectedMedia=0;
  const NativeSocket=window.WebSocket;
  window.WebSocket=class extends NativeSocket {
    constructor(url,...args){
      super(url,...args);
      if(new URL(String(url),location.href).pathname!=='/speech-stream')return;
      const record={header:null,end:null,frames:0,samples:0,badSequence:false,closed:false};window.fixturePcmWires.push(record);
      this.addEventListener('message',({data})=>{
        if(typeof data==='string'){
          try{const value=JSON.parse(data);
            if(value.type==='speech-start')record.header={generation:value.generation,start:value.start,end:value.end,sample_rate:value.sample_rate,format:value.format};
            if(value.type==='speech-end')record.end={frames:value.frames,samples:value.samples};
          }catch{record.badSequence=true;}
        }else if(data instanceof ArrayBuffer){
          if(data.byteLength<6||(data.byteLength-4)%2||new DataView(data).getUint32(0,false)!==record.frames)record.badSequence=true;
          record.frames++;record.samples+=(data.byteLength-4)/2;
        }
      });this.addEventListener('close',()=>{record.closed=true;});
    }
  };
  const NativeWorklet=window.AudioWorkletNode;
  window.AudioWorkletNode=class extends NativeWorklet {
    constructor(context,name,...args){
      super(context,name,...args);if(name!=='vance-pcm-speech')return;
      const record={postedFrames:0,postedSamples:0,playing:false,signal:false,finished:null,stopPosted:false,disconnected:false,errors:0};
      this.fixtureRecord=record;window.fixtureWorklets.push(record);
      const post=this.port.postMessage.bind(this.port);
      this.port.postMessage=(data,...rest)=>{
        if(data?.type==='pcm'){record.postedFrames++;record.postedSamples+=data.samples.length;}
        if(data?.type==='stop')record.stopPosted=true;
        return post(data,...rest);
      };
      this.port.addEventListener('message',({data})=>{
        if(data.type==='playing')record.playing=true;
        if(data.type==='signal')record.signal=true;
        if(data.type==='finished')record.finished={samples:data.samples,underrun_samples:data.underrun_samples};
        if(data.type==='error')record.errors++;
      });
    }
    disconnect(...args){if(this.fixtureRecord)this.fixtureRecord.disconnected=true;return super.disconnect(...args);}
  };
  speechSynthesis.speak=()=>{window.fixtureUnexpectedMedia++;throw new Error('Unexpected installed synthesis fallback');};
  if(navigator.mediaDevices)navigator.mediaDevices.getUserMedia=()=>{window.fixtureUnexpectedMedia++;return Promise.reject(new Error('Unexpected microphone'));};
})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {"complete": False, "physical_listener": False, "provider_calls": 0, "spend": 0}

    def mark(**values):
        report.update(values)
        (output / "partial-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    assets = installed_voices(PRIVATE, POCKET_VOICE)
    assert "pocket-alba" in assets, "pinned local expressive voice must already be installed"
    with TemporaryDirectory(prefix="vance-pocket-repeat-fixture-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        store.set_preferences(
            "owner",
            {
                "communication": {
                    "voice": {"stock_voice_id": "pocket-alba", "language": "en-US", "speed": 1.0}
                }
            },
        )
        model = Model()
        pilot = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", daily_model_calls=20, allow_local_only=True
        )

        def durable():
            with store.read_db() as db:
                names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                # This media-only room intentionally has no local reminder
                # review feature. Preserve absence of optional journal tables
                # as evidence too; repeat must not initialize or mutate them.
                return {
                    table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                    if table in names
                    else None
                    for table in (*JOURNALS, "schedules", "studio_reminder_snoozes")
                }

        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
                ) as outbound,
                StockVoiceBank(assets) as bank,
                serve_pocket(threading.Event()) as port,
            ):
                speech = RecordingPocket(port, bank)
                with (
                    room(pilot, speech) as lab,
                    browser(chrome, output, profile_prefix="vance-pocket-repeat-chrome-") as (
                        rpc,
                        js,
                        click,
                        screenshot,
                    ),
                ):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=30,
                    )
                    click("#setup-skip")
                    until(
                        lambda: js(
                            "stockVoiceState?.active==='pocket-alba'&&document.getElementById('neural').checked&&document.getElementById('speak').checked"
                        ),
                        seconds=20,
                    )
                    assert speech.stock_voice == "pocket-alba"
                    js(INSTRUMENT)
                    rpc(
                        "Runtime.evaluate",
                        expression="window.VancePcmSpeech.prepare()",
                        userGesture=True,
                        returnByValue=True,
                    )
                    until(lambda: js("window.VancePcmSpeech.ready()"), seconds=15)

                    def ask(text):
                        until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
                        js(f"document.getElementById('text').value={json.dumps(text)}")
                        rpc(
                            "Runtime.evaluate",
                            expression="document.getElementById('send').click()",
                            userGesture=True,
                            returnByValue=True,
                        )

                    def exact_count(text):
                        return js(
                            f"[...document.querySelectorAll('#thread .entry')].filter(e=>e.textContent==={json.dumps(text)}).length"
                        )

                    def status(text):
                        return js(f"document.getElementById('status').textContent==={json.dumps(text)}")

                    def offset():
                        browser_counts = js("[window.fixturePcmWires.length,window.fixtureWorklets.length]")
                        return len(speech.records), *browser_counts

                    def completed_media(start):
                        native_start, wire_start, worklet_start = start
                        until(lambda: bool(speech.records[native_start:]), seconds=15)
                        native = speech.records[native_start:]
                        wires = js("window.fixturePcmWires")[wire_start:]
                        worklets = js("window.fixtureWorklets")[worklet_start:]
                        assert 1 <= len(native) == len(wires) == len(worklets)
                        assert "".join(row["text"] for row in native) == ANSWER
                        next_offset = 0
                        for row, wire, worklet in zip(native, wires, worklets, strict=True):
                            assert (
                                row["voice"] == "pocket-alba"
                                and row["complete"]
                                and row["samples"] > 0
                                and row["peak"] >= 300
                                and row["failure"] is None
                            ), row
                            header = wire["header"]
                            assert (
                                header
                                and header["start"] == next_offset
                                and header["end"] - header["start"] == len(row["text"])
                            ), wire
                            next_offset = header["end"]
                            assert (
                                header["sample_rate"] == 24000
                                and header["format"] == "pcm16le"
                                and not wire["badSequence"]
                                and wire["frames"] > 0
                            ), wire
                            assert wire["end"] == {"frames": wire["frames"], "samples": wire["samples"]}, wire
                            assert (
                                row["samples"]
                                == wire["samples"]
                                == worklet["postedSamples"]
                                == worklet["finished"]["samples"]
                            ), (row, wire, worklet)
                            assert (
                                wire["frames"] == worklet["postedFrames"]
                                and worklet["playing"]
                                and worklet["signal"]
                                and not worklet["errors"]
                                and worklet["disconnected"]
                            ), worklet
                        assert next_offset == len(ANSWER)
                        metrics = js("JSON.parse(document.getElementById('metrics').textContent).at(-1)")
                        for key in (
                            "stream_first_rendered_signal_ms",
                            "synthesis_request_to_start_event_ms",
                            "synthesis_request_to_end_event_ms",
                            "stream_underrun_ms",
                        ):
                            assert type(metrics[key]) in (int, float) and metrics[key] >= 0, (key, metrics)
                        assert js(
                            f"heard==={len(ANSWER)}&&neuralStream===null&&!replyIsPlaying()&&window.fixtureUnexpectedMedia===0"
                        )
                        return {
                            "native_records": native,
                            "browser_wires": wires,
                            "worklets": worklets,
                            "event_metrics": metrics,
                        }

                    start = offset()
                    ask(QUESTION)
                    until(lambda: exact_count(ORIGINAL) == 1, seconds=20)
                    until(
                        lambda: histories(store) == [("played", len(ANSWER), ANSWER)] and status("Ready."),
                        seconds=35,
                    )
                    original = completed_media(start)
                    screenshot("original-native-fully-played")
                    mark(original_fully_played=True, original_media=original)
                    prior = durable()
                    assert (
                        len(model.calls) == 1
                        and not prior["tasks"]
                        and not prior["schedules"]
                        and not prior["studio_reminders"]
                    )
                    assert lab.session._repeat_source is not None and not lab.session._repeat_active

                    start = offset()
                    ask("Could you say that again, please?")
                    until(lambda: exact_count(REPEATED) == 1 and status("Ready."), seconds=35)
                    until(lambda: not lab.session._repeat_active and lab.session.reply is None, seconds=10)
                    repeated = completed_media(start)
                    assert repeated["event_metrics"]["model_ms"] == 0
                    assert len(model.calls) == 1 and durable() == prior and exact_count(ORIGINAL) == 1
                    screenshot("exact-native-repeat-drained")
                    mark(
                        exact_native_repeat_drained=True,
                        repeat_media=repeated,
                        unchanged_journal_model_work=True,
                    )

                    start = offset()
                    ask("Repeat that")
                    until(
                        lambda: (
                            exact_count(REPEATED) == 2
                            and js(
                                "neuralStream!==null&&replyIsPlaying()&&Number.isFinite(sample?.stream_first_rendered_signal_ms)&&sample.synthesis_request_to_end_event_ms===null"
                            )
                        ),
                        seconds=20,
                    )
                    # Stop during a real rendered-signal-active repeat, not
                    # before synthesis or after it has completely drained.
                    rpc(
                        "Runtime.evaluate",
                        expression="document.getElementById('stop').click()",
                        userGesture=True,
                        returnByValue=True,
                    )
                    until(
                        lambda: (
                            status("Paused. Pending work has not been cancelled.")
                            and js("neuralStream===null&&!replyIsPlaying()")
                        ),
                        seconds=10,
                    )
                    until(
                        lambda: not lab.session._repeat_active and lab.session._repeat_source is None,
                        seconds=10,
                    )
                    js(
                        "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))"
                    )
                    stopped = js("JSON.parse(document.getElementById('metrics').textContent).at(-1)")
                    stopped_worklets = js("window.fixtureWorklets")[start[2] :]
                    assert (
                        stopped["interrupted"] is True
                        and stopped["synthesis_request_to_end_event_ms"] is None
                        and type(stopped["stop_command_to_cancel_return_ms"]) in (int, float)
                    ), stopped
                    assert stopped_worklets and all(
                        row["stopPosted"] and row["disconnected"] for row in stopped_worklets
                    ), stopped_worklets
                    assert js(f"heard<{len(ANSWER)}&&window.fixtureUnexpectedMedia===0")
                    assert len(model.calls) == 1 and durable() == prior
                    screenshot("native-repeat-stopped-during-render")
                    mark(
                        stop_cleared_repeat_only=True,
                        stop_event_metrics=stopped,
                        stopped_worklets=stopped_worklets,
                    )
                    # Late packets cannot revive the retired turn/source or
                    # trigger another synthesis by retrying the command.
                    until(lambda: len(speech.records) > start[0], seconds=10)
                    stopped_native = speech.records[start[0] :]
                    assert all(row["voice"] == "pocket-alba" for row in stopped_native)
                    assert ANSWER.startswith("".join(row["text"] for row in stopped_native))
                    before_denial = offset()
                    ask("Repeat that")
                    until(lambda: status(UNAVAILABLE), seconds=15)
                    js(
                        "new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))"
                    )
                    assert (
                        offset() == before_denial
                        and exact_count(REPEATED) == 2
                        and len(model.calls) == 1
                        and durable() == prior
                    )
                    assert not js("Boolean(document.querySelector('.action-controls button.primary'))")
                    screenshot("retired-native-repeat-denied")
                    mark(retired_repeat_denied_without_media=True, stopped_native=stopped_native)
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        ),
                        seconds=20,
                    )
                    assert durable() == prior
                assert outbound.call_count == 0
                mark(selected_voice="pocket-alba", asset_requests=bank.served_counts(), body_completed=True)
            assert socket_closed(port), "owned Pocket sidecar port did not close"
            markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
            assert (
                len(markers) == 1
                and markers[0]["verified_closed"]
                and markers[0]["body_state"] == "completed"
            ), markers
            if markers[0]["mechanism"] == "windows-child-job":
                assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
            mark(
                complete=True,
                model_calls=len(model.calls),
                owned_browser_closed=True,
                owned_pocket_port_closed=True,
                actual_browser_pcm=True,
                actual_native_pocket=True,
            )
        finally:
            pilot.close()
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.chrome, args.output)
    print(
        json.dumps(
            {
                key: result[key]
                for key in (
                    "complete",
                    "model_calls",
                    "actual_browser_pcm",
                    "actual_native_pocket",
                    "owned_browser_closed",
                    "owned_pocket_port_closed",
                    "physical_listener",
                    "spend",
                )
            },
            indent=2,
        )
    )
