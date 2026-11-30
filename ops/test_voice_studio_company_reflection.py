"""Real authenticated private reflection page, exact local journal and abrupt restart."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot.crew_mute import publish_request, request_path
from imperium.pilot.store import Store
from test_voice_studio_habitat_reboot import ROOT, CREW_ACCOUNT, runtime
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaReflection={in:[],out:[],ready:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='ready')qaReflection.ready++;if(v.type==='studio-company-reflection-result')qaReflection.in.push(v);});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='studio-company-reflection')qaReflection.out.push(v);}return super.send(data);}};})()"""
PERSONAL = "Private personal page\nRemember a favorite song. <home> 第二行."
HABITAT = "Private habitat page\nI want to remember the quiet afternoon and a funny story."
CREW = "Private dry crew page\nA story for myself on the next break."
UNSAVED = "Unsaved literal text"


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / p
        for p in (
            "studio_company_reflection.py",
            "studio_home_discard.py",
            "studio_offline_handoff.py",
            "store.py",
            "presence.py",
            "privacy.py",
            "local_voice.py",
            "voice_lab/company-reflection-panel.js",
            "voice_lab/company-reflection.css",
            "voice_lab/voice.js",
            "voice_lab/index.html",
        )
    ]
    pins = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
    exits = []
    report = {"complete": False, "spend": 0, "stages": [], "process_exits": exits, "source_sha256": pins}

    def mark(stage, **data):
        report["stages"].append(stage)
        report.update(data)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-habitat-boot-") as folder:
        directory = Path(folder)
        owner = Store(directory / "pilot.sqlite3", clock=time.time)
        owner.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        owner.set_provisioned("owner", verified=True)
        with owner.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        crew_dir = directory / "vance-habitat-boot-crew"
        crew_dir.mkdir()
        crew = Store(crew_dir / "pilot.sqlite3", clock=time.time)
        crew.register_local(CREW_ACCOUNT, "America/Chicago")

        def rows(sql, args=(), s=owner):
            with s.read_db() as db:
                return [tuple(r) for r in db.execute(sql, args)]

        def pages(s=owner):
            return rows("SELECT context,body,updated FROM studio_company_reflection ORDER BY context", s=s)

        def journal(s=owner):
            with s.read_db() as db:
                return "\n".join(db.iterdump())

        with browser(chrome, output, profile_prefix="vance-reflection-chrome-") as (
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
                        "['Private local session','Session muted'].includes(document.getElementById('studio-header-state')?.textContent)&&typeof el==='function'&&qaReflection.ready>0"
                    ),
                    seconds=20,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js(
                    "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-company-reflection-panel').closest('details').open=true"
                )
                until(lambda: js("!el('studio-room').hidden"))

            def turn(text, expected, s=owner, account="owner"):
                until(lambda: js("!el('send').disabled"))
                js(
                    f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )
                click("#send")
                until(
                    lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})&&!pending"),
                    seconds=15,
                )
                until(
                    lambda: bool(
                        rows(
                            "SELECT 1 FROM local_voice_turns v JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id WHERE v.account_id=? AND m.role='user' AND m.content=? AND v.state='displayed'",
                            (account, text),
                            s,
                        )
                    )
                )

            def resume_displayed(s=owner, account="owner"):
                until(
                    lambda: bool(
                        rows(
                            "SELECT 1 FROM local_voice_turns v JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id WHERE v.account_id=? AND m.role='user' AND m.content='Resume company' AND v.state='displayed'",
                            (account,),
                            s,
                        )
                    ),
                    seconds=15,
                )

            def visible():
                return js(
                    "!el('studio-company-reflection-panel').hidden&&!el('company-reflection-open').disabled"
                )

            def empty():
                return js("el('company-reflection-editor').hidden&&!el('company-reflection-body').value")

            def hidden():
                return js(
                    "el('studio-company-reflection-panel').hidden&&el('company-reflection-editor').hidden&&!el('company-reflection-body').value"
                )

            def read(s=owner):
                js("el('studio-company-reflection-panel').closest('details').open=true")
                until(visible)
                assert empty()
                n = js("qaReflection.in.length")
                before = journal(s)
                click("#company-reflection-open")
                until(lambda: js(f"qaReflection.in.length>{n}&&!el('company-reflection-editor').hidden"))
                assert journal(s) == before
                return js("qaReflection.in.at(-1).result")

            def field(value):
                js(
                    f"el('company-reflection-body').value={json.dumps(value)};el('company-reflection-body').dispatchEvent(new Event('input',{{bubbles:true}}))"
                )

            def save(value):
                field(value)
                until(lambda: js("!el('company-reflection-save').disabled"))
                n = js("qaReflection.in.length")
                click("#company-reflection-save")
                until(
                    lambda: js(
                        f"qaReflection.in.length>{n}&&el('company-reflection-status').textContent==='Saved locally.'"
                    )
                )
                r = js("qaReflection.in.at(-1).result")
                assert r["status"] == "saved" and r["page"]["body"] == value
                return r

            def raw(old, expected="changed"):
                frame = {
                    "type": "studio-company-reflection",
                    "operation": "save",
                    "request": "a" * 24,
                    "scope": js("companyScope"),
                    "generation": js("generation"),
                    "expected": old,
                    "body": "Stale replay",
                }
                n = js("qaReflection.in.length")
                js(f"ws.send(JSON.stringify({json.dumps(frame)}))")
                until(lambda: js(f"qaReflection.in.length>{n}"))
                assert js("qaReflection.in.at(-1).result.status") == expected

            with runtime(directory, "owner", 0, "reflection-before", exits) as (url, stop):
                connect(url)
                turn("Company on personal", "Company is on in personal")
                assert visible() and empty() and js("qaReflection.out.length===0")
                initial = read()
                assert initial["page"] is None
                one = save(PERSONAL)
                count = js("qaReflection.out.length")
                before = journal()
                js("el('company-reflection-prompts').open=true")
                assert js("qaReflection.out.length") == count and journal() == before
                field(UNSAVED)
                click("#company-reflection-close")
                assert js("!el('company-reflection-close-ask').hidden")
                click("#company-reflection-close-keep")
                assert js("el('company-reflection-body').value") == UNSAVED
                click("#company-reflection-close")
                click("#company-reflection-close-drop")
                assert empty() and read()["page"] == one["page"]
                turn("Company on habitat", "Company is on in habitat")
                assert empty() and read()["page"] is None
                two = save(HABITAT)
                assert len(pages()) == 2
                js("el('company-reflection-editor').scrollIntoView({block:'center'})")
                screenshot("private-reflection-desktop")
                field(UNSAVED)
                stop()
                mark("literal-personal-habitat-optional-prompts-no-transfer-abrupt-unsaved")
            with runtime(directory, "owner", 2 * 86400, "reflection-restarted", exits) as (url, _stop):
                connect(url)
                assert visible() and empty() and js("qaReflection.out.length===0")
                r = read()
                assert r["page"] == two["page"] and r["revision"] != two["revision"]
                before = journal()
                raw(two["revision"])
                assert journal() == before
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=720,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                js("el('company-reflection-editor').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&el('company-reflection-save').getBoundingClientRect().height>=44"
                )
                screenshot("private-reflection-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                click("#priority")
                until(hidden)
                until(lambda: js("!el('human-recovery-resume').disabled"), seconds=15)
                click("#human-recovery-resume")
                until(visible)
                resume_displayed()
                assert empty()
                r = read()
                assert r["page"] == two["page"]
                click("#company-reflection-delete")
                assert js("el('company-reflection-confirm').disabled")
                click("#company-reflection-delete-check")
                click("#company-reflection-confirm")
                until(
                    lambda: js("el('company-reflection-status').textContent==='Saved page deleted locally.'")
                )
                assert pages()[0] == ("habitat", None, None) and pages()[1][1] == PERSONAL
                js("el('studio-company-reflection-panel').closest('details').open=false")
                until(hidden)
                js("el('studio-company-reflection-panel').closest('details').open=true")
                until(visible)
                assert empty() and read()["page"] is None
                mark("restarted-two-day-saved-only-stale-token-mobile-priority-exact-delete")
            with runtime(directory, "normal", 2 * 86400, "reflection-normal-exclusion", exits) as (
                url,
                _stop,
            ):
                connect(url)
                turn("Company on personal", "Context: personal.")
                assert hidden() and js("qaReflection.out.length===0")
                mark("connected-normal-excluded-private-page")
            with runtime(crew_dir, "crew", 0, "reflection-crew", exits) as (url, stop):
                connect(url)
                turn("Company on drycrew", "Context: drycrew.", crew, CREW_ACCOUNT)
                assert visible() and empty() and read(crew)["page"] is None
                saved = save(CREW)
                assert pages(crew)[0][1] == CREW
                stop()
            with runtime(crew_dir, "crew", 2 * 86400, "reflection-crew-restarted", exits) as (url, _stop):
                connect(url)
                assert visible() and empty() and js("qaReflection.out.length===0")
                assert read(crew)["page"] == saved["page"]
                publish_request(request_path(crew.path))
                until(hidden, seconds=15)
                assert pages(crew)[0][1] == CREW
                until(lambda: js("!el('human-recovery-resume').disabled"), seconds=15)
                click("#human-recovery-resume")
                until(visible)
                resume_displayed(crew, CREW_ACCOUNT)
                assert empty() and read(crew)["page"] == saved["page"]
                mark("separate-drycrew-local-restart-new-operator-priority-and-explicit-resume")
            for s, path in ((owner, directory), (crew, crew_dir)):
                assert not (path / "forbidden-attempt.log").exists()
                for t in ("tasks", "usage", "home_drafts", "company_facts", "studio_offline_handoff"):
                    assert rows(f"SELECT COUNT(*) FROM {t}", s=s) == [(0,)]
                assert not rows(
                    "SELECT 1 FROM messages WHERE content IN (?,?,?)", (PERSONAL, HABITAT, CREW), s
                )
                assert rows("PRAGMA integrity_check", s=s) == [("ok",)]
        assert pins == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
        mark(
            "closed",
            complete=True,
            provider_calls=0,
            model_calls=0,
            external_dispatches=0,
            browser_closed=True,
            source_pin_unchanged=True,
            delay_seconds=172800,
        )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
