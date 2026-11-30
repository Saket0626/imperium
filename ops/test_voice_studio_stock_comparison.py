"""Real muted Chromium A/B comparison, exact authorized local preview endpoint; pinned WAV fixtures."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch
import wave

from websockets.sync.server import serve
from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech, STOCK_PREVIEW_TEXT
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.profiles import validate_communication
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_offline_owner import LocalModel, OfflineOwnerTests
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


HASHES = {
    "pocket-george": "1e9f5b05592bc918b26e0829ec4d6ed258e9abf2875171c607034ddd138e2d70",
    "pocket-alba": "066cb3307a879c85de998e89c1a23f871e3d6d346c154c3208bc5105b4a3dd47",
    "pocket-marius": "6a0f867b39575cb52b290f22db4471165509895faeca9bca5a80d2447063b8fa",
}
INSTRUMENT = r"""(()=>{
 const Native=window.Audio,originalTimeout=window.setTimeout.bind(window),fetchActual=window.fetch.bind(window),NativeSocket=window.WebSocket;
 window.qaCompare={mode:'normal',media:[],requests:[],gain:0,out:[],deadline:[],accelerate:false,levelFail:false,levelCalls:0,blobs:[]};
 window.WebSocket=class extends NativeSocket{send(raw){if(typeof raw==='string')qaCompare.out.push(JSON.parse(raw).type);return super.send(raw);}};
 window.setTimeout=(callback,delay,...args)=>{if(delay===25000&&qaCompare.accelerate){qaCompare.deadline.push(delay);return originalTimeout(callback,220,...args);}return originalTimeout(callback,delay,...args);};
 window.fetch=async(url,...args)=>{const path=new URL(String(url),location.href),response=await fetchActual(url,...args);if(path.pathname==='/stock-preview'){const row={voice:path.searchParams.get('voice'),status:response.status,hash:null};qaCompare.requests.push(row);const read=response.blob.bind(response);response.blob=async()=>{const blob=await read();row.hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',await blob.arrayBuffer()))].map(x=>x.toString(16).padStart(2,'0')).join('');return blob;};}return response;};
 Object.defineProperty(window,'VanceBufferedStockGain',{configurable:true,set(value){const original=value.adjustBlob.bind(value);Object.defineProperty(window,'VanceBufferedStockGain',{configurable:true,value:Object.freeze({...value,adjustBlob(...args){qaCompare.gain++;return original(...args);}})});}});
 Object.defineProperty(window,'VanceComparisonLevel',{configurable:true,set(value){const original=value.matchBlob.bind(value);Object.defineProperty(window,'VanceComparisonLevel',{configurable:true,value:Object.freeze({...value,matchBlob(...args){qaCompare.levelCalls++;if(qaCompare.levelFail)throw Error('synthetic matcher failure');return original(...args);}})});}});
 const createURL=URL.createObjectURL.bind(URL);URL.createObjectURL=blob=>{const url=createURL(blob);if(blob.type==='audio/wav'){const row={hash:null};qaCompare.blobs.push(row);void blob.arrayBuffer().then(async bytes=>{const v=new DataView(bytes),r=[];let peak=0;for(let i=44;i+959<bytes.byteLength;i+=960){let sum=0;for(let j=i;j<i+960;j+=2){const x=v.getInt16(j,true);sum+=x*x;}r.push(Math.sqrt(sum/480));}for(let i=44;i<bytes.byteLength;i+=2)peak=Math.max(peak,Math.abs(v.getInt16(i,true)));const active=r.filter(x=>x>=Math.max(...r)*.1).sort((a,b)=>a-b),m=Math.floor(active.length/2);row.rms=active.length%2?active[m]:(active[m-1]+active[m])/2;row.peak=peak;row.bytes=bytes.byteLength;row.hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');});}return url;};
 window.Audio=class extends Native{constructor(url){super(url);this.row={playing:0,ended:0,paused:0,mode:qaCompare.mode};qaCompare.media.push(this.row);this.addEventListener('playing',()=>this.row.playing++);this.addEventListener('ended',()=>this.row.ended++);}play(){if(qaCompare.mode==='reject')return Promise.reject(Error('fixture output rejected'));if(qaCompare.mode==='hang')return new Promise(()=>{});return super.play();}pause(){this.row.paused++;return super.pause();}};
})()"""


class PinnedPocket(PocketSpeech):
    def __init__(self, audio_root):
        super().__init__(65535)
        self.clips = {}
        for voice, digest in HASHES.items():
            data = (audio_root / f"{voice}-0.wav").read_bytes()
            assert sha256(data).hexdigest() == digest
            with wave.open(BytesIO(data), "rb") as source:
                assert (source.getnchannels(), source.getsampwidth(), source.getframerate()) == (1, 2, 24000)
                self.clips[voice] = source.readframes(source.getnframes())
        self.calls = []
        self.fail = False

    @property
    def stock_voices(self):
        return tuple(self.clips)

    def stream(self, text, *, current, _preview_voice=None):
        assert text == STOCK_PREVIEW_TEXT and _preview_voice in self.clips and current()
        self.calls.append({"voice": _preview_voice, "fixed_request": True, "failed": self.fail})
        if self.fail:
            raise LocalSpeechError("fixture-preview-unavailable")
        yield self.clips[_preview_voice]


class NoModel:
    def respond(self, **_context):
        raise AssertionError("unexpected model call")


@contextmanager
def room(pilot, speech, account="owner"):
    lab = BrowserVoiceLab(pilot, account, port=0, lifetime=180, speech_renderer=speech, local_reviews=True)
    with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield lab
        finally:
            if lab.connection is not None:
                lab.connection.close()
            assert lab.idle.wait(10)
            server.shutdown()
            worker.join(5)
            assert not worker.is_alive()


def run(chrome, output, audio_root):
    output.mkdir(parents=True, exist_ok=False)
    speech = PinnedPocket(audio_root)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "physical_hearing_verified": False,
        "new_synthesis": False,
        "browser_muted": True,
        "pinned_wav_sha256": HASHES,
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    def voice_preferences(store, account="owner"):
        return validate_communication(store.account(account)["preferences"].get("communication", {}))

    with TemporaryDirectory(prefix="vance-stock-compare-owner-") as directory:
        store = Store(Path(directory) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        store.set_preferences(
            "owner", {"communication": {"wording_profile": "butler", "voice": {"speed": 1.0}}}
        )
        pilot = build_owner_pilot(
            {"state_directory": directory},
            store,
            NoModel(),
            "owner",
            allow_local_only=True,
            daily_model_calls=0,
        )
        offline = OfflineOwnerTests()
        offline.setUp()
        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("external provider request forbidden")
                ) as external,
                browser(chrome, output, profile_prefix="vance-stock-comparison-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=INSTRUMENT)

                def gesture(selector):
                    rpc(
                        "Runtime.evaluate",
                        expression=f"document.querySelector({json.dumps(selector)}).click()",
                        userGesture=True,
                        returnByValue=True,
                    )

                def enter(lab, eligible=True):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof el==='function'"
                        ),
                        seconds=25,
                    )
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js(
                        "el('voice').closest('details').open=true;el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))"
                    )
                    until(lambda: js("!el('stock-voice-panel').hidden"))
                    if eligible:
                        until(lambda: js("!el('studio-stock-compare').hidden"))
                    else:
                        assert hidden()

                def hidden():
                    return js(
                        "el('studio-stock-compare').hidden&&!stockPreview&&el('studio-stock-compare-play-a').disabled&&el('studio-stock-compare-feedback').hidden"
                    )

                def expand():
                    js("el('studio-stock-compare').open=true")
                    until(
                        lambda: js(
                            "el('studio-stock-compare').open&&!el('studio-stock-compare-play-a').disabled"
                        )
                    )

                def choose(voice):
                    js(
                        f"el('studio-stock-compare-candidate').value={json.dumps(voice)};el('studio-stock-compare-candidate').dispatchEvent(new Event('change',{{bubbles:true}}))"
                    )
                    assert js("!el('studio-stock-compare-play-b').disabled")

                def sample(lane, voice):
                    gesture(f"#studio-stock-compare-play-{lane}")
                    until(
                        lambda: js(
                            f"!stockPreview&&el('studio-stock-compare-{lane}-status').textContent==='Browser playback finished'"
                        ),
                        seconds=15,
                    )
                    assert js("qaCompare.media.at(-1).playing>=1&&qaCompare.media.at(-1).ended===1")
                    assert js("qaCompare.requests.at(-1)") == {
                        "voice": voice,
                        "status": 200,
                        "hash": HASHES[voice],
                    }

                def matched_sample(lane, voice, fallback=False):
                    gesture(f"#studio-stock-compare-play-{lane}")
                    expected = "Original level; match unavailable" if fallback else "Digital levels matched"
                    until(
                        lambda: js(
                            f"!stockPreview&&el('studio-stock-compare-{lane}-status').textContent.includes({json.dumps(expected)})&&qaCompare.blobs.at(-1)?.hash"
                        ),
                        seconds=15,
                    )
                    assert js("qaCompare.media.at(-1).playing>=1&&qaCompare.media.at(-1).ended===1")
                    assert js("qaCompare.requests.at(-1).hash") == HASHES[voice]
                    blob = js("qaCompare.blobs.at(-1)")
                    if fallback:
                        assert blob["hash"] == HASHES[voice]
                    else:
                        assert (
                            blob["hash"] != HASHES[voice]
                            and abs(blob["rms"] - 1200) <= 36
                            and blob["peak"] <= 29490
                        )
                    return blob

                def leave():
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                    assert hidden()

                with room(pilot, speech) as lab:
                    enter(lab)
                    baseline = voice_preferences(store)
                    expand()
                    assert js(
                        "el('studio-stock-compare-a-label').textContent==='A · George'&&el('studio-stock-compare-a-note').textContent==='Current saved voice'&&el('studio-stock-compare-play-b').disabled&&qaCompare.requests.length===0"
                    )
                    assert js("Array.from(el('studio-stock-compare-candidate').options,o=>o.value)") == [
                        "",
                        "pocket-alba",
                        "pocket-marius",
                    ]
                    sample("a", "pocket-george")
                    assert js(
                        "el('studio-stock-compare-feedback').hidden&&!el('studio-stock-compare-result').textContent"
                    )
                    choose("pocket-alba")
                    assert js("el('studio-stock-compare-a-status').textContent==='Browser playback finished'")
                    sample("b", "pocket-alba")
                    assert js(
                        "!el('studio-stock-compare-feedback').hidden&&!el('studio-stock-compare-result').textContent&&qaCompare.out.filter(x=>x==='stock-voice-select').length===0"
                    )
                    assert voice_preferences(store) == baseline and speech.stock_voice == "pocket-george"
                    originals = js("qaCompare.blobs.slice(-2)")
                    assert [r["hash"] for r in originals] == [HASHES["pocket-george"], HASHES["pocket-alba"]]
                    assert js("qaCompare.levelCalls===0")
                    click("#studio-stock-compare-level-toggle")
                    assert js(
                        "el('studio-stock-compare-feedback').hidden&&el('studio-stock-compare-level-toggle').getAttribute('aria-pressed')==='true'"
                    )
                    matched_a = matched_sample("a", "pocket-george")
                    matched_b = matched_sample("b", "pocket-alba")
                    assert abs(matched_a["rms"] - matched_b["rms"]) <= 72 and js(
                        "!el('studio-stock-compare-feedback').hidden&&qaCompare.levelCalls===2"
                    )
                    js("el('studio-stock-compare-level-toggle').scrollIntoView({block:'center'})")
                    screenshot("same-phrase-digital-match-desktop")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=320,
                        height=568,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("el('studio-stock-compare-level-toggle').scrollIntoView({block:'center'})")
                    assert js(
                        "el('studio-stock-compare-level-toggle').getBoundingClientRect().height>=44&&document.documentElement.scrollWidth<=innerWidth"
                    )
                    screenshot("same-phrase-digital-match-mobile")
                    rpc("Emulation.clearDeviceMetricsOverride")
                    js("qaCompare.levelFail=true")
                    fallback_b = matched_sample("b", "pocket-alba", fallback=True)
                    assert js(
                        "el('studio-stock-compare-feedback').hidden&&el('studio-stock-compare-result').textContent.includes('switch matching off')"
                    )
                    js("qaCompare.levelFail=false")
                    click("#studio-stock-compare-level-toggle")
                    assert js(
                        "el('studio-stock-compare-feedback').hidden&&el('studio-stock-compare-level-toggle').getAttribute('aria-pressed')==='false'"
                    )
                    sample("a", "pocket-george")
                    sample("b", "pocket-alba")
                    assert js("qaCompare.levelCalls===3&&qaCompare.gain===0")
                    assert voice_preferences(store) == baseline and speech.stock_voice == "pocket-george"
                    mark(
                        "comparison-only-digital-match-fallback-and-original-reset",
                        original_levels=originals,
                        matched_levels=[matched_a, matched_b],
                        fallback_level=fallback_b,
                    )
                    js("el('studio-stock-compare').scrollIntoView({block:'center'})")
                    screenshot("same-phrase-comparison-desktop")
                    click("#studio-stock-compare-report-unheard")
                    assert js("el('studio-stock-compare-result').textContent.includes('not audible enough')")
                    click("#studio-stock-compare-report-b")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=320,
                        height=568,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("el('studio-stock-compare-feedback').scrollIntoView({block:'center'})")
                    geometry = js(
                        "(()=>{const r=el('studio-stock-compare').getBoundingClientRect(),buttons=[...el('studio-stock-compare').querySelectorAll('button:not([hidden])')].map(e=>e.getBoundingClientRect());return {width:r.width,minButton:Math.min(...buttons.map(b=>b.height)),inside:buttons.every(b=>b.left>=r.left&&b.right<=r.right),overflow:document.documentElement.scrollWidth>innerWidth};})()"
                    )
                    assert geometry["minButton"] >= 44 and geometry["inside"] and not geometry["overflow"], (
                        geometry
                    )
                    screenshot("same-phrase-comparison-mobile")
                    rpc("Emulation.clearDeviceMetricsOverride")
                    click("#studio-stock-compare-picker")
                    assert js(
                        "el('stock-voice').value==='pocket-alba'&&document.activeElement===el('stock-voice-apply')&&qaCompare.out.filter(x=>x==='stock-voice-select').length===0"
                    )
                    assert voice_preferences(store) == baseline and speech.stock_voice == "pocket-george"
                    click("#stock-voice-apply")
                    until(lambda: voice_preferences(store)["voice"]["stock_voice_id"] == "pocket-alba")
                    until(lambda: js("!el('studio-stock-compare').hidden&&!stockSelectionPending"))
                    assert (
                        voice_preferences(store)["wording_profile"] == baseline["wording_profile"]
                        and voice_preferences(store)["voice"]["speed"] == baseline["voice"]["speed"]
                    )
                    assert js("qaCompare.out.filter(x=>x==='stock-voice-select').length===1")
                    expand()
                    assert js(
                        "el('studio-stock-compare-a-label').textContent==='A · Alba'&&el('studio-stock-compare-feedback').hidden"
                    )
                    mark(
                        "distinct-pinned-same-phrase-browser-completion-explicit-report-picker-and-save",
                        mobile=geometry,
                    )

                    speech.fail = True
                    gesture("#studio-stock-compare-play-a")
                    until(
                        lambda: js(
                            "!stockPreview&&el('studio-stock-compare-a-status').textContent.includes('unavailable')"
                        )
                    )
                    assert js(
                        "qaCompare.requests.at(-1).status===503&&el('studio-stock-compare-feedback').hidden"
                    )
                    speech.fail = False
                    js("qaCompare.mode='reject'")
                    gesture("#studio-stock-compare-play-a")
                    until(
                        lambda: js(
                            "!stockPreview&&el('studio-stock-compare-a-status').textContent.includes('unavailable')"
                        )
                    )
                    assert js("qaCompare.media.at(-1).mode==='reject'")
                    js("qaCompare.mode='hang';qaCompare.accelerate=true")
                    gesture("#studio-stock-compare-play-a")
                    until(
                        lambda: js(
                            "!stockPreview&&el('studio-stock-compare-a-status').textContent.includes('timed out')"
                        )
                    )
                    assert js(
                        "qaCompare.deadline.at(-1)===25000&&qaCompare.media.at(-1).mode==='hang'&&qaCompare.media.at(-1).paused>=1&&el('studio-stock-compare-feedback').hidden"
                    )
                    js("qaCompare.mode='normal';qaCompare.accelerate=false")
                    click("#studio-stock-compare-level-toggle")
                    gesture("#studio-stock-compare-play-a")
                    until(lambda: js("stockPreview?.player"))
                    js("window.retiredComparison=stockPreview.player.onended")
                    click("#studio-stock-compare-stop")
                    js("window.retiredComparison();delete window.retiredComparison")
                    assert js(
                        "!stockPreview&&el('studio-stock-compare-a-status').textContent==='Not played'&&el('studio-stock-compare-feedback').hidden&&qaCompare.media.at(-1).paused>=1&&el('studio-stock-compare-level-toggle').getAttribute('aria-pressed')==='false'"
                    )
                    mark("failed-output-timeout-explicit-stop-and-late-callback-no-report")

                    js("el('stock-voice').value='pocket-marius'")
                    click("#stock-voice-apply")
                    until(
                        lambda: js(
                            "!el('studio-stock-compare').hidden&&stockVoiceState.active==='pocket-marius'&&!el('marius-volume-balance').disabled"
                        )
                    )
                    click("#marius-volume-balance")
                    assert js("mariusBalanced===true")
                    expand()
                    sample("a", "pocket-marius")
                    choose("pocket-george")
                    sample("b", "pocket-george")
                    assert js(
                        "qaCompare.gain===0&&mariusBalanced===true&&!el('studio-stock-compare-feedback').hidden"
                    )
                    assert voice_preferences(store)["voice"]["stock_voice_id"] == "pocket-marius"
                    mark(
                        "comparison-original-sample-level-does-not-change-normal-session-balance",
                        gain_calls=0,
                    )

                    # The existing individually requested ordinary preview retains its own balance path.
                    gesture("#stock-voice-preview")
                    until(
                        lambda: js(
                            "!stockPreview&&el('stock-voice-status').textContent.includes('sample finished')"
                        ),
                        seconds=15,
                    )
                    assert js("qaCompare.gain===1&&mariusBalanced===true&&!el('studio-stock-compare').hidden")
                    expand()
                    gesture("#studio-stock-compare-play-a")
                    until(lambda: js("stockPreview?.player"))
                    js(
                        "el('text').value='What time is it?';el('text').dispatchEvent(new Event('input',{bubbles:true}));el('send').click()"
                    )
                    assert js(
                        "!stockPreview&&el('studio-stock-compare-feedback').hidden&&qaCompare.media.at(-1).paused>=1"
                    )
                    until(
                        lambda: js(
                            "!el('send').disabled&&el('thread').textContent.includes('What time is it?')&&!el('studio-stock-compare').hidden"
                        ),
                        seconds=20,
                    )
                    mark(
                        "existing-balanced-preview-and-explicit-conversation-turn-retire-comparison",
                        ordinary_preview_gain_calls=1,
                    )

                    expand()
                    gesture("#studio-stock-compare-play-a")
                    until(lambda: js("stockPreview?.player"))
                    js("el('studio-stock-compare').open=false")
                    until(lambda: js("!stockPreview&&el('studio-stock-compare-feedback').hidden"))
                    assert js("qaCompare.media.at(-1).paused>=1")
                    expand()
                    gesture("#studio-stock-compare-play-a")
                    until(lambda: js("stockPreview?.player"))
                    js("el('voice').closest('details').open=false")
                    until(hidden)
                    js("el('voice').closest('details').open=true")
                    until(lambda: js("!el('studio-stock-compare').hidden"))
                    expand()
                    click("#studio-stock-compare-level-toggle")
                    gesture("#studio-stock-compare-play-a")
                    until(lambda: js("stockPreview?.player"))
                    js(
                        "Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
                    )
                    until(hidden)
                    js("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
                    until(lambda: js("!el('studio-stock-compare').hidden"))
                    assert js(
                        "!el('studio-stock-compare').open&&el('studio-stock-compare-a-status').textContent==='Not played'&&el('studio-stock-compare-level-toggle').getAttribute('aria-pressed')==='false'"
                    )
                    expand()
                    gesture("#studio-stock-compare-play-a")
                    until(lambda: js("stockPreview?.player"))
                    click("#priority")
                    until(hidden)
                    leave()
                    mark("collapse-hidden-priority-and-end-retire-owned-media")

                offline.build_offline()
                offline.session.close()
                offline.f.store.set_preferences(
                    offline.f.account, {"communication": {"voice": {"stock_voice_id": "pocket-anna"}}}
                )
                with room(offline.pilot, speech, offline.f.account) as lab:
                    enter(lab)
                    assert js(
                        "studioOwnerOffline===true&&stockVoiceState.saved==='pocket-anna'&&stockVoiceState.active==='pocket-george'"
                    )
                    expand()
                    assert js("el('studio-stock-compare-a-note').textContent.includes('fallback')")
                    sample("a", "pocket-george")
                    choose("pocket-alba")
                    sample("b", "pocket-alba")
                    click("#studio-stock-compare-report-neutral")
                    assert (
                        voice_preferences(offline.f.store, offline.f.account)["voice"]["stock_voice_id"]
                        == "pocket-anna"
                    )
                    js(
                        "el('text').value='Company on personal';el('text').dispatchEvent(new Event('input',{bubbles:true}))"
                    )
                    click("#send")
                    until(lambda: js("studioCompanyActive===true&&!el('send').disabled"))
                    assert hidden()
                    leave()
                    assert not offline.model.calls
                    mark("offline-admitted-current-fallback-no-saved-overwrite-private-company-excluded")

                with TemporaryDirectory(prefix="vance-stock-compare-crew-") as folder:
                    crew_store = Store(Path(folder) / "pilot.sqlite3", clock=time.time)
                    crew_store.register_local("crew-stock-compare", "America/Chicago")
                    crew_model = LocalModel()
                    crew = Pilot(crew_store, reasoner=crew_model, sms_adapter=None, daily_model_calls=0)
                    try:
                        with room(crew, speech, "crew-stock-compare") as lab:
                            enter(lab, eligible=False)
                            leave()
                        assert not crew_model.calls
                    finally:
                        crew.close()
                    mark("separate-crew-profile-excluded")
                assert external.call_count == 0

            marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
            assert (
                len(marker) == 1
                and marker[0]["verified_closed"] is True
                and marker[0]["body_state"] == "completed"
            )
            mark(
                "closed",
                complete=True,
                provider_calls=0,
                model_calls=0,
                exact_fixed_preview_requests=len(speech.calls),
                browser_closed=True,
            )
            return report
        finally:
            pilot.close()
            offline.doCleanups()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--chrome", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--audio-root", type=Path, default=Path(".vance/stock-voice-default-probe"))
    args = cli.parse_args()
    print(json.dumps(run(args.chrome, args.output, args.audio_root), indent=2))
