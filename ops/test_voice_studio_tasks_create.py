"""Authenticated actual Chrome Google Tasks create; synthetic loopback only."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from websockets.sync.server import serve

from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot import studio_tasks_create as host
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_tasks_create_workflow import TasksCreateWorkflow
from test_pilot_google_tasks_create import ACCOUNT, ARGS, LIST, TASK
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


@contextmanager
def room(pilot):
    lab = BrowserVoiceLab(pilot, ACCOUNT, port=0, lifetime=180, local_reviews=True)
    with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield lab
        finally:
            lab.idle.wait(5)
            if lab.local_review_worker:
                lab.local_review_worker.join(5)
            server.shutdown()
            thread.join(3)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual Chrome, actual disposable HTTP, production local reviewed create broker",
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = TasksCreateWorkflow()
    f.setUp()
    f.session.close()
    base = host._approval

    def observe(*args):
        result = base(*args)
        f.provider.approval = result
        return result

    def count():
        with f.store.read_db() as db:
            return {
                kind: db.execute("SELECT count(*) FROM tasks WHERE kind=?", (kind,)).fetchone()[0]
                for kind in ("action", "sms")
            }

    try:
        with (
            f.provider.server(),
            patch.object(host, "_approval", side_effect=observe),
            browser(chrome, output, profile_prefix="vance-tasks-create-chrome-") as (rpc, js, click, shot),
        ):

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
                    lambda: js(
                        "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                    ),
                    seconds=20,
                )
                js(
                    """window.wire=[];window.reviews=[];window.timings=[];const send0=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{wire.push(JSON.parse(data))}catch{}return send0.call(this,data)};ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review')reviews.push(v);if(v.type==='reply')timings.push(v.timing)}catch{}});"""
                )
                click('[data-workspace-destination="activity"]')

            def open_entry():
                until(
                    lambda: js(
                        "!document.getElementById('studio-tasks-create-control').hidden&&!document.getElementById('studio-tasks-create-open').disabled"
                    ),
                    seconds=12,
                )
                click("#studio-tasks-create-open")
                until(lambda: js("!!document.querySelector('#studio-tasks-create-entry-panel select')"))

            def fill():
                js(
                    f"""(()=>{{const root=document.getElementById('studio-tasks-create-entry-panel'),s=root.querySelector('select'),t=root.querySelector('textarea'),d=root.querySelector('input[type=date]');s.value={json.dumps(LIST)};t.value={json.dumps(ARGS["title"])};d.value={json.dumps(ARGS["due_date"])};for(const e of [s,t,d])e.dispatchEvent(new Event('input',{{bubbles:true}}));}})()"""
                )
                js(
                    "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).find(b=>b.textContent==='Preview exact task').click()"
                )
                until(
                    lambda: js(
                        "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).some(b=>b.textContent==='Request exact review')"
                    )
                )

            with room(f.pilot) as lab:
                enter(lab)
                open_entry()
                assert not f.provider.calls and count() == {"action": 0, "sms": 0}
                assert js("document.querySelector('#studio-tasks-create-entry-panel select').value==='' ")
                shot("01-explicit-list-selection")
                fill()
                assert js("document.querySelector('.tasks-create-entry-fields').hidden")
                js(
                    "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).find(b=>b.textContent==='Edit').click()"
                )
                assert js(
                    f"!document.querySelector('.tasks-create-entry-fields').hidden && document.querySelector('#studio-tasks-create-entry-panel textarea').value==={json.dumps(ARGS['title'])}"
                )
                fill()
                js(
                    "document.getElementById('studio-tasks-create-entry-panel').scrollIntoView({block:'center'})"
                )
                shot("02-exact-task-preview")
                assert not f.provider.calls and count()["action"] == 0
                mark("read-only-list-and-preview")
                js(
                    "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).find(b=>b.textContent==='Request exact review').click()"
                )
                until(
                    lambda: js(
                        "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                    ),
                    seconds=20,
                )
                frame = js("reviews.at(-1).review")
                action = frame["action_id"]
                assert frame["operation"] == "tasks.task.create" and frame["arguments"] == ARGS
                assert f.store.task(action)["state"] == "proposed" and not f.provider.calls
                assert js("wire.filter(w=>w.type==='text').length===1")
                assert js(
                    "timings.at(-1).planning_path==='exact-owner-google-task-form'&&timings.at(-1).model_ms===0"
                )
                shot("03-standard-review")
                mark("real-owner-turn-exact-review")
                click(".action-controls button.primary")
                until(lambda: f.store.task(action)["state"] == "verified", seconds=20)
                until(
                    lambda: js(
                        "document.querySelector('.action-result')?.textContent.includes('Verified')||document.querySelector('.action-result')?.textContent.includes('verified')"
                    ),
                    seconds=20,
                )
                assert f.provider.methods() == ["GET", "GET", "POST", "GET", "GET", "GET"]
                assert f.provider.created[TASK]["title"] == ARGS["title"] and host.central_receipt_matches(
                    f.store.task(action)["result"]
                )
                assert count() == {"action": 1, "sms": 0}
                js("document.querySelector('.action-result').scrollIntoView({block:'center'})")
                shot("04-verified-task-receipt")
                mark(
                    "one-external-effect-exact-readback",
                    methods=f.provider.methods(),
                    task_count=len(f.provider.created),
                    model_calls=0,
                )
                click('[data-workspace-destination="activity"]')
                until(
                    lambda: js("document.querySelector('#studio-tasks .task-detail-toggle')!==null"),
                    seconds=12,
                )
                click("#studio-tasks .task-detail-toggle")
                until(
                    lambda: js(
                        f"document.querySelector('#studio-tasks .task-detail')?.textContent.includes({json.dumps(TASK)})"
                    ),
                    seconds=12,
                )
                assert f.provider.methods().count("POST") == 1 and len(f.provider.calls) == 6
                js("document.querySelector('#studio-tasks .task-detail').scrollIntoView({block:'center'})")
                shot("05-protected-activity-reference")
                mark("protected-activity-id-no-network")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    mobile=False,
                    deviceScaleFactor=1,
                )
                until(lambda: js("!document.getElementById('studio-tasks-create-open').disabled"), seconds=12)
                open_entry()
                fill()
                js(
                    "document.getElementById('studio-tasks-create-entry-panel').scrollIntoView({block:'center'})"
                )
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth && !document.getElementById('studio-tasks-create-entry-panel').hidden"
                )
                assert js(
                    "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).find(b=>b.textContent==='Request exact review').getBoundingClientRect().bottom<=innerHeight"
                )
                shot("06-mobile-preview")
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Session ended'"
                    ),
                    seconds=20,
                )
                assert count() == {"action": 1, "sms": 0} and f.provider.methods().count("POST") == 1
                mark("mobile-and-unsubmitted-retirement")
            offline = build_owner_pilot(
                {"state_directory": str(f.path)}, f.store, None, ACCOUNT, allow_local_only=True, offline=True
            )
            with room(offline) as lab:
                enter(lab)
                assert js("document.getElementById('studio-tasks-create-control').hidden")
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Session ended'"
                    ),
                    seconds=20,
                )
                mark("offline-absent-and-no-replay")
        mark("closed", complete=True)
    finally:
        f.doCleanups()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    run(args.chrome, args.output)
