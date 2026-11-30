"""Actual authenticated private offline export and real synthetic local JSON download."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.presence import _save_home_draft
from imperium.pilot.store import Store
from test_pilot_offline_owner import LocalModel, OfflineOwnerTests
from test_voice_studio_company_word_game import crew_room
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
FACT = "Exact favorite <literal> 第二行"
NOTE = "Exact handoff <img src=x>\n第二行"
OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaExport={in:[],out:[],states:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='studio-state')qaExport.states++;if(v.type==='studio-private-context-export-result')qaExport.in.push({request:v.request,status:v.result?.status});});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='studio-private-context-export')qaExport.out.push({operation:v.operation,selected:v.selected?.length||0});}return super.send(data);}};})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / v
        for v in (
            "studio_private_export.py",
            "local_voice.py",
            "offline_owner.py",
            "studio_offline_handoff.py",
            "voice_lab/private_context_export.js",
            "voice_lab/voice.js",
            "voice_lab/index.html",
            "voice_lab/studio.css",
        )
    ]
    hashes = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
    report = {"complete": False, "spend": 0, "stages": [], "source_sha256": hashes}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    case = OfflineOwnerTests()
    case.setUp()
    f = case.f
    try:
        case.build_offline()
        case.session.close()
        f.pilot.sms_adapter = None

        def journal():
            with f.store.read_db() as db:
                return "\n".join(db.iterdump())

        with (
            TemporaryDirectory(prefix="vance-export-download-") as folder,
            patch(
                "requests.Session.send", side_effect=AssertionError("external provider forbidden")
            ) as outbound,
            browser(chrome, output, profile_prefix="vance-private-export-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ),
        ):
            downloads = Path(folder)
            rpc("Page.setDownloadBehavior", behavior="allow", downloadPath=str(downloads))
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

            def connect(lab):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof el==='function'"
                    ),
                    seconds=25,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js(
                    "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-private-export-panel').closest('details').open=true"
                )
                until(lambda: js("!el('send').disabled"))

            def refresh():
                state = js("qaExport.states")
                js("studioRefresh()")
                until(lambda: js(f"qaExport.states>{state}"))

            def turn(lab, text):
                until(lambda: js("!el('send').disabled"))
                js(
                    f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")
                until(
                    lambda: lab.session is not None and not lab.session.busy and lab.session.reply is None,
                    seconds=20,
                )
                until(lambda: js("!el('send').disabled"))
                refresh()

            def empty():
                return js(
                    "el('studio-private-export-selection').hidden&&!el('studio-private-export-list').textContent&&el('studio-private-export-download').disabled"
                )

            def hidden():
                return empty() and js(
                    "el('studio-private-export-panel').hidden&&el('studio-private-export-inspect').disabled"
                )

            def inspect():
                js("el('studio-private-export-panel').closest('details').open=true")
                until(
                    lambda: js(
                        "!el('studio-private-export-panel').hidden&&!el('studio-private-export-inspect').disabled"
                    )
                )
                click("#studio-private-export-inspect")
                until(
                    lambda: js(
                        "!el('studio-private-export-selection').hidden&&qaExport.in.at(-1)?.status==='inspected'"
                    )
                )

            def choose(label):
                target = f"[...el('studio-private-export-list').querySelectorAll('label')].find(e=>e.textContent.includes({json.dumps(label)})).querySelector('input')"
                js(f"{target}.click();true")
                assert js(f"{target}.checked")

            def gesture_download():
                rpc(
                    "Runtime.evaluate",
                    expression="el('studio-private-export-download').click()",
                    userGesture=True,
                    returnByValue=True,
                )

            def leave():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()

            with room(case.pilot) as lab:
                connect(lab)
                assert hidden()
                turn(lab, "Company on personal")
                turn(lab, "Remember personal-only: Never export outside personal")
                turn(lab, "Company on habitat")
                turn(lab, "Remember favorite: " + FACT)
                turn(lab, "Remember unselected: Should remain unselected")
                until(lambda: js("!el('studio-offline-handoff-inspect').disabled"))
                click("#studio-offline-handoff-inspect")
                until(lambda: js("!el('studio-offline-handoff-body').hidden"))
                click("#studio-offline-handoff-new")
                for field, value in (("subject", "Message home"), ("text", NOTE)):
                    js(
                        f"{{const e=el('studio-offline-handoff-{field}');e.value={json.dumps(value)};e.dispatchEvent(new Event('input',{{bubbles:true}}));}}"
                    )
                click("#studio-offline-handoff-save")
                until(
                    lambda: js(
                        "el('studio-offline-handoff-status').textContent==='Saved locally. Nothing is queued or sent.'"
                    )
                )
                click("#studio-offline-handoff-close")
                with f.store.db() as db:
                    db.execute(
                        "INSERT INTO company_facts VALUES(?,?,?,?,?,?)",
                        (
                            f.account,
                            "habitat",
                            "unproven",
                            "Not an owner fact",
                            "provider-fixture",
                            f.store.clock(),
                        ),
                    )
                    _save_home_draft(
                        db,
                        f.account,
                        "habitat",
                        "connected-fixture",
                        {
                            "to": "hidden@example.test",
                            "subject": "Connected draft sentinel",
                            "body": "Never export",
                        },
                        f.store.clock(),
                    )
                f.store.remember(
                    f.account, "normal-only", "Do not expose normal", "fixture", owner_explicit=True
                )
                refresh()
                before = journal()
                inspect()
                assert js(
                    "el('studio-private-export-list').querySelectorAll('input').length===3&&el('studio-private-export-download').disabled&&![...el('studio-private-export-list').querySelectorAll('input')].some(x=>x.checked)"
                )
                choose("favorite")
                choose("Message home")
                assert js(
                    f"[...el('studio-private-export-list').querySelectorAll('pre:not([hidden])')].map(x=>x.textContent).includes({json.dumps(FACT)})&&[...el('studio-private-export-list').querySelectorAll('pre:not([hidden])')].map(x=>x.textContent).includes({json.dumps(NOTE)})&&!el('studio-private-export-panel').querySelector('img,script')"
                )
                js("el('studio-private-export-panel').scrollIntoView({block:'center'})")
                screenshot("private-export-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=568,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('studio-private-export-download').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&el('studio-private-export-download').getBoundingClientRect().height>=44"
                )
                screenshot("private-export-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                assert not list(downloads.iterdir())
                gesture_download()
                until(
                    lambda: js(
                        "el('studio-private-export-status').textContent.includes('Local download requested')"
                    )
                )
                file = until(lambda: next(iter(downloads.glob("*.json")), None), seconds=15)
                assert not list(downloads.glob("*.crdownload"))
                payload = json.loads(file.read_text(encoding="utf8"))
                assert (
                    set(payload) == {"version", "context", "exported_at", "records"}
                    and payload["context"] == "habitat"
                    and len(payload["records"]) == 2
                )
                assert {r["kind"] for r in payload["records"]} == {"fact", "note"}
                fact = next(r for r in payload["records"] if r["kind"] == "fact")
                note = next(r for r in payload["records"] if r["kind"] == "note")
                assert (
                    fact["name"] == "favorite"
                    and fact["content"] == FACT
                    and set(fact) == {"kind", "name", "content", "saved_at", "provenance"}
                )
                assert (
                    note["subject"] == "Message home"
                    and note["body"] == NOTE
                    and set(note) == {"kind", "subject", "body", "saved_at", "provenance"}
                )
                assert not any(
                    s in file.read_text(encoding="utf8")
                    for s in (
                        "unselected",
                        "personal-only",
                        "normal-only",
                        "Connected draft sentinel",
                        "unproven",
                        "hidden@example.test",
                    )
                )
                assert journal() == before and js(
                    "qaExport.out.map(x=>x.operation).join(',')==='inspect,download'"
                )
                mark(
                    "explicit-selected-exact-real-local-json-download-no-journal-mobile",
                    download_sha256=sha256(file.read_bytes()).hexdigest(),
                    download_record_count=2,
                    download_bytes=file.stat().st_size,
                )

                with f.store.db() as db:
                    db.execute(
                        "UPDATE studio_offline_handoff SET body='Changed concurrent note',revision=revision+1 WHERE account_id=? AND context='habitat'",
                        (f.account,),
                    )
                gesture_download()
                until(
                    lambda: js(
                        "qaExport.in.at(-1).status==='changed'&&el('studio-private-export-status').textContent.includes('changed')"
                    )
                )
                assert empty() and len(list(downloads.glob("*.json"))) == 1
                inspect()
                choose("favorite")
                js(
                    "Object.defineProperty(document,'hidden',{value:true,configurable:true});Object.defineProperty(document,'visibilityState',{value:'hidden',configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
                )
                assert hidden()
                js(
                    "delete document.hidden;delete document.visibilityState;document.dispatchEvent(new Event('visibilitychange'))"
                )
                assert empty()
                inspect()
                choose("favorite")
                turn(lab, "Company on personal")
                assert empty()
                inspect()
                assert js(
                    "el('studio-private-export-list').querySelectorAll('input').length===1&&el('studio-private-export-list').textContent.includes('personal-only')&&!el('studio-private-export-list').textContent.includes('favorite')"
                )
                click("#priority")
                until(hidden)
                turn(lab, "Resume company")
                assert empty()
                turn(lab, "Company on drycrew")
                assert hidden()
                turn(lab, "Company on habitat")
                leave()
                mark("stale-selected-no-second-file-hidden-private-scope-priority-drycrew-end")

            with room(f.pilot) as lab:
                connect(lab)
                assert hidden()
                turn(lab, "Company on habitat")
                assert hidden()
                leave()
                mark("connected-owner-excluded")

            with room(case.pilot) as lab:
                connect(lab)
                inspect()
                choose("favorite")
                with f.store.db() as db:
                    db.execute("UPDATE accounts SET enabled=0 WHERE id=?", (f.account,))
                js("studioRefresh()")
                until(hidden, seconds=20)
                js("el('studio-private-export-download').click()")
                assert len(list(downloads.glob("*.json"))) == 1
                if js("el('studio-header-state').textContent!=='Session ended'"):
                    leave()
                mark("actual-revoke-retired-view-stale-download-inert")

            with TemporaryDirectory(prefix="vance-export-crew-") as crew_folder:
                store = Store(Path(crew_folder) / "pilot.sqlite3", clock=time.time)
                store.register_local("crew-export-fixture", "America/Chicago")
                model = LocalModel()
                crew = Pilot(store, reasoner=model, sms_adapter=None, daily_model_calls=0)
                try:
                    with crew_room(crew, "crew-export-fixture") as lab:
                        try:
                            connect(lab)
                            turn(lab, "Company on personal")
                            assert hidden()
                            leave()
                        finally:
                            rpc("Page.navigate", url="about:blank")
                            assert lab.idle.wait(10)
                    assert not model.calls
                finally:
                    crew.close()
                mark("separate-crew-excluded")
            assert (
                outbound.call_count == 0 and not case.model.calls and len(list(downloads.glob("*.json"))) == 1
            )
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
        assert hashes == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
        mark(
            "closed",
            complete=True,
            provider_calls=0,
            model_calls=0,
            browser_closed=True,
            source_pin_unchanged=True,
        )
        return report
    finally:
        case.doCleanups()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))
