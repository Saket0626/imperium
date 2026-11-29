"""Actual selected Pocket streaming versus opt-in smooth buffered playback.

Two matched exact local clock/date questions, opposite route order. Disposable
authenticated owner, no model/provider/actual microphone, muted Chromium and
real native speech. Digital media events are not evidence of physical hearing.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_speech import PocketSpeech
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import STOCK_VOICES, StockVoiceBank, installed_voices
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
import probe_pocket_smoothness as pocket
import run_shared_voice_studio as studio
from test_voice_studio_clock_native import INSTRUMENT_ATTRIBUTION, NoModel, SOURCES
from test_voice_studio_presentation import journal, room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
VOICE = "pocket-george"
FIXTURES = (
    ("What time is it in Chicago?", "9:15 PM Central Standard Time", ("stream", "smooth")),
    ("What day is it?", "Tuesday, November 17, 2026", ("smooth", "stream")),
)
INSTRUMENT = (
    INSTRUMENT_ATTRIBUTION
    + r""";
(()=>{
  const nativeFetch=window.fetch,NativeAudio=window.Audio,NativeContext=window.AudioContext;
  const blobs=new WeakMap(),urls=new Map();qa.smoothBuffers=[];qa.smoothPlayers=[];
  window.fetch=async function(url,...args){
    const parsed=new URL(String(url),location.href);
    if(parsed.pathname!=='/speech')return nativeFetch.call(this,url,...args);
    const row={range:{generation:Number(parsed.searchParams.get('generation')),start:Number(parsed.searchParams.get('start')),end:Number(parsed.searchParams.get('end'))},requestAt:performance.now(),status:null,blobAt:null,metrics:null};
    qa.smoothBuffers.push(row);
    const res=await nativeFetch.call(this,url,...args);row.status=res.status;
    const read=res.blob.bind(res);res.blob=async()=>{
      const blob=await read();row.blobAt=performance.now();blobs.set(blob,row);
      // Observe exact bytes without delaying the browser's actual playback
      // choice or storing any PCM in the report.
      blob.arrayBuffer().then(async bytes=>{
        const view=new DataView(bytes),fmt=new Uint8Array(bytes,0,44),ascii=(a,b)=>String.fromCharCode(...fmt.slice(a,b));
        let peak=0;for(let i=44;i<bytes.byteLength;i+=2)peak=Math.max(peak,Math.abs(view.getInt16(i,true)));
        const digest=new Uint8Array(await crypto.subtle.digest('SHA-256',bytes.slice(44)));
        row.metrics={samples:(bytes.byteLength-44)/2,peak,sha256:Array.from(digest,b=>b.toString(16).padStart(2,'0')).join(''),
          canonical:ascii(0,4)==='RIFF'&&ascii(8,16)==='WAVEfmt '&&ascii(36,40)==='data'&&view.getUint32(4,true)===bytes.byteLength-8&&view.getUint32(40,true)===bytes.byteLength-44&&view.getUint16(20,true)===1&&view.getUint16(22,true)===1&&view.getUint32(24,true)===24000&&view.getUint16(34,true)===16};
      }).catch(()=>row.metrics={canonical:false});return blob;
    };return res;
  };
  const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
  URL.createObjectURL=blob=>{const url=create(blob);if(blobs.has(blob))urls.set(url,blobs.get(blob));return url;};
  URL.revokeObjectURL=url=>{urls.delete(url);return revoke(url);};
  window.Audio=class extends NativeAudio{
    constructor(url){super(url);const source=urls.get(url);this.observation={generation:source?.range.generation??null,playingAt:null,signalAt:null,endedAt:null,mediaDuration:null};qa.smoothPlayers.push(this.observation);
      this.addEventListener('playing',()=>this.observation.playingAt=performance.now());
      this.addEventListener('ended',()=>{this.observation.endedAt=performance.now();this.observation.mediaDuration=this.duration;this.stopFixtureMeter();});}
    async play(){if(!this.meter){this.meter=new NativeContext();const src=this.meter.createMediaElementSource(this),analyser=this.meter.createAnalyser();analyser.fftSize=256;src.connect(analyser).connect(this.meter.destination);const values=new Float32Array(analyser.fftSize);await this.meter.resume();
      this.timer=setInterval(()=>{analyser.getFloatTimeDomainData(values);if(this.observation.playingAt!==null&&this.observation.signalAt===null&&values.some(v=>Math.abs(v)>=300/32768))this.observation.signalAt=performance.now();},10);}return super.play();}
    pause(){super.pause();this.stopFixtureMeter();}
    stopFixtureMeter(){clearInterval(this.timer);if(this.meter&&this.meter.state!=='closed')this.meter.close();}
  };
})()
"""
)


class MeasuredPocket(PocketSpeech):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows = []

    def stream(self, text, *, current, _preview_voice=None):
        row = {
            "text": text,
            "voice": _preview_voice or self.stock_voice,
            "samples": 0,
            "peak": 0,
            "complete": False,
        }
        self.rows.append(row)
        digest = sha256()
        started = time.perf_counter()
        try:
            with closing(super().stream(text, current=current, _preview_voice=_preview_voice)) as chunks:
                for frame in chunks:
                    assert 0 < len(frame) <= 4096 and len(frame) % 2 == 0
                    if row["samples"] == 0:
                        row["first_pcm_ms"] = (time.perf_counter() - started) * 1000
                    row["samples"] += len(frame) // 2
                    row["peak"] = max(row["peak"], max(abs(v[0]) for v in struct.iter_unpack("<h", frame)))
                    digest.update(frame)
                    yield frame
            row["complete"] = True
        finally:
            row["pcm_sha256"] = digest.hexdigest()
            row["complete_ms"] = (time.perf_counter() - started) * 1000


def pins():
    paths = set(SOURCES) | {
        "ops/test_voice_studio_smooth_native.py",
        "ops/probe_pocket_smoothness.py",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/studio.css",
        "prototype/imperium/pilot/pocket_voice_catalog.py",
        "prototype/imperium/pilot/studio_owner.py",
    }
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in sorted(paths)}


def exercise(lab, renderer, store, chrome, output, report):
    with browser(chrome, output, profile_prefix="vance-smooth-native-chrome-") as (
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
        until(
            lambda: js("!!neuralKey&&el('speak').checked&&stockVoiceState.active==='pocket-george'"),
            seconds=15,
        )
        rpc(
            "Runtime.evaluate",
            expression="window.VancePcmSpeech.prepare()",
            userGesture=True,
            returnByValue=True,
        )
        try:
            until(lambda: js("window.VancePcmSpeech.ready()&&!el('smooth-playback').disabled"), seconds=12)
        except TimeoutError:
            # Closed booleans only: never persist the authenticated media key,
            # session URL, voice content, or arbitrary browser state.
            report["initial_availability"] = js(
                "(()=>({workletReady:window.VancePcmSpeech.ready(),connected,closed,studioLocalReview,"
                "studioCompanyActive,companyMuted,browserMute,priorityIdle:priorityPending===null,"
                "neuralKeyPresent:!!neuralKey,neuralStreaming,stockPresent:!!stockVoiceState,"
                "stockActive:stockVoiceState?.active??null,stockSaved:stockVoiceState?.saved??null,"
                "localeCompatible:voiceLocalePlan(localeSaved||{},voices,el('voice').value).pocket,"
                "stockCanUse:stockCanUse(),smoothAvailable:smoothPlaybackAvailable(),"
                "smoothDisabled:el('smooth-playback').disabled,smoothHidden:el('smooth-playback-option').hidden,"
                "neuralChecked:el('neural').checked,speakChecked:el('speak').checked,pending,"
                "micStarting,streamActive:!!stream,stockSelectionPending,preview:!!stockPreview,"
                "voiceReviewRequired,replyIsPlaying:replyIsPlaying(),workAudioActive:workAudioActive(),"
                "crewContactCurrent:crewContactCurrent(),speechSynthesisSpeaking:speechSynthesis.speaking}))()"
            )
            raise
        assert js("!el('smooth-playback').checked")
        report["default_streaming"] = True
        for query, expected, modes in FIXTURES:
            exact_pair = []
            for mode in modes:
                until(
                    lambda: js(
                        "!pending&&!replyIsPlaying()&&!el('send').disabled&&!el('smooth-playback').disabled"
                    ),
                    seconds=20,
                )
                desired = mode == "smooth"
                if js("el('smooth-playback').checked") != desired:
                    # Explicit control; anchor and normal interaction, not a
                    # programmatic dispatch of the media route.
                    click("#smooth-playback")
                assert js("el('smooth-playback').checked") == desired
                first = js(
                    "({frames:qa.clockFrames.length,events:qa.events.length,nodes:qa.nodes.length,media:qa.media.length,buffers:qa.smoothBuffers.length,players:qa.smoothPlayers.length,installed:qa.installed})"
                )
                native_start = len(renderer.rows)
                js(f"el('text').value={json.dumps(query)};true")
                click("#send")
                until(lambda: js("qa.clockFrames.length") > first["frames"], seconds=12)
                frame = js("qa.clockFrames.at(-1)")
                gen = frame["generation"]
                assert expected in frame["text"] and frame["action"] is None
                assert frame["timing"]["model_ms"] == 0 and frame["timing"]["reply_route"].startswith(
                    "vance-host-clock-v3:"
                )
                until(
                    lambda: any(
                        row["generation"] == gen and row["state"] == "played"
                        for row in journal(store, lab.session.id)["turns"]
                    ),
                    seconds=35,
                )
                until(lambda: js("!pending&&!replyIsPlaying()"), seconds=12)
                if desired:
                    until(
                        lambda: js(
                            "qa.smoothBuffers.at(-1)?.metrics!==null&&qa.smoothPlayers.at(-1)?.endedAt!==null"
                        ),
                        seconds=5,
                    )
                else:
                    until(lambda: js("qa.media.every(m=>m.closed)"), seconds=5)
                observed = js(
                    f"""(()=>({{events:qa.events.slice({first["events"]}),nodes:qa.nodes.slice({first["nodes"]}),media:qa.media.slice({first["media"]}),buffers:qa.smoothBuffers.slice({first["buffers"]}),players:qa.smoothPlayers.slice({first["players"]}),installed:qa.installed}}))()"""
                )
                assert observed["installed"] == first["installed"]
                sends = [e for e in observed["events"] if e["kind"] == "send-text" and e["text"] == query]
                assert len(sends) == 1
                submit = sends[0]["at"]
                rendered = renderer.rows[native_start:]
                assert len(rendered) == 1 and rendered[0]["complete"] and rendered[0]["voice"] == VOICE
                native = rendered[0]
                assert (
                    native["text"] == frame["text"]
                    and native["peak"] > 300
                    and 0 < native["samples"] <= 480000
                )
                exact_pair.append((frame["text"], native["text"]))
                saved = [row for row in journal(store, lab.session.id)["turns"] if row["generation"] == gen]
                assert (
                    len(saved) == 1
                    and saved[0]["state"] == "played"
                    and saved[0]["heard"] == len(frame["text"])
                )
                assert (
                    saved[0]["assistant"] == frame["text"]
                    and saved[0]["user"] == query
                    and saved[0]["action_id"] is None
                )
                row = {
                    "query": query,
                    "reply": frame["text"],
                    "mode": mode,
                    "generation": gen,
                    "reply_ms": frame["at"] - submit,
                    "native": native,
                    "exact_full_played_receipt": True,
                }
                if desired:
                    assert (
                        not observed["nodes"]
                        and not observed["media"]
                        and len(observed["buffers"]) == len(observed["players"]) == 1
                    )
                    buffer, player = observed["buffers"][0], observed["players"][0]
                    assert buffer["status"] == 200 and buffer["range"] == {
                        "generation": gen,
                        "start": 0,
                        "end": len(frame["text"]),
                    }
                    assert (
                        buffer["metrics"]["canonical"]
                        and buffer["metrics"]["samples"] == native["samples"]
                        and buffer["metrics"]["sha256"] == native["pcm_sha256"]
                    )
                    assert (
                        player["generation"] == gen
                        and player["playingAt"] is not None
                        and player["signalAt"] is not None
                        and player["endedAt"] is not None
                    )
                    assert abs(player["mediaDuration"] - native["samples"] / 24000) < 0.04
                    assert (
                        frame["at"]
                        <= buffer["requestAt"]
                        <= buffer["blobAt"]
                        <= player["playingAt"]
                        <= player["signalAt"]
                        <= player["endedAt"]
                    )
                    row.update(
                        submit_to_first_playing_ms=player["playingAt"] - submit,
                        submit_to_first_signal_ms=player["signalAt"] - submit,
                        submit_to_end_ms=player["endedAt"] - submit,
                        buffered_samples=native["samples"],
                        buffered_complete_before_play=True,
                        stream_underrun_ms=None,
                        signal_measurement="10ms analyser poll, absolute threshold 300/32768",
                    )
                else:
                    assert (
                        not observed["buffers"]
                        and not observed["players"]
                        and len(observed["nodes"]) == len(observed["media"]) == 1
                    )
                    node, media = observed["nodes"][0], observed["media"][0]
                    assert (
                        media["range"] == {"generation": gen, "start": 0, "end": len(frame["text"])}
                        and media["closed"]
                    )
                    assert (
                        media["wireEnd"]["samples"]
                        == media["samples"]
                        == node["finished"]["samples"]
                        == native["samples"]
                    )
                    assert frame["at"] <= node["playingAt"] <= node["signalAt"] <= node["finished"]["at"]
                    row.update(
                        submit_to_first_playing_ms=node["playingAt"] - submit,
                        submit_to_first_signal_ms=node["signalAt"] - submit,
                        submit_to_end_ms=node["finished"]["at"] - submit,
                        stream_underrun_ms=node["finished"]["underrun_samples"] / 24,
                        signal_measurement="worklet PCM absolute threshold 300/32768",
                    )
                report["rows"].append(row)
                print(json.dumps(row), flush=True)
            assert exact_pair[0] == exact_pair[1]
        assert js("qa.requests===0&&!el('smooth-playback').checked")
        screenshot("smooth-native-comparison-final")


def run(chrome, output, stop):
    source = pins()
    report = {
        "complete": False,
        "source_sha256": source,
        "spend": 0,
        "provider_calls": 0,
        "physical_listener": False,
        "raw_pcm_stored": False,
        "rows": [],
        "native_close": {},
    }
    assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE)
    assert set(assets) == set(STOCK_VOICES)
    model = NoModel()
    bank_port = None
    try:
        with TemporaryDirectory(prefix="vance-smooth-native-") as directory, StockVoiceBank(assets) as bank:
            clock = datetime(2026, 11, 18, 3, 15, tzinfo=timezone.utc).timestamp()
            store = Store(Path(directory) / "pilot.sqlite3", clock=lambda: clock)
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            # A generic no-provider Pilot is deliberately not admitted to
            # owner-local review (BrowserVoiceLab.external_reviews and
            # .local_reminders are both false). Exercise the actual explicit
            # owner-local builder with no provider configuration instead.
            pilot = build_owner_pilot(
                {"state_directory": directory},
                store,
                model,
                "owner",
                daily_model_calls=0,
                allow_local_only=True,
            )
            try:
                with pocket.native("float32-default", stop, report["native_close"]) as port:
                    bank_port = bank._server.server_port
                    renderer = MeasuredPocket(port, stock_bank=bank)
                    renderer.render("Ready.", current=lambda: not stop.is_set())
                    renderer.rows.clear()
                    with (
                        room(pilot, renderer, report) as lab,
                        patch(
                            "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
                        ) as outbound,
                    ):
                        exercise(lab, renderer, store, chrome, output, report)
                        report["blocked_outbound_attempts"] = outbound.call_count
                        report["model_calls"] = model.calls
                        state = journal(store, lab.session.id)
                        assert (
                            len(state["turns"]) == 4
                            and state["tasks"] == state["schedules"] == 0
                            and not state["usage"]
                            and model.calls == 0
                            and outbound.call_count == 0
                        )
                        report["no_work_or_model_effect"] = True
            finally:
                pilot.close()
        report["bank_closed"] = bank_port is not None and studio.socket_closed(bank_port)
        report["complete"] = len(report["rows"]) == 4
    except Exception as error:
        report["failure_type"] = type(error).__name__
        raise
    finally:
        markers = [json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = (
            len(markers) == 1
            and markers[0]["verified_closed"]
            and markers[0]["after"]["active"] == 0
            and markers[0]["root_wait"] == 0
        )
        report["source_unchanged"] = source == pins()
        report["complete"] = bool(
            report["complete"]
            and all(
                report.get(k)
                for k in (
                    "chrome_closed",
                    "source_unchanged",
                    "bank_closed",
                    "relay_closed",
                    "relay_worker_closed",
                    "no_work_or_model_effect",
                )
            )
            and report["native_close"].get("child_exited")
            and report["native_close"].get("port_closed")
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    output = studio.private_file(args.output)
    output.mkdir()
    with ExitStack() as guards:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        lifetime = WindowsLifetime()
        guards.callback(lifetime.close)
        with stop_event() as stop:
            run(args.chrome, output, stop)


if __name__ == "__main__":
    main()
