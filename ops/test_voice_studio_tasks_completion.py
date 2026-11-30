"""Actual Chromium Activity-only Google Tasks completion and read-only recovery."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from threading import Event

from test_pilot_studio_tasks_completion import CompletionWorkflow, OWNER, TASK
from test_voice_studio_tasks_create import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    root = Path(__file__).resolve().parents[1]
    paths = [
        "ops/test_voice_studio_tasks_completion.py",
        "prototype/tests/test_pilot_studio_tasks_completion.py",
        "prototype/imperium/pilot/studio_tasks_completion.py",
        "prototype/imperium/pilot/google_tasks_reschedule_journal.py",
        "prototype/imperium/pilot/google_tasks_reschedule_provider.py",
        "prototype/imperium/pilot/google_tasks_completion_provider.py",
        "prototype/imperium/pilot/google_tasks_completion_connection.py",
        "prototype/imperium/pilot/google_tasks_completion_setup.py",
        "prototype/imperium/pilot/tasks_completion_admission.py",
        "prototype/imperium/pilot/tasks_completion_receipt_erase.py",
        "prototype/imperium/pilot/google_sheets_oauth.py",
        "prototype/imperium/pilot/store.py",
        "prototype/imperium/pilot/studio_state.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/studio.js",
        "prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/voice_lab/tasks-completion-panel.js",
    ]

    def hashes():
        return {name: sha256((root / name).read_bytes()).hexdigest() for name in paths}

    frozen = hashes()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "source_sha256": frozen,
        "stages": [],
        "evidence": "actual owner Studio + protected independent completion admission + disposable Google create/completion HTTP, not live",
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with browser(chrome, output, profile_prefix="vance-tasks-completion-chrome-") as (
        rpc,
        js,
        click,
        shot,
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
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.completionFrames=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type.startsWith('studio-tasks-completion'))completionFrames.push(v)}catch{}})"
            )
            click('[data-workspace-destination="activity"]')
            until(lambda: js("document.querySelectorAll('#studio-tasks li').length>0"), seconds=25)

        def leave():
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
            assert js("document.getElementById('studio-tasks-completion').hidden")

        def detail(action):
            until(
                lambda: js(
                    f"[...document.querySelectorAll('#studio-tasks li')].some(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(action)}))"
                ),
                seconds=20,
            )
            assert js(
                f"(()=>{{const item=[...document.querySelectorAll('#studio-tasks li')].find(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(action)}));const b=item?.querySelector('.task-detail-toggle');if(!b)return false;if(b.getAttribute('aria-expanded')!=='true')b.click();return true;}})()"
            )

        def control(text, root_selector="#studio-tasks"):
            expr = f"[...document.querySelectorAll({json.dumps(root_selector + ' button')})].find(b=>b.textContent==={json.dumps(text)}&&!b.disabled)"
            until(lambda: js(f"Boolean({expr})"), seconds=20)
            js(f"({expr}).click()")

        def preview(source):
            detail(source)
            control("Mark task completed")
            until(lambda: js("!document.getElementById('studio-tasks-completion').hidden"))
            control("Read exact task for review", "#studio-tasks-completion")
            until(
                lambda: js(
                    "[...document.querySelectorAll('#studio-tasks-completion button')].some(b=>b.textContent==='Approve mark completed'&&!b.disabled)"
                ),
                seconds=20,
            )
            assert js(
                "document.getElementById('studio-tasks-completion').textContent.includes('Literal <note> ñ')&&!document.getElementById('studio-tasks-completion').querySelector('note')"
            )
            assert js(
                f"!document.getElementById('studio-tasks-completion').textContent.includes({json.dumps(TASK)})&&document.getElementById('studio-tasks-completion').textContent.includes('Current version')"
            )

        def outcome(expected):
            until(
                lambda: js(
                    f"completionFrames.some(v=>v.type==='studio-tasks-completion-result'&&v.status==={json.dumps(expected)})"
                ),
                seconds=25,
            )
            return js(
                f"completionFrames.filter(v=>v.type==='studio-tasks-completion-result'&&v.status==={json.dumps(expected)}).at(-1)"
            )

        for mode in ("verified", "uncertain", "stop"):
            f = CompletionWorkflow()
            f.setUp()
            f.session.close()
            try:
                original = deepcopy(f.current)
                with f.http.server():
                    with room(f.f.pilot) as lab:
                        enter(lab)
                        preview(f.source)
                        assert f.methods() == ["GET"] * 5 and f.http.effects == 0
                        with f.f.store.read_db() as db:
                            assert (
                                db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0]
                                == 1
                            )
                        if mode == "verified":
                            shot("01-desktop-exact-completion-review")
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=390,
                                height=844,
                                deviceScaleFactor=1,
                                mobile=False,
                            )
                            js(
                                "document.getElementById('studio-tasks-completion').scrollIntoView({block:'center'})"
                            )
                            assert js("document.documentElement.scrollWidth<=innerWidth+2")
                            shot("02-mobile-completion-review")
                            control("Cancel review", "#studio-tasks-completion")
                            until(lambda: js("document.getElementById('studio-tasks-completion').hidden"))
                            assert f.http.effects == 0 and f.methods() == ["GET"] * 5
                            f.http.calls.clear()
                            preview(f.source)
                            assert f.methods() == ["GET"] * 5
                            rpc("Emulation.clearDeviceMetricsOverride")
                        elif mode == "uncertain":
                            f.http.mode = "close"
                        f.http.calls.clear()
                        if mode == "stop":
                            reached, release = Event(), Event()

                            def held_patch():
                                reached.set()
                                assert release.wait(15)

                            f.http.patch_hook = held_patch
                            old_generation = js("generation")
                            try:
                                control("Approve mark completed", "#studio-tasks-completion")
                                until(reached.is_set, seconds=10)
                                assert js("!document.getElementById('stop').disabled")
                                click("#stop")
                                until(
                                    lambda: js(
                                        f"generation>{old_generation}&&document.getElementById('studio-tasks-completion').hidden"
                                    ),
                                    seconds=8,
                                )
                            finally:
                                release.set()
                            correction = f.http.approval.operation_id
                            until(lambda: f.f.store.task(correction)["state"] == "verified", seconds=20)
                        else:
                            control("Approve mark completed", "#studio-tasks-completion")
                            frame = outcome(mode)
                            correction = frame["completion_id"]
                            assert f.f.store.task(correction)["state"] == mode
                        assert f.methods() == (
                            ["GET"] * 3 + ["PATCH"] + (["GET"] * 5 if mode != "uncertain" else [])
                        )
                        assert f.http.effects == 1
                        assert f.current == original | {
                            "status": "completed",
                            "completed": "2026-11-28T00:00:01Z",
                            "etag": "completed-etag",
                            "updated": "2026-11-28T00:00:01Z",
                        }
                        if mode == "verified":
                            mark(
                                "exact-selected-source-preview-cancel-fresh-approval-one-conditional-patch-independent-readback",
                                verified_fixture_patches=1,
                            )
                        elif mode == "uncertain":
                            mark("unknown-response-one-patch-no-second-write", uncertain_fixture_patches=1)
                        else:
                            mark(
                                "stop-speech-retired-presentation-preserved-approved-exact-write",
                                stop_fixture_patches=1,
                            )
                        leave()
                    if mode == "uncertain":
                        with room(f.f.pilot) as lab:
                            enter(lab)
                            detail(correction)
                            control("Check uncertain completion")
                            until(lambda: js("!document.getElementById('studio-tasks-completion').hidden"))
                            shot("03-read-only-recovery-review")
                            f.http.calls.clear()
                            control("Check original completion", "#studio-tasks-completion")
                            frame = outcome("observed")
                            assert (
                                frame["completion_id"] == correction
                                and f.methods() == ["GET"] * 5
                                and f.http.effects == 1
                            )
                            assert f.f.store.task(correction)["result"]["provider_accepted"] is False
                            mark("rejoin-explicit-get-only-observed-not-causation", reconcile_gets=5)
                            leave()
                assert f.f.store.approve(OWNER, correction) is False and f.f.pilot.run_once() is False
            finally:
                f.doCleanups()
    markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
    assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
    assert hashes() == frozen
    mark("closed", complete=True, source_unchanged=True, owned_browser_closed=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
