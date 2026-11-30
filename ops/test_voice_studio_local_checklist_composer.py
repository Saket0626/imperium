"""Actual authenticated Chrome for exact composer-to-local-checklist review."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from test_pilot_studio_local_plan import StudioLocalPlanTests
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
BASE = "studio-local-checklist-"
SOURCES = (
    "ops/test_voice_studio_local_checklist_composer.py",
    "ops/test_studio_local_checklist_ui.mjs",
    "prototype/imperium/pilot/studio_local_checklist.py",
    "prototype/imperium/pilot/voice_lab/index.html",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "prototype/imperium/pilot/voice_lab/studio.js",
    "prototype/imperium/pilot/voice_lab/local-checklist-panel.js",
    "prototype/imperium/pilot/voice_lab/studio.css",
    "prototype/imperium/pilot/local_voice.py",
)


def hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    pinned = hashes()
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "source_sha256": pinned,
        "stages": [],
        "evidence": "Actual authenticated Chrome, disposable owner, real local SQLite, no human listening",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    fixtures = []
    try:
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
        ) as outbound:
            for offline in (False, True):
                helper = StudioLocalPlanTests()
                helper.setUp()
                fixtures.append(helper)
                f = helper.owner(offline=offline)
                f.session.close()
            with browser(chrome, output, profile_prefix="vance-checklist-composer-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ):
                for offline, helper in zip((False, True), fixtures, strict=True):
                    f = helper.f
                    label = "offline" if offline else "normal"
                    baseline = helper.snapshot()
                    initial_calls = len(helper.fixture.calls(f))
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
                            window.checklistFrames=[];window.checklistRequests=[];window.textRequests=[];
                            window.holdNextBrowse=false;window.heldBrowse=null;
                            ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type?.startsWith('studio-local-checklist-'))checklistFrames.push(v)}catch{}});
                            window.originalSocketSend=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type?.startsWith('studio-local-checklist-'))checklistRequests.push(v);if(v.type==='text')textRequests.push(v);
                              if(v.type==='studio-local-checklist-browse'&&holdNextBrowse){holdNextBrowse=false;heldBrowse=raw;return;}}catch{}return originalSocketSend.call(this,raw)};
                            true""")
                        until(
                            lambda: js(
                                "!el('studio-local-checklist').hidden&&!el('studio-local-checklist-open').disabled"
                            ),
                            seconds=12,
                        )

                        def fill(text):
                            js(
                                f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                            )

                        def submit(text):
                            fill(text)
                            click("#send")

                        def editor():
                            until(lambda: js(f"!!el('{BASE}editor')&&!el('{BASE}body').hidden"), seconds=10)

                        # A delayed host browse must not consume a subsequently edited composer.
                        js("holdNextBrowse=true;true")
                        old = "Add Pack notebook to my local checklist for tomorrow"
                        submit(old)
                        assert js("heldBrowse!==null") and js("el('text').value") == old
                        assert not js(f"!!el('{BASE}editor')")
                        replacement = "Keep this unrelated unsent draft."
                        fill(replacement)
                        assert js("el('text').value") == replacement
                        delayed_raw = js("heldBrowse")
                        delayed_id = json.loads(delayed_raw)["request"]
                        js("originalSocketSend.call(ws,heldBrowse);heldBrowse=null;true")
                        until(
                            lambda: js(f"checklistFrames.some(v=>v.request==={json.dumps(delayed_id)})"),
                            seconds=10,
                        )
                        assert js("el('text').value") == replacement
                        assert not js(f"!!el('{BASE}editor')") and helper.snapshot() == baseline

                        invalid = 'Add "Café report" to my local checklist on 2027-02-29'
                        before_invalid = js("checklistRequests.length")
                        submit(invalid)
                        assert js("el('text').value") == invalid
                        assert "Nothing was saved" in js(
                            "el('studio-local-checklist-composer-status').textContent"
                        )
                        assert js("checklistRequests.length") == before_invalid

                        if offline:
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=390,
                                height=844,
                                deviceScaleFactor=1,
                                mobile=False,
                            )
                        title = "Prepare café report <draft>"
                        request = f'Please add "{title}" to my local checklist for tomorrow'
                        submit(request)
                        editor()
                        assert js(f"el('{BASE}title').value") == title
                        assert js(f"el('{BASE}due').value") == "2026-11-17"
                        assert js("el('text').value") == ""
                        assert "Nothing has been saved" in js(f"el('{BASE}status').textContent")
                        assert helper.snapshot() == baseline and not js(f"!!el('{BASE}confirm')")
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        # Verify the product scrolled the actual editor into view,
                        # rather than staging a screenshot after resizing.
                        until(
                            lambda: js(
                                f"el('{BASE}title').getBoundingClientRect().top>0&&el('{BASE}title').getBoundingClientRect().bottom<innerHeight"
                            ),
                            seconds=8,
                        )
                        shot(label + "-composer-prefilled-local-checklist")

                        click("#" + BASE + "preview")
                        until(lambda: js(f"!!el('{BASE}confirm')&&!el('{BASE}confirm').disabled"), seconds=10)
                        review = js("checklistFrames.at(-1).review")
                        assert review["before"] is None and review["after"]["title"] == title
                        assert review["after"]["due_date"] == "2026-11-17"
                        assert helper.snapshot() == baseline
                        fill("Independent unsent draft while reviewing")
                        click("#" + BASE + "cancel")
                        assert js("el('text').value") == "Independent unsent draft while reviewing"
                        assert helper.snapshot() == baseline
                        assert not js("checklistRequests.some(v=>v.type==='studio-local-checklist-confirm')")
                        mark(label + "-exact-relative-date-prefill-and-cancel")

                        # A second explicit entry is edited and separately reviewed before its only write.
                        submitted_title = "Buy spare batteries"
                        final_title = "Buy AA spare batteries"
                        submit(f"Add {submitted_title} to my local checklist on 2028-02-29")
                        editor()
                        assert js(f"el('{BASE}title').value") == submitted_title
                        js(f"el('{BASE}title').value={json.dumps(final_title)};true")
                        click("#" + BASE + "preview")
                        until(lambda: js(f"!!el('{BASE}confirm')&&!el('{BASE}confirm').disabled"), seconds=10)
                        review = js("checklistFrames.at(-1).review")
                        assert review["after"]["title"] == final_title
                        assert review["after"]["due_date"] == "2028-02-29"
                        assert helper.snapshot() == baseline
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        shot(label + "-composer-exact-checklist-review")
                        if offline:
                            rpc("Emulation.clearDeviceMetricsOverride")
                        click("#" + BASE + "confirm")
                        until(
                            lambda: js(
                                f"checklistFrames.at(-1)?.result?.status==='created'&&el('{BASE}body').hidden"
                            ),
                            seconds=10,
                        )
                        current = helper.snapshot()
                        checklist_rows = current.pop("checklist")
                        baseline_other = dict(baseline)
                        old_checklist = baseline_other.pop("checklist")
                        assert len(checklist_rows) == len(old_checklist) + 1 and current == baseline_other
                        row = checklist_rows[-1]
                        assert row[2:6] == (1, final_title, "2028-02-29", "open"), row
                        assert (
                            js(
                                "checklistRequests.filter(v=>v.type==='studio-local-checklist-confirm').length"
                            )
                            == 1
                        )
                        assert (
                            js("textRequests.length") == 0 and len(helper.fixture.calls(f)) == initial_calls
                        )
                        mark(label + "-edited-separate-review-one-local-save")

                        if not offline:
                            submit("Company on workshop")
                            until(lambda: js("el('studio-local-checklist').hidden"), seconds=10)
                            denied = "Add Private item to my local checklist"
                            before_private = js("checklistRequests.length")
                            before_text = js("textRequests.length")
                            submit(denied)
                            assert js("el('text').value") == denied
                            assert "unavailable" in js(
                                "el('studio-local-checklist-composer-status').textContent"
                            )
                            assert js("checklistRequests.length") == before_private
                            assert js("textRequests.length") == before_text
                            assert helper.snapshot()["checklist"] == checklist_rows
                            mark("company-private-denial-keeps-draft-no-browse-or-model")
                            submit("Company off")
                            until(lambda: js("!el('studio-local-checklist').hidden"), seconds=10)
                        click("#leave")
                        until(
                            lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=12
                        )
            assert not outbound.call_count
    finally:
        for helper in fixtures:
            helper.doCleanups()
    marker = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
    assert len(marker) == 1 and marker[0]["verified_closed"] and marker[0]["body_state"] == "completed"
    assert hashes() == pinned
    mark(
        "closed",
        complete=True,
        source_unchanged=True,
        owned_browser_closed=True,
        normal_and_offline_confirmed_local_writes=2,
        model_calls_before_company_control=0,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
