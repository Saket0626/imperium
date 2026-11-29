"""Actual owned Pocket + muted Chrome verification of optional Marius balance.

No actual owner account, device, microphone, model/provider, saved audio or
system volume change. The fixture model supplies public synthetic wording;
the production browser/host/range/PCM/playback and gain helper are real.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch

from websockets.sync.server import serve

from imperium.pilot.local_speech import PocketSpeech, STOCK_PREVIEW_TEXT
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices, STOCK_VOICES
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from probe_sealed_dialogue_prefetch import serve_pocket
from probe_shared_offline_repair import journal
from probe_shared_spoken_correction import OBSERVATION
import run_shared_voice_studio as studio
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
QUESTION = "What do you think of the blue telescope?"
ANSWER = "The blue telescope is beside the window."


class Model:
    def __init__(self):
        self.calls = 0

    def respond(self, **context):
        self.calls += 1
        assert context["history"][-1]["content"] == QUESTION
        return {"reply": ANSWER, "action": None}, {"total_tokens": 8}


class ObservedPocket(PocketSpeech):
    def __init__(self, port, bank):
        super().__init__(port, stock_bank=bank)
        self.records = []

    def stream(self, text, *, current, _preview_voice=None):
        row = {
            "text": text,
            "voice": _preview_voice or self.stock_voice,
            "samples": 0,
            "peak": 0,
            "complete": False,
        }
        self.records.append(row)
        digest = sha256()
        squares = 0
        try:
            for pcm in super().stream(text, current=current, _preview_voice=_preview_voice):
                digest.update(pcm)
                for (sample,) in struct.iter_unpack("<h", pcm):
                    row["samples"] += 1
                    row["peak"] = max(row["peak"], abs(sample))
                    squares += sample * sample
                yield pcm
            row["complete"] = True
        finally:
            row["pcm_sha256"] = digest.hexdigest()
            row["rms"] = (squares / row["samples"]) ** 0.5 if row["samples"] else 0


INSTRUMENT = (
    OBSERVATION
    + r""";
