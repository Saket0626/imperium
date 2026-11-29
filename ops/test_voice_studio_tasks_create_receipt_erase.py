"""Actual authenticated Studio historical receipt after explicit local erasure."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from imperium.pilot import local_review, tasks_create_receipt_erase
from test_pilot_tasks_create_workflow import TasksCreateWorkflow
from test_pilot_google_tasks_create import ACCOUNT, TASK
from test_voice_studio_tasks_create import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    f = TasksCreateWorkflow()
    f.setUp()
    try:
        action = f.propose()
        f.approve(action)
        with f.provider.server():
            assert local_review.run_approved(f.pilot, ACCOUNT, action)
        original = f.store.task(action)
        assert original["state"] == "verified" and f.provider.methods().count("POST") == 1
        f.session.close()
        with patch(
            "requests.sessions.Session.send",
            side_effect=AssertionError("No provider call allowed after erase"),
        ) as no_provider:
            assert (
                tasks_create_receipt_erase.erase_receipt(
                    f.store, f.pilot.tasks_create_journal, ACCOUNT, action, confirm=lambda *_: True
                )
                == "erased"
            )
            assert f.store.task(action) == original
            with (
                browser(chrome, output, profile_prefix="vance-tasks-erase-chrome-") as (rpc, js, click, shot),
                room(f.pilot) as lab,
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
                until(
                    lambda: js(
                        "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                    )
                )
                click('[data-workspace-destination="activity"]')
                until(lambda: js("!!document.querySelector('#studio-tasks .task-detail-toggle')"))
                click("#studio-tasks .task-detail-toggle")
                until(
                    lambda: js(
                        "document.querySelector('#studio-tasks .task-detail')?.textContent.includes('Protected receipt content was removed locally')"
                    )
                )
                assert js(
                    f"!document.querySelector('#studio-tasks .task-detail').textContent.includes({json.dumps(TASK)})"
                )
                assert js(
                    "document.querySelector('#studio-tasks .task-detail').textContent.includes('historical action status')&&!Array.from(document.querySelectorAll('#studio-tasks button')).some(b=>b.textContent==='Check accepted task')"
                )
                js("document.querySelector('#studio-tasks .task-detail').scrollIntoView({block:'center'})")
                shot("01-historical-receipt-erased")
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Session ended'"
                    )
                )
            assert not no_provider.called and f.store.task(action) == original
        report = {
            "complete": True,
            "spend": 0,
            "evidence": "actual authenticated Chrome with explicitly erased disposable protected receipt",
            "historical_action_unchanged": True,
            "provider_reference_absent": True,
            "no_provider_calls_after_erase": True,
            "browser_closed": True,
        }
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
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
