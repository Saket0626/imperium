"""Actual owned Chromium: bounded recent-work triage, no model/provider.

Production HTML/CSS/Studio controller; authenticated UI frames are disposable
fixtures. No owner data, provider call, approval, navigation, or external work.
"""

import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import threading

from test_voice_studio_ui import Handler, until
from test_voice_studio_workflow import browser


ACTION, DIGEST, TOKEN = "a" * 32, "b" * 64, "c" * 32
UPDATED = "2026-11-29T13:00:00Z"
STATES = [
    ("uncertain", "tasks.task.create"),
    ("verified", "sheets.range.read"),
    ("proposed", "calendar.create"),
    ("failed", "gmail.send"),
    ("verified", "calendar.availability"),
    ("waiting", "gmail.reply"),
    ("running", "calendar.update"),
    ("verified", "drive.search"),
    ("uncertain", "github.issue.get"),
    ("failed", "docs.read"),
    ("proposed", "reminder.create"),
    ("verified", "tasks.tasklist.get"),
    ("waiting", "people.contact.get"),
    ("running", "forms.form.get"),
    ("cancelled", "outlook.messages.list"),
    ("verified", "onenote.pages.list"),
]


def rows():
    return [
        {
            "id": ACTION if i == 0 else f"{i:032x}",
            "operation": op,
            "state": state,
            "stage": "issuing" if i == 0 else state,
            "updated_at": UPDATED,
            "created_at": UPDATED,
            "approval_required": state == "proposed",
            "details_available": i == 0,
        }
        for i, (state, op) in enumerate(STATES)
    ]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "evidence": "Actual Chromium production Studio rendering, synthetic authenticated callback seam",
        "checks": [],
    }

    def mark(check):
        report["checks"].append(check)
        (output / "partial-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with browser(chrome, output, profile_prefix="vance-activity-triage-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ):
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=1100,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                rpc("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/")
                until(
                    lambda: js(
                        "Boolean(window.summary)&&document.fonts.status==='loaded'&&Array.from(document.images).every(i=>i.complete&&i.naturalWidth>0)"
                    ),
                    seconds=20,
                )
                click("#setup-skip")
                until(lambda: js("document.body.dataset.stage==='room'"))
                js(
                    """window.detailRequests=[];window.recoveryFrames=[];window.binding={scope:0,generation:1};VanceStudio.setDetail(v=>{detailRequests.push(v);return true});VanceStudio.setTasksCreateRecovery(v=>{recoveryFrames.push(v);return true},()=>binding);VanceStudio.onMessage({type:'turn',generation:1});"""
                )
                snapshot = {
                    "account_kind": "owner",
                    "scope": 0,
                    "enabled": True,
                    "provisioned": True,
                    "wording_profile": "friend",
                    "time_zone": "America/Chicago",
                    "channel": {"kind": "sms", "bound": False},
                    "connection_directory": {
                        "version": "vance-connections-v1",
                        "visibility": "normal",
                        "entries": [],
                        "groups": [],
                    },
                    "tasks": rows(),
                }

                def publish(value):
                    js(
                        f"window.summary={json.dumps(value)};VanceStudio.onMessage({{type:'studio-state',studio:window.summary}})"
                    )

                def counts():
                    return js(
                        "Array.from(document.querySelectorAll('#studio-activity-triage button strong')).map(e=>e.textContent)"
                    )

                def visible_states():
                    return js(
                        "Array.from(document.querySelectorAll('#studio-tasks>li .task-state')).map(e=>e.dataset.state)"
                    )

                publish(snapshot)
                until(
                    lambda: js(
                        "!document.getElementById('studio-activity-triage').hidden&&document.querySelectorAll('#studio-tasks>li').length===15"
                    )
                )
                assert counts() == ["15", "6", "4"] and len(visible_states()) == 15
                assert js(
                    "document.getElementById('studio-activity-filter-status').textContent.includes('up to 15 in the current scope')"
                )
                js("document.getElementById('studio-activity-triage').scrollIntoView({block:'center'})")
                screenshot("01-desktop-all")
                mark("bounded-all-counts-and-no-claim-completeness")

                click("#studio-activity-filter-attention")
                assert visible_states() == [
                    "uncertain",
                    "proposed",
                    "failed",
                    "uncertain",
                    "failed",
                    "proposed",
                ]
                assert counts() == ["15", "6", "4"] and js(
                    "document.getElementById('studio-activity-filter-attention').getAttribute('aria-pressed')==='true'"
                )
                assert js(
                    "detailRequests.length===0&&recoveryFrames.length===0&&!window.calls.some(x=>x[0]==='review'||x[0]==='text')"
                )
                click("#studio-tasks>li:first-child .task-detail-toggle")
                detail = {
                    "action_id": ACTION,
                    "scope": 0,
                    "digest": DIGEST,
                    "operation": "tasks.task.create",
                    "state": "uncertain",
                    "stage": "issuing",
                    "read_only": True,
                    "arguments": {"tasklist_id": "fixture-list", "title": "Synthetic uncertain task"},
                    "result": None,
                    "tasks_create_recovery": {"token": TOKEN, "generation": 1},
                }
                js(
                    f"VanceStudio.onMessage({{...{json.dumps({'type': 'studio-action-detail', 'scope': 0, 'action_id': ACTION, 'detail': detail})},request:detailRequests.at(-1).request}})"
                )
                until(
                    lambda: js(
                        "document.querySelector('.task-detail')?.textContent.includes('Check accepted task')"
                    )
                )
                # Keyboard activation is real Chromium input, not a synthetic callback.
                rpc("Page.bringToFront")
                js(
                    """window.keyTrace=[];const filterButton=document.getElementById('studio-activity-filter-verified');for(const event of ['keydown','keyup','click'])filterButton.addEventListener(event,e=>keyTrace.push([e.type,e.key??null,e.isTrusted]));filterButton.focus()"""
                )
                assert js("document.activeElement.id==='studio-activity-filter-verified'")
                rpc(
                    "Input.dispatchKeyEvent",
                    type="rawKeyDown",
                    key=" ",
                    code="Space",
                    windowsVirtualKeyCode=32,
                    nativeVirtualKeyCode=32,
                )
                rpc(
                    "Input.dispatchKeyEvent",
                    type="keyUp",
                    key=" ",
                    code="Space",
                    windowsVirtualKeyCode=32,
                    nativeVirtualKeyCode=32,
                )
                assert visible_states() == ["verified"] * 4, js(
                    "({keyTrace,focus:document.activeElement.id,selected:document.getElementById('studio-activity-triage').dataset.filter})"
                )
                assert js(
                    "document.activeElement.id==='studio-activity-filter-verified'&&!document.querySelector('.task-detail')"
                )
                expected = {
                    "type": "studio-tasks-create-reconcile-retire",
                    "action_id": ACTION,
                    "digest": DIGEST,
                    "scope": 0,
                    "generation": 1,
                    "token": TOKEN,
                }
                assert js("recoveryFrames") == [expected]
                js(
                    f"VanceStudio.onMessage({{...{json.dumps({'type': 'studio-action-detail', 'scope': 0, 'action_id': ACTION, 'detail': detail})},request:detailRequests[0].request}})"
                )
                assert not js("Boolean(document.querySelector('.task-detail'))")
                mark("attention-detail-keyboard-filter-exact-retirement-late-refused")

                click("#studio-activity-filter-attention")
                assert len(visible_states()) == 6 and not js(
                    "Boolean(document.querySelector('.task-detail'))"
                )
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=360,
                    height=800,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("document.getElementById('studio-activity-triage').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&Array.from(document.querySelectorAll('#studio-activity-triage button')).every(e=>{const r=e.getBoundingClientRect(),nav=document.querySelector('.workspace-jump-rail').getBoundingClientRect();return r.width>0&&r.height>=44&&r.left>=0&&r.right<=innerWidth&&r.top>=nav.bottom&&r.bottom<=innerHeight})"
                )
                screenshot("02-mobile-attention")
                mark("mobile-fit-and-no-reopen-hidden-detail")

                publish(snapshot | {"tasks": [rows()[1]]})
                assert counts() == ["1", "0", "1"] and visible_states() == []
                assert js(
                    "document.getElementById('studio-activity-filter-status').textContent.includes('No records awaiting review, uncertain or failed in this view')"
                )
                js("document.getElementById('studio-activity-triage').scrollIntoView({block:'center'})")
                screenshot("03-mobile-empty-attention")
                mark("same-scope-refresh-retains-filter-and-truthful-empty-state")

                js(
                    "VanceStudio.onMessage({type:'context-changed',company:{scope:1,active:true,muted:false}})"
                )
                publish(
                    snapshot
                    | {
                        "scope": 1,
                        "connection_directory": {"version": "vance-connections-v1", "visibility": "private"},
                        "tasks": [],
                    }
                )
                assert counts() == ["0", "0", "0"] and js(
                    "document.getElementById('studio-activity-triage').hidden&&!document.getElementById('studio-activity-filter-status').textContent"
                )
                publish(snapshot)  # stale normal scope must not restore sensitive counts
                assert counts() == ["0", "0", "0"] and js(
                    "document.getElementById('studio-activity-triage').hidden"
                )
                js(
                    "VanceStudio.onMessage({type:'context-changed',company:{scope:2,active:false,muted:false}})"
                )
                offline = snapshot | {
                    "scope": 2,
                    "offline": True,
                    "connection_directory": {"version": "vance-connections-v1", "visibility": "offline"},
                    "tasks": [rows()[10] | {"state": "verified", "approval_required": False}],
                }
                publish(offline)
                assert (
                    counts() == ["1", "0", "1"]
                    and visible_states() == ["verified"]
                    and js(
                        "document.getElementById('studio-activity-filter-all').getAttribute('aria-pressed')==='true'"
                    )
                )
                js("VanceStudio.onMessage({type:'priority-stop',company:{scope:3,muted:true}})")
                assert (
                    counts() == ["0", "0", "0"]
                    and visible_states() == []
                    and js("document.getElementById('studio-activity-triage').hidden")
                )
                js("VanceStudio.onMessage({type:'connection-ended'})")
                assert counts() == ["0", "0", "0"] and js(
                    "document.getElementById('studio-activity-triage').hidden"
                )
                assert js("!window.calls.some(x=>x[0]==='review'||x[0]==='text')")
                mark("private-stale-offline-mute-end-and-zero-action-callbacks")
        finally:
            server.shutdown()
            thread.join(timeout=5)
    report["complete"] = True
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    config = parser.parse_args()
    print(json.dumps(run(config.chrome, config.output), indent=2))
