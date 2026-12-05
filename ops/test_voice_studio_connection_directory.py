"""Actual private Studio connection directory, search/filter/guide and scope fences."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot import canvas_provider as canvas
from imperium.pilot import studio_state
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.read_providers import READ_PROVIDERS
from imperium.pilot.studio_owner import build_owner_pilot
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from test_pilot_offline_owner import LocalModel
import test_pilot_notion_workflow as workflow
import test_pilot_canvas_provider as canvas_fixture


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    test = workflow.NotionWorkflowTests()
    test.setUp()
    f, g = test.f, test.g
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
        test.publish()
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        # Compare the browser with the independently projected current host
        # registry/status, not the original seven-family launch snapshot.
        verification = LocalVoiceSession(f.pilot, f.account)
        try:
            verification.local_review_enabled = True
            projection = studio_state.snapshot(verification, external_execution=True)["connection_directory"]
        finally:
            verification.close()
        expected = {entry["namespace"]: entry for entry in projection["entries"]}
        assert set(expected) == {"google", *(spec.namespace for spec in READ_PROVIDERS)}
        saved_names = {name for name, entry in expected.items() if entry["authorization"] == "connected"}
        setup_names = {
            name
            for name, entry in expected.items()
            if entry["setup_dependency"] is None
            and entry["authorization"] in {"not-configured", "disconnected"}
        }
        unavailable_names = {
            name
            for name, entry in expected.items()
            if entry["setup_dependency"] is not None or entry["authorization"] == "unavailable"
        }
        slack_status = expected["slack-read"]["apps"][0]["authorization"]
        slack_label = {
            "connected": "Saved authorization",
            "disconnected": "Not connected",
            "not-configured": "Not configured",
            "unavailable": "Verification unavailable",
        }[slack_status]
        peer_epochs = test.peer_epochs()
        prior = test.manager.load(f.account)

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

        def turn(text, js, click):
            until(lambda: js("!document.getElementById('send').disabled"))
            js(f"document.getElementById('text').value={json.dumps(text)}")
            click("#send")

        def search(value, js):
            js(
                f"document.getElementById('studio-connection-search').value={json.dumps(value)};document.getElementById('studio-connection-search').dispatchEvent(new Event('input'))"
            )

        def visible(js):
            return js(
                "Array.from(document.querySelectorAll('.connection-directory-row:not([hidden])')).map(row=>row.dataset.connectionId)"
            )

        def leave(js, click):
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))

        with patch(
            "requests.Session.send", side_effect=AssertionError("directory must not contact providers")
        ) as outbound:
            with room(f.pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-connections').hidden&&['studio-canvas','studio-drive','studio-github','studio-notion'].every(id=>document.getElementById(id)?.textContent==='Saved authorization')"
                    )
                )
                assert set(visible(js)) == set(expected), visible(js)
                assert js("document.getElementById('studio-microsoft').textContent==='Setup needed'")
                assert js("document.getElementById('studio-google').textContent==='Saved authorization'"), js(
                    "document.getElementById('studio-google').textContent"
                )
                assert js(
                    "document.getElementById('studio-connection-note').textContent.includes('not a live provider check')"
                )
                js(
                    "document.getElementById('studio-read-connections').open=true;document.getElementById('studio-read-connections').scrollIntoView({block:'start'})"
                )
                screenshot("connections-desktop")
                # Use the actual composer; no provider/model/approval is
                # involved in these private, local navigation controls.
                before_contexts = len(f.reasoning.calls)
                started = time.perf_counter()
                turn("Can you connect to Microsoft To Do?", js, click)
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                setup_ms = (time.perf_counter() - started) * 1000
                assert visible(js) == ["microsoft-todo-read"]
                assert js("document.getElementById('studio-connection-guide-title').textContent.includes('Microsoft To Do') && document.getElementById('text').value==='' && document.getElementById('studio-read-connection-status').textContent.includes('Nothing was connected')")
                assert js("document.getElementById('thread').textContent.includes('You: Can you connect to Microsoft To Do?') && document.getElementById('thread').textContent.includes('Setup: Microsoft To Do')")
                screenshot("chat-open-microsoft-todo")
                started = time.perf_counter()
                turn("Connect to Notion", js, click)
                until(lambda: visible(js) == ["notion-read"])
                saved_ms = (time.perf_counter() - started) * 1000
                assert js("document.getElementById('studio-connection-guide').hidden && document.getElementById('studio-read-connection-status').textContent.includes('Saved authorization; live access not checked')")
                turn("connect to Slack", js, click)
                until(lambda: visible(js) == ["slack-read"])
                assert js("document.getElementById('studio-read-connection-status').textContent.includes('Live setup unavailable')")
                turn("Show my connections", js, click)
                until(lambda: set(visible(js)) == set(expected))
                assert len(f.reasoning.calls) == before_contexts
                # Exact navigation cannot capture mixed work or unknown apps.
                assert js("(()=>{const c=document.getElementById('text');for(const t of ['Connect to Notion and send a note','Connect to Unknown App','Connect to Google','Connect to Microsoft To Do\\nSend a note']){c.value=t;if(window.VanceStudio.prepareConnectionComposer(t))return false;}c.value='';return true;})()")
                click('[data-connection-filter="saved"]')
                assert saved_names == {
                    "google",
                    "canvas",
                    "google-workspace-read",
                    "github-read",
                    "notion-read",
                }
                assert set(visible(js)) == saved_names, visible(js)
                click('[data-connection-filter="setup"]')
                assert set(visible(js)) == setup_names and "slack-read" not in setup_names, (visible(js), sorted(setup_names), js("document.getElementById('studio-connection-search').value"))
                assert js(
                    f"document.getElementById('studio-slack').textContent==={json.dumps(slack_label)}&&!document.querySelector('[data-setup-guide=slack]')&&document.querySelector('[data-connection-id=slack-read] .connection-dependency').textContent.includes('Private HTTPS redirect host required')"
                )
                click('[data-connection-filter="unavailable"]')
                assert set(visible(js)) == unavailable_names and "slack-read" in unavailable_names
                click('[data-connection-filter="all"]')
                search("notion", js)
                assert visible(js) == ["notion-read"]
                search("no matching service", js)
                assert visible(js) == []
                assert not js("document.getElementById('studio-connection-empty').hidden")
                search("", js)
                assert set(visible(js)) == set(expected)
                click('[data-setup-guide="microsoft-todo"]')
                assert js(
                    "!document.getElementById('studio-connection-guide').hidden&&document.getElementById('studio-connection-guide-title').textContent.includes('Microsoft To Do')"
                )
                assert js(
                    "document.getElementById('studio-connection-guide').textContent.includes('vance-microsoft-todo-setup.ps1')"
                )
                assert js(
                    "document.querySelectorAll('#studio-connection-guide input,#studio-connection-guide a').length===0"
                )
                js("document.getElementById('studio-connection-guide').scrollIntoView({block:'center'})")
                screenshot("todo-local-guide")
                click("#studio-connection-guide-close")
                click('[data-setup-guide="notion"]')
                assert js(
                    "document.getElementById('studio-connection-guide').textContent.includes('vance-notion-setup.ps1')"
                )
                click("#studio-connection-guide-close")
                click('#studio-read-connection-list button[data-namespace="notion-read"]')
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-connection-review').hidden&&document.getElementById('studio-read-connection-target').textContent==='Notion'"
                    )
                )
                click("#studio-read-connection-cancel")
                assert test.manager.load(f.account) == prior and test.peer_epochs() == peer_epochs
                assert outbound.call_count == 0 and f.reasoning.calls == []
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                js("document.getElementById('studio-read-connections').scrollIntoView({block:'start'})")
                assert js("document.documentElement.scrollWidth<=window.innerWidth")
                assert js(
                    "Array.from(document.querySelectorAll('.connection-directory-row')).every(row=>row.scrollWidth<=row.clientWidth+1)"
                )
                screenshot("connections-mobile-390")
                search("microsoft", js)
                click('[data-setup-guide="microsoft-todo"]')
                js("document.getElementById('studio-connection-guide').scrollIntoView({block:'start'})")
                assert js("document.documentElement.scrollWidth<=window.innerWidth")
                screenshot("connection-guide-mobile-390")
                # Company/private mode must immediately remove directory status,
                # search and guide content. Company off starts normal scope again.
                turn("Company on personal", js, click)
                until(lambda: js("document.getElementById('studio-read-connections').hidden"))
                assert js(
                    "!document.getElementById('studio-notion')&&!document.getElementById('studio-microsoft')&&document.getElementById('studio-connection-guide').hidden"
                )
                assert js("(()=>{const c=document.getElementById('text');c.value='Show my connections';const r=window.VanceStudio.prepareConnectionComposer(c.value);c.value='';return r===false&&!document.getElementById('studio-notion');})()")
                turn("Company off", js, click)
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-connections').hidden&&document.getElementById('studio-notion')?.textContent==='Saved authorization'"
                    )
                )
                assert js("document.getElementById('studio-connection-search').value===''")
                leave(js, click)
                assert js(
                    "document.getElementById('studio-read-connections').hidden&&!document.getElementById('studio-notion')"
                )
            offline = build_owner_pilot(
                {"state_directory": str(f.path)},
                f.store,
                LocalModel(),
                f.account,
                daily_model_calls=20,
                allow_local_only=True,
                offline=True,
            )
            try:
                with room(offline) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                    connect_room(lab, rpc, js, click)
                    until(
                        lambda: js(
                            "document.getElementById('studio-google')?.textContent==='Offline · not loaded'"
                        )
                    )
                    assert js(
                        "document.getElementById('studio-read-connections').hidden&&!document.getElementById('studio-notion')&&!document.getElementById('studio-microsoft')"
                    )
                    assert js("(()=>{const c=document.getElementById('text');c.value='Connect to Notion';const r=window.VanceStudio.prepareConnectionComposer(c.value);c.value='';return r===false&&!document.getElementById('studio-notion');})()")
                    leave(js, click)
            finally:
                offline.close()
            assert outbound.call_count == 0
        assert test.manager.load(f.account) == prior and test.peer_epochs() == peer_epochs
        assert f.sent == [] and f.google_http.calls == []
        report = {
            "actual_authenticated_directory": True,
            "directory_connection_surfaces": len(expected),
            "five_saved_grants_not_live_reachability": True,
            "search_filter_and_empty": True,
            "composer_navigation_saved_setup_blocked_and_all": True,
            "composer_navigation_zero_model_calls": True,
            "setup_submit_to_visible_ms": round(setup_ms, 1),
            "saved_submit_to_visible_ms": round(saved_ms, 1),
            "composer_navigation_refused_private_and_offline": True,
            "inert_guided_setup_both_providers": True,
            "exact_removal_cancel_no_mutation": True,
            "private_offline_end_scope_purge": True,
            "desktop_and_390px_no_horizontal_overflow": True,
            "provider_calls": 0,
            "model_calls": 0,
            "spend": 0,
        }
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    finally:
        test.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)
