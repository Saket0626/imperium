"""Actual Chromium exact Sheets review, inert Activity, offline and peer isolation."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot import google_sheets_provider as s, canvas_provider as canvas
from test_pilot_offline_owner import LocalModel
from test_pilot_reasoning import Response
import test_pilot_google_sheets_workflow as workflow
import test_pilot_google_sheets_provider as fixture
import test_pilot_canvas_provider as canvas_fixture


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    test = workflow.SheetsWorkflowTests()
    test.setUp()
    f = test.f
    g = test.peer.n.g
    try:
        f.now = time.time()
        f.publish(expires_at=f.now + 3600)
        g.canvas.publish(
            f.account,
            expected_revision=g.canvas.revision(f.account),
            expected_epoch=f.store.canvas_owner_epoch(f.account),
            origin=canvas_fixture.ORIGIN,
            canvas_user_id=canvas_fixture.PRINCIPAL,
            scopes=(canvas.COURSES_SCOPE,),
            access_token=canvas_fixture.TOKEN,
            expires_at=f.now + 3600,
        )
        g.publish()
        test.peer.n.publish()
        test.peer.publish_todo()
        test.peer.publish()
        test.publish()
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        epochs, grants = test.peer_epochs(), test.peer_grants()

        def transport(endpoint, payload, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return f.reasoning.post(endpoint, json=payload, headers=headers, timeout=timeout)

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

        def turn(prompt, js, click):
            until(lambda: js("!document.getElementById('send').disabled"))
            js(f"document.getElementById('text').value={json.dumps(prompt)}")
            click("#send")

        def leave(js, click):
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))

        with (
            patch("imperium.pilot.reasoning._stream_local", side_effect=transport),
            test.server(test.range_responses()) as http,
            f.canvas_server(
                [
                    canvas_fixture.response(
                        canvas_fixture.COURSE_PATH, [canvas_fixture.course(name="Peer retained")]
                    )
                ]
            ) as canvas_http,
        ):
            with room(f.pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        "['studio-canvas','studio-drive','studio-github','studio-notion','studio-microsoft','studio-slack','studio-sheets'].every(id=>document.getElementById(id)?.textContent==='Saved authorization')"
                    )
                )
                js("document.getElementById('studio-read-connections').open=true")
                click('[data-setup-guide="google-sheets"]')
                until(
                    lambda: js(
                        "document.getElementById('studio-connection-guide-body').textContent.includes('distinct Desktop OAuth client')"
                    )
                )
                screenshot("sheets-owner-setup-guide")
                # Close guide without invoking setup; the guide is static and contains no admission authority.
                js("document.getElementById('studio-connection-search').dispatchEvent(new Event('input'))")
                before = len(f.reasoning.calls)
                turn(workflow.EXACT.replace(fixture.FILE, "other-id"), js, click)
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes(\"isn't available under your separate saved Google Sheets read authorization\")"
                    )
                )
                assert len(f.reasoning.calls) == before and g.action_count() == 0 and not http.calls
                f.reasoning.response = Response(
                    {"reply": "", "action": {"name": s.RANGE_READ, "arguments": fixture.ARGS}}
                )
                turn(workflow.EXACT, js, click)
                try:
                    until(
                        lambda: js(
                            "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                        ),
                        seconds=30,
                    )
                except TimeoutError:
                    screenshot("sheets-review-timeout")
                    raise AssertionError(
                        (
                            js("document.getElementById('thread').innerText"),
                            len(f.reasoning.calls),
                            g.action_count(),
                        )
                    ) from None
                payload = js(
                    "Object.fromEntries(Array.from(document.querySelectorAll('.action-payload > div'),e=>[e.querySelector('dt').textContent,e.querySelector('dd').textContent]))"
                )
                assert payload == {
                    "spreadsheet id": fixture.FILE,
                    "sheet title": fixture.TITLE,
                    "range": "B2:D3",
                }, payload
                assert not http.calls and not canvas_http.requests
                screenshot("sheets-exact-reviewed-range")
                click(".action-controls button.primary")
                until(
                    lambda: js(
                        "document.querySelector('.action-result h4')?.textContent==='Verified receipt'"
                    ),
                    seconds=20,
                )
                assert js(
                    "document.querySelector('.action-result').innerText.includes('3 of the 6 requested cells')"
                )
                assert len(http.calls) == 4 and not canvas_http.requests
                until(
                    lambda: js(
                        "Boolean(document.querySelector('#studio-tasks .task-state[data-state=verified]')&&document.querySelector('.task-detail-toggle'))"
                    )
                )
                click(".task-detail-toggle")
                until(lambda: js("Boolean(document.querySelector('.task-detail .source-preview h3'))"))
                assert js(
                    "document.querySelector('.task-detail .source-preview').textContent.includes('sheets-injected-fixture')&&document.querySelector('.task-detail .source-preview').textContent.includes('=SUM(A1:A3)')&&!document.getElementById('sheets-injected-fixture')"
                )
                js("document.querySelector('.task-detail .source-preview').scrollIntoView({block:'center'})")
                screenshot("sheets-inert-formula-and-cell")
                assert "sheets-injected-fixture" not in json.dumps(
                    f.reasoning.calls
                ) and "sheets-injected-fixture" not in json.dumps(
                    f.store.history(f.account, for_reasoning=True)
                )
                leave(js, click)
            prior = test.manager.load(f.account)
            model = LocalModel()
            offline = build_owner_pilot(
                {"state_directory": str(f.path)},
                f.store,
                model,
                f.account,
                daily_model_calls=30,
                allow_local_only=True,
                offline=True,
            )
            try:
                with patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected offline provider call")
                ) as outbound:
                    with room(offline) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                        connect_room(lab, rpc, js, click)
                        until(
                            lambda: js(
                                "document.getElementById('studio-account-note').textContent.includes('offline')"
                            )
                        )
                        assert js(
                            "!document.getElementById('studio-sheets')&&document.getElementById('studio-read-connections').hidden&&!document.getElementById('studio-tasks').children.length"
                        )
                        turn(workflow.EXACT, js, click)
                        until(
                            lambda: js(
                                "document.getElementById('thread').textContent.includes(\"can't access connected apps\")"
                            )
                        )
                        assert not model.calls and not js(
                            "document.body.textContent.includes('sheets-injected-fixture')"
                        )
                        screenshot("sheets-offline-isolation")
                        leave(js, click)
                    assert outbound.call_count == 0
            finally:
                offline.close()
            assert test.manager.load(f.account) == prior and test.peer_epochs() == epochs
            with room(f.pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        "document.getElementById('studio-sheets')?.textContent==='Saved authorization'"
                    )
                )
                js("document.getElementById('studio-read-connections').open=true")
                click('#studio-read-connection-list button[data-namespace="google-sheets-read"]')
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-connection-review').hidden&&document.getElementById('studio-read-connection-target').textContent==='Google Sheets'"
                    )
                )
                click("#studio-read-connection-cancel")
                assert test.manager.status(f.account)["connected"] and len(http.calls) == 4
                click('#studio-read-connection-list button[data-namespace="google-sheets-read"]')
                until(lambda: js("!document.getElementById('studio-read-connection-confirm').disabled"))
                screenshot("sheets-local-removal-review")
                click("#studio-read-connection-confirm")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=20,
                )
                assert not js("document.body.textContent.includes('sheets-injected-fixture')")
            assert (
                test.manager.load(f.account) is None
                and test.peer_grants() == grants
                and test.peer_epochs() == epochs
            )
            with room(f.pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        "document.getElementById('studio-sheets')?.textContent==='Not connected'&&['studio-canvas','studio-drive','studio-github','studio-notion','studio-microsoft','studio-slack'].every(id=>document.getElementById(id)?.textContent==='Saved authorization')"
                    )
                )
                f.reasoning.response = Response(
                    {"reply": "", "action": {"name": canvas.COURSES, "arguments": {}}}
                )
                turn("List my Canvas courses", js, click)
                try:
                    until(
                        lambda: js(
                            "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                        ),
                        seconds=30,
                    )
                except TimeoutError:
                    screenshot("peer-review-timeout")
                    raise AssertionError(
                        (
                            js("document.getElementById('thread').innerText"),
                            len(f.reasoning.calls),
                            g.action_count(),
                        )
                    ) from None
                assert not canvas_http.requests and len(http.calls) == 4
                click(".action-controls button.primary")
                until(
                    lambda: js(
                        "document.querySelector('.action-result h4')?.textContent==='Verified receipt'&&document.querySelector('.action-result').innerText.includes('Peer retained')"
                    ),
                    seconds=20,
                )
                screenshot("peer-after-sheets-removal")
                leave(js, click)
            assert [call["path"] for call in http.calls] == [
                fixture.IDENTITY_PATH,
                fixture.PATH,
                fixture.PATH,
                fixture.IDENTITY_PATH,
            ]
            assert len(canvas_http.requests) == 1
        with f.store.read_db() as db:
            assert db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0] == 2
            assert (
                db.execute("SELECT count(*) FROM tasks WHERE kind='action' AND result IS NULL").fetchone()[0]
                == 1
            )
            assert db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0] == 0
        assert not f.google_http.calls and not f.sent
        report = {
            "seven_independent_fixture_grants": True,
            "static_setup_guide": True,
            "unadmitted_zero_model_provider": True,
            "exact_range_review": True,
            "formula_and_markup_inert": True,
            "offline_zero_model_provider": True,
            "reviewed_local_revoke": True,
            "peers_unchanged_and_canvas_read": True,
            "sheets_gets": 4,
            "real_provider_calls": 0,
            "carrier_sends": 0,
        }
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    finally:
        test.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
