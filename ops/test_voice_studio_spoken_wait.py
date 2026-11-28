"""Actual muted browser, synthetic speech origin and held-model wait audio.

The model, decoder and selected local renderer are disposable fixtures;
the authenticated host, capture/turn, pending status, audio element,
browser signal/cancellation and journal contracts are actual production.
No physical microphone/listener, native model, provider or spend.
"""

import argparse
import base64
from contextlib import contextmanager
from io import BytesIO
import http.client
import json
import math
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch
import wave

from websockets.sync.server import serve

from imperium.pilot.local_speech import PocketSpeech, LocalSpeechError
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.profiles import validate_communication
from imperium.pilot.reply_wait import TEXT, PROTOCOL
from imperium.pilot.store import Store, encode
from imperium.pilot.studio_owner import build_owner_pilot
from probe_shared_spoken_correction import OBSERVATION
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def tone(rate, seconds, *, frequency=410):
    return b"".join(
        struct.pack("<h", int(8000 * math.sin(2 * math.pi * frequency * n / rate)))
        for n in range(round(rate * seconds))
    )


def wav(pcm):
    output = BytesIO()
    with wave.open(output, "wb") as dest:
        dest.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        dest.writeframes(pcm)
    return output.getvalue()


class FixturePocket(PocketSpeech):
    def __init__(self):
        super().__init__(12345)
        self.wait_pcm = tone(24000, 3.0)
        self.reply_pcm = tone(24000, 0.5, frequency=620)
        self.records = []

    @property
    def stock_voices(self):
        return ("pocket-george", "pocket-alba")

    def render(self, text, *, current):
        if not current():
            raise LocalSpeechError("fixture-stale")
        self.records.append({"text": text, "voice": self.stock_voice, "kind": "buffered"})
        return wav(self.wait_pcm if text == TEXT else self.reply_pcm)

    def stream(self, text, *, current, _preview_voice=None):
        self.records.append({"text": text, "voice": self.stock_voice, "kind": "stream"})
        for offset in range(0, len(self.reply_pcm), 4096):
            if not current():
                raise LocalSpeechError("fixture-stale")
            yield self.reply_pcm[offset : offset + 4096]


class Decoder:
    def __init__(self, model):
        self.model = model
        self.emitted = False

    def reset(self):
        self.emitted = False

    def feed(self, pcm):
        # Never synthesize a recognized word from the idle watch's silence.
        if not self.emitted and any(abs(sample[0]) > 100 for sample in struct.iter_unpack("<h", pcm)):
            self.emitted = True
            return True, self.model[0]
        return False, ""

    def flush(self):
        return ""


class HeldModel:
    def __init__(self):
        self.started = [threading.Event() for _ in range(9)]
        self.release = [threading.Event() for _ in range(9)]
        self.calls = 0

    def respond(self, **context):
        index = self.calls
        self.calls += 1
        assert index < len(self.started)
        self.started[index].set()
        if not self.release[index].wait(30):
            raise AssertionError("fixture model was not released")
        return {"reply": f"Fixture response {index + 1}.", "action": None}, {"total_tokens": 8}


