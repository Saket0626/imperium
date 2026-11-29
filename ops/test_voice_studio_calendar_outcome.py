"""Actual standalone owner Studio Activity recheck of a disposable unknown event."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot.local_voice import LocalVoiceSession
from test_pilot_calendar_uncertain_recheck import CalendarUncertainRecheckTests
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    result = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual standalone authenticated Studio; disposable Google state",
    }

    def mark(stage, **extra):
        result["stages"].append(stage)
        result.update(extra)
        (output / "report.json").write_text(json.dumps(result, indent=2), encoding="utf8")

    f = CalendarUncertainRecheckTests()
    f.setUp()
    inner = f.f.f
    try:
        f.f.session.close()
        token = f.tokens.load("owner")
        inner.now = time.time()
        f.tokens.save("owner", {**token, "expires_at": inner.now + 3600})
        f.f.session = inner.session = LocalVoiceSession(f.pilot, "owner")
        f.f.session.local_review_enabled = True
        f.addCleanup(f.f.session.close)
        action, remote_id = f.uncertain()
        original = f.store.task(action)
        f.f.session.close()
        inner.now = original["approved_until"] + 1
        mark("prior-reviewed-committed-timeout-original-approval-expired")
        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected external HTTP")
            ) as outbound,
            patch.object(inner.model, "respond", side_effect=AssertionError("recheck used model")) as model,
            room(f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-calendar-outcome-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ),
        ):
            rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!document.getElementById('studio-onboarding').hidden"):
                click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
            )
            until(
                lambda: js("document.body.dataset.stage==='room'&&!document.getElementById('send').disabled")
            )
            js(
                """window.wire=[];window.replies=[];const oldSend=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{wire.push(JSON.parse(data))}catch{}return oldSend.call(this,data)};ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='reply')replies.push(v)}catch{}});"""
            )
            click('[data-workspace-destination="activity"]')
            toggle = "#studio-tasks .task-detail-toggle"
            expr = "Array.from(document.querySelectorAll('#studio-tasks .task-detail button')).find(b=>b.textContent==='Check original event')"

            def open_detail():
                until(lambda: js(f"!!document.querySelector('{toggle}')"))
                click(toggle)
                until(lambda: js(f"!!({expr})"), seconds=15)

            open_detail()
            assert f.calls_since_initial() == []
            js("document.querySelector('#studio-tasks .task-detail').scrollIntoView({block:'center'})")
            shot("01-current-original-event-recheck")
            mark("actual-current-offer-no-provider-check")
            js(
                "document.getElementById('text').value='Unsent personal draft';document.getElementById('text').dispatchEvent(new Event('input'))"
            )
            js(f"({expr}).click()")
            until(
                lambda: js(
                    "document.querySelector('#studio-tasks .task-detail')?.textContent.includes('unsent chat draft')"
                )
            )
            assert js(
                "document.getElementById('text').value==='Unsent personal draft'&&wire.filter(w=>w.type==='text').length===0"
            )
            assert f.calls_since_initial() == []
            js(
                "document.getElementById('text').value='';document.getElementById('text').dispatchEvent(new Event('input'))"
            )
            click(toggle)
            open_detail()
            mark("unsent-chat-preserved-no-recheck")
            js(f"window.oldCheck={expr};oldCheck.click()")
            until(lambda: f.store.task(action)["state"] == "verified", seconds=20)
            until(lambda: js("replies.length>0&&replies.at(-1).text.length>0"), seconds=20)
            reply = js("replies.at(-1)")
            assert reply["action_id"] is None and reply["timing"]["model_ms"] == 0
            assert js(f"wire.filter(w=>w.type==='text'&&w.text==='RECHECK {action}').length===1")
            final = f.store.task(action)
            assert final["args"] == original["args"] and final["action_digest"] == original["action_digest"]
            assert final["approved_until"] == original["approved_until"]
            assert final["result"]["external_id"] == remote_id
            f.assert_only_exact_get(remote_id)
            assert not outbound.called and not model.called
            # Standalone Studio consumed its one read synchronously, no global
            # worker or queued write/recheck required.
            with f.store.read_db() as db:
                assert db.execute("SELECT count(*) FROM tasks WHERE kind='google_recheck'").fetchone()[0] == 0
            shot("02-original-event-confirmed")
            mark(
                "one-exact-original-get-verified-no-global-worker",
                methods=[call[0] for call in f.http.calls],
                model_calls=0,
                exact_event_count=1,
            )
            click('[data-workspace-destination="activity"]')
            until(
                lambda: js("document.getElementById('studio-tasks').textContent.includes('Verified')"),
                seconds=15,
            )
            click(toggle)
            until(lambda: js("!!document.querySelector('#studio-tasks .task-detail')"))
            until(
                lambda: js(
                    "document.querySelector('#studio-tasks .task-detail').textContent.includes('Verified')"
                )
            )
            assert not js(f"!!({expr})")
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, mobile=False, deviceScaleFactor=1
            )
            js(
                "document.querySelector('#studio-tasks .task-detail').scrollIntoView({block:'center'});oldCheck.click()"
            )
            assert js(
                "wire.filter(w=>w.type==='text').length===1&&document.documentElement.scrollWidth<=innerWidth"
            )
            f.assert_only_exact_get(remote_id)
            shot("03-verified-no-retry-mobile")
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Session ended'"))
            mark("verified-detail-no-stale-replay-mobile-session-ended")
        mark("closed", complete=True)
    finally:
        f.doCleanups()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    run(a.chrome, a.output)
