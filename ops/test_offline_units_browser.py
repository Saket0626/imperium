"""Exact everyday conversions in actual model-free Local Essentials and private habitat."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit

from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.store import Store
from imperium.pilot.offline_units import VERSION, ROUTE, CLARIFY, UNSUPPORTED
import run_shared_voice_studio as studio
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]

PINNED = (
    "ops/run_offline_essentials.py",
    "ops/test_offline_units_browser.py",
    "prototype/imperium/pilot/offline_units.py",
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


OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaUnits={replies:[],text:[]};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='reply')qaUnits.replies.push(v);});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='text')qaUnits.text.push(v);}return super.send(data);}};})()"""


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

            with browser(chrome, output, profile_prefix="vance-essentials-units-chrome-") as (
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
                    n = js("qaUnits.replies.length")
                    click("#send")
                    until(
                        lambda: js(
                            f"qaUnits.replies.length>{n}&&el('thread').textContent.includes({json.dumps(expected)})&&!pending"
                        ),
                        seconds=15,
                    )
                    result = js("qaUnits.replies.at(-1)")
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

                example = "Convert 12 inches to centimeters"
                until(
                    lambda: js(
                        "!el('studio-starters').hidden&&!!Array.from(el('studio-starter-list').children).find(x=>x.textContent.includes('Convert a measurement'))"
                    )
                )
                for width in (390, 320):
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=width,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=True,
                    )
                    assert js(
                        "document.documentElement.scrollWidth<=innerWidth&&getComputedStyle(el('studio-starter-list')).gridTemplateColumns.split(' ').length===2"
                    )
                    js("el('studio-starters').scrollIntoView({block:'center'})")
                    screenshot(f"essentials-unit-starters-{width}")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=980,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                assert js(
                    "getComputedStyle(el('studio-starter-list')).gridTemplateColumns.split(' ').length===2"
                )
                js("el('studio-starters').scrollIntoView({block:'center'})")
                screenshot("essentials-unit-starter-desktop")
                count = js("qaUnits.text.length")
                js(
                    "Array.from(el('studio-starter-list').children).find(x=>x.textContent.includes('Convert a measurement')).click()"
                )
                assert js("el('text').value") == example and js("qaUnits.text.length") == count
                reply(example, "12 inches is 30.48 centimeters.", ROUTE, submit=False)
                reply(
                    "Convert 1 U.S. liquid gallon to liters",
                    "1 U.S. liquid gallon is 3.785411784 liters.",
                    ROUTE,
                )
                reply("How many pounds is 5 kilograms?", "5 kilograms is about 11.0231131092 pounds.", ROUTE)
                report["stages"].append("editable-starter-exact-length-volume-mass-rounding")
                reply(
                    "convert 1 gallon to liters",
                    "Please specify U.S. liquid gallons or imperial gallons.",
                    CLARIFY,
                )
                reply("convert 1 kg to liters", "different kinds of quantities", CLARIFY)
                reply("convert 10 USD to EUR", "I can convert one ordinary quantity", UNSUPPORTED)
                reply(
                    "convert 5 mg to grams for my medication",
                    "I can convert one ordinary quantity",
                    UNSUPPORTED,
                )
                report["stages"].append("no-ambiguous-density-currency-medical-inference")
                reply("Company on habitat", "Company is on in habitat.")
                reply(
                    "32 °F to Celsius",
                    "For absolute temperature, 32 degrees Fahrenheit is 0 degrees Celsius.",
                    ROUTE,
                )
                reply(
                    "convert 1 imperial fluid ounce to milliliters",
                    "1 imperial fluid ounce is 28.4130625 milliliters.",
                    ROUTE,
                )
                reply(
                    "convert 10 liters to gallons for oxygen supply",
                    "I can convert one ordinary quantity",
                    UNSUPPORTED,
                )
                reply(
                    "Tell me an original story about a blue piano.", "Open conversation needs the local model"
                )
                screenshot("essentials-private-habitat-conversions")
                report["stages"].append("private-habitat-exact-units-no-operational-or-open-model")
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
