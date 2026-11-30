"""Actual authenticated Chrome exact scheduled local reminder replacement; no network."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch
from test_pilot_studio_reminder_replace import ReminderReplacementTests, NEW, OLD_TEXT, NEW_TEXT
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
PATHS = [
    "ops/test_voice_studio_reminder_replace.py",
    "prototype/tests/test_pilot_studio_reminder_replace.py",
] + [
    "prototype/imperium/pilot/" + p
    for p in (
        "studio_reminder_replace.py",
        "studio_reminders.py",
        "studio_reminder_entry.py",
        "studio_reminder_snooze.py",
        "store.py",
        "engine.py",
        "local_voice.py",
        "local_review.py",
        "revisions.py",
        "voice_conversation.py",
        "voice_lab/studio.js",
        "voice_lab/voice.js",
        "voice_lab/reminder-entry-panel.js",
        "voice_lab/index.html",
        "voice_lab/studio.css",
    )
]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)

    def hashes():
        return {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in PATHS}

    frozen = hashes()
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "source_sha256": frozen,
        "stages": [],
        "evidence": "Actual authenticated Chrome and durable local reminder journal; no external provider, model or carrier.",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = ReminderReplacementTests()
    f.setUp()
    f.f.session.close()
    before = deepcopy(f.f.http.calls)
    try:
        with (
            patch("requests.Session.send", side_effect=AssertionError("real network")),
            patch.object(f.f.model, "respond", side_effect=AssertionError("model called")),
            room(f.f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-reminder-replace-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ),
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=f"Date.now=()=>{int(f.f.now * 1000)};")
            rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!el('studio-onboarding').hidden"):
                click("#setup-skip")
            js(
                "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.reviews=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)reviews.push(v.review)}catch{}})"
            )
            click('[data-workspace-destination="activity"]')
            until(
                lambda: js("!el('studio-reminders-panel').hidden&&!el('studio-reminder-manage').disabled"),
                seconds=20,
            )
            click("#studio-reminder-manage")
            row = f"[...el('studio-reminder-saved').querySelectorAll('li')].find(x=>x.dataset.actionId==={json.dumps(f.original)})"
            expr = f"({row})?.querySelectorAll('button')"
            until(lambda: js(f"[...({expr}||[])].some(b=>b.textContent==='Edit reminder')"), seconds=20)
            js(f"[...{expr}].find(b=>b.textContent==='Edit reminder').click()")
            panel = "#studio-reminder-entry-panel"
            until(lambda: js(f"!!document.querySelector('{panel} input[type=time]')"))
            assert js(
                f"document.querySelector('{panel} input[type=date]').value==='2026-11-16'&&document.querySelector('{panel} input[type=time]').value=== '10:05'&&document.querySelector('{panel} textarea').value==={json.dumps(OLD_TEXT)}"
            )
            assert f.row(f.original) == f.old
            shot("01-edit-old-scheduled-reminder")
            js(
                f"document.querySelector('{panel} input[type=time]').value='10:10';document.querySelector('{panel} textarea').value={json.dumps(NEW_TEXT)};for(const e of document.querySelectorAll('{panel} input,{panel} textarea'))e.dispatchEvent(new Event('input',{{bubbles:true}}))"
            )
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("el('studio-reminder-entry-panel').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("02-mobile-edit-replacement")
            rpc("Emulation.clearDeviceMetricsOverride")
            js(
                f"[...document.querySelectorAll('{panel} button')].find(b=>b.textContent==='Check time').click()"
            )
            until(
                lambda: js(
                    f"[...document.querySelectorAll('{panel} button')].some(b=>b.textContent==='Request exact review')"
                )
            )
            assert f.row(f.original) == f.old
            js(
                f"[...document.querySelectorAll('{panel} button')].find(b=>b.textContent==='Request exact review').click()"
            )
            until(
                lambda: js(
                    "reviews.some(r=>r.replacement?.version==='studio-reminder-replace-v1')&&document.querySelector('.action-controls button.primary')?.textContent==='Approve reminder replacement'&&!document.querySelector('.action-controls button.primary').disabled"
                ),
                seconds=25,
            )
            rv = js("reviews.at(-1)")
            a = rv["action_id"]
            assert (
                rv["arguments"] == {"at": NEW, "text": NEW_TEXT}
                and rv["replacement"]["original_action_id"] == f.original
                and rv["replacement"]["original_text"] == OLD_TEXT
            )
            assert (
                f.row(f.original) == f.old
                and f.row(a) is None
                and f.store.task(a)["state"] == "proposed"
                and f.f.http.calls == before
            )
            assert js(
                f"el('studio-action-region').innerText.includes({json.dumps(OLD_TEXT)})&&el('studio-action-region').innerText.includes({json.dumps(NEW_TEXT)})"
            )
            shot("03-exact-old-and-new-separate-approval")
            mark(
                "literal existing reminder date/time/text, editable draft, exact old and new separate approval; no effect before approval"
            )
            click(".action-controls button.primary")
            until(lambda: f.store.task(a)["state"] == "verified", seconds=25)
            f.complete(a)
            assert f.f.http.calls == before
            until(lambda: js("studioActionReview?.terminal==='verified'&&!pending"), seconds=20)
            click('[data-workspace-destination="activity"]')
            if js("el('studio-reminder-manage').getAttribute('aria-expanded')!=='true'"):
                click("#studio-reminder-manage")
            until(lambda: js(f"({row})?.querySelector('.task-state')?.textContent==='Replaced'"), seconds=20)
            assert js(
                f"[...el('studio-reminder-saved').querySelectorAll('li')].some(x=>x.dataset.actionId==={json.dumps(a)}&&x.querySelector('.task-state').textContent==='Scheduled')"
            )
            shot("04-verified-new-and-retired-old")
            mark(
                "one saved future replacement, exact old marked replaced, historical original receipt immutable",
                active_schedule_count=1,
                mobile_no_horizontal_overflow=True,
            )
            click("#leave")
            until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
        owned = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(owned) == 1 and owned[0]["verified_closed"] and owned[0]["body_state"] == "completed"
        assert hashes() == frozen
        mark("closed", complete=True, source_unchanged=True, owned_browser_closed=True)
    finally:
        f.doCleanups()
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))
