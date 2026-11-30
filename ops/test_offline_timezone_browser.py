"""Exact named-zone date conversion in actual model-free Local Essentials and habitat."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit

from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.store import Store
from imperium.pilot.offline_timezone import VERSION, ROUTE, CLARIFY, UNSUPPORTED
from imperium.pilot import offline_units
import run_shared_voice_studio as studio
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]

PINNED = (
    "ops/run_offline_essentials.py",
    "ops/test_offline_timezone_browser.py",
    "prototype/imperium/pilot/offline_timezone.py",
    "prototype/imperium/pilot/offline_units.py",
    "prototype/imperium/pilot/studio_calendar_entry.py",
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


OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaZone={replies:[],text:[]};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='reply')qaZone.replies.push(v);});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='text')qaZone.text.push(v);}return super.send(data);}};})()"""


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

            with browser(chrome, output, profile_prefix="vance-essentials-timezone-chrome-") as (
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

                def reply(text, expected, route=None, submit=True):
                    until(lambda: js("!el('send').disabled"))
                    if submit:
                        js(
                            f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                        )
                    n = js("qaZone.replies.length")
                    click("#send")
                    until(
                        lambda: js(
                            f"qaZone.replies.length>{n}&&el('thread').textContent.includes({json.dumps(expected)})&&!pending"
                        ),
                        seconds=15,
                    )
                    result = js("qaZone.replies.at(-1)")
                    assert result["action_id"] is None and result["timing"]["model_ms"] == 0
                    if route is not None:
                        assert result["timing"]["reply_route"] == VERSION + ":" + route, result
                        evidence = result["timing"]["fact_sources"]
                        if route == ROUTE:
                            assert len(evidence) == 1 and evidence[0]["version"] == VERSION
                            assert not {"amount", "input", "result", "literal", "value"} & set(evidence[0])
                        else:
                            assert evidence == []

                    def displayed():
                        with store.read_db() as db:
                            return bool(
                                db.execute(
                                    "SELECT 1 FROM local_voice_turns v JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id WHERE v.account_id='fixture-owner' AND m.role='user' AND m.content=? AND v.state='displayed'",
                                    (text,),
                                ).fetchone()
                            )

                    until(displayed)
                    return result

                r = reply(
                    "Convert 2026-12-01 at 3:30 PM in America/Chicago to Europe/London",
                    "December 1, 2026 at 9:30 PM in Europe/London (UTC+00:00). UTC instant: 2026-12-01 21:30 UTC",
                    ROUTE,
                )
                assert r["timing"]["fact_sources"][0]["resolver"] == "studio-calendar-entry-v1"
                assert "2026-12-01" not in repr(r["timing"]["fact_sources"])
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=980,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('thread').scrollIntoView({block:'center',behavior:'instant'})")
                screenshot("timezone-conversion-desktop")
                reply(
                    "Convert 2026-07-01 15:30 America/Chicago to Europe/London",
                    "Europe/London (UTC+01:00). UTC instant: 2026-07-01 20:30 UTC",
                    ROUTE,
                )
                reply(
                    "2026-12-01 00:15 Pacific/Kiritimati to Pacific/Honolulu",
                    "November 30, 2026 at 12:15 AM in Pacific/Honolulu (UTC-10:00)",
                    ROUTE,
                )
                report["stages"].append("exact-IANA-seasonal-offsets-and-date-rollover")
                reply(
                    "2027-11-07 01:30 America/Chicago to UTC",
                    "first occurrence: UTC-05:00 (2027-11-07 06:30 UTC); second occurrence: UTC-06:00 (2027-11-07 07:30 UTC)",
                    CLARIFY,
                )
                reply(
                    "first occurrence",
                    "Please restate the full exact date, time and both IANA zones",
                    CLARIFY,
                )
                reply(
                    "2027-11-07 01:30 America/Chicago second occurrence to UTC",
                    "UTC-06:00, second occurrence",
                    ROUTE,
                )
                reply("2027-11-07 06:30 UTC to America/Chicago", "UTC-05:00, first occurrence", ROUTE)
                reply("2027-03-14 02:30 America/Chicago to UTC", "does not exist", CLARIFY)
                reply(
                    "Convert 2026-12-01 3 PM CST to PST", "I can't infer abbreviations or city names", CLARIFY
                )
                reply("Convert 12/1/26 3 PM CST to PST", "Please give a date as YYYY-MM-DD", CLARIFY)
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                assert js("document.documentElement.scrollWidth<=innerWidth")
                js(
                    "el('thread').scrollIntoView({block:'center',behavior:'instant'});el('thread').scrollTop=el('thread').scrollHeight"
                )
                screenshot("timezone-clarification-mobile")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=980,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                report["stages"].append("DST-both-occurrences-gap-no-assumption-mobile")
                reply(
                    "Convert 2026-12-01 15:30 UTC to Europe/London for mission timing",
                    "I only convert one ordinary",
                    UNSUPPORTED,
                )
                r = reply("Convert 12 inches to centimeters", "12 inches is 30.48 centimeters.")
                assert r["timing"]["reply_route"] == offline_units.VERSION + ":" + offline_units.ROUTE
                reply("Company on habitat", "Company is on in habitat.")
                reply(
                    "Convert 2026-12-01 23:45 UTC to Asia/Kathmandu",
                    "December 2, 2026 at 5:30 AM in Asia/Kathmandu (UTC+05:45)",
                    ROUTE,
                )
                reply(
                    "Tell me an original story about a blue piano.", "Open conversation needs the local model"
                )
                report["stages"].append("private-habitat-exact-no-operational-or-model-and-original-units")
                with store.read_db() as db:
                    for table in ("tasks", "usage", "home_drafts", "company_facts"):
                        assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
                    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                report["stages"].append("actual-journal-no-task-provider-or-model")
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=15,
                )
                report["stages"].append("explicit-private-session-end")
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
