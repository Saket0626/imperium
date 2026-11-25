"""Actual Chromium + shared Studio review + disposable Canvas HTTP, no live provider."""

import argparse
import json
from pathlib import Path
import threading
import time
from unittest.mock import patch

from websockets.sync.server import serve

from test_voice_studio_workflow import browser
from test_voice_studio_ui import until
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot import canvas_provider as canvas
import test_pilot_canvas_workflow as workflow
from test_pilot_canvas_provider import COURSE_PATH, ASSIGNMENT_PATH, course, assignment, response
from test_pilot_reasoning import Response


def run(chrome, output):
    fixture = workflow.CanvasPilotTests()
    fixture.setUp()
    output.mkdir(parents=True, exist_ok=True)
    try:
        fixture.now = time.time()
        fixture.pilot.sms_adapter = None
        fixture.reasoning.response = Response(
            {
                "reply": "Not completed.",
                "action": {"name": canvas.ASSIGNMENTS, "arguments": {"course_id": "42"}},
            }
        )
        lab = BrowserVoiceLab(fixture.pilot, "owner", port=0, lifetime=120, local_reviews=True)

        def model_transport(endpoint, request, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return fixture.reasoning.post(endpoint, json=request, headers=headers, timeout=timeout)

        with (
            patch("imperium.pilot.reasoning._stream_local", side_effect=model_transport),
            fixture.server(
                [
                    response(COURSE_PATH, [course(42, "Physics")]),
                    response(
                        ASSIGNMENT_PATH, [assignment(52, name="Lab report", due_at="2026-11-30T15:00:00Z")]
                    ),
                ]
            ) as provider,
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with browser(chrome, output) as (rpc, js, click, screenshot):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        )
                    )
                    click("#setup-skip")
                    until(
                        lambda: js(
                            "document.getElementById('studio-canvas')?.innerText==='Saved authorization'"
                        )
                    )
                    assert js(
                        "document.getElementById('studio-google').innerText==='Verification unavailable'"
                    )
                    js(
                        "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
                    )
                    until(lambda: js("!document.getElementById('send').disabled"))
                    js("document.getElementById('text').value='List Canvas assignments for course 42'")
                    click("#send")
                    until(lambda: js("Boolean(document.querySelector('.action-controls button.primary'))"))
                    assert js("document.getElementById('studio-action-region').innerText.includes('42')")
                    assert js(
                        "document.getElementById('studio-action-region').innerText.includes('List Canvas assignments')"
                    )
                    assert provider.requests == []
                    screenshot("canvas-exact-review")
                    click(".action-controls button.primary")
                    until(
                        lambda: js(
                            "document.querySelector('.action-result h4')?.textContent==='Verified receipt'"
                        ),
                        seconds=15,
                    )
                    assert js(
                        "document.getElementById('studio-action-region').innerText.includes('Lab report')"
                    )
                    assert len(provider.requests) == 2
                    screenshot("canvas-verified-receipt")
                    with fixture.store.read_db() as db:
                        row = db.execute("SELECT id,state,result FROM tasks WHERE kind='action'").fetchone()
                        assert row["state"] == "verified"
                        action = row["id"]
                        observed = json.loads(row["result"])
                        assert (
                            observed["provider"] == "canvas" and observed["operation"] == canvas.ASSIGNMENTS
                        )
                        assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0] == 0
                    until(lambda: js("Boolean(document.querySelector('.task-detail-toggle'))"))
                    click(".task-detail-toggle")
                    until(
                        lambda: js(
                            "document.querySelector('.task-detail .activity-receipt')?.textContent.includes('Lab report')"
                        )
                    )
                    assert len(provider.requests) == 2
                    fixture.revoke()
                    # The account epoch and cached content retire together.
                    # Force a refresh if the existing heartbeat has not yet
                    # observed the disconnect; no provider call is possible.
                    js("document.getElementById('studio-refresh').click()")
                    until(
                        lambda: js(
                            "!document.querySelector('.task-detail')&&!document.getElementById('studio-action-region').innerText.includes('Lab report')"
                        ),
                        seconds=15,
                    )
                    assert fixture.store.task(action)["result"] is None
                    assert len(provider.requests) == 2
                    print(
                        "Canvas Studio verified: exact course review, 2 GETs, natural receipt, read-only details, revocation clears data; no SMS or live provider."
                    )
            finally:
                server.shutdown()
                thread.join(5)
                if lab.local_review_worker:
                    lab.local_review_worker.join(5)
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.out)
