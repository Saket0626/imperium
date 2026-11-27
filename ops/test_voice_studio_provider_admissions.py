"""Real Studio/browser review across simultaneous, isolated fixture read grants."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from test_voice_studio_reminders import room
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until
from imperium.pilot import canvas_provider as canvas, google_workspace_provider as workspace
import test_pilot_workspace_workflow as workflow
from test_pilot_canvas_provider import COURSE_PATH, course, response
from test_pilot_google_workspace_provider import DRIVE_PATH, identity, provider, row
from test_pilot_reasoning import Response


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    fixture = workflow.WorkspacePilotTests()
    fixture.setUp()
    try:
        fixture.now = time.time()
        fixture.publish(expires_at=fixture.now + 3600)
        manager = fixture.connect_canvas()
        fixture.pilot.sync_external_read_connections(fixture.account)
        fixture.pilot.sms_adapter = None
        assert (
            manager.status(fixture.account)["connected"]
            and fixture.manager.status(fixture.account)["connected"]
        )
        pre_admission = fixture.store.canvas_owner_epoch(fixture.account)

        def model_transport(endpoint, payload, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return fixture.reasoning.post(endpoint, json=payload, headers=headers, timeout=timeout)

        def query(operation, arguments, prompt, expected, js, click):
            before = (len(canvas_http.requests), len(workspace_http.calls))
            fixture.reasoning.response = Response(
                {"reply": "", "action": {"name": operation, "arguments": arguments}}
            )
            until(lambda: js("!document.getElementById('send').disabled"))
            js(f"document.getElementById('text').value={json.dumps(prompt)}")
            click("#send")
            until(
                lambda: js(
                    "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                )
            )
            assert (len(canvas_http.requests), len(workspace_http.calls)) == before
            click(".action-controls button.primary")
            until(
                lambda: js(
                    f"document.querySelector('.action-result h4')?.textContent==='Verified receipt' && document.querySelector('.action-result').textContent.includes({json.dumps(expected)})"
                ),
                seconds=20,
            )

        def connect_room(lab, rpc, js, click):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                )
            )
            click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
            )

        with (
            patch("imperium.pilot.reasoning._stream_local", side_effect=model_transport),
            fixture.canvas_server(
                [
                    response(COURSE_PATH, [course(name="Independent Physics")]),
                    response(COURSE_PATH, [course(name="Fresh Physics")]),
                ]
            ) as canvas_http,
            fixture.server(
                [
                    identity(),
                    provider(DRIVE_PATH + "/file-1", row(name="Independent Workspace File")),
                    identity(),
                ]
            ) as workspace_http,
        ):
            with room(fixture.pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        "document.getElementById('studio-canvas')?.textContent==='Saved authorization'&&document.getElementById('studio-drive')?.textContent==='Saved authorization'"
                    )
                )
                screenshot("simultaneous-saved-authorizations")
                assert not canvas_http.requests and not workspace_http.calls
                query(canvas.COURSES, {}, "List my Canvas courses", "Independent Physics", js, click)
                assert len(canvas_http.requests) == 1 and not workspace_http.calls
                query(
                    workspace.DRIVE_METADATA,
                    {"file_id": "file-1"},
                    "Check Drive metadata for file ID file-1",
                    "Independent Workspace File",
                    js,
                    click,
                )
                assert len(workspace_http.calls) == 3 and len(canvas_http.requests) == 1
                screenshot("second-independent-receipt")
                fixture.revoke()
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=20,
                )
                assert not js(
                    "document.getElementById('studio-action-region').textContent.includes('Independent Workspace File')"
                )
            assert manager.status(fixture.account)["connected"]
            assert not fixture.manager.status(fixture.account)["connected"]
            assert fixture.store.canvas_owner_epoch(fixture.account) == pre_admission
            with room(fixture.pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        "document.getElementById('studio-canvas')?.textContent==='Saved authorization'&&document.getElementById('studio-drive')?.textContent==='Not connected'"
                    )
                )
                assert len(workspace_http.calls) == 3 and len(canvas_http.requests) == 1
                query(canvas.COURSES, {}, "List my Canvas courses again", "Fresh Physics", js, click)
                screenshot("fresh-canvas-after-workspace-revoke")
                click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
            assert len(canvas_http.requests) == 2 and len(workspace_http.calls) == 3
            with fixture.store.read_db() as db:
                tasks = [
                    dict(r) for r in db.execute("SELECT state,args,result FROM tasks WHERE kind='action'")
                ]
                assert len(tasks) == 3, tasks
                assert db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0] == 0
            assert sum(t["result"] is None for t in tasks) == 1
            assert all("Independent Workspace File" not in (t["result"] or "") for t in tasks)
            assert fixture.google_http.calls == [] and fixture.sent == []
        report = {
            "simultaneous_grants": True,
            "fresh_peer_read_after_revoke_rejoin": True,
            "revoked_content_purged": True,
            "canvas_fixture_gets": 2,
            "workspace_fixture_gets": 3,
            "carrier_or_live_provider_calls": 0,
            "spend": 0,
        }
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)
