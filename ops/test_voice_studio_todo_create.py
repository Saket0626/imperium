"""Actual authenticated Studio To Do write with disposable Graph fixture."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch
from imperium.pilot import studio_todo_create as host, todo_create_admission as fence
from imperium.pilot.microsoft_todo_create_provider import CREATE, NAMESPACE
from imperium.pilot.microsoft_todo_create_plan import command
from test_pilot_microsoft_todo_create_workflow import TodoCreateWorkflow
from test_pilot_microsoft_todo_create import ACCOUNT, ARGS, LIST, TASK
from test_voice_studio_tasks_create import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "ops/test_voice_studio_todo_create.py",
    "prototype/imperium/pilot/studio_todo_create.py",
    "prototype/imperium/pilot/todo_create_admission.py",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/store.py",
    "prototype/imperium/pilot/voice_lab/studio.js",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "prototype/imperium/pilot/voice_lab/index.html",
)


def hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def run(chrome, output, modes=("verified", "uncertain", "recovered")):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "stages": [],
        "modes": list(modes),
        "source_sha256": hashes(),
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    try:
        with browser(chrome, output, profile_prefix="vance-todo-create-chrome-") as (rpc, js, click, shot):
            for mode in modes:
                f = TodoCreateWorkflow()
                f.setUp()
                f.session.close()
                original = host._approval

                def approval(*args):
                    result = original(*args)
                    f.provider.approval = result
                    return result

                original_mark = f.store.mark_issuing

                def checked(task):
                    result = original_mark(task)
                    f.provider.broker_reserved = (
                        result is True and f.store.task(task["id"])["stage"] == "issuing"
                    )
                    return result

                try:
                    with (
                        f.provider.server(),
                        patch.object(host, "_approval", side_effect=approval),
                        patch.object(f.store, "mark_issuing", side_effect=checked),
                        room(f.pilot) as lab,
                    ):
                        if mode == "uncertain":
                            f.provider.post_mode = "close"
                        elif mode == "recovered":
                            f.provider.post_mode = "mismatch"
                        rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            ),
                            seconds=25,
                        )
                        if js("!document.getElementById('studio-onboarding').hidden"):
                            click("#setup-skip")
                        js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));true")
                        until(
                            lambda: js("document.body.dataset.stage==='room'&&!el('send').disabled"),
                            seconds=20,
                        )
                        js(
                            """window.todoWire=[];window.todoReviews=[];window.todoFrames=[];window.todoDetails=[];window.todoRecovery=[];const send0=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{todoWire.push(JSON.parse(data))}catch{}return send0.call(this,data)};ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review')todoReviews.push(v);if(v.type==='reply')todoFrames.push(v);if(v.type==='studio-action-detail')todoDetails.push(v);if(v.type==='studio-tasks-create-reconcile-result')todoRecovery.push(v)}catch{}});true"""
                        )
                        click('[data-workspace-destination="activity"]')
                        until(
                            lambda: js(
                                "!el('studio-todo-create-open').disabled&&!el('studio-todo-create-control').hidden"
                            ),
                            seconds=15,
                        )
                        click("#studio-todo-create-open")
                        until(lambda: js("el('studio-todo-create-list').options.length===2"), seconds=15)
                        assert js("el('studio-todo-create-list').value===''")
                        assert LIST not in js("el('studio-todo-create-list').textContent")
                        assert f.provider.calls == []
                        js(
                            f"""(()=>{{const a=el('studio-todo-create-list'),b=el('studio-todo-create-title'),c=el('studio-todo-create-due');a.value='1';b.value={json.dumps(ARGS["title"])};c.value={json.dumps(ARGS["due_utc"])};for(const v of [a,b,c])v.dispatchEvent(new Event('input',{{bubbles:true}}));return true}})()"""
                        )
                        click("#studio-todo-create-preview")
                        until(lambda: js("!el('studio-todo-create-review').hidden"))
                        assert js("el('studio-todo-create-reviewed-list').textContent") == LIST
                        assert js("el('studio-todo-create-reviewed-title').textContent") == ARGS["title"]
                        assert ARGS["due_utc"] in js("el('studio-todo-create-reviewed-due').textContent")
                        assert f.provider.calls == [] and js("todoWire.filter(v=>v.type==='text').length===0")
                        if mode == "verified":
                            shot("01-explicit-preview")
                        click("#studio-todo-create-prepare")
                        until(lambda: js("el('text').value.length>0"))
                        assert (
                            js("el('text').value") == command(ARGS)
                            or json.loads(js("el('text').value").removeprefix("Create Microsoft To Do task "))
                            == ARGS
                        )
                        assert f.provider.calls == [] and js("todoWire.filter(v=>v.type==='text').length===0")
                        if mode == "verified":
                            mark("explicit-list-preview-and-prepare-no-dispatch")
                        click("#send")
                        until(
                            lambda: js(
                                "todoReviews.length>0&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                            ),
                            seconds=25,
                        )
                        review = js("todoReviews.at(-1).review")
                        action = review["action_id"]
                        assert review["operation"] == CREATE and review["arguments"] == ARGS
                        assert f.store.task(action)["state"] == "proposed" and f.provider.calls == []
                        assert js("todoFrames.at(-1).timing.model_ms===0")
                        if mode == "verified":
                            shot("02-exact-review")
                            mark("explicit-owner-review-before-provider")
                        click(".action-controls button.primary")
                        until(
                            lambda: (
                                f.store.task(action)["state"]
                                == ("verified" if mode == "verified" else "uncertain")
                            ),
                            seconds=45,
                        )
                        saved = f.store.task(action)
                        assert f.provider.methods().count("POST") == 1 and len(f.provider.created) == 1
                        assert (
                            f.provider.created[TASK]["title"] == ARGS["title"]
                            and not f.provider.created[TASK]["isReminderOn"]
                        )
                        if mode == "verified":
                            assert host.central_receipt_matches(saved["result"])
                            until(
                                lambda: js(
                                    "document.body.innerText.includes('Verified creation receipt')&&document.body.innerText.includes('Microsoft To Do accepted creation')"
                                ),
                                seconds=15,
                            )
                            assert TASK not in js("document.body.innerText")
                            shot("03-verified-receipt")
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=390,
                                height=844,
                                deviceScaleFactor=1,
                                mobile=True,
                            )
                            shot("04-mobile")
                            assert js("document.documentElement.scrollWidth<=innerWidth")
                            rpc("Emulation.clearDeviceMetricsOverride")
                            mark(
                                "actual-verified-one-post-and-mobile",
                                fixture_verified_http=len(f.provider.calls),
                            )
                        elif mode == "recovered":
                            mark("accepted-id-uncertain-central-state")
                            assert not saved["result"] or not saved["result"].get("verified")
                            assert f.pilot.todo_create_journal.status(f.provider.approval)["task_id"] == TASK
                            mark("accepted-id-confirmed-in-protected-journal")
                            f.now += 121
                            f.provider.now = f.now
                            click('[data-workspace-destination="activity"]')
                            click("#studio-refresh")
                            shot("05a-recovery-activity")
                            until(
                                lambda: js(
                                    f"Array.from(document.querySelectorAll('#studio-tasks li')).some(e=>e.textContent.includes({json.dumps(action)})&&e.querySelector('.task-state')?.dataset.state==='uncertain'&&e.querySelector('.task-detail-toggle'))"
                                ),
                                seconds=20,
                            )
                            js(
                                f"Array.from(document.querySelectorAll('#studio-tasks li')).find(e=>e.textContent.includes({json.dumps(action)})&&e.querySelector('.task-state')?.dataset.state==='uncertain'&&e.querySelector('.task-detail-toggle')).querySelector('.task-detail-toggle').click();true"
                            )
                            mark("accepted-id-detail-requested")
                            shot("05b-recovery-detail")
                            until(
                                lambda: js("Boolean(todoDetails.at(-1)?.detail?.tasks_create_recovery)"),
                                seconds=20,
                            )
                            until(
                                lambda: js(
                                    "Array.from(document.querySelectorAll('#studio-tasks button')).some(b=>b.textContent==='Check accepted To Do task'&&!b.disabled)"
                                ),
                                seconds=15,
                            )
                            assert TASK not in js("document.body.innerText")
                            assert f.provider.methods().count("POST") == 1
                            shot("05-accepted-id-recovery")
                            js(
                                "Array.from(document.querySelectorAll('#studio-tasks button')).find(b=>b.textContent==='Check accepted To Do task').click();true"
                            )
                            until(lambda: f.store.task(action)["state"] == "verified", seconds=45)
                            until(lambda: js("todoRecovery.some(v=>v.status==='verified')"), seconds=20)
                            assert f.provider.methods().count("POST") == 1 and len(f.provider.created) == 1
                            assert host.central_receipt_matches(f.store.task(action)["result"])
                            assert f.store.task(action)["approved_until"] == saved["approved_until"]
                            mark(
                                "accepted-id-fresh-get-only-after-original-approval-expired",
                                fixture_recovery_http=len(f.provider.calls),
                            )
                        else:
                            assert not saved["result"] or not saved["result"].get("verified")
                            until(lambda: js("!pending&&!el('send').disabled"), seconds=15)
                            js(f"el('text').value={json.dumps(command(ARGS))};true")
                            click("#send")
                            until(lambda: js("todoFrames.at(-1).text.includes('unresolved')"), seconds=20)
                            assert f.provider.methods().count("POST") == 1
                            mark(
                                "uncertain-no-repeat-or-invented-completion",
                                fixture_uncertain_http=len(f.provider.calls),
                            )
                        with f.store.read_db() as db:
                            assert (
                                db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0] == 0
                            )
                            assert (
                                db.execute("SELECT COUNT(*) FROM usage WHERE provider='model'").fetchone()[0]
                                == 0
                            )
                        current = fence.current_fence(f.store, ACCOUNT)
                        assert fence.apply_change(
                            f.store,
                            NAMESPACE,
                            ACCOUNT,
                            current.admission_epoch,
                            2,
                            "revoked",
                            expected_owner_epoch=current.owner_epoch,
                        )
                        assert host.grant_current(f.pilot, ACCOUNT) is None
                        click("#leave")
                        until(lambda: js("closed===true"), seconds=10)
                finally:
                    f.doCleanups()
        report["complete"] = True
    except Exception as exc:
        import traceback
        report["failure"] = type(exc).__name__
        report["failure_location"] = traceback.format_exc(limit=5)
        raise
    finally:
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = (
            len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["after"]["active"] == 0
        )
        report["sources_unchanged"] = hashes() == report["source_sha256"]
        report["complete"] = report["complete"] and report["chrome_closed"] and report["sources_unchanged"]
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["complete"]
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--mode", choices=("verified", "uncertain", "recovered"), action="append")
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output, tuple(a.mode) if a.mode else ("verified", "uncertain", "recovered")), indent=2))
