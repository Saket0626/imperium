"""Actual authenticated Chrome private email draft save, reopen, edit and reviewed fixture send."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch
from test_pilot_local_review import LocalReviewTests
from test_pilot_studio_mail_drafts import EDIT
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
PATHS = ["ops/test_voice_studio_mail_drafts.py", "prototype/tests/test_pilot_studio_mail_drafts.py"] + [
    "prototype/imperium/pilot/" + p
    for p in (
        "studio_mail_drafts.py",
        "google.py",
        "store.py",
        "engine.py",
        "local_voice.py",
        "local_review.py",
        "voice_conversation.py",
        "revisions.py",
        "voice_lab/studio.js",
        "voice_lab/voice.js",
        "voice_lab/mail-drafts-panel.js",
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
        "evidence": "Actual authenticated Chrome, disposable owner SQLite and verified fixture Gmail MIME; no real provider.",
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = LocalReviewTests()
    f.setUp()
    f.session.close()
    f.model.plan = {
        "reply": "",
        "action": {
            "name": "gmail.send",
            "arguments": {
                "to": "recipient@example.test",
                "subject": "Pilot check",
                "body": "Hello from the pilot.",
            },
        },
    }

    def sql_row():
        with f.store.read_db() as db:
            value = db.execute("SELECT * FROM studio_mail_drafts").fetchone()
            return dict(value) if value else None

    try:
        with (
            patch("requests.Session.send", side_effect=AssertionError("real network")),
            browser(chrome, output, profile_prefix="vance-local-mail-drafts-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ),
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=f"Date.now=()=>{int(f.now * 1000)};")

            def enter(lab):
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
                    "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.reviews=[];window.drafts=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)reviews.push(v.review);if(v.type.startsWith('studio-mail-drafts-'))drafts.push(v)}catch{}})"
                )

            def button(label, root="#studio-mail-drafts"):
                expr = f"[...document.querySelectorAll('{root} button')].find(b=>b.textContent==={json.dumps(label)})"
                until(lambda: js(f"!!({expr})&&!({expr}).disabled"), seconds=20)
                js(f"({expr}).click()")

            def show_shelf():
                click('[data-workspace-destination="activity"]')
                until(
                    lambda: js(
                        "!el('studio-mail-drafts-control').hidden&&!el('studio-mail-drafts-open').disabled"
                    ),
                    seconds=20,
                )
                if js("el('studio-mail-drafts').hidden"):
                    click("#studio-mail-drafts-open")
                until(
                    lambda: (
                        js("drafts.some(v=>v.type==='studio-mail-drafts-browse'&&v.result)")
                        or js("el('studio-mail-drafts').innerText.includes('Local draft')")
                    ),
                    seconds=20,
                )

            with room(f.pilot) as lab:
                enter(lab)
                text = 'Send an email to recipient@example.test with subject "Pilot check" and body "Hello from the pilot."'
                js(f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input'))")
                click("#send")
                until(
                    lambda: js(
                        "reviews.some(r=>r.operation==='gmail.send'&&r.save_draft_available===true)&&[...document.querySelectorAll('.action-controls button')].some(b=>b.textContent==='Save draft for later'&&!b.disabled)"
                    ),
                    seconds=25,
                )
                original = js("reviews.at(-1)")
                source = original["action_id"]
                assert f.store.task(source)["state"] == "proposed" and not f.http.calls
                shot("01-eligible-exact-unsent-review")
                button("Save draft for later", ".action-controls")
                until(lambda: f.store.task(source)["state"] == "cancelled", seconds=20)
                row = sql_row()
                assert (
                    row["source_action_id"] == source
                    and json.loads(row["payload"]) == original["arguments"]
                    and not f.http.calls
                )
                until(lambda: js("el('studio-mail-drafts').innerText.includes('Pilot check')"), seconds=20)
                shot("02-saved-local-draft-no-send")
                mark(
                    "exact eligible unapproved source atomically retired and owner-local plaintext draft saved; zero provider calls"
                )
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
            with (
                patch.object(f.model, "respond", side_effect=AssertionError("draft review used model")),
                room(f.pilot) as lab,
            ):
                enter(lab)
                show_shelf()
                button("Open draft")
                button("Edit draft")
                assert js(
                    "document.querySelector('#studio-mail-drafts input[type=email]').value==='recipient@example.test'"
                )
                js(
                    f"(()=>{{const root=el('studio-mail-drafts'),fields=root.querySelectorAll('input,textarea');[...fields].forEach((e,i)=>e.value={json.dumps([EDIT['to'], EDIT['subject'], EDIT['body']])}[i]);}})()"
                )
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('studio-mail-drafts').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth+2")
                shot("03-mobile-edit-exact-draft")
                rpc("Emulation.clearDeviceMetricsOverride")
                button("Save exact changes")
                until(lambda: sql_row()["revision"] == 2, seconds=20)
                assert json.loads(sql_row()["payload"]) == EDIT and not f.http.calls
                until(
                    lambda: js("el('studio-mail-drafts').innerText.includes('Local draft changes saved.')"),
                    seconds=20,
                )
                button("Request exact Gmail review")
                until(
                    lambda: js(
                        "reviews.some(r=>r.operation==='gmail.send')&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                    ),
                    seconds=25,
                )
                fresh = js("reviews.at(-1)")
                action = fresh["action_id"]
                assert (
                    action != source
                    and fresh["arguments"] == EDIT
                    and f.store.task(action)["state"] == "proposed"
                    and sql_row()["review_action_id"] == action
                    and not f.http.calls
                )
                shot("04-fresh-exact-literal-gmail-review")
                mark(
                    "fresh authenticated session reopened, CAS-edited literal recipient and message, new exact review independently prepared, still zero provider writes"
                )
                click(".action-controls button.primary")
                until(lambda: f.store.task(action)["state"] == "verified", seconds=25)
                assert f.http.send_count == 1
                mime = f.http.parsed("sent1")
                assert (
                    str(mime["To"]) == EDIT["to"]
                    and str(mime["Subject"]) == EDIT["subject"]
                    and mime.get_body().get_content().replace("\r\n", "\n").rstrip("\n") == EDIT["body"]
                )
                until(lambda: js("studioActionReview?.terminal==='verified'&&!pending"), seconds=20)
                show_shelf()
                until(
                    lambda: js("el('studio-mail-drafts').innerText.includes('Sent · verified')"), seconds=20
                )
                button("Open draft")
                assert js(
                    "![...el('studio-mail-drafts').querySelectorAll('button')].some(b=>b.textContent==='Request exact Gmail review')"
                )
                shot("05-verified-sent-draft-no-repeat")
                button("Delete local copy")
                button("Confirm delete")
                until(lambda: sql_row()["payload"] is None, seconds=20)
                assert f.store.task(action)["state"] == "verified" and f.http.send_count == 1
                shot("06-local-copy-deletion-keeps-action-receipt")
                mark(
                    "one exact independently verified Gmail fixture MIME after separate approval; sent draft cannot repeat and local plaintext deletion preserves historical receipt",
                    fixture_send_count=1,
                    mobile_no_horizontal_overflow=True,
                    model_calls_after_save=0,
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
