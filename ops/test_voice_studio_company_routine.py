"""Actual authenticated Offline routine: literal saved recipe, local walk, abrupt restart and scoped privacy."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot.store import Store
from test_voice_studio_habitat_reboot import ROOT, CREW_ACCOUNT, runtime
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaRoutine={in:[],out:[],ready:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='ready')qaRoutine.ready++;if(v.type==='studio-company-routine-result')qaRoutine.in.push(v);});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='studio-company-routine')qaRoutine.out.push(v);}return super.send(data);}};})()"""
PERSONAL = ("My evening", ["Read one page", "Write <home> 第二行", "Choose a song"])
HABITAT = ("Habitat evening", ["Journal one memory", "Read a favorite poem"])


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / v
        for v in (
            "studio_company_routine.py",
            "store.py",
            "presence.py",
            "privacy.py",
            "local_voice.py",
            "voice_lab/company-routine-panel.js",
            "voice_lab/company-routine.css",
            "voice_lab/voice.js",
            "voice_lab/index.html",
        )
    ]
    pins = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
    exits = []
    report = {"complete": False, "spend": 0, "stages": [], "process_exits": exits, "source_sha256": pins}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-habitat-boot-") as folder:
        directory = Path(folder)
        store = Store(directory / "pilot.sqlite3", clock=time.time)
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        crew_dir = directory / "vance-habitat-boot-crew"
        crew_dir.mkdir()
        crew = Store(crew_dir / "pilot.sqlite3", clock=time.time)
        crew.register_local(CREW_ACCOUNT, "America/Chicago")

        def recipes(s=store):
            with s.read_db() as db:
                return [
                    (r["context"], r["title"], json.loads(r["steps"]))
                    for r in db.execute(
                        "SELECT context,title,steps FROM studio_company_routine ORDER BY context"
                    )
                ]

        def journal(s=store):
            with s.read_db() as db:
                return "\n".join(db.iterdump())

        def no_external():
            for s, d in ((store, directory), (crew, crew_dir)):
                assert not (d / "forbidden-attempt.log").exists()
                with s.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                    assert db.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == 0
                    assert db.execute("SELECT COUNT(*) FROM home_drafts").fetchone()[0] == 0
                    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

        with browser(chrome, output, profile_prefix="vance-company-routine-chrome-") as (
            rpc,
            js,
            click,
            screenshot,
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

            def connect(url):
                rpc("Page.navigate", url="about:blank")
                until(lambda: js("location.href==='about:blank'"))
                rpc("Page.navigate", url=url)
                until(
                    lambda: js(
                        "['Private local session','Session muted'].includes(document.getElementById('studio-header-state')?.textContent)&&typeof el==='function'&&qaRoutine.ready>0"
                    ),
                    seconds=20,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js(
                    "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-company-routine-panel').closest('details').open=true"
                )
                until(lambda: js("!el('studio-room').hidden"))

            def turn(text, expected, s=store, account="owner"):
                until(lambda: js("!el('send').disabled"))
                js(
                    f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")
                until(
                    lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})&&!pending"),
                    seconds=15,
                )

                def displayed():
                    with s.read_db() as db:
                        return (
                            db.execute(
                                "SELECT 1 FROM local_voice_turns v JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id WHERE v.account_id=? AND m.role='user' AND m.content=? AND v.state='displayed' ORDER BY v.created DESC LIMIT 1",
                                (account, text),
                            ).fetchone()
                            is not None
                        )

                until(displayed)

            def count():
                return js("qaRoutine.out.length")

            def field(id, value):
                js(
                    f"el('studio-company-routine-{id}').value={json.dumps(value)};el('studio-company-routine-{id}').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )

            def hidden():
                return js(
                    "el('studio-company-routine-panel').hidden&&el('studio-company-routine-body').hidden&&!el('studio-company-routine-title').textContent&&!el('studio-company-routine-step').textContent"
                )

            def unopened():
                return js(
                    "!el('studio-company-routine-panel').hidden&&el('studio-company-routine-body').hidden&&!el('studio-company-routine-open').disabled&&!el('studio-company-routine-title').textContent&&!el('studio-company-routine-step').textContent"
                )

            def open_routine():
                js("el('studio-company-routine-panel').closest('details').open=true")
                until(unopened)
                n = count()
                click("#studio-company-routine-open")
                until(
                    lambda: js(
                        "qaRoutine.in.at(-1)?.result?.status==='inspected'&&!el('studio-company-routine-body').hidden"
                    )
                )
                assert count() == n + 1
                return js("qaRoutine.in.at(-1).result.routine")

            def save(title, steps, edit=False):
                click("#studio-company-routine-edit" if edit else "#studio-company-routine-create")
                field("name", title)
                for i, text in enumerate(steps):
                    if i >= 2 and not js(f"!!el('studio-company-routine-step-{i + 1}')"):
                        click("#studio-company-routine-add")
                    field(f"step-{i + 1}", text)
                assert js("!el('studio-company-routine-save').disabled")
                click("#studio-company-routine-save")
                until(
                    lambda: js(
                        "qaRoutine.in.at(-1)?.result?.status==='saved'&&!el('studio-company-routine-saved').hidden"
                    )
                )
                result = js("qaRoutine.in.at(-1).result.routine")
                assert (result["title"], result["steps"]) == (title, steps)
                return result

            def begin():
                click("#studio-company-routine-start")
                until(
                    lambda: js(
                        "!el('studio-company-routine-walk').hidden&&el('studio-company-routine-count').textContent.startsWith('Step 1 of ' )"
                    )
                )

            def stop_session():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()

            with runtime(directory, "owner", 0, "routine-owner-before-crash", exits) as (url, stop):
                connect(url)
                assert hidden() and count() == 0
                turn("Company on personal", "Company is on in personal")
                until(unopened)
                assert count() == 0
                before = journal()
                assert open_routine() is None and journal() == before
                n = save(*PERSONAL)
                assert recipes() == [("personal", *PERSONAL)]
                assert js(
                    "Array.from(el('studio-company-routine-steps').children,x=>x.textContent).includes('Write <home> 第二行')&&!el('studio-company-routine-steps').querySelector('home')"
                )
                baseline = journal()
                frames = count()
                begin()
                assert js("el('studio-company-routine-step').textContent==='Read one page'")
                click("#studio-company-routine-next")
                assert js("el('studio-company-routine-step').textContent==='Write <home> 第二行'")
                js("el('studio-company-routine-walk').scrollIntoView({block:'center'})")
                screenshot("routine-saved-walk-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=568,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('studio-company-routine-next').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&el('studio-company-routine-next').getBoundingClientRect().height>=44"
                )
                screenshot("routine-walk-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                click("#studio-company-routine-skip")
                assert js("el('studio-company-routine-step').textContent==='Choose a song'")
                click("#studio-company-routine-next")
                assert js(
                    "el('studio-company-routine-walk').hidden&&el('studio-company-routine-status').textContent.includes('not logged')"
                )
                assert count() == frames and journal() == baseline
                mark("literal-owner-recipe-exact-no-progress-tracking-desktop-mobile")
                turn("Company on habitat", "Company is on in habitat")
                assert open_routine() is None
                h = save(*HABITAT)
                assert recipes() == [("habitat", *HABITAT), ("personal", *PERSONAL)]
                begin()
                click("#studio-company-routine-next")
                assert js("el('studio-company-routine-step').textContent==='Read a favorite poem'")
                stop()
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()
                no_external()
                mark("habitat-personal-isolation-abrupt-exit-clears-step")

            with runtime(directory, "owner", 0, "routine-owner-reopen", exits) as (url, stop):
                connect(url)
                until(unopened)
                assert count() == 0
                assert open_routine() == h
                begin()
                assert js("el('studio-company-routine-step').textContent==='Journal one memory'")
                click("#studio-company-routine-finish")
                correction = ("Habitat evening revised", ["Read one page", "Write a letter home"])
                h2 = save(*correction, edit=True)
                stale = {
                    "type": "studio-company-routine",
                    "operation": "delete",
                    "request": "a" * 24,
                    "scope": js("companyScope"),
                    "generation": js("generation"),
                    "expected": h["digest"],
                }
                js(f"ws.send(JSON.stringify({json.dumps(stale)}))")
                until(
                    lambda: js(
                        "qaRoutine.in.at(-1).request==='aaaaaaaaaaaaaaaaaaaaaaaa'&&qaRoutine.in.at(-1).result.status==='changed'"
                    )
                )
                assert recipes() == [("habitat", *correction), ("personal", *PERSONAL)]
                begin()
                click("#priority")
                until(hidden)
                assert recipes() == [("habitat", *correction), ("personal", *PERSONAL)]
                until(lambda: js("!el('human-recovery-resume').disabled"), seconds=15)
                click("#human-recovery-resume")
                until(unopened, seconds=15)
                assert open_routine() == h2
                click("#studio-company-routine-erase")
                assert js("!el('studio-company-routine-deletion').hidden")
                click("#studio-company-routine-delete-confirm")
                until(
                    lambda: js(
                        "qaRoutine.in.at(-1)?.result?.status==='deleted'&&!el('studio-company-routine-empty').hidden"
                    )
                )
                assert recipes() == [("personal", *PERSONAL)]
                turn("Company on personal", "Company is on in personal")
                assert open_routine() == n
                begin()
                js("el('studio-company-routine-panel').closest('details').open=false")
                until(hidden)
                js("el('studio-company-routine-panel').closest('details').open=true")
                until(unopened)
                assert open_routine() == n
                begin()
                assert js("el('studio-company-routine-count').textContent==='Step 1 of 3'")
                turn("Company on drycrew", "Company is on in drycrew")
                until(hidden)
                turn("Company on personal", "Company is on in personal")
                assert open_routine() == n
                with store.db() as db:
                    db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
                js("studioRefresh()")
                until(hidden, seconds=15)
                assert recipes() == [("personal", *PERSONAL)]
                stop(False)
                no_external()
                mark("fresh-restart-no-auto-read-progress-cas-delete-mute-collapse-scope-revoke")

            with runtime(crew_dir, "crew", 0, "routine-crew", exits) as (url, stop):
                connect(url)
                turn("Company on drycrew", "Context: drycrew.", crew, CREW_ACCOUNT)
                assert hidden() and count() == 0 and recipes(crew) == []
                stop_session()
                stop(False)
                no_external()
                mark("separate-drycrew-excluded")

        marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(marker) == 1 and marker[0]["verified_closed"] and marker[0]["body_state"] == "completed"
        assert pins == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
        mark(
            "closed",
            complete=True,
            provider_calls=0,
            model_calls=0,
            external_tasks=0,
            browser_closed=True,
            source_pin_unchanged=True,
        )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))
