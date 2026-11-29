"""Actual browser read-only confirmation of an accepted-but-uncertain task."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from imperium.pilot import studio_tasks_create as host
from test_pilot_tasks_create_workflow import TasksCreateWorkflow
from test_pilot_google_tasks_create import ARGS, TASK
from test_voice_studio_tasks_create import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual authenticated Chrome and disposable Google Tasks service; explicit GET-only known-ID reconciliation",
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    def setup():
        f = TasksCreateWorkflow()
        f.setUp()
        f.session.close()
        return f

    with browser(chrome, output, profile_prefix="vance-tasks-recovery-chrome-") as (rpc, js, click, shot):

        def enter(lab):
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
                lambda: js("document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"),
                seconds=20,
            )
            js("""window.detailFrames=[];window.recoveryFrames=[];window.reviewFrames=[];window.wire=[];
            ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='studio-action-detail')detailFrames.push(v);if(v.type==='studio-tasks-create-reconcile-result')recoveryFrames.push(v);if(v.type==='local-review')reviewFrames.push(v)}catch{}});
            const send0=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{wire.push(JSON.parse(data))}catch{}return send0.call(this,data)};""")

        def create(f):
            command = host.PREFIX + json.dumps(ARGS, ensure_ascii=False, separators=(",", ":"))
            js(f"document.getElementById('text').value={json.dumps(command)}")
            click("#send")
            until(
                lambda: js(
                    "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                ),
                seconds=15,
            )
            action = js("reviewFrames.at(-1).review.action_id")
            assert f.store.task(action)["state"] == "proposed" and not f.provider.calls
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"] == "uncertain")
            assert f.provider.methods() == ["GET", "GET", "POST"]
            return action

        def leave():
            click("#leave")
            until(
                lambda: js("document.getElementById('studio-header-state')?.textContent==='Session ended'"),
                seconds=15,
            )

        def detail(action):
            click('[data-workspace-destination="activity"]')
            until(
                lambda: js(
                    f"Array.from(document.querySelectorAll('#studio-tasks li')).some(e=>e.textContent.includes({json.dumps(action)})&&e.querySelector('.task-detail-toggle'))"
                ),
                seconds=15,
            )
            js(
                f"Array.from(document.querySelectorAll('#studio-tasks li')).find(e=>e.textContent.includes({json.dumps(action)})&&e.querySelector('.task-detail-toggle')).querySelector('.task-detail-toggle').click()"
            )
            until(lambda: js("detailFrames.length>0 && detailFrames.at(-1).detail!==null"), seconds=15)

        def observe(f, *args):
            record = original_approval(*args)
            f.provider.approval = record
            return record

        original_approval = host._approval
        f = setup()
        try:
            f.provider.post_mode = "mismatch"
            with (
                f.provider.server(),
                patch.object(host, "_approval", side_effect=lambda *args: observe(f, *args)),
            ):
                with room(f.pilot) as lab:
                    enter(lab)
                    action = create(f)
                    assert f.provider.journal.status(f.provider.approval)["state"] == "accepted"
                    leave()
                # Separate authenticated session; original review expired for writes.
                f.now += 121
                with room(f.pilot) as lab:
                    enter(lab)
                    detail(action)
                    until(
                        lambda: js(
                            "!!Array.from(document.querySelectorAll('#studio-tasks button')).find(b=>b.textContent==='Check accepted task'&&!b.disabled)"
                        )
                    )
                    assert len(f.provider.calls) == 3 and js(
                        "detailFrames.at(-1).detail.tasks_create_recovery!==undefined"
                    )
                    assert js(
                        f"!document.querySelector('#studio-tasks .task-detail').textContent.includes({json.dumps(TASK)})"
                    )
                    js(
                        "document.querySelector('#studio-tasks .task-detail').scrollIntoView({block:'center'})"
                    )
                    shot("01-accepted-uncertainty-readonly-offer")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        mobile=False,
                        deviceScaleFactor=1,
                    )
                    js(
                        "Array.from(document.querySelectorAll('#studio-tasks button')).find(b=>b.textContent==='Check accepted task').scrollIntoView({block:'center'})"
                    )
                    assert js(
                        "document.documentElement.scrollWidth<=innerWidth && Array.from(document.querySelectorAll('#studio-tasks button')).find(b=>b.textContent==='Check accepted task').getBoundingClientRect().bottom<=innerHeight"
                    )
                    shot("01b-mobile-recovery-offer")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=1440,
                        height=1100,
                        mobile=False,
                        deviceScaleFactor=1,
                    )
                    mark("known-accepted-id-after-rejoin-no-network")
                    # Close alone (before requesting another detail) must retire
                    # the host token, not merely remove the browser button.
                    js("window.oldRecovery=detailFrames.at(-1).detail")
                    click("#studio-tasks .task-detail-toggle")
                    until(
                        lambda: js(
                            "wire.some(w=>w.type==='studio-tasks-create-reconcile-retire'&&w.token===oldRecovery.tasks_create_recovery.token)"
                        )
                    )
                    js(
                        """(()=>{const d=oldRecovery,r=d.tasks_create_recovery;ws.send(JSON.stringify({type:'studio-tasks-create-reconcile',action_id:d.action_id,digest:d.digest,scope:d.scope,generation:r.generation,token:r.token}));})()"""
                    )
                    until(lambda: js("recoveryFrames.at(-1)?.status==='unavailable'"))
                    assert len(f.provider.calls) == 3 and f.store.task(action)["state"] == "uncertain"
                    mark("retired-token-refused-no-requests")
                    # Host retired prior offer; explicitly reopen and perform the current one-use review.
                    click("#studio-tasks .task-detail-toggle")
                    until(
                        lambda: js(
                            "detailFrames.at(-1).detail.tasks_create_recovery.token!==oldRecovery.tasks_create_recovery.token"
                        )
                    )
                    until(
                        lambda: js(
                            "!!Array.from(document.querySelectorAll('#studio-tasks button')).find(b=>b.textContent==='Check accepted task'&&!b.disabled)"
                        )
                    )
                    js(
                        "Array.from(document.querySelectorAll('#studio-tasks button')).find(b=>b.textContent==='Check accepted task').click()"
                    )
                    until(lambda: f.store.task(action)["state"] == "verified", seconds=20)
                    until(lambda: js("recoveryFrames.some(v=>v.status==='verified')"), seconds=15)
                    assert f.provider.methods() == ["GET", "GET", "POST", "GET", "GET", "GET", "GET", "GET"]
                    assert len(f.provider.created) == 1 and f.provider.created[TASK]["title"] == ARGS["title"]
                    assert host.central_receipt_matches(f.store.task(action)["result"])
                    # Verify exact stored Activity in the browser, no new provider call.
                    until(
                        lambda: js(
                            "document.querySelector('#studio-tasks')?.textContent.includes('Verified')"
                        )
                    )
                    if not js("!!document.querySelector('#studio-tasks .task-detail')"):
                        detail(action)
                    elif not js(
                        f"document.querySelector('#studio-tasks .task-detail').textContent.includes({json.dumps(TASK)})"
                    ):
                        click("#studio-tasks .task-detail-toggle")
                        click("#studio-tasks .task-detail-toggle")
                    until(
                        lambda: js(
                            f"document.querySelector('#studio-tasks .task-detail')?.textContent.includes({json.dumps(TASK)})"
                        ),
                        seconds=15,
                    )
                    js(
                        "document.querySelector('#studio-tasks .task-detail').scrollIntoView({block:'center'})"
                    )
                    shot("02-verified-reconciled-activity")
                    assert len(f.provider.calls) == 8
                    with f.store.read_db() as db:
                        assert db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0] == 0
                        assert (
                            db.execute(
                                "SELECT count(*) FROM activity WHERE event='tasks-create-reconciled' AND task_id=?",
                                (action,),
                            ).fetchone()[0]
                            == 1
                        )
                    mark("one-post-and-five-get-only-recovery", methods=f.provider.methods(), task_count=1)
                    leave()
        finally:
            f.doCleanups()
        f = setup()
        try:
            f.provider.post_mode = "malformed"
            with (
                f.provider.server(),
                patch.object(host, "_approval", side_effect=lambda *args: observe(f, *args)),
            ):
                with room(f.pilot) as lab:
                    enter(lab)
                    action = create(f)
                    detail(action)
                    assert js("detailFrames.at(-1).detail.tasks_create_recovery===undefined")
                    assert not js(
                        "Array.from(document.querySelectorAll('#studio-tasks button')).some(b=>b.textContent==='Check accepted task')"
                    )
                    assert f.store.task(action)["state"] == "uncertain" and len(f.provider.calls) == 3
                    shot("03-unknown-outcome-no-recovery-offer")
                    mark("unknown-identity-no-recheck-no-reissue")
                    leave()
        finally:
            f.doCleanups()
    mark("closed", complete=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)