WAIT_OBSERVATION = (
    OBSERVATION
    + r""";
(()=>{
  const NativeAudio=window.Audio, NativeContext=window.AudioContext;
  qa.waitFrames=[];qa.waitAudio=[];qa.syntheticInputs=[];qa.waitStops=[];
  document.addEventListener('click',event=>{if(event.target.closest?.('#stop'))qa.waitStops.push(performance.now());},true);
  const originalMic=navigator.mediaDevices.getUserMedia;
  navigator.mediaDevices.getUserMedia=async(...args)=>{const media=await originalMic(...args);qa.syntheticInputs.push(qa.input);return media;};
  const NativeSocket=window.WebSocket;
  window.WebSocket=class extends NativeSocket{
    constructor(...args){super(...args);if(!this.media)this.addEventListener('message',({data})=>{if(typeof data==='string'){const m=JSON.parse(data);if(['reply-wait-audio','progress','reply','interrupted'].includes(m.type))qa.waitFrames.push({type:m.type,generation:m.generation,request:m.request??null,voice_id:m.voice_id??null,protocol:m.protocol??null,at:performance.now()});}});}
  };
  window.Audio=class extends NativeAudio{
    constructor(url){super(url);this.record={createdAt:performance.now(),playingAt:null,signalAt:null,pausedAt:null,endedAt:null};qa.waitAudio.push(this.record);this.addEventListener('playing',()=>this.record.playingAt=performance.now());this.addEventListener('ended',()=>{this.record.endedAt=performance.now();this.stopFixtureMeter();});}
    async play(){
      if(!this.meter){this.meter=new NativeContext();const src=this.meter.createMediaElementSource(this),analyser=this.meter.createAnalyser();analyser.fftSize=256;src.connect(analyser).connect(this.meter.destination);const values=new Float32Array(analyser.fftSize);await this.meter.resume();this.meterTimer=setInterval(()=>{analyser.getFloatTimeDomainData(values);if(this.record.playingAt!==null&&this.record.signalAt===null&&values.some(v=>Math.abs(v)>.0001))this.record.signalAt=performance.now();},10);}
      return super.play();
    }
    pause(){this.record.pausedAt??=performance.now();super.pause();this.stopFixtureMeter();}
    stopFixtureMeter(){clearInterval(this.meterTimer);if(this.meter&&this.meter.state!=='closed')this.meter.close();}
  };
})()
"""
)


@contextmanager
def room(pilot, renderer, decoder):
    lab = BrowserVoiceLab(
        pilot, "owner", port=0, lifetime=240, model=decoder, speech_renderer=renderer, local_reviews=True
    )
    with (
        patch("imperium.pilot.local_voice.OfflineRecognizer", Decoder),
        serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
    ):
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield lab
        finally:
            # A failed browser assertion must not leave the deliberately
            # held fixture worker alive while the room tears down.
            for event in pilot.reasoner.release:
                event.set()
            if lab.connection is not None:
                lab.connection.close()
            server.shutdown()
            thread.join(5)
            assert not thread.is_alive()
            assert lab.idle.wait(8)


