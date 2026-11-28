"""Actual authenticated directory readiness/filter/privacy fixture; no provider calls."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_offline_owner import LocalModel
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_trello_transient_workflow as workflow


BLOCKED = {
    "google-classroom-read",
    "microsoft-onenote-read",
    "trello-read",
    "gitlab-read",
    "google-forms-read",
    "discord-read",
    "slack-read",
}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual owner-local Chromium; only disposable saved-grant/status projections, no provider",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = workflow.TrelloTransientWorkflowTests()
    case.setUp()
    f = case.f
    try:
        f.now = time.time()
        for connection in (case.peer, case):
            connection.manager.publish(
                f.account,
                expected_revision=connection.manager.revision(f.account),
                expected_epoch=connection.epoch(),
                credentials=connection.credentials(),
            )
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        prior, peer = case.manager.load(f.account), case.peer.manager.load(f.account)
        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("directory must not contact providers")
            ) as outbound,
            browser(chrome, output, profile_prefix="vance-directory-readiness-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):

            def connect(lab):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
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

            def turn(value):
                until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
                js(
                    f"document.getElementById('text').value={json.dumps(value)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")

            def visible():
                return set(
                    js(
                        "Array.from(document.querySelectorAll('.connection-directory-row:not([hidden])')).map(row=>row.dataset.connectionId)"
                    )
                )

            def search(value):
                js(
                    f"document.getElementById('studio-connection-search').value={json.dumps(value)};document.getElementById('studio-connection-search').dispatchEvent(new Event('input'))"
                )

            def leave():
                if js("document.getElementById('studio-header-state').textContent!=='Session ended'"):
                    click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )

            with room(f.pilot) as lab:
                connect(lab)
                until(
                    lambda: js(
                        "document.getElementById('studio-trello')?.textContent==='Saved authorization'&&document.getElementById('studio-google-tasks')?.textContent==='Saved authorization'"
                    ),
                    seconds=20,
                )
                click('[data-workspace-destination="connections"]')
                js("document.getElementById('studio-read-connections').open=true")
                assert js(
                    "document.getElementById('studio-classroom')?.textContent==='Not configured'&&document.getElementById('studio-onenote')?.textContent==='Not configured'&&document.getElementById('studio-slack')?.textContent==='Not connected'&&document.getElementById('studio-discord')?.textContent==='Not configured'&&document.getElementById('studio-sheets')?.textContent==='Not connected'"
                )
                actual_blocked = set(
                    js(
                        "Array.from(document.querySelectorAll('.connection-directory-row')).filter(row=>row.querySelector('.connection-badge[data-state=setup-unavailable]')).map(row=>row.dataset.connectionId)"
                    )
                )
                assert actual_blocked == BLOCKED, actual_blocked
                assert js(
                    "document.querySelector('[data-connection-id=trello-read] .connection-dependency').textContent.includes('Live setup unavailable')&&document.getElementById('studio-connection-note').textContent.includes('not a live provider check')"
                )
                total = len(visible())
                assert total > len(BLOCKED)
                assert js(
                    "document.getElementById('studio-connection-results').textContent.includes('connection surfaces')&&document.getElementById('studio-directory-summary').textContent.includes('setup unavailable')"
                )
                click('[data-connection-filter="setup"]')
                assert not visible() & BLOCKED and "google-sheets-read" in visible()
                click('[data-connection-filter="saved"]')
                assert "trello-read" in visible() and "google-tasks-read" in visible()
                click('[data-connection-filter="unavailable"]')
                assert BLOCKED <= visible() and "google-tasks-read" not in visible()
                click('[data-connection-filter="all"]')
                search("live setup unavailable")
                assert visible() == BLOCKED
                search("signed interaction relay")
                assert visible() == {"discord-read"}
                search("private HTTPS redirect")
                assert visible() == {"slack-read"}
                search("")
                assert len(visible()) == total
                mark(
                    "saved-authorization-separate-from-closed-live-setup-dependencies",
                    directory_surfaces=total,
                    blocked=len(BLOCKED),
                    no_live_reachability_claim=True,
                )

                click('[data-connection-filter="unavailable"]')
                js("document.getElementById('studio-read-connections').scrollIntoView({block:'start'})")
                screenshot("readiness-unavailable-desktop")
                assert js(
                    "document.querySelector('[data-setup-guide=trello]').textContent==='Requirements'&&!document.querySelector('[data-setup-guide=slack]')"
                )
                click('[data-setup-guide="trello"]')
                until(lambda: js("!document.getElementById('studio-connection-guide').hidden"))
                assert js(
                    "document.getElementById('studio-connection-guide-body').textContent.includes('There is no runnable live setup command')&&!document.getElementById('studio-connection-guide-body').querySelector('pre, a, input')"
                )
                click("#studio-connection-guide-close")
                click('[data-connection-filter="saved"]')
                assert js(
                    "document.querySelector('[data-setup-guide=google-tasks]').textContent==='Setup guide'"
                )
                click('[data-setup-guide="google-tasks"]')
                assert js(
                    "document.getElementById('studio-connection-guide-body').querySelector('pre')?.textContent.includes('vance-google-tasks-setup.ps1')"
                )
                click("#studio-connection-guide-close")
                click('[data-connection-filter="unavailable"]')
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("document.getElementById('studio-read-connections').scrollIntoView({block:'start'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&Array.from(document.querySelectorAll('.connection-directory-row:not([hidden]),.connection-filters button')).every(e=>e.scrollWidth<=e.clientWidth+1)"
                )
                screenshot("readiness-unavailable-mobile")
                click('[data-setup-guide="trello"]')
                js("document.getElementById('studio-connection-guide').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("readiness-requirements-mobile")
                mark("requirements-no-command-normal-guide-and-mobile", mobile_no_overflow=True)
                rpc("Emulation.clearDeviceMetricsOverride")

                turn("Company on habitat")
                until(
                    lambda: js(
                        "document.getElementById('studio-read-connections').hidden&&document.getElementById('studio-connection-guide').hidden&&!document.querySelector('.connection-directory-row')&&document.getElementById('studio-google')?.textContent==='Hidden in private context'&&document.getElementById('studio-connection-search').value===''&&!document.getElementById('studio-trello')"
                    ),
                    seconds=20,
                )
                leave()
                mark("private-scope-removes-directory-requirements-and-search")

            offline_model = LocalModel()
            offline = build_owner_pilot(
                {"state_directory": str(f.path)},
                f.store,
                offline_model,
                f.account,
                daily_model_calls=20,
                allow_local_only=True,
                offline=True,
            )
            try:
                with room(offline) as lab:
                    connect(lab)
                    until(
                        lambda: js(
                            "document.getElementById('studio-google')?.textContent==='Offline · not loaded'"
                        ),
                        seconds=20,
                    )
                    assert js(
                        "document.getElementById('studio-read-connections').hidden&&document.getElementById('studio-connection-guide').hidden&&!document.querySelector('.connection-directory-row')&&!document.getElementById('studio-trello')"
                    )
                    leave()
                    mark("offline-rejoin-without-saved-or-dependency-data")
                assert not offline_model.calls
            finally:
                offline.close()
            outbound.assert_not_called()
        assert (
            case.manager.load(f.account) == prior
            and case.peer.manager.load(f.account) == peer
            and f.pilot.reasoner.calls == 0
        )
        markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
        assert (
            len(markers) == 1
            and markers[0]["verified_closed"] is True
            and markers[0]["body_state"] == "completed"
        )
        if markers[0]["mechanism"] == "windows-child-job":
            assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
        mark(
            "closed",
            complete=True,
            provider_calls=0,
            model_calls=0,
            grants_unchanged=True,
            owner_browser_closed=True,
        )
        return report
    finally:
        case.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
