"""Actual authenticated owner Studio overview over already-admitted projections."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot import studio_reminders
from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel
from test_pilot_studio_local_plan import StudioLocalPlanTests
from test_pilot_studio_reminder_series import epoch
from test_voice_studio_company_word_game import crew_room
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaOverview={out:[]};window.WebSocket=class extends Native{send(raw){if(typeof raw==='string'){const v=JSON.parse(raw);qaOverview.out.push(v.type);}return super.send(raw);}};})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {"complete": False, "spend": 0, "stages": []}
    fixtures = []

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    def seed(offline):
        case = StudioLocalPlanTests()
        case.setUp()
        f = case.owner(offline=offline)
        fixtures.append((case, f))
        label = "OFFLINE_PRIVATE_FIXTURE" if offline else "NORMAL_PRIVATE_FIXTURE"
        case.create_checklist(label + " owner today", "2026-11-16")
        case.create_checklist(label + " undated", None)
        case.create_checklist(label + " completed", "2026-11-16", completed=True)
        case.fixture.one_time(f, "2026-11-16T10:30:00-06:00", label + " reminder")
        f.prefs(quiet_start=None, quiet_end=None)
        f.rejoin(now=epoch("2026-11-16T16:31:00Z"))
        studio_reminders.tick(f.session)
        assert len(studio_reminders.projection(f.session)["notifications"]) == 1
        f.session.close()
        return case, f, label, len(case.fixture.calls(f))

    try:
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
        ) as outbound:
            normal = seed(False)
            offline = seed(True)
            with browser(chrome, output, profile_prefix="vance-workspace-overview-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

                def root_text():
                    return js("el('studio-workspace-overview').textContent")

                def enter(lab, eligible=True):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof el==='function'"
                        ),
                        seconds=25,
                    )
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
                    until(lambda: js("!el('send').disabled"))
                    if eligible:
                        until(
                            lambda: js(
                                "!el('studio-workspace-overview').hidden&&!document.querySelector('[data-overview-action=local-plan]').disabled&&el('studio-overview-plan').textContent.includes('1 visible one-time due notice')"
                            ),
                            seconds=20,
                        )
                    else:
                        assert hidden()

                def hidden():
                    return js(
                        "el('studio-workspace-overview').hidden&&[...el('studio-workspace-overview').querySelectorAll('button')].every(b=>b.disabled)&&!el('studio-workspace-overview').textContent.includes('visible one-time due')"
                    )

                def select(action):
                    click(f'[data-overview-action="{action}"]')

                def compose(value):
                    js(
                        f"el('text').value={json.dumps(value)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )

                def send(lab, value, expected):
                    until(lambda: js("!el('send').disabled"), seconds=20)
                    compose(value)
                    click("#send")
                    until(
                        lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})"), seconds=20
                    )
                    until(
                        lambda: (
                            lab.session is not None and lab.session.reply is None and not lab.session.busy
                        ),
                        seconds=20,
                    )

                def leave():
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                    assert hidden()

                for case, f, label, calls in (normal, offline):
                    with room(f.base.pilot) as lab:
                        enter(lab)
                        assert label not in root_text() and "Checklist not currently inspected" in root_text()
                        assert js(
                            "el('studio-overview-work').querySelector('.overview-metrics dd').textContent===String([...el('studio-tasks').querySelectorAll('.task-state')].filter(x=>x.dataset.state==='verified').length)"
                        )
                        if label.startswith("NORMAL"):
                            assert js(
                                "Number(el('studio-overview-work').querySelector('.overview-metrics dd').textContent)>=1"
                            )
                        before = case.snapshot()
                        wire = js("qaOverview.out.length")
                        if label.startswith("NORMAL"):
                            summary = js("el('studio-directory-summary').textContent")
                            assert summary and all(
                                part.strip().replace(" setup", " need setup") in root_text()
                                if part.strip().endswith(" setup")
                                else part.strip() in root_text()
                                for part in summary.split("·")
                            )
                            assert "Saved authorization, not live provider reachability." in root_text()
                            select("connections")
                            assert js("document.activeElement===el('studio-connection-search')")
                        else:
                            assert "Provider credentials are not loaded" in root_text() and js(
                                "document.querySelector('[data-overview-action=connections]').hidden"
                            )
                        select("activity")
                        assert js("document.activeElement===el('studio-work-heading')")
                        select("reminders")
                        assert js(
                            "document.activeElement===el('studio-reminder-manage')&&!el('studio-reminder-history').hidden===false"
                        )
                        select("checklist")
                        assert js(
                            "document.activeElement===el('studio-local-checklist-open')&&el('studio-local-checklist-open').getAttribute('aria-expanded')==='false'"
                        )
                        assert case.snapshot() == before
                        wire_types = js(f"qaOverview.out.slice({wire})")
                        assert set(wire_types) <= {"studio-state", "studio-reminders"}, wire_types
                        click("#studio-local-checklist-open")
                        until(lambda: "2 open · 1 marked complete locally" in root_text())
                        assert label not in root_text() and "Inspected 2026-11-16 16:31 UTC" in root_text()
                        assert case.snapshot() == before
                        js("window.scrollTo(0,0)")
                        shot(label.split("_")[0].lower() + "-overview-desktop")
                        click("#studio-local-checklist-open")
                        until(lambda: "Checklist not currently inspected" in root_text())
                        select("local-plan")
                        assert js(
                            "el('text').value===\"What's on my local plan today?\"&&document.activeElement===el('text')"
                        )
                        assert js("document.querySelector('[data-overview-action=local-plan]').disabled")
                        compose("Unsent owner text — leave intact")
                        js("document.querySelector('[data-overview-action=local-plan]').click()")
                        assert js("el('text').value==='Unsent owner text — leave intact'")
                        assert case.snapshot() == before
                        compose("")
                        click("#studio-quick-actions")
                        js(
                            "el('studio-quick-actions-search').value='at a glance';el('studio-quick-actions-search').dispatchEvent(new Event('input',{bubbles:true}))"
                        )
                        click('[data-quick-action="overview"]')
                        assert js(
                            "document.activeElement===el('studio-overview-title')&&!el('studio-quick-actions-tray').hidden===false"
                        )
                        if label.startswith("NORMAL"):
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=320,
                                height=568,
                                deviceScaleFactor=1,
                                mobile=False,
                            )
                            js("el('studio-overview-title').scrollIntoView({block:'center'})")
                            geometry = js(
                                "(()=>{const p=el('studio-workspace-overview').getBoundingClientRect(),b=[...el('studio-workspace-overview').querySelectorAll('button:not([hidden])')].map(e=>e.getBoundingClientRect());return {width:p.width,minButton:Math.min(...b.map(r=>r.height)),inside:b.every(r=>r.left>=p.left&&r.right<=p.right),overflow:document.documentElement.scrollWidth>innerWidth};})()"
                            )
                            assert (
                                geometry["minButton"] >= 44
                                and geometry["inside"]
                                and not geometry["overflow"]
                            ), geometry
                            shot("owner-overview-mobile")
                            js("el('studio-overview-work').scrollIntoView({block:'center'})")
                            shot("owner-overview-mobile-work")
                            rpc("Emulation.clearDeviceMetricsOverride")
                            mark(
                                "normal-admitted-aggregates-actual-checklist-count-no-hidden-reads-mobile",
                                mobile=geometry,
                                overview_navigation_wire=sorted(set(wire_types)),
                            )
                        # Actual explicit local plan is read-only, separate from preparing a prompt.
                        select("local-plan")
                        click("#send")
                        until(
                            lambda: js(
                                f"el('thread').textContent.includes({json.dumps(label + ' owner today')})&&el('thread').textContent.includes({json.dumps(label + ' reminder')})&&!el('send').disabled"
                            ),
                            seconds=20,
                        )
                        until(
                            lambda: (
                                lab.session is not None and lab.session.reply is None and not lab.session.busy
                            )
                        )
                        assert case.snapshot() == before and len(case.fixture.calls(f)) == calls
                        mark(
                            label.split("_")[0].lower()
                            + "-actual-local-plan-no-model-provider-or-work-effect"
                        )
                        if label.startswith("OFFLINE"):
                            send(lab, "Company on personal", "Company is on in personal")
                            until(
                                lambda: js(
                                    "!el('studio-workspace-overview').hidden&&!el('studio-overview-company').hidden"
                                ),
                                seconds=20,
                            )
                            assert js(
                                "['plan','work','connections'].every(id=>el('studio-overview-'+id).hidden)&&!el('studio-workspace-overview').textContent.includes('visible one-time due')&&!el('studio-workspace-overview').textContent.includes('recent current-scope journal')"
                            )
                            assert label not in root_text()
                            js("document.querySelector('[data-overview-action=local-plan]').click()")
                            assert js("el('text').value===''")
                            select("company")
                            assert js("el('recall').closest('details').open")
                            shot("private-company-overview")
                            click("#priority")
                            until(hidden)
                            send(lab, "Resume company", "Media controls are available again")
                            send(lab, "Company on drycrew", "Company is on in drycrew")
                            until(hidden)
                            mark("offline-company-private-mute-drycrew-no-projection")
                        leave()

                with TemporaryDirectory(prefix="vance-overview-crew-") as folder:
                    store = Store(Path(folder) / "pilot.sqlite3", clock=time.time)
                    store.register_local("crew-overview-fixture", "America/Chicago")
                    model = LocalModel()
                    crew = Pilot(store, reasoner=model, sms_adapter=None, daily_model_calls=0)
                    try:
                        with crew_room(crew, "crew-overview-fixture") as lab:
                            try:
                                enter(lab, eligible=False)
                                leave()
                            finally:
                                rpc("Page.navigate", url="about:blank")
                                assert lab.idle.wait(10)
                        assert not model.calls
                    finally:
                        crew.close()
                    mark("independent-crew-and-session-end-closed-projection")
            assert outbound.call_count == 0
        marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert (
            len(marker) == 1
            and marker[0]["verified_closed"] is True
            and marker[0]["body_state"] == "completed"
        )
        mark("closed", complete=True, provider_calls=0, model_calls_after_seed=0, browser_closed=True)
        return report
    finally:
        for case, _ in fixtures:
            case.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
