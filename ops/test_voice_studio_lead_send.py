"""Actual authenticated Chrome exact owner lead follow-up; disposable Gmail fixture."""

import argparse
from pathlib import Path
import json
from hashlib import sha256
from unittest.mock import patch
from test_pilot_studio_lead_send import LeadSendTests
from test_voice_studio_reminders import room
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until

ROOT = Path(__file__).resolve().parents[1]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    files = [
        ROOT / "prototype/imperium/pilot" / p
        for p in (
            "studio_lead_send.py",
            "studio_lead_followup.py",
            "store.py",
            "engine.py",
            "local_voice.py",
            "local_review.py",
            "voice_conversation.py",
            "revisions.py",
            "voice_lab/lead-followup-panel.js",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
        )
    ]
    pins = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}
    report = {"complete": False, "spend": 0, "real_provider_calls": 0, "stages": [], "source_sha256": pins}

    def mark(stage, **data):
        report["stages"].append(stage)
        report.update(data)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = LeadSendTests()
    f.setUp()
    f.session.close()
    try:
        with (
            patch("requests.Session.send", side_effect=AssertionError("no real network")),
            patch.object(f.f.model, "respond", side_effect=AssertionError("no model")),
        ):
            with browser(chrome, output, profile_prefix="vance-lead-send-chrome-") as (rpc, js, click, shot):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=f"Date.now=()=>{int(f.f.now * 1000)};")
                with room(f.pilot) as lab:
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"),
                        seconds=25,
                    )
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js("""el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));
                    window.frames=[];window.replies=[];const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type.startsWith('studio-lead-followup')||v.type==='local-review')frames.push(v)}catch{}return original.call(this,data);};ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)replies.push(v.review)}catch{}});""")
                    until(
                        lambda: js("document.body.dataset.stage==='room'&&!el('send').disabled"), seconds=25
                    )

                    def button(label, root):
                        expr = f"[...document.querySelectorAll('{root} button')].find(b=>b.textContent==={json.dumps(label)})"
                        until(lambda: js(f"!!({expr})&&!({expr}).disabled"), seconds=15)
                        js(f"({expr}).click()")

                    def queue():
                        click('[data-workspace-destination="activity"]')
                        click("#studio-lead-queue-open")
                        until(lambda: js("!!document.querySelector('.lead-followup-open')"))

                    def review():
                        click(".lead-followup-open")
                        until(lambda: js("!!document.querySelector('.lead-followup-form textarea')"))
                        js(
                            f"document.querySelector('.lead-followup-form input').value={json.dumps(f.payload['subject'])};document.querySelector('.lead-followup-form textarea').value={json.dumps(f.payload['body'])}"
                        )
                        button("Review draft", ".lead-followup-form")
                        until(
                            lambda: js(
                                "document.querySelector('.lead-followup-form button.primary')?.textContent==='Copy draft'"
                            )
                        )
                        assert f.f.http.calls == []
                        assert js(
                            "document.querySelector('.lead-followup-literal').textContent.includes('Literal <b>quote</b>')&&!document.querySelector('.lead-followup-literal b')"
                        )

                    queue()
                    review()
                    shot("lead-draft-desktop")
                    button("Cancel", ".lead-followup-form")
                    assert js("!document.querySelector('.lead-followup-form')")
                    with f.store.read_db() as db:
                        assert db.execute("SELECT count(*) FROM lead_actions").fetchone()[0] == 0
                    mark("draft_cancel_without_tasks")
                    review()
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    shot("lead-draft-mobile")
                    button("Prepare Gmail review", ".lead-followup-form")
                    until(
                        lambda: js(
                            "[...el('studio-action-region').querySelectorAll('button')].some(b=>b.textContent==='Approve exact action'&&!b.disabled)"
                        ),
                        seconds=20,
                    )
                    assert f.f.http.calls == []
                    with f.store.read_db() as db:
                        action = db.execute("SELECT task_id FROM lead_actions").fetchone()[0]
                    task = f.store.task(action)
                    assert (
                        task["state"] == "proposed"
                        and task["args"]["arguments"] == f.payload
                        and task["args"]["approval_required"] is True
                    )
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    shot("lead-exact-review-mobile")
                    mark("separate_durable_exact_proposal", mobile_no_overflow=True)
                    button("Approve exact action", "#studio-action-region")
                    until(
                        lambda: f.store.task(action)["state"] in ("verified", "failed", "uncertain"),
                        seconds=15,
                    )
                    assert f.store.task(action)["state"] == "verified", f.store.task(action)["error"]
                    until(
                        lambda: js(
                            "el('studio-action-region').textContent.includes('verified')||el('studio-action-region').textContent.includes('Verified')"
                        ),
                        seconds=15,
                    )
                    assert f.f.http.send_count == 1
                    mail = f.f.http.parsed("sent1")
                    assert (
                        str(mail["To"]) == f.payload["to"]
                        and str(mail["Subject"]) == f.payload["subject"]
                        and mail.get_body().get_content().replace("\r\n", "\n").strip() == f.payload["body"]
                    )
                    assert f.store.task(action)["result"]["verified"] is True
                    shot("lead-verified-mobile")
                    mark("fixture_mime_and_readback", fixture_send_count=1)
                    click('[data-workspace-destination="activity"]')
                    if js("el('studio-lead-queue-panel').hidden"):
                        click("#studio-lead-queue-open")
                    until(
                        lambda: js(
                            "el('studio-lead-queue-content').textContent.includes('Verified')||el('studio-lead-queue-content').textContent.includes('verified')"
                        ),
                        seconds=15,
                    )
                    assert js("!document.querySelector('.lead-followup-open')")
                    assert f.f.http.send_count == 1
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=15)
        f.f.assert_no_carrier()
        assert pins == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert (
            len(markers) == 1
            and markers[0]["verified_closed"] is True
            and markers[0]["body_state"] == "completed"
        ), markers
        if markers[0]["mechanism"] == "windows-child-job":
            assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
        mark("closed", complete=True, one_linked_action=True)
        return report
    finally:
        f.doCleanups()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))