(()=>{
  const NativeAudio=window.Audio,NativeContext=window.AudioContext;
  const originalFetch=window.fetch,blobPaths=new WeakMap(),adjustedIds=new WeakMap(),urls=new Map();
  qa.balanceRows=[];qa.balanceAudio=[];qa.balanceHttp=[];
  window.fetch=async function(url,...args){
    const response=await originalFetch.call(this,url,...args),path=new URL(String(url),location.href).pathname;
    if(path==='/speech'||path==='/stock-preview'||path==='/reply-wait-clip'||path==='/work-speech'){
      const row={path,status:response.status};qa.balanceHttp.push(row);
      const read=response.blob.bind(response);response.blob=async()=>{const blob=await read();blobPaths.set(blob,path);return blob;};
    }
    return response;
  };
  function metrics(buffer){
    const view=new DataView(buffer),n=(view.byteLength-44)/2;let squares=0,peak=0;
    for(let i=44;i<view.byteLength;i+=2){const s=view.getInt16(i,true);squares+=s*s;peak=Math.max(peak,Math.abs(s));}
    return {samples:n,rms:Math.sqrt(squares/n),peak};
  }
  async function digest(buffer){const hash=new Uint8Array(await crypto.subtle.digest('SHA-256',buffer.slice(44)));return Array.from(hash,b=>b.toString(16).padStart(2,'0')).join('');}
  function roundEven(v){const a=Math.abs(v),n=Math.floor(a),f=a-n;return (v<0?-1:1)*(f>.5||(f===.5&&n%2===1)?n+1:n);}
  Object.defineProperty(window,'VanceBufferedStockGain',{configurable:true,set(value){
    const actual=value.adjustBlob.bind(value);
    Object.defineProperty(window,'VanceBufferedStockGain',{configurable:true,value:Object.freeze({...value,async adjustBlob(blob,voice){
      const source=await blob.arrayBuffer(),before=metrics(source),started=performance.now(),result=await actual(blob,voice),elapsed=performance.now()-started;
      const target=await result.arrayBuffer(),after=metrics(target),gain=Math.min(4,2500/before.rms,29490/before.peak);
      const a=new DataView(source),b=new DataView(target);
      const sameHeader=source.byteLength===target.byteLength&&new Uint8Array(source,0,44).every((x,i)=>x===new Uint8Array(target,0,44)[i]);
      let exact=sameHeader;
      if(exact)for(let i=44;i<a.byteLength;i+=2)if(b.getInt16(i,true)!==roundEven(a.getInt16(i,true)*(result===blob?1:gain))){exact=false;break;}
      const record={id:qa.balanceRows.length,path:blobPaths.get(blob)||null,voice,before,after,
        original_pcm_sha256:await digest(source),adjusted_pcm_sha256:await digest(target),
        gain:result===blob?1:gain,changed:result!==blob,exact,header:sameHeader,helper_ms:elapsed};
      qa.balanceRows.push(record);adjustedIds.set(result,record.id);return result;
    }})});
  }});
  const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
  URL.createObjectURL=blob=>{const url=create(blob);if(adjustedIds.has(blob))urls.set(url,adjustedIds.get(blob));return url;};
  URL.revokeObjectURL=url=>{urls.delete(url);return revoke(url);};
  window.Audio=class extends NativeAudio{
    constructor(url){super(url);this.record={id:urls.get(url)??null,playingAt:null,signalAt:null,pausedAt:null,endedAt:null};qa.balanceAudio.push(this.record);
      this.addEventListener('playing',()=>this.record.playingAt=performance.now());
      this.addEventListener('ended',()=>{this.record.endedAt=performance.now();this.stopFixtureMeter();});}
    async play(){
      if(!this.meter){this.meter=new NativeContext();const src=this.meter.createMediaElementSource(this),analyser=this.meter.createAnalyser();analyser.fftSize=256;src.connect(analyser).connect(this.meter.destination);const values=new Float32Array(analyser.fftSize);await this.meter.resume();
        this.timer=setInterval(()=>{analyser.getFloatTimeDomainData(values);if(this.record.playingAt!==null&&this.record.signalAt===null&&values.some(v=>Math.abs(v)>.0001))this.record.signalAt=performance.now();},10);}
      return super.play();
    }
    pause(){this.record.pausedAt??=performance.now();super.pause();this.stopFixtureMeter();}
    stopFixtureMeter(){clearInterval(this.timer);if(this.meter&&this.meter.state!=='closed')this.meter.close();}
  };
})()
"""
)


def sources():
    paths = (
        "ops/test_voice_studio_marius_balance.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/local_speech.py",
        "prototype/imperium/pilot/voice_lab/buffered-stock-gain.js",
        "prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/speech-stream.js",
        "prototype/imperium/pilot/voice_lab/speech-worklet.js",
    )
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


@contextmanager
def room(pilot, speech, report):
    lab = BrowserVoiceLab(pilot, "owner", port=0, lifetime=300, speech_renderer=speech, local_reviews=True)
    try:
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield lab
            finally:
                if lab.connection is not None:
                    lab.connection.close()
                idle = lab.idle.wait(10)
                server.shutdown()
                thread.join(5)
                report["relay_worker_closed"] = not thread.is_alive()
                assert idle and report["relay_worker_closed"]
    finally:
        report["relay_closed"] = lab.port > 0 and studio.socket_closed(lab.port)


def check_gain(row, rendered, path, literal):
    assert row["path"] == path and row["voice"] == "pocket-marius"
    assert rendered["voice"] == "pocket-marius" and rendered["text"] == literal and rendered["complete"]
    assert row["changed"] and row["gain"] > 1 and row["gain"] <= 4 and row["exact"] and row["header"]
    assert row["before"]["samples"] == row["after"]["samples"] == rendered["samples"]
    assert row["before"]["peak"] == rendered["peak"] and abs(row["before"]["rms"] - rendered["rms"]) < 0.001
    assert row["original_pcm_sha256"] == rendered["pcm_sha256"]
    assert row["after"]["peak"] <= 29490 and row["after"]["rms"] > row["before"]["rms"]


def exercise(lab, store, model, speech, chrome, output, report):
    with browser(chrome, output, profile_prefix="vance-marius-balance-chrome-") as (
        rpc,
        js,
        click,
        screenshot,
    ):
        rpc("Page.addScriptToEvaluateOnNewDocument", source=INSTRUMENT)
        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
        until(
            lambda: js(
                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
            ),
            seconds=25,
        )
        click("#setup-skip")
        assert js(
            "studioLocalReview&&stockVoiceState.active==='pocket-george'&&el('marius-volume-option').hidden&&!el('marius-volume-balance').checked"
        )

        def select(voice):
            until(lambda: js("!el('stock-voice-apply').disabled&&!pending&&!replyIsPlaying()"), seconds=20)
            js(f"el('stock-voice').value={json.dumps(voice)};true")
            click("#stock-voice-apply")
            until(
                lambda: js(f"stockVoiceState.active==={json.dumps(voice)}&&!stockSelectionPending"),
                seconds=15,
            )

        def type_text(question):
            js(f"el('text').value={json.dumps(question)};true")
            click("#send")

        def completed_turns():
            return journal(store, lab.session.id)["turns"]

        def preview():
            rpc(
                "Runtime.evaluate",
                expression="el('stock-voice-preview').click()",
                userGesture=True,
                returnByValue=True,
            )
            until(
                lambda: js(
                    "qa.balanceAudio.at(-1)?.signalAt!==null&&qa.balanceAudio.at(-1)?.signalAt!==undefined"
                ),
                seconds=15,
            )
            until(
                lambda: js("!stockPreview&&el('stock-voice-status').textContent.includes('sample finished')"),
                seconds=25,
            )

        def capture_balance_control(name):
            """Capture the actual control, not the top of a scrolled Activity room."""

            def capture(width, height, mobile, suffix):
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=width,
                    height=height,
                    deviceScaleFactor=1,
                    mobile=mobile,
                )
                js(
                    "el('marius-volume-option').scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});true"
                )
                geometry = js(
                    "(()=>{const p=el('marius-volume-option'),r=p.getBoundingClientRect(),c=el('marius-volume-balance');"
                    "return {w:innerWidth,h:innerHeight,scrollWidth:document.documentElement.scrollWidth,"
                    "left:r.left,top:r.top,right:r.right,bottom:r.bottom,hidden:p.hidden,checked:c.checked,disabled:c.disabled};})()"
                )
                assert geometry["w"] == width and geometry["scrollWidth"] <= width
                assert not geometry["hidden"] and geometry["checked"] and not geometry["disabled"]
                assert geometry["left"] >= -1 and geometry["right"] <= width + 1
                assert geometry["top"] >= -1 and geometry["bottom"] <= height + 1
                report.setdefault("control_geometry", {})[name + suffix] = geometry
                screenshot(name + suffix)

            capture(1440, 1100, False, "")
            capture(390, 844, True, "-mobile")
            rpc(
                "Emulation.setDeviceMetricsOverride",
                width=1440,
                height=1100,
                deviceScaleFactor=1,
                mobile=False,
            )
            js(
                "el('marius-volume-option').scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});true"
            )

        try:
            select("pocket-marius")
            assert js(
                "!el('marius-volume-option').hidden&&!el('marius-volume-balance').checked&&!el('marius-volume-balance').disabled"
            )
            report["gates"]["default_off_selected_marius"] = True
            click("#marius-volume-balance")
            assert js(
                "mariusBalanced&&el('marius-volume-status').textContent.includes('first audio may start later')"
            )
            assert model.calls == 0 and not speech.records
            report["gates"]["explicit_enable_no_inference"] = True
            capture_balance_control("marius-balance-enabled")
            preview()
            first = js("qa.balanceRows[0]")
            check_gain(first, speech.records[0], "/stock-preview", STOCK_PREVIEW_TEXT)
            assert js("qa.balanceAudio[0].id===0&&qa.balanceAudio[0].endedAt!==null")
            assert model.calls == 0 and len(speech.records) == 1
            report["gates"]["exact_calibrated_preview_one_native_render"] = True

            type_text(QUESTION)
            until(lambda: js("qa.balanceAudio.length===2&&qa.balanceAudio[1].signalAt!==null"), seconds=25)
            until(lambda: bool(completed_turns()) and completed_turns()[-1]["state"] == "played", seconds=35)
            until(lambda: js("!pending&&!replyIsPlaying()"), seconds=8)
            first_turn = completed_turns()[-1]
            assert first_turn["assistant"] == ANSWER and first_turn["heard"] == len(ANSWER)
            check_gain(js("qa.balanceRows[1]"), speech.records[1], "/speech", ANSWER)
            assert js("qa.balanceAudio[1].id===1&&qa.balanceAudio[1].endedAt!==null&&qa.media.length===0")
            assert model.calls == 1 and len(speech.records) == 2
            report["gates"]["actual_buffered_gain_exact_durable_reply"] = True
            screenshot("balanced-primary-completed")

            type_text(QUESTION)
            until(lambda: js("qa.balanceAudio.length===3&&qa.balanceAudio[2].signalAt!==null"), seconds=25)
            assert js("replyIsPlaying()")
            stop_generation = js("generation")
            click("#stop")
            until(lambda: js("qa.balanceAudio[2].pausedAt!==null&&!replyIsPlaying()&&!pending"), seconds=8)
            until(lambda: completed_turns()[-1]["state"] == "interrupted", seconds=8)
            assert js("qa.balanceAudio[2].endedAt===null")
            stopped = completed_turns()[-1]
            assert (
                stopped["generation"] == stop_generation
                and stopped["heard"] == 0
                and stopped["assistant"] is None
            )
            assert not js(f"qa.events.some(r=>r.kind==='send-played'&&r.generation==={stop_generation})")
            check_gain(js("qa.balanceRows[2]"), speech.records[2], "/speech", ANSWER)
            assert model.calls == 2 and len(speech.records) == 3
            report["gates"]["stop_retires_balanced_audio_without_false_heard"] = True

            until(lambda: js("!el('marius-volume-balance').disabled"), seconds=8)
            assert js(
                "mariusBalanced&&el('marius-volume-balance').checked&&el('marius-volume-status').textContent.includes('On for this session')"
            )
            report["gates"]["control_recovers_after_stop"] = True
            capture_balance_control("balanced-toggle-after-stop")
            report["gates"]["visible_control_desktop_and_mobile"] = True
            click("#marius-volume-balance")
            assert js("!mariusBalanced&&!el('marius-volume-balance').checked")
            rpc(
                "Runtime.evaluate",
                expression="window.VancePcmSpeech.prepare()",
                userGesture=True,
                returnByValue=True,
            )
            until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)
            type_text(QUESTION)
            until(lambda: js("qa.nodes.some(n=>n.signalAt!==null)&&qa.media.length===1"), seconds=25)
            until(lambda: completed_turns()[-1]["state"] == "played", seconds=35)
            until(
                lambda: js("!pending&&!neuralStream&&!replyIsPlaying()&&qa.media.every(m=>m.closed)"),
                seconds=10,
            )
            assert js("qa.balanceRows.length===3&&qa.balanceAudio.length===3&&qa.nodes[0].finished!==null")
            wire = js("qa.media[0]")
            assert wire["samples"] == wire["wireEnd"]["samples"] == speech.records[3]["samples"]
            streamed = completed_turns()[-1]
            assert streamed["assistant"] == ANSWER and streamed["heard"] == len(ANSWER)
            assert model.calls == 3 and len(speech.records) == 4
            report["gates"]["toggle_off_restores_literal_stream_and_exact_drain"] = True

            select("pocket-alba")
            assert js(
                "el('marius-volume-option').hidden&&!mariusBalanced&&!el('marius-volume-balance').checked"
            )
            preview()
            assert js("qa.balanceRows.length===3&&qa.balanceAudio.length===4&&qa.balanceAudio[3].id===null")
            assert (
                speech.records[4]["voice"] == "pocket-alba"
                and speech.records[4]["text"] == STOCK_PREVIEW_TEXT
                and speech.records[4]["complete"]
            )
            report["gates"]["other_stock_untouched"] = True

            select("pocket-marius")
            assert js("!mariusBalanced&&!el('marius-volume-balance').checked")
            click("#marius-volume-balance")
            type_text("Company on personal")
            until(
                lambda: js("studioCompanyActive===true&&el('marius-volume-option').hidden&&!mariusBalanced"),
                seconds=12,
            )
            assert js("qa.balanceRows.length===3")
            report["gates"]["private_scope_retires_balance"] = True
            screenshot("balance-private-retired")
            report["completed"] = all(report["gates"].values())
        finally:
            report["browser"] = js(
                "({gain:qa.balanceRows,audio:qa.balanceAudio,http:qa.balanceHttp,stream:qa.media,nodes:qa.nodes,events:qa.events})"
            )
            report["journal"] = completed_turns()
            report["renderer_records"] = speech.records
            report["model_calls"] = model.calls
            if not js("el('leave').disabled"):
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=5)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "completed": False,
        "gates": {},
        "physical_listener": False,
        "raw_audio_stored": False,
        "source_sha256": sources(),
        "native_closed": False,
        "bank_closed": False,
        "relay_closed": False,
    }
    port = bank_port = None
    try:
        assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE)
        assert set(assets) == set(STOCK_VOICES)
        with TemporaryDirectory(prefix="vance-marius-balance-") as folder:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            model = Model()
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                model,
                "owner",
                daily_model_calls=12,
                allow_local_only=True,
            )
            try:
                with patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected provider request")
                ) as outbound:
                    with StockVoiceBank(assets) as bank:
                        bank_port = bank._server.server_port
                        with serve_pocket(threading.Event()) as port:
                            speech = ObservedPocket(port, bank)
                            with room(pilot, speech, report) as lab:
                                exercise(lab, store, model, speech, chrome, output, report)
                        report["native_closed"] = studio.socket_closed(port)
                        report["bank_counts"] = bank.served_counts()
                    report["bank_closed"] = studio.socket_closed(bank_port)
                    assert not outbound.called
                with store.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                    assert db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0] == 0
                assert "marius" not in json.dumps(store.account("owner")["preferences"]).lower().replace(
                    "pocket-marius", ""
                )
                report["gates"]["no_provider_work_or_persisted_gain"] = True
            finally:
                pilot.close()
    finally:
        report["native_closed"] = bool(port and studio.socket_closed(port))
        report["bank_closed"] = bool(bank_port and studio.socket_closed(bank_port))
        markers = [
            json.loads(path.read_text(encoding="utf-8")) for path in output.glob("browser-ownership-*.json")
        ]
        report["chrome_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        report["sources_unchanged"] = sources() == report["source_sha256"]
        report["completed"] = (
            report["completed"]
            and all(
                report[key]
                for key in (
                    "native_closed",
                    "bank_closed",
                    "relay_closed",
                    "chrome_closed",
                    "sources_unchanged",
                )
            )
            and all(report["gates"].values())
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                key: report.get(key)
                for key in (
                    "completed",
                    "gates",
                    "native_closed",
                    "bank_closed",
                    "relay_closed",
                    "chrome_closed",
                    "sources_unchanged",
                )
            },
            indent=2,
        )
    )
    assert report["completed"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(args.chrome, args.out)
