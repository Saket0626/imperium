"""Actual reviewed local reminder, exact smooth buffered work narration."""

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_voice_studio_presentation import room, journal
from test_voice_studio_smooth_playback import OBSERVE
from test_voice_studio_spoken_wait import FixturePocket
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "prototype/imperium/pilot/voice_lab/index.html",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "prototype/imperium/pilot/local_voice.py",
)
INSTRUMENT = (
    OBSERVE
    + r""";
(()=>{qa.workBuffers=[];const original=window.fetch;window.fetch=async function(url,...args){const p=new URL(String(url),location.href);const grant=p.searchParams.get('work_grant');const row=p.pathname==='/speech'&&typeof grant==='string'&&/^[a-f0-9]{32}$/.test(grant)?{generation:Number(p.searchParams.get('generation')),start:Number(p.searchParams.get('start')),end:Number(p.searchParams.get('end')),status:null,exactGrant:true}:null;if(row)qa.workBuffers.push(row);const response=await original.call(this,url,...args);if(row)row.status=response.status;return response;};})();
"""
)


def source_hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "physical_hearing": False,
        "source_sha256": source_hashes(),
        "stages": [],
    }
    text = "Check the telescope lens"
    at = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(microsecond=0).isoformat()

    class Model:
        def __init__(self):
            self.calls = 0

        def respond(self, **_):
            self.calls += 1
            return {
                "reply": "",
                "action": {"name": "reminder.create", "arguments": {"at": at, "text": text}},
            }, {"total_tokens": 1}

    renderer = FixturePocket()
    model = Model()
    try:
        with TemporaryDirectory(prefix="vance-smooth-work-") as folder:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register(
                "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                model,
                "owner",
                daily_model_calls=10,
                allow_local_only=True,
            )
            try:
                with (
                    patch(
                        "requests.Session.send", side_effect=AssertionError("unexpected provider")
                    ) as outbound,
                    room(pilot, renderer, report) as lab,
                    browser(chrome, output, profile_prefix="vance-smooth-work-chrome-") as (
                        rpc,
                        js,
                        click,
                        screenshot,
                    ),
                ):
                    rpc("Page.addScriptToEvaluateOnNewDocument", source=INSTRUMENT)
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=20,
                    )
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    until(
                        lambda: js("!el('smooth-playback-option').hidden&&!el('smooth-playback').disabled"),
                        seconds=12,
                    )
                    rpc(
                        "Runtime.evaluate",
                        expression="window.VancePcmSpeech.prepare()",
                        userGesture=True,
                        returnByValue=True,
                    )
                    until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)
                    click("#smooth-playback")
                    js(
                        "el('speak-work').checked=true;el('speak-work').dispatchEvent(new Event('change'));true"
                    )
                    assert js("smoothPlayback&&el('speak').checked&&el('neural').checked")
                    q = f'Remind me at {at} with exact reminder text "{text}".'
                    js(f"el('text').value={json.dumps(q)};true")
                    click("#send")
                    until(
                        lambda: js(
                            "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                        ),
                        seconds=15,
                    )
                    try:
                        until(
                            lambda: any(
                                row["state"] == "played" for row in journal(store, lab.session.id)["turns"]
                            ),
                            seconds=15,
                        )
                    except TimeoutError:
                        report["primary_diagnostic"] = {
                            "browser": js(
                                "({status:el('status').textContent,pending,playing:replyIsPlaying(),smoothPlayback,selected:stockVoiceState?.active,smoothHttp:qa.smoothHttp,smoothAudio:qa.smoothAudio,installed:qa.installed,media:qa.media,presentation:qa.presentationFrames,ack:qa.presentationAcks})"
                            ),
                            "journal": journal(store, lab.session.id)["turns"],
                            "renderer": renderer.records,
                        }
                        raise
                    baseline = journal(store, lab.session.id)["turns"]
                    action = baseline[-1]["action_id"]
                    assert action and store.task(action)["state"] == "proposed"
                    with store.read_db() as db:
                        assert db.execute("SELECT COUNT(*) FROM studio_reminders").fetchone()[0] == 0
                    assert js("qa.workBuffers.length===0")
                    report["stages"].append("smooth-proposal-no-work-before-exact-approval")
                    before = len(renderer.records)
                    calls = model.calls
                    stream = js("qa.media.length")
                    click(".action-controls button.primary")
                    until(
                        lambda: js(
                            "document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"
                        ),
                        seconds=15,
                    )
                    until(
                        lambda: js("workProgressTarget?.result===true&&!el('work-progress').hidden"),
                        seconds=15,
                    )
                    message = js("el('work-progress').textContent")
                    until(lambda: js("sample?.work_speech_complete===true&&!workAudioActive()"), seconds=15)
                    actual = js("qa.workBuffers")
                    records = renderer.records[before:]
                    assert len(actual) == 1 and actual[0] == {
                        "generation": baseline[-1]["generation"],
                        "start": 0,
                        "end": len(message),
                        "status": 200,
                        "exactGrant": True,
                    }, actual
                    assert (
                        len(records) == 1
                        and records[0]["kind"] == "buffered"
                        and records[0]["text"] == message
                        and js("qa.media.length") == stream
                    ), records
                    assert model.calls == calls and journal(store, lab.session.id)["turns"] == baseline
                    with store.read_db() as db:
                        saved = db.execute(
                            "SELECT r.action_id,r.state,t.state,json_extract(t.args,'$.arguments.text') FROM studio_reminders r JOIN tasks t ON t.id=r.action_id AND t.account_id=r.account_id"
                        ).fetchall()
                        assert [tuple(r) for r in saved] == [(action, "scheduled", "verified", text)]
                    assert (
                        store.task(action)["state"] == "verified"
                        and not outbound.called
                        and js("qa.requests===0")
                    )
                    screenshot("smooth-reviewed-work-result")
                    report.update(
                        buffered_work_ranges=actual,
                        work_playback_completed=True,
                        unchanged_primary_history=True,
                        saved_reminders=1,
                        additional_model_calls=0,
                        external_provider_calls=0,
                    )
                    report["stages"].append("exact-buffered-work-grant-same-verified-action-one-effect")
                    click("#leave")
                    until(lambda: js("closed"))
            finally:
                pilot.close()
    finally:
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = (
            len(markers) == 1
            and markers[0]["verified_closed"]
            and markers[0]["body_state"] == "completed"
            and markers[0]["after"]["active"] == 0
        )
        report["sources_unchanged"] = source_hashes() == report["source_sha256"]
        report["complete"] = len(report["stages"]) == 2 and all(
            report.get(k)
            for k in ("relay_closed", "relay_worker_closed", "chrome_closed", "sources_unchanged")
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
