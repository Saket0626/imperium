"""Actual authenticated disposable Chrome daily briefing exact time review."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from test_pilot_studio_briefing_time import BriefingTimeTests
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    files = [
        ROOT / "prototype/imperium/pilot" / p
        for p in (
            "studio_briefing_time.py",
            "local_voice.py",
            "engine.py",
            "store.py",
            "work_status.py",
            "revisions.py",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
            "voice_lab/index.html",
        )
    ]
    pins = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}
    evidence = {"complete": False, "provider_calls": 0, "spend": 0, "stages": [], "source_sha256": pins}

    def mark(stage, **details):
        evidence["stages"].append(stage)
        evidence.update(details)
        (output / "report.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")

    f = BriefingTimeTests()
    f.setUp()
    try:
        action = f.source
        original = f.original
        calls = len(f.clock.model.contexts)
        f.session.close()
        with browser(chrome, output, profile_prefix="vance-briefing-time-chrome-") as (
            rpc,
            js,
            click,
            screenshot,
        ):
            with room(f.pilot) as lab:
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                    ),
                    seconds=25,
                )
                if js("!document.getElementById('studio-onboarding').hidden"):
                    click("#setup-skip")
                js("""document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));
                window.briefingRequests=[];window.briefingResponses=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type.startsWith('studio-briefing-'))briefingResponses.push(v);}catch{}});
                const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type.startsWith('studio-briefing-'))briefingRequests.push(v);}catch{}return original.call(this,data);};""")
                until(
                    lambda: js(
                        "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled&&/^(Ready|Microphone unavailable|Getting the microphone ready)/.test(document.getElementById('status').textContent)"
                    ),
                    seconds=20,
                )
                until(
                    lambda: js(
                        "!document.getElementById('studio-briefing-control').hidden&&!document.getElementById('studio-briefing-open').disabled"
                    ),
                    seconds=20,
                )
                click('[data-workspace-destination="activity"]')
                click("#studio-briefing-open")
                until(
                    lambda: js(
                        "document.getElementById('studio-briefing-list').textContent.includes('09:15')"
                    ),
                    seconds=15,
                )
                click("#studio-briefing-list li button:nth-of-type(2)")
                assert js(
                    "document.getElementById('studio-briefing-time-clock').value==='09:15'&&!document.getElementById('studio-briefing-time-entry').hidden&&document.getElementById('studio-briefing-confirm').disabled"
                )
                assert f.row() == f.old and js("briefingRequests.length===1")
                click("#studio-briefing-time-check")
                assert js(
                    "document.getElementById('studio-briefing-status').textContent.includes('different')&&briefingRequests.length===1"
                )
                mark("open_and_noop")

                def preview():
                    js("document.getElementById('studio-briefing-time-clock').value='11:00'")
                    click("#studio-briefing-time-check")
                    until(
                        lambda: js(
                            "!document.getElementById('studio-briefing-confirm').disabled&&document.getElementById('studio-briefing-review-exact').textContent.includes('11:00')"
                        ),
                        seconds=15,
                    )
                    assert f.row() == f.old
                    return js("briefingResponses.filter(v=>v.type==='studio-briefing-time-preview').at(-1)")

                old = preview()
                screenshot("time-review-desktop")
                click("#studio-briefing-cancel")
                assert f.row() == f.old
                js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                assert js("document.getElementById('studio-briefing-confirm').disabled")
                mark("cancel_stale_preview")
                click("#studio-briefing-list li button:nth-of-type(2)")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("time-entry-mobile")
                proof = preview()
                js("document.getElementById('studio-briefing-review').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("time-review-mobile")
                click("#studio-briefing-confirm")
                until(
                    lambda: js(
                        "document.getElementById('studio-briefing-status').textContent.includes('New daily time saved')"
                    ),
                    seconds=15,
                )
                assert (
                    f.row()["local_time"] == "11:00"
                    and f.row()["next_at"] == proof["proof"]["snapshot"]["new_next"]
                )
                assert f.store.task(action) == original and not f.children()
                assert js("briefingRequests.filter(v=>v.type==='studio-briefing-time-confirm').length===1")
                screenshot("time-saved-mobile")
                mark("exact_confirm_same_schedule", mobile_no_overflow=True, immutable_original=True)
                click("#studio-briefing-refresh")
                until(
                    lambda: js(
                        "document.getElementById('studio-briefing-list').textContent.includes('11:00')"
                    ),
                    seconds=15,
                )
                assert js("document.getElementById('studio-briefing-review').hidden")
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=15,
                )
        assert len(f.clock.model.contexts) == calls and not f.clock.connector.calls
        with f.store.read_db() as db:
            assert (
                db.execute(
                    "SELECT COUNT(*) FROM activity WHERE task_id=? AND event='studio-briefing-time-confirmed'",
                    (action,),
                ).fetchone()[0]
                == 1
            )
        assert pins == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert (
            len(markers) == 1
            and markers[0]["verified_closed"] is True
            and markers[0]["body_state"] == "completed"
        ), markers
        if markers[0]["mechanism"] == "windows-child-job":
            assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
        mark("closed", complete=True, model_calls_after_setup=0, one_local_revision=True)
        return evidence
    finally:
        f.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
