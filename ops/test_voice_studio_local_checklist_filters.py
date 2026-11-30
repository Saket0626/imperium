"""Actual Chrome owner-local checklist planning filters, disposable fixtures only."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from imperium.pilot import studio_local_checklist as checklist
from test_pilot_studio_local_plan import StudioLocalPlanTests
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
BASE = "studio-local-checklist-"
OWN = (
    "ops/test_voice_studio_local_checklist_filters.py",
    "ops/test_studio_local_checklist_ui.mjs",
    "prototype/tests/test_pilot_studio_local_checklist.py",
    "prototype/imperium/pilot/studio_local_checklist.py",
    "prototype/imperium/pilot/voice_lab/local-checklist-panel.js",
)
SHARED = tuple(
    "prototype/imperium/pilot/" + name
    for name in (
        "store.py",
        "local_voice.py",
        "voice_lab/index.html",
        "voice_lab/studio.js",
        "voice_lab/voice.js",
        "voice_lab/studio.css",
    )
)


def hashes(paths):
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in paths}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    frozen, common = hashes(OWN), hashes(SHARED)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "source_sha256": frozen,
        "shared_source_start_sha256": common,
        "evidence": "Actual authenticated Chrome Studio, synthetic owner and exact reviewed local records; no provider or physical hearing",
        "stages": [],
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    def seed(offline):
        helper = StudioLocalPlanTests()
        helper.setUp()
        fixture = helper.owner(offline=offline)
        label = "OFFLINE" if offline else "NORMAL"
        titles = {
            "overdue": f"{label} Earlier café <img src=x>",
            "today": f"{label} Prepare report café",
            "edge": f"{label} Week edge",
            "future": f"{label} Day after week",
            "undated": f"{label} Someday",
            "completed": f"{label} Finished checklist",
        }
        dates = {
            "overdue": "2026-11-15",
            "today": "2026-11-16",
            "edge": "2026-11-22",
            "future": "2026-11-23",
            "undated": None,
            "completed": "2026-11-16",
        }
        for kind, title in titles.items():
            helper.create_checklist(title, dates[kind], completed=kind == "completed")
        fixture.session.close()
        return helper, fixture, label, titles

    fixtures = []
    try:
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
        ) as outbound:
            for offline in (False, True):
                fixtures.append(seed(offline))
            with browser(chrome, output, profile_prefix="vance-checklist-planning-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ):
                for helper, f, label, titles in fixtures:
                    baseline = helper.snapshot()
                    before_model = len(helper.fixture.calls(f))
                    with room(f.base.pilot) as lab:
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            ),
                            seconds=20,
                        )
                        if js("!el('studio-onboarding').hidden"):
                            click("#setup-skip")
                        js("""el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));
                            window.checklistFrames=[];window.checklistRequests=[];
                            ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type?.startsWith('studio-local-checklist-'))checklistFrames.push(v)}catch{}});
                            const old=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type?.startsWith('studio-local-checklist-'))checklistRequests.push(v)}catch{}return old.call(this,raw)};
                            const section=el('studio-local-checklist').closest('details');if(section)section.open=true;true""")
                        until(
                            lambda: js(
                                "!el('studio-local-checklist').hidden&&!el('studio-local-checklist-open').disabled"
                            ),
                            seconds=12,
                        )

                        def show():
                            click("#" + BASE + "open")
                            until(
                                lambda: js(
                                    "!!el('studio-local-checklist-filter')&&!!checklistFrames.at(-1)?.view"
                                ),
                                seconds=10,
                            )
                            return js("checklistFrames.at(-1).view")

                        def choose(mode, expected):
                            js(
                                f"el('{BASE}filter').value={json.dumps(mode)};el('{BASE}filter').dispatchEvent(new Event('change',{{bubbles:true}}));true"
                            )
                            actual = js(f"el('{BASE}list').textContent")
                            assert all(
                                (title in actual) == (kind in expected) for kind, title in titles.items()
                            ), actual
                            assert js(f"!el('{BASE}list').querySelector('img,script,a')")

                        view = show()
                        assert view["version"] == checklist.BROWSE_VERSION
                        assert (
                            view["planning_day"] == "2026-11-16" and view["next_7_days_end"] == "2026-11-22"
                        )
                        assert (
                            view["timezone"] == "America/Chicago"
                            and view["open_count"] == 5
                            and view["completed_count"] == 1
                        )
                        assert js(
                            f"el('{BASE}planning-day').textContent.includes('2026-11-16 · America/Chicago')"
                        )
                        initial_requests = js("checklistRequests.length")
                        choose("today", {"today"})
                        choose("overdue", {"overdue"})
                        choose("week", {"today", "edge"})
                        choose("undated", {"undated"})
                        choose("completed", {"completed"})
                        choose("open", {"overdue", "today", "edge", "future", "undated"})
                        js(
                            f"el('{BASE}search').value='CAFÉ';el('{BASE}search').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                        )
                        actual = js(f"el('{BASE}list').textContent")
                        assert all(
                            (title in actual) == (kind in {"overdue", "today"})
                            for kind, title in titles.items()
                        )
                        assert js(
                            f"el('{BASE}filter-count').textContent.includes('Showing 2 of 6 saved items')"
                        )
                        assert js("checklistRequests.length") == initial_requests
                        click("#" + BASE + "refresh")
                        until(lambda: js(f"!!el('{BASE}filter')&&!!checklistFrames.at(-1)?.view"), seconds=10)
                        assert js(f"el('{BASE}search').value==='CAFÉ'&&el('{BASE}filter').value==='open'")
                        assert js("Object.keys(checklistRequests.at(-1)).sort().join(',')==='generation,request,scope,type'")
                        assert js("checklistRequests.at(-1).type") == BASE + "browse"
                        assert js(f"el('{BASE}filter-count').textContent.includes('Showing 2 of 6 saved items')")
                        if label == "OFFLINE":
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=390,
                                height=844,
                                deviceScaleFactor=1,
                                mobile=False,
                            )
                        js(f"el('{BASE}planning-day').scrollIntoView({{block:'start'}});window.scrollBy(0,-90);true")
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        shot(f"{label.lower()}-planning-checklist-filters")
                        if label == "OFFLINE":
                            rpc("Emulation.clearDeviceMetricsOverride")
                        # Use the only visible exact item. No title/date search is sent to the server.
                        choose("today", {"today"})
                        js(
                            f"Array.from(el('{BASE}list').querySelectorAll('button')).find(b=>b.textContent==='Review mark complete').click();true"
                        )
                        until(
                            lambda: js(f"!!el('{BASE}confirm')&&!!checklistFrames.at(-1)?.review"), seconds=10
                        )
                        review = js("checklistFrames.at(-1).review")
                        item = next(x for x in view["items"] if x["title"] == titles["today"])
                        assert review["before"] == item and review["after"]["title"] == titles["today"]
                        assert js("checklistRequests.at(-1).fields") == {
                            "id": item["id"],
                            "digest": item["digest"],
                        }
                        assert helper.snapshot() == baseline
                        click("#" + BASE + "cancel")
                        until(lambda: js(f"el('{BASE}body').hidden"), seconds=8)
                        assert helper.snapshot() == baseline
                        show()
                        assert js(f"el('{BASE}search').value===''&&el('{BASE}filter').value==='all'")
                        assert helper.snapshot() == baseline and len(helper.fixture.calls(f)) == before_model
                        click("#leave")
                        until(
                            lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=12
                        )
                        assert js(
                            f"el('{BASE}body').hidden&&!el('{BASE}body').textContent.includes({json.dumps(titles['today'])})"
                        )
                    mark(label.lower() + "-actual-date-filter-search-and-exact-cancelled-review")
            assert not outbound.call_count
    finally:
        for helper, _, _, _ in fixtures:
            helper.doCleanups()

    marker = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
    assert len(marker) == 1 and marker[0]["verified_closed"] and marker[0]["body_state"] == "completed"
    assert frozen == hashes(OWN)
    shared_end = hashes(SHARED)
    mark(
        "closed",
        complete=True,
        source_unchanged=True,
        shared_source_unchanged=common == shared_end,
        shared_source_end_sha256=shared_end,
        owned_browser_closed=True,
        model_calls_after_seed=0,
        filter_search_wire_requests=0,
        checklist_mutations_after_seed=0,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