def get_status(lab, path, *, key=True):
    client = http.client.HTTPConnection("127.0.0.1", lab.port, timeout=3)
    try:
        client.request("GET", path, headers={"X-Vance-Speech-Key": lab.speech_key} if key else {})
        response = client.getresponse()
        response.read()
        return response.status
    finally:
        client.close()


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "completed": False,
        "gates": {},
        "native_model": False,
        "native_renderer": False,
        "native_recognizer": False,
        "physical_listener": False,
    }
    with TemporaryDirectory(prefix="vance-spoken-wait-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        prefs = store.account("owner")["preferences"]
        prefs["communication"] = validate_communication(prefs.get("communication", {}))
        prefs["communication"]["voice"]["stock_voice_id"] = "pocket-alba"
        with store.db() as db:
            db.execute("UPDATE accounts SET preferences=? WHERE id='owner'", (encode(prefs),))
        model, renderer, decoder = HeldModel(), FixturePocket(), [""]
        pilot = build_owner_pilot(
            {"state_directory": folder},
            store,
            model,
            "owner",
            allow_local_only=True,
            offline=True,
            daily_model_calls=20,
        )
        try:
            with (
                patch("requests.Session.send", side_effect=AssertionError("provider request")) as http,
                room(pilot, renderer, decoder) as lab,
                browser(chrome, output, profile_prefix="vance-spoken-wait-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=WAIT_OBSERVATION)
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                    ),
                    seconds=25,
                )
                click("#setup-skip")
                until(lambda: js("recognitionAvailable&&!el('mic').disabled&&neuralStreaming"), seconds=30)
                assert js(
                    "stockVoiceState.active==='pocket-alba'&&el('speak').checked&&el('neural').checked&&!el('speak-wait').checked"
                )
                report["gates"]["opt_in_default_off"] = True
                assert get_status(lab, "/reply-wait-clip?voice=pocket-alba", key=False) == 403
                assert get_status(lab, "/reply-wait-clip?voice=pocket-alba&text=arbitrary") != 200
                assert not renderer.records
                click("#speak-wait")
                until(lambda: js("el('wait-speech-status').textContent.includes('Ready')"), seconds=12)
                assert (
                    renderer.records == [{"text": TEXT, "voice": "pocket-alba", "kind": "buffered"}]
                    and model.calls == 0
                )
                report["gates"]["exact_authenticated_idle_clip"] = True

                pcm = base64.b64encode(tone(16000, 0.8)).decode("ascii")

                def spoken(text, *, edited=None, barge=False):
                    decoder[0] = text
                    js(
                        f"el('auto').checked=false;el('barge').checked={'true' if barge else 'false'};el('barge').dispatchEvent(new Event('change'))"
                    )
                    rpc(
                        "Runtime.evaluate",
                        expression="el('mic').click()",
                        userGesture=True,
                        returnByValue=True,
                    )
                    try:
                        until(lambda: js("!!(transcribing&&wireCapture&&stream)"), seconds=8)
                    except TimeoutError:
                        report["capture_diagnostic"] = js(
                            "({status:el('status').textContent,mic:el('mic').textContent,connected,closed,"
                            "micStarting,recognitionAvailable,stream:!!stream,wire:!!wireCapture,transcribing,"
                            "browserMute,companyMuted,priorityPending,fixtureInput:!!qa.input,requests:qa.requests,"
                            "fixtureInputs:qa.syntheticInputs.length,events:qa.events})"
                        )
                        screenshot("capture-start-diagnostic")
                        raise
                    finished = js("qa.events.filter(e=>e.kind==='fixture-end'&&e.label==='spoken').length")
                    js(f"playSynthetic('spoken',{json.dumps(pcm)})")
                    until(lambda: js(f"el('partial').textContent.includes({json.dumps(text)})"), seconds=8)
                    until(
                        lambda: js(
                            f"qa.events.filter(e=>e.kind==='fixture-end'&&e.label==='spoken').length==={finished + 1}"
                        ),
                        seconds=8,
                    )
                    click("#finish")
                    until(
                        lambda: js(
                            "!!transcriptReview&&el('status').textContent.includes('Review the transcript')"
                        ),
                        seconds=10,
                    )
                    assert js("el('text').value") == text
                    if edited is not None:
                        js(
                            f"el('text').value={json.dumps(edited)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                        )
                    click("#send")

                def typed(text):
                    until(lambda: js("!el('send').disabled"))
                    js(f"el('text').value={json.dumps(text)}")
                    click("#send")

                def wait_start(index):
                    assert model.started[index].wait(8)

                def offer_count():
                    return js("qa.waitFrames.filter(row=>row.type==='reply-wait-audio').length")

                def audio_count():
                    return js("qa.waitAudio.length")

                def release(index, *, expected=True):
                    model.release[index].set()
                    if expected:
                        until(
                            lambda: js(f"el('thread').textContent.includes('Fixture response {index + 1}.')"),
                            seconds=10,
                        )
                        until(lambda: js("!pending&&!neuralStream&&!replyIsPlaying()"), seconds=10)
                    else:
                        until(lambda: lab.idle.is_set() or not lab.session.busy, seconds=8)

                spoken("Why is the sky blue?")
                wait_start(0)
                assert get_status(lab, "/reply-wait-clip?voice=pocket-alba") != 200
                until(lambda: js("qa.waitAudio.some(row=>row.signalAt!==null)"), seconds=8)
                assert offer_count() == audio_count() == 1
                assert js("!el('thread').textContent.includes(" + json.dumps(TEXT) + ")")
                offer = js("qa.waitFrames.find(row=>row.type==='reply-wait-audio')")
                assert offer["voice_id"] == "pocket-alba" and offer["protocol"] == PROTOCOL
                assert not js(
                    f"qa.events.some(row=>row.kind==='send-played'&&row.generation==={offer['generation']})"
                )
                screenshot("spoken-wait-playing")
                release(0)
                first = js("qa.waitAudio[0]")
                assert (
                    first["pausedAt"] is not None
                    and first["endedAt"] is None
                    and first["signalAt"] < first["pausedAt"]
                )
                report["first_offer_to_signal_ms"] = first["signalAt"] - offer["at"]
                report["gates"]["real_pending_one_shot_and_primary_retirement"] = True

                spoken("What is a neutron star?")
                wait_start(1)
                until(lambda: js("qa.waitAudio.length===2&&qa.waitAudio[1].signalAt!==null"), seconds=8)
                click("#stop")
                until(
                    lambda: js("qa.waitAudio[1].pausedAt!==null&&el('status').textContent.includes('Paused')")
                )
                release(1, expected=False)
                assert js("!el('thread').textContent.includes('Fixture response 2.')")
                report["stop_click_to_wait_pause_ms"] = js("qa.waitAudio[1].pausedAt-qa.waitStops.at(-1)")
                report["gates"]["stop_cancels_wait_late_reply_not_journaled"] = True

                typed("Why is the moon bright?")
                wait_start(2)
                until(lambda: js("qa.waitFrames.filter(row=>row.type==='progress').length>=3"), seconds=8)
                assert offer_count() == audio_count() == 2
                release(2)
                report["gates"]["typed_wait_no_audio"] = True

                spoken("What is a rainbow?", edited="Why do rainbows form?")
                wait_start(3)
                until(lambda: js("qa.waitFrames.filter(row=>row.type==='progress').length>=4"), seconds=8)
                assert offer_count() == audio_count() == 2
                release(3)
                report["gates"]["edited_transcript_no_audio"] = True

                model.release[4].set()
                spoken("What is a galaxy?")
                wait_start(4)
                release(4)
                assert offer_count() == audio_count() == 2
                report["gates"]["short_actual_model_no_audio"] = True

                # Live watch is deliberately outside this first audio scope.
                spoken("Why do stars shine?", barge=True)
                wait_start(5)
                until(lambda: js("wireCapture?.watch===true"), seconds=8)
                until(lambda: js("qa.waitFrames.filter(row=>row.type==='progress').length>=5"), seconds=8)
                assert audio_count() == 2
                release(5)
                js("el('barge').checked=false;el('barge').dispatchEvent(new Event('change'))")
                report["gates"]["live_microphone_watch_abstains"] = True

                # Saved all-day quiet policy forbids a supplementary status.
                quiet = store.account("owner")["preferences"] | {"quiet_start": "00:00", "quiet_end": "00:00"}
                with store.db() as db:
                    db.execute("UPDATE accounts SET preferences=? WHERE id='owner'", (encode(quiet),))
                before = offer_count()
                spoken("What makes clouds form?")
                wait_start(6)
                until(lambda: js("qa.waitFrames.filter(row=>row.type==='progress').length>=6"), seconds=8)
                assert offer_count() == before and audio_count() == 2
                release(6)
                report["gates"]["quiet_policy_no_offer"] = True

                with store.db() as db:
                    db.execute("UPDATE accounts SET preferences=? WHERE id='owner'", (encode(prefs),))
                click("#speak-wait")
                spoken("What causes seasons?")
                wait_start(7)
                until(lambda: js("qa.waitFrames.filter(row=>row.type==='progress').length>=7"), seconds=8)
                assert audio_count() == 2
                release(7)
                report["gates"]["opt_out_no_audio"] = True
                assert len([row for row in renderer.records if row["text"] == TEXT]) == 1
                report["gates"]["no_wait_synthesis_during_model"] = True
                assert model.calls == 8
                report["browser"] = js(
                    "({audio:qa.waitAudio,frames:qa.waitFrames,events:qa.events,nodes:qa.nodes})"
                )
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                js(
                    "qa.syntheticInputs.forEach(input=>{input.track.stop();if(input.ctx.state!=='closed')input.ctx.close();})"
                )
                assert not http.called
            with store.read_db() as db:
                assert db.execute("SELECT COUNT(*) FROM messages WHERE content=?", (TEXT,)).fetchone()[0] == 0
                assert (
                    db.execute(
                        "SELECT COUNT(*) FROM messages WHERE role='assistant' AND content='Fixture response 2.'"
                    ).fetchone()[0]
                    == 0
                )
                assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                assert db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0] == 0
            report["gates"]["no_status_transcript_task_or_provider"] = True
            report["renderer_records"] = renderer.records
            report["model_calls"] = model.calls
            report["completed"] = all(report["gates"].values())
        finally:
            for event in model.release:
                event.set()
            pilot.close()
            markers = [
                json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")
            ]
            report["chrome_owned_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
            report["completed"] = report["completed"] and report["chrome_owned_closed"]
            (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["completed"]
    print(
        json.dumps(
            {key: value for key, value in report.items() if key not in {"browser", "renderer_records"}},
            indent=2,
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
