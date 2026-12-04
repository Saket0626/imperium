"""Actual Local Essentials literal read-aloud, native availability and controlled audio ownership."""

from argparse import ArgumentParser
import base64
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import time
from urllib.parse import urlsplit

from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.store import Store
import run_shared_voice_studio as studio
from test_voice_studio_ui import until
from test_voice_studio_habitat_reboot import runtime as fixture_runtime, CREW_ACCOUNT
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]

PINNED = (
    "ops/run_offline_essentials.py",
    "ops/test_voice_studio_literal_reader.py",
    "prototype/imperium/pilot/voice_lab/literal-reader-panel.js",
    "prototype/imperium/pilot/voice_lab/literal-reader.css",
    "ops/test_literal_reader_panel.mjs",
    "ops/test_voice_studio_habitat_reboot.py",
    "ops/install-vance-studio-shortcuts.ps1",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/offline_owner.py",
    "prototype/imperium/pilot/voice_lab/studio.js",
    "prototype/imperium/pilot/voice_lab/studio.css",
    "prototype/imperium/pilot/voice_lab/index.html",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "prototype/imperium/pilot/store.py",
    "prototype/imperium/pilot/local_review.py",
    "prototype/imperium/pilot/engine.py",
)


OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaReader={frames:[],replies:[],ready:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='reply')qaReader.replies.push(v);if(v.type==='ready')qaReader.ready++;});}send(data){if(typeof data==='string')qaReader.frames.push(data);else qaReader.frames.push('binary');return super.send(data);}};})()"""
SPEECH_FIXTURE = r"""(()=>{const local=[{name:'Fixture local English',voiceURI:'fixture-en',lang:'en-US',localService:true},{name:'Fixture local French',voiceURI:'fixture-fr',lang:'fr-FR',localService:true}],remote={name:'Fixture remote never',voiceURI:'fixture-remote',lang:'en-US',localService:false};
const state={local,remote,voices:[...local,remote],utterances:[],current:null,cancels:0};window.qaSpeech=state;
window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;this.rate=1;}};
Object.defineProperty(speechSynthesis,'getVoices',{configurable:true,value:()=>state.voices.slice()});
Object.defineProperty(speechSynthesis,'speaking',{configurable:true,get:()=>state.current!==null});
Object.defineProperty(speechSynthesis,'pending',{configurable:true,get:()=>false});
Object.defineProperty(speechSynthesis,'speak',{configurable:true,value:u=>{state.current=u;state.utterances.push(u);}});
Object.defineProperty(speechSynthesis,'cancel',{configurable:true,value:()=>{state.cancels++;state.current=null;}});
state.start=()=>{state.current?.onstart?.({});};
state.finish=()=>{const u=state.current;state.current=null;u?.onend?.({});};
speechSynthesis.dispatchEvent(new Event('voiceschanged'));
})()"""
PUBLIC = "Literal <tag>. Second line. A short public reading fixture."
NATIVE = "A local reading test."


def pins():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in PINNED}


def run(output, chrome):
    output.mkdir(parents=True, exist_ok=False)
    state = output / "synthetic-state"
    store = Store(state / "pilot.sqlite3")
    store.register("fixture-owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
    store.set_provisioned("fixture-owner", verified=True)
    with store.db() as db:
        db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture-owner'")
    config = output / "owner.json"
    config.write_text(json.dumps({"version": 1, "state_directory": str(state)}), encoding="utf8")
    url, stop, runtime, log = (
        output / name for name in ("session.url", "stop.request", "runtime.json", "child.log")
    )
    report = {
        "complete": False,
        "spend": 0,
        "actual_owner": False,
        "physical_hearing": False,
        "stages": [],
        "source_sha256": pins(),
    }
    child = None
    port = None
    life = WindowsLifetime()
    try:
        env = studio.isolated_environment()
        python, env = studio.python_executable(env)
        command = [
            python,
            "-B",
            str(ROOT / "ops/run_offline_essentials.py"),
            "--config",
            str(config),
            "--account",
            "fixture-owner",
            "--minutes",
            "3",
            "--url-file",
            str(url),
            "--stop-file",
            str(stop),
            "--report-file",
            str(runtime),
        ]
        with log.open("wb") as capture:
            began = time.monotonic()
            child = subprocess.Popen(
                command,
                cwd=ROOT,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=capture,
                stderr=capture,
                close_fds=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

            def ready():
                if child.poll() is not None:
                    raise RuntimeError("essentials-launcher-exited-before-ready")
                return url.is_file() and url.stat().st_size > 0

            with browser(chrome, output, profile_prefix="vance-literal-reader-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ):
                until(ready, seconds=30)
                link = urlsplit(url.read_text(encoding="ascii"))
                assert link.hostname == "127.0.0.1" and link.fragment
                port = link.port
                rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)
                rpc("Page.navigate", url=link.geturl())
                until(
                    lambda: js(
                        "!!document.getElementById('studio-essentials-note')&&studioOwnerOffline===true"
                    ),
                    seconds=20,
                )
                report["authenticated_mode_seconds"] = round(time.monotonic() - began, 3)
                if js("!document.getElementById('studio-onboarding').hidden"):
                    click("#setup-skip")
                until(
                    lambda: js(
                        "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                    ),
                    seconds=20,
                )
                report["room_usable_seconds"] = round(time.monotonic() - began, 3)
                assert js(
                    "!recognitionAvailable&&!neuralKey&&document.getElementById('studio-essentials-note').textContent.includes('No conversational model or microphone')&&document.querySelector('.room-top h1').textContent==='Local essentials.'&&!document.getElementById('studio-starter-list').textContent.includes('Think it through')"
                )
                js(
                    "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
                )

                def visible():
                    return js("!el('studio-literal-reader').hidden")

                def clear():
                    return js(
                        "!el('literal-reader-text').value&&!el('literal-reader-status').textContent&&el('literal-reader-stop').disabled&&stockPreview?.kind!=='literal-reader'"
                    )

                def opened():
                    until(visible)
                    if not js("el('studio-literal-reader').open"):
                        click("#literal-reader-summary")
                    until(lambda: js("el('studio-literal-reader').open"))

                def field(text):
                    js(
                        f"el('literal-reader-text').value={json.dumps(text)};el('literal-reader-text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )

                def choose(voice):
                    js(
                        f"el('literal-reader-voice').value={json.dumps(voice)};el('literal-reader-voice').dispatchEvent(new Event('change',{{bubbles:true}}))"
                    )

                def begin(text=PUBLIC):
                    opened()
                    field(text)
                    choose("fixture-en")
                    until(lambda: js("!el('literal-reader-read').disabled"))
                    click("#literal-reader-read")
                    until(lambda: js("stockPreview?.kind==='literal-reader'&&!!qaSpeech.current"))

                def panel_capture(name):
                    clip = js(
                        "(()=>{const r=el('studio-literal-reader').getBoundingClientRect();return {x:r.left+scrollX,y:r.top+scrollY,width:r.width,height:r.height,scale:1};})()"
                    )
                    assert clip["width"] > 0 and clip["height"] > 0
                    data = rpc("Page.captureScreenshot", format="png", captureBeyondViewport=True, clip=clip)[
                        "data"
                    ]
                    (output / (name + ".png")).write_bytes(base64.b64decode(data))

                def dump(s=store):
                    with s.read_db() as db:
                        return "\n".join(db.iterdump())

                def turn(text, expected):
                    until(lambda: js("!el('send').disabled"))
                    js(
                        f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                    n = js("qaReader.replies.length")
                    click("#send")
                    until(
                        lambda: js(
                            f"qaReader.replies.length>{n}&&el('thread').textContent.includes({json.dumps(expected)})&&!pending"
                        ),
                        seconds=15,
                    )

                    def displayed():
                        with store.read_db() as db:
                            return bool(
                                db.execute(
                                    "SELECT 1 FROM local_voice_turns v JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id WHERE v.account_id='fixture-owner' AND m.role='user' AND m.content=? AND v.state='displayed'",
                                    (text,),
                                ).fetchone()
                            )

                    until(displayed)

                until(visible)
                assert clear() and js("!el('studio-literal-reader').open")
                opened()
                assert js("el('literal-reader-read').disabled")
                baseline = dump()
                frames = js("qaReader.frames.length")
                report["native_local_voice_count"] = js(
                    "speechSynthesis.getVoices().filter(v=>v.localService===true).length"
                )
                if report["native_local_voice_count"] > 0:
                    native = js("Array.from(el('literal-reader-voice').options).find(v=>v.value)?.value")
                    assert native
                    field(NATIVE)
                    choose(native)
                    until(lambda: js("!el('literal-reader-read').disabled"))
                    js(
                        "qaReader.nativeStatus=[];new MutationObserver(()=>qaReader.nativeStatus.push(el('literal-reader-status').textContent)).observe(el('literal-reader-status'),{childList:true,subtree:true,characterData:true})"
                    )
                    js(
                        "qaReader.nativeErrors=[];const nativeSpeak=speechSynthesis.speak.bind(speechSynthesis);Object.defineProperty(speechSynthesis,'speak',{configurable:true,value:u=>{u.addEventListener('error',e=>qaReader.nativeErrors.push(String(e.error||'unknown')));nativeSpeak(u);}})"
                    )
                    # CDP userGesture marks this exact automation evaluation
                    # as browser user activation; no autoplay setting changed.
                    activation = rpc(
                        "Runtime.evaluate",
                        expression="(()=>{const before=navigator.userActivation.isActive;el('literal-reader-read').click();return {before,after:navigator.userActivation.hasBeenActive};})()",
                        returnByValue=True,
                        awaitPromise=True,
                        userGesture=True,
                    )
                    assert "exceptionDetails" not in activation
                    report["native_trusted_activation"] = activation["result"]["value"]
                    try:
                        until(
                            lambda: js(
                                "/reported complete|could not be confirmed|did not start|timed out/.test(el('literal-reader-status').textContent)"
                            ),
                            seconds=13,
                        )
                        report["native_playback_outcome"] = js("el('literal-reader-status').textContent")
                    except TimeoutError:
                        if js("!el('literal-reader-stop').disabled"):
                            click("#literal-reader-stop")
                            report["native_playback_outcome"] = (
                                "No terminal event within fixture window; explicit stop."
                            )
                        else:
                            report["native_playback_outcome"] = (
                                "No active or terminal native playback event was observed."
                            )
                    report["native_start_event"] = js(
                        "qaReader.nativeStatus.some(x=>x.includes('playback started'))"
                    )
                    report["native_error_codes"] = js(
                        "qaReader.nativeErrors.filter(v=>/^[a-z-]{1,40}$/.test(v))"
                    )
                else:
                    field(NATIVE)
                    assert js(
                        "el('literal-reader-read').disabled&&el('literal-reader-availability').textContent.includes('No installed local')"
                    )
                    report["native_playback_outcome"] = "No installed local voice reported."
                    report["native_start_event"] = False
                assert dump() == baseline and js("qaReader.frames.length") == frames
                click("#literal-reader-clear")
                assert clear()
                report["stages"].append("actual-native-local-voice-availability-and-honest-event-outcome")
                # Controlled system callback fixture; distinct from the actual
                # native voice attempt above and never claims human hearing.
                js(SPEECH_FIXTURE)
                opened()
                choose("fixture-en")
                field(PUBLIC)
                assert js(
                    "Array.from(el('literal-reader-voice').options).every(v=>v.value!=='fixture-remote')&&!el('literal-reader-read').disabled"
                )
                before = dump()
                count = js("qaReader.frames.length")
                n = js("qaSpeech.utterances.length")
                cancels = js("qaSpeech.cancels")
                js("qaSpeech.current={text:'Unowned ordinary speech'};literalReaderPanel.sync()")
                assert js("el('literal-reader-read').disabled")
                js("el('literal-reader-read').click()")
                assert (
                    js("qaSpeech.current.text==='Unowned ordinary speech'")
                    and js("qaSpeech.cancels") == cancels
                )
                js("qaSpeech.current=null;literalReaderPanel.sync()")
                begin()
                assert js(
                    "Object.keys(stockPreview.literalReaderTicket).sort().join(',')==='binding,lang,name,rate,voiceURI'"
                )
                js("qaSpeech.start()")
                js("el('studio-literal-reader').scrollIntoView({block:'center',behavior:'instant'})")
                screenshot("literal-reader-playing-fixture-desktop")
                panel_capture("literal-reader-panel-desktop")
                until(lambda: js("el('literal-reader-status').textContent.includes('part 1')"))
                for _ in range(10):
                    if not js("!!qaSpeech.current"):
                        break
                    js("qaSpeech.start();qaSpeech.finish()")
                assert js(
                    "el('literal-reader-status').textContent.includes('reported complete')&&el('literal-reader-status').textContent.includes('Hearing is not verified')"
                )
                assert js(f"qaSpeech.utterances.slice({n}).map(u=>u.text).join('')") == PUBLIC
                assert js(
                    f"qaSpeech.utterances.slice({n}).every(u=>u.voice.localService===true&&u.voice.voiceURI==='fixture-en')"
                )
                assert dump() == before and js("qaReader.frames.length") == count
                report["stages"].append(
                    "exclusive-owned-exact-literal-sequential-callbacks-no-socket-or-journal"
                )
                begin()
                js("qaReader.oldEnd=qaSpeech.current.onend")
                click("#literal-reader-stop")
                assert js("el('literal-reader-text').value") == PUBLIC and js(
                    "stockPreview?.kind!=='literal-reader'"
                )
                begin()
                n = js("qaSpeech.utterances.length")
                js("qaReader.oldEnd()")
                assert js("qaSpeech.utterances.length") == n
                js("qaSpeech.current.onerror?.({})")
                assert js("el('literal-reader-status').textContent.includes('could not be confirmed')")
                js(
                    "qaSpeech.voices=[qaSpeech.remote];speechSynthesis.dispatchEvent(new Event('voiceschanged'))"
                )
                assert js(
                    "el('literal-reader-read').disabled&&el('literal-reader-availability').textContent.includes('No installed local')"
                )
                js(
                    "qaSpeech.voices=[...qaSpeech.local,qaSpeech.remote];speechSynthesis.dispatchEvent(new Event('voiceschanged'))"
                )
                begin()
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                js("el('studio-literal-reader').scrollIntoView({block:'center',behavior:'instant'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&el('literal-reader-stop').getBoundingClientRect().height>=44"
                )
                screenshot("literal-reader-playing-fixture-mobile")
                panel_capture("literal-reader-panel-mobile")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=980,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js(
                    "Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});Object.defineProperty(document,'visibilityState',{configurable:true,get:()=> 'hidden'});document.dispatchEvent(new Event('visibilitychange'))"
                )
                until(lambda: js("el('studio-literal-reader').hidden"))
                assert clear()
                js(
                    "delete document.hidden;delete document.visibilityState;document.dispatchEvent(new Event('visibilitychange'))"
                )
                until(visible)
                assert clear() and js("!el('studio-literal-reader').open")
                report["stages"].append("actual-DOM-stop-late-callback-error-remote-negative-mobile-hidden")
                begin()
                click("#priority")
                until(lambda: js("el('studio-literal-reader').hidden"))
                assert clear()
                until(lambda: js("!el('human-recovery-resume').disabled"), seconds=15)
                click("#human-recovery-resume")
                until(visible)
                assert clear()
                begin()
                turn("Company on habitat", "Company is on in habitat.")
                until(visible)
                assert clear()
                begin()
                turn("Company off", "Company is off.")
                until(visible)
                assert clear()
                begin()
                click("#literal-reader-summary")
                until(lambda: js("!el('studio-literal-reader').open"))
                assert clear()
                begin()
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert clear() and js("el('studio-literal-reader').hidden")
                assert not any(PUBLIC in frame or NATIVE in frame for frame in js("qaReader.frames"))
                with store.read_db() as db:
                    for table in ("tasks", "usage", "home_drafts", "company_facts"):
                        assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
                    assert not db.execute(
                        "SELECT 1 FROM messages WHERE content LIKE ? OR content LIKE ?",
                        ("%" + PUBLIC + "%", "%" + NATIVE + "%"),
                    ).fetchone()
                    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                report["stages"].append(
                    "priority-explicit-resume-company-switch-collapse-end-no-retained-literal"
                )
                child.wait(timeout=35)
                with TemporaryDirectory(prefix="vance-habitat-boot-") as temp:
                    directory = Path(temp)
                    other = Store(directory / "pilot.sqlite3")
                    other.register(
                        "owner", "+13125550101", "+13125550102", "AC" + "2" * 32, "America/Chicago"
                    )
                    other.set_provisioned("owner", verified=True)
                    with other.db() as db:
                        db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
                    crew_dir = directory / "vance-habitat-boot-crew"
                    crew_dir.mkdir()
                    crew = Store(crew_dir / "pilot.sqlite3")
                    crew.register_local(CREW_ACCOUNT, "America/Chicago")
                    exits = []

                    def reconnect(url_):
                        rpc("Page.navigate", url="about:blank")
                        until(lambda: js("location.href==='about:blank'"))
                        rpc("Page.navigate", url=url_)
                        until(lambda: js("typeof el==='function'&&qaReader.ready>0"), seconds=15)
                        if js("!el('studio-onboarding').hidden"):
                            click("#setup-skip")
                        until(lambda: js("!el('studio-room').hidden"))

                    for directory_, mode, label in (
                        (directory, "normal", "reader-normal-exclusion"),
                        (directory, "owner", "reader-standard-offline-exclusion"),
                        (crew_dir, "crew", "reader-crew-exclusion"),
                    ):
                        with fixture_runtime(directory_, mode, 0, label, exits) as (url_, _stop):
                            reconnect(url_)
                            assert js("el('studio-literal-reader').hidden") and clear()
                report["stages"].append("connected-standard-offline-and-crew-excluded")
            child.wait(timeout=35)
            assert child.returncode == 0 and not url.exists() and not stop.exists()
            r = json.loads(runtime.read_text(encoding="utf8"))
            assert (
                r["mode"] == "owner-local-essentials"
                and r["ready"]
                and r["children_reaped"]
                and r["ports_closed"]
                and r["url_retired"]
            )
            assert (
                all(
                    r[k] is False
                    for k in (
                        "model_started",
                        "recognition_started",
                        "native_speech_started",
                        "external_execution",
                    )
                )
                and r["provider_workers_started"] == 0
                and r["spend"] == 0
            )
            assert studio.socket_closed(port)
            report["launcher_ready_seconds"] = r["launch_ms"] / 1000
            report["stages"].append("all-owned-resources-closed")
    finally:
        if child is not None and child.poll() is None:
            stop.touch(exist_ok=True)
            studio.stop_process(child, cooperative=True, timeout=15)
        life.close()
        markers = [json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = (
            len(markers) == 1
            and markers[0]["verified_closed"]
            and markers[0]["after"]["active"] == 0
            and markers[0]["root_wait"] == 0
        )
        report["child_reaped"] = child is not None and child.poll() is not None
        report["port_closed"] = port is not None and studio.socket_closed(port)
        report["url_retired"] = not url.exists()
        report["source_unchanged"] = pins() == report["source_sha256"]
        report["complete"] = len(report["stages"]) == 6 and all(
            report[k]
            for k in ("chrome_closed", "child_reaped", "port_closed", "url_retired", "source_unchanged")
        )
        report["runtime_report_sha256"] = (
            sha256(runtime.read_bytes()).hexdigest() if runtime.is_file() else None
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(studio.private_file(args.output), args.chrome)
