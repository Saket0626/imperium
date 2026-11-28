"""Actual authenticated Chromium exact local schedule-stop fixture; no provider effects."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import test_pilot_briefing_schedule_status as fixture
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    evidence = {"complete": False, "provider_calls": 0, "spend": 0, "stages": []}

    def mark(stage, **details):
        evidence["stages"].append(stage)
        evidence.update(details)
        (output / "report.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")

    f = fixture.BriefingScheduleStatusTests()
    f.setUp()
    try:
        action = f.schedule("09:15")
        initial = f.store.task(action)
        calls = len(f.fixture.model.contexts)

        def enabled():
            with f.store.read_db() as db:
                return db.execute("SELECT enabled FROM schedules WHERE id=?", (action,)).fetchone()[0]

        with browser(chrome, output, profile_prefix="vance-briefing-stop-chrome-") as (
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
                assert js(
                    "briefingRequests.length===0&&document.getElementById('studio-briefing-panel').hidden"
                )
                click('[data-workspace-destination="activity"]')
                click("#studio-briefing-open")
                until(
                    lambda: js(
                        "document.getElementById('studio-briefing-list').textContent.includes('09:15')"
                    ),
                    seconds=15,
                )
                assert not js(
                    f"document.getElementById('studio-briefing-list').textContent.includes('{action}')"
                )
                assert enabled() == 1 and js("briefingRequests.length===1")
                mark("explicit-inspection", no_automatic_read=True, mask=True)

                def preview():
                    click("#studio-briefing-list button")
                    until(
                        lambda: js(
                            "!document.getElementById('studio-briefing-review').hidden&&!document.getElementById('studio-briefing-confirm').disabled"
                        ),
                        seconds=15,
                    )
                    assert enabled() == 1

                preview()
                assert js(
                    "document.getElementById('studio-briefing-review-exact').textContent.includes('09:15')"
                )
                screenshot("briefing-review-desktop")
                click("#studio-briefing-cancel")
                until(lambda: js("document.getElementById('studio-briefing-review').hidden"), seconds=8)
                assert enabled() == 1 and js("!briefingRequests.some(v=>v.type==='studio-briefing-confirm')")
                mark("keep-schedule", no_stop=True)

                preview()
                old = js("briefingResponses.filter(v=>v.type==='studio-briefing-preview').at(-1)")
                js(
                    "document.getElementById('text').value='Company on habitat';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                )
                click("#send")
                until(
                    lambda: js(
                        "document.getElementById('studio-briefing-control').hidden&&document.getElementById('studio-briefing-panel').hidden&&document.getElementById('studio-briefing-list').children.length===0"
                    ),
                    seconds=15,
                )
                js(f"window.VanceStudio.onMessage({json.dumps(old)})")
                assert js(
                    "document.getElementById('studio-briefing-review').hidden&&document.getElementById('studio-briefing-confirm').disabled"
                )
                assert enabled() == 1
                until(lambda: js("!document.getElementById('send').disabled"), seconds=15)
                js(
                    "document.getElementById('text').value='Company off';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))"
                )
                click("#send")
                until(
                    lambda: js(
                        "!document.getElementById('studio-briefing-control').hidden&&!document.getElementById('studio-briefing-open').disabled"
                    ),
                    seconds=20,
                )
                mark("scope-retired-preview", stale_frame_refused=True)

                click('[data-workspace-destination="activity"]')
                click("#studio-briefing-open")
                until(
                    lambda: js(
                        "document.getElementById('studio-briefing-list').textContent.includes('09:15')"
                    ),
                    seconds=15,
                )
                preview()
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("document.getElementById('studio-briefing-review').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("briefing-review-mobile")
                click("#studio-briefing-confirm")
                until(
                    lambda: js(
                        "document.getElementById('studio-briefing-status').textContent.includes('Future briefing schedule stopped')"
                    ),
                    seconds=15,
                )
                assert enabled() == 0
                assert js(
                    "document.getElementById('studio-briefing-list').textContent.includes('Off')&&!document.querySelector('#studio-briefing-list button')"
                )
                assert js("briefingRequests.filter(v=>v.type==='studio-briefing-confirm').length===1")
                frames = js(
                    "briefingRequests.filter(v=>v.type==='studio-briefing-confirm'||v.type==='studio-briefing-preview')"
                )
                assert frames[-1]["preview_request"] == frames[-2]["request"]
                assert frames[-1]["request"] != frames[-2]["request"]
                assert frames[-1]["schedule_id"] == action
                screenshot("briefing-stopped-mobile")
                mark("exact-confirmed-stop", mobile_no_overflow=True, one_confirm=True)
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=15,
                )

        assert f.store.task(action) == initial
        assert len(f.fixture.model.contexts) == calls and not f.fixture.connector.calls
        with f.store.read_db() as db:
            assert (
                db.execute(
                    "SELECT COUNT(*) FROM activity WHERE task_id=? AND event='studio-briefing-stop-confirmed'",
                    (action,),
                ).fetchone()[0]
                == 1
            )
        markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
        assert (
            len(markers) == 1
            and markers[0]["verified_closed"] is True
            and markers[0]["body_state"] == "completed"
        ), markers
        if markers[0]["mechanism"] == "windows-child-job":
            assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
        mark(
            "closed",
            complete=True,
            owner_browser_closed=True,
            setup_task_unchanged=True,
            model_calls_after_setup=0,
            confirmed_stop_audit=1,
        )
        return evidence
    finally:
        f.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
