"""Actual Local Essentials visual timer, no durable state or outgoing authority."""

from argparse import ArgumentParser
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
    "ops/test_voice_studio_session_timer.py",
    "prototype/imperium/pilot/voice_lab/session-timer-panel.js",
    "prototype/imperium/pilot/voice_lab/session-timer.css",
    "ops/test_session_timer_panel.mjs",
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


OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaTimer={frames:[],replies:[],ready:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='reply')qaTimer.replies.push(v);if(v.type==='ready')qaTimer.ready++;});}send(data){if(typeof data==='string')qaTimer.frames.push(JSON.parse(data).type);else qaTimer.frames.push('binary');return super.send(data);}};})()"""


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

            with browser(chrome, output, profile_prefix="vance-session-timer-chrome-") as (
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
                    return js("!el('studio-session-timer').hidden")

                def clear():
                    return js(
                        "!el('session-timer-minutes').value&&!el('session-timer-seconds').value&&!el('session-timer-clock').textContent&&!el('session-timer-status').textContent&&el('session-timer-cancel').hidden"
                    )

                def running():
                    return js(
                        "!el('session-timer-result').hidden&&!el('session-timer-cancel').hidden&&el('session-timer-status').textContent==='Timer running. Visual only.'"
                    )

                def opened():
                    until(visible)
                    if not js("el('studio-session-timer').open"):
                        click("#session-timer-summary")
                    until(lambda: js("el('studio-session-timer').open"))

                def field(m, s):
                    for key, val in (("minutes", m), ("seconds", s)):
                        js(
                            f"el('session-timer-{key}').value={json.dumps(val)};el('session-timer-{key}').dispatchEvent(new Event('input',{{bubbles:true}}))"
                        )

                def begin(m, s):
                    opened()
                    field(m, s)
                    assert js("!el('session-timer-start').disabled")
                    click("#session-timer-start")
                    until(running)

                def dump(s=store):
                    with s.read_db() as db:
                        return "\n".join(db.iterdump())

                def turn(text, expected):
                    until(lambda: js("!el('send').disabled"))
                    js(
                        f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                    n = js("qaTimer.replies.length")
                    click("#send")
                    until(
                        lambda: js(
                            f"qaTimer.replies.length>{n}&&el('thread').textContent.includes({json.dumps(expected)})&&!pending"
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
                assert clear() and js("!el('studio-session-timer').open")
                opened()
                assert js("el('session-timer-start').disabled")
                baseline = dump()
                frames = js("qaTimer.frames.length")
                for m, s in (("121", "0"), ("120", "1"), ("0", "60"), ("0", "0"), ("1.2", "0")):
                    field(m, s)
                    assert js("el('session-timer-start').disabled")
                begin("0", "4")
                js("el('session-timer-result').scrollIntoView({block:'center'})")
                screenshot("session-timer-running-desktop")
                until(lambda: js("el('session-timer-clock').textContent==='0:03'"), seconds=3)
                js(
                    "el('text').value='Unsent timer fixture';el('text').dispatchEvent(new Event('input',{bubbles:true}));el('text').focus()"
                )
                until(
                    lambda: js(
                        "el('session-timer-status').textContent==='Timer complete. Nothing was saved.'"
                    ),
                    seconds=6,
                )
                assert js(
                    "el('session-timer-clock').textContent==='0:00'&&el('text').value==='Unsent timer fixture'&&document.activeElement===el('text')"
                )
                assert dump() == baseline and js("qaTimer.frames.length") == frames
                js("el('text').value='';el('text').dispatchEvent(new Event('input',{bubbles:true}))")
                report["stages"].append("real-monotonic-tick-expiry-no-frame-journal-focus-or-composer-loss")
                begin("120", "0")
                assert js("el('session-timer-clock').textContent==='120:00'")
                click("#session-timer-cancel")
                assert js("el('session-timer-status').textContent.includes('cancelled')")
                begin("0", "30")
                turn("What time is it?", "It's")
                assert running()
                js(
                    "el('session-timer-cancel').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))"
                )
                assert js(
                    "el('session-timer-cancel').hidden&&el('session-timer-status').textContent.includes('cancelled')"
                )
                begin("0", "30")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                js("el('session-timer-result').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&el('session-timer-cancel').getBoundingClientRect().height>=44"
                )
                screenshot("session-timer-running-mobile")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=980,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                click("#session-timer-summary")
                until(lambda: js("!el('studio-session-timer').open"))
                assert clear()
                opened()
                assert clear()
                report["stages"].append("bounded-explicit-cancel-escape-ordinary-chat-mobile-collapse")
                begin("0", "30")
                js(
                    "Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});Object.defineProperty(document,'visibilityState',{configurable:true,get:()=> 'hidden'});document.dispatchEvent(new Event('visibilitychange'))"
                )
                until(lambda: js("el('studio-session-timer').hidden"))
                assert clear()
                js(
                    "delete document.hidden;delete document.visibilityState;document.dispatchEvent(new Event('visibilitychange'))"
                )
                until(visible)
                assert clear() and js("!el('studio-session-timer').open")
                begin("0", "30")
                click("#priority")
                until(lambda: js("el('studio-session-timer').hidden"))
                assert clear()
                until(lambda: js("!el('human-recovery-resume').disabled"), seconds=15)
                click("#human-recovery-resume")
                until(visible)
                assert clear() and js("!el('studio-session-timer').open")
                begin("0", "30")
                turn("Company on habitat", "Company is on in habitat.")
                assert js("el('studio-session-timer').hidden") and clear()
                turn("Company off", "Company is off.")
                until(visible)
                assert clear()
                report["stages"].append("visibility-priority-explicit-resume-company-scope-no-timer-replay")
                begin("0", "30")
                with store.read_db() as db:
                    for table in ("tasks", "usage", "home_drafts", "company_facts"):
                        assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
                    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                assert not any(isinstance(kind, str) and "timer" in kind for kind in js("qaTimer.frames"))
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert js("el('studio-session-timer').hidden") and clear()
                report["stages"].append("explicit-ends-active-timer-no-frame-no-durable-work")
                child.wait(timeout=35)
                # Independently authenticated real fixture modes, no timer
                # projection in connected normal or separate crew. A fresh
                # offline owner can revoke while an active timer is visible.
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
                        until(lambda: js("typeof el==='function'&&qaTimer.ready>0"), seconds=15)
                        if js("!el('studio-onboarding').hidden"):
                            click("#setup-skip")
                        until(lambda: js("!el('studio-room').hidden"))

                    for directory_, mode, label in (
                        (directory, "normal", "timer-normal-exclusion"),
                        (crew_dir, "crew", "timer-crew-exclusion"),
                    ):
                        with fixture_runtime(directory_, mode, 0, label, exits) as (url_, _stop):
                            reconnect(url_)
                            assert js("el('studio-session-timer').hidden") and clear()
                    with fixture_runtime(directory, "owner", 0, "timer-fresh-offline", exits) as (
                        url_,
                        abrupt,
                    ):
                        reconnect(url_)
                        until(visible)
                        assert clear() and js("!el('studio-session-timer').open")
                        begin("0", "30")
                        abrupt()
                    with fixture_runtime(directory, "owner", 180, "timer-restarted-offline", exits) as (
                        url_,
                        _stop,
                    ):
                        reconnect(url_)
                        until(visible)
                        assert clear() and js("!el('studio-session-timer').open")
                        begin("0", "30")
                        with other.db() as db:
                            db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
                        js("el('studio-refresh').click()")
                        until(lambda: js("el('studio-session-timer').hidden"), seconds=15)
                        assert clear()
                    report["isolated_process_exits"] = exits
                report["stages"].append("connected-crew-exclusion-abrupt-offline-restart-observed-revoke")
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
