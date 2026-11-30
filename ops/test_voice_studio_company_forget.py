"""Actual authenticated private fact review/erase, scoped conversation copies and restart."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot.store import Store, encode
from test_voice_studio_habitat_reboot import ROOT, CREW_ACCOUNT, runtime
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaForget={in:[],out:[],lists:[],ready:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='ready')qaForget.ready++;if(v.type==='studio-company-fact-forget-result')qaForget.in.push(v);if(v.type==='studio-memory-list')qaForget.lists.push(v);});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='studio-company-fact-forget')qaForget.out.push(v);}return super.send(data);}};})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / v
        for v in (
            "studio_company_forget.py",
            "studio_memory.py",
            "presence.py",
            "offline_owner.py",
            "local_voice.py",
            "voice_lab/company-forget-panel.js",
            "voice_lab/company-forget.css",
            "voice_lab/voice.js",
            "voice_lab/studio.js",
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

        def query(sql, args=(), s=store):
            with s.read_db() as db:
                return [tuple(r) for r in db.execute(sql, args)]

        def facts():
            return query("SELECT context,name,content FROM company_facts ORDER BY context,name")

        def journal():
            with store.read_db() as db:
                return "\n".join(db.iterdump())

        def effects():
            return {
                t: query(f"SELECT * FROM {t} ORDER BY rowid")
                for t in (
                    "home_drafts",
                    "studio_offline_handoff",
                    "studio_company_routine",
                    "tasks",
                    "receipts",
                    "memories",
                    "usage",
                )
            }

        def no_external():
            for s, path in ((store, directory), (crew, crew_dir)):
                assert not (path / "forbidden-attempt.log").exists()
                with s.read_db() as db:
                    assert (
                        db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                        and db.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == 0
                        and db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    )

        with browser(chrome, output, profile_prefix="vance-private-forget-chrome-") as (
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
                        "['Private local session','Session muted'].includes(document.getElementById('studio-header-state')?.textContent)&&typeof el==='function'&&qaForget.ready>0"
                    ),
                    seconds=20,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js(
                    "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-private-forget-panel').closest('details').open=true"
                )
                until(lambda: js("!el('studio-room').hidden"))

            def turn(text, expected, *, s=store, account="owner"):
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
                        query(
                            "SELECT 1 FROM local_voice_turns v JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id WHERE m.account_id=? AND m.role='user' AND m.content=? AND v.state='displayed'",
                            (account, text),
                            s,
                        )
                    )
                )

            def open_memory():
                js("el('studio-private-forget-panel').closest('details').open=true")
                until(lambda: js("!el('studio-memory-open').disabled&&el('studio-memory-content').hidden"))
                n = js("qaForget.lists.length")
                click("#studio-memory-open")
                until(
                    lambda: js(
                        f"qaForget.lists.length>{n}&&!el('studio-memory-content').hidden&&qaForget.lists.at(-1).page!==null"
                    )
                )
                return js("qaForget.lists.at(-1).page")

            def review(name):
                n = js("qaForget.in.length")
                control = f"Array.from(el('studio-memory-facts').children).find(li=>li.querySelector('strong')?.textContent==={json.dumps(name)})?.querySelector('[data-memory-action=private-forget]')"
                until(lambda: js(f"!!({control})&&!({control}).disabled"))
                js(f"({control}).click()")
                until(
                    lambda: js(
                        f"qaForget.in.length>{n}&&qaForget.in.at(-1).result.status==='review'&&!el('studio-private-forget-review').hidden"
                    )
                )
                return js("qaForget.in.at(-1)")

            def hidden():
                return js(
                    "el('studio-private-forget-panel').hidden&&el('studio-private-forget-review').hidden&&!el('studio-private-forget-value').textContent"
                )

            def raw_confirm(prior, request, confirmed=True, expected="unavailable"):
                f = {
                    "type": "studio-company-fact-forget",
                    "operation": "confirm",
                    "scope": prior["scope"],
                    "generation": prior["generation"],
                    "request": request,
                    "token": prior["result"]["token"],
                    "confirmed": confirmed,
                }
                js(f"ws.send(JSON.stringify({json.dumps(f)}))")
                until(
                    lambda: js(
                        f"qaForget.in.at(-1)?.request==={json.dumps(request)}&&qaForget.in.at(-1).result.status==={json.dumps(expected)}"
                    )
                )

            def consent():
                click("#studio-private-forget-consent")
                assert js("!el('studio-private-forget-confirm').disabled")

            def leave():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()

            with runtime(directory, "owner", 0, "private-forget-before-reboot", exits) as (url, stop):
                connect(url)
                assert hidden()
                turn("Company on personal", "Company is on in personal")
                turn("Remember pet: Personal name", "Remembered in personal only")
                turn("Remember keep: Personal other", "Remembered in personal only")
                turn("Company on habitat", "Company is on in habitat")
                turn("Remember pet: Habitat name", "Remembered in habitat only")
                turn("Company on personal", "Company is on in personal")
                turn("Company recall off", "Recall")
                now = store.clock()
                epoch = store.account("owner")["epoch"]
                with store.db() as db:
                    db.execute(
                        "INSERT INTO studio_offline_handoff VALUES(?,?,?,?,?,?,?)",
                        ("owner", "personal", "b" * 32, 1, "Note", "Keep separate", now),
                    )
                    db.execute(
                        "INSERT INTO studio_company_routine VALUES(?,?,?,?,?,?,?)",
                        ("owner", "personal", "c" * 32, 1, "Routine", encode(["Read", "Write"]), now),
                    )
                before = journal()
                page = open_memory()
                assert journal() == before and page["context"] == "personal" and len(page["facts"]) == 2
                assert all("private_forget_digest" in f for f in page["facts"]) and js(
                    "el('studio-memory-facts').querySelectorAll('[data-memory-action=private-forget]').length===2"
                )
                p = review("pet")
                assert (
                    p["result"]["fact"]["content"] == "Personal name"
                    and journal() == before
                    and js(
                        "el('studio-private-forget-confirm').disabled&&!el('studio-private-forget-consent').checked"
                    )
                )
                raw_confirm(p, "a" * 24, False)
                assert journal() == before
                click("#studio-private-forget-cancel")
                until(hidden)
                until(lambda: js("qaForget.in.at(-1).result.status==='cancelled'"))
                raw_confirm(p, "b" * 24)
                assert journal() == before
                p = review("pet")
                consent()
                js("el('studio-private-forget-panel').scrollIntoView({block:'center'})")
                screenshot("private-fact-exact-review-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=568,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('studio-private-forget-confirm').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&el('studio-private-forget-confirm').getBoundingClientRect().height>=44"
                )
                screenshot("private-fact-exact-review-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                # Simulate a concurrent literal journal correction before the
                # same-scope confirm; must not erase a changed record.
                with store.db() as db:
                    db.execute(
                        "UPDATE company_facts SET content='Changed concurrently' WHERE context='personal' AND name='pet'"
                    )
                before_confirm = js("qaForget.out.length")
                click("#studio-private-forget-confirm")
                try:
                    until(
                        lambda: js(
                            f"qaForget.out.slice({before_confirm}).filter(x=>x.operation==='confirm').some(x=>qaForget.in.some(r=>r.request===x.request&&r.result.status==='changed'))&&el('studio-private-forget-status').textContent.includes('selected fact changed')"
                        )
                    )
                except TimeoutError:
                    mark(
                        "stale-confirm-diagnostic",
                        observation=js(
                            f"({{outDelta:qaForget.out.length-{before_confirm},lastOut:qaForget.out.at(-1)?.operation,lastStatus:qaForget.in.at(-1)?.result?.status,scope:companyScope,generation,muted:companyMuted,hidden:el('studio-private-forget-panel').hidden,checked:el('studio-private-forget-consent').checked,disabled:el('studio-private-forget-confirm').disabled,reviewHidden:el('studio-private-forget-review').hidden,status:el('studio-private-forget-status').textContent}})"
                        ),
                    )
                    raise
                assert ("personal", "pet", "Changed concurrently") in facts()
                with store.db() as db:
                    db.execute(
                        "UPDATE company_facts SET content='Personal name' WHERE context='personal' AND name='pet'"
                    )
                prior_lists = js("qaForget.lists.length")
                click("#studio-memory-refresh")
                until(
                    lambda: js(
                        f"qaForget.lists.length>{prior_lists}&&qaForget.lists.at(-1).page.facts.some(f=>f.name==='pet'&&f.content==='Personal name')&&!el('studio-memory-content').hidden&&el('studio-memory-facts').querySelectorAll('[data-memory-action=private-forget]').length===2"
                    )
                )
                p = review("pet")
                consent()
                other = effects()
                outside = query(
                    "SELECT m.event_id,m.role,m.content FROM messages m WHERE account_id='owner' AND NOT EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id AND c.context='personal') ORDER BY m.rowid"
                )
                copies = query(
                    "SELECT COUNT(*) FROM messages m WHERE account_id='owner' AND EXISTS(SELECT 1 FROM company_turns c WHERE c.account_id=m.account_id AND c.event_id=m.event_id AND c.context='personal')"
                )[0][0]
                click("#studio-private-forget-confirm")
                until(
                    lambda: js(
                        "qaForget.in.at(-1)?.result?.status==='forgotten'&&el('studio-memory-feedback').textContent.includes('Exact saved fact removed')"
                    ),
                    seconds=15,
                )
                assert js("qaForget.in.at(-1).result.cleared_copies") == copies and facts() == [
                    ("habitat", "pet", "Habitat name"),
                    ("personal", "keep", "Personal other"),
                ]
                assert (
                    effects() == other
                    and store.account("owner")["epoch"] == epoch
                    and query(
                        "SELECT event_id,role,content FROM messages WHERE account_id='owner' ORDER BY rowid"
                    )
                    == outside
                )
                until(hidden)
                raw_confirm(p, "c" * 24)
                assert facts() == [("habitat", "pet", "Habitat name"), ("personal", "keep", "Personal other")]
                no_external()
                mark("exact-preview-unchecked-cancel-stale-cas-mobile-private-delete-only")
                stop()
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()

            with runtime(directory, "owner", 0, "private-forget-reopened", exits) as (url, stop):
                connect(url)
                assert hidden()
                page = open_memory()
                assert [f["name"] for f in page["facts"]] == ["keep"] and page["facts"][0][
                    "content"
                ] == "Personal other"
                turn("Company on habitat", "Company is on in habitat")
                page = open_memory()
                assert [f["content"] for f in page["facts"]] == ["Habitat name"]
                p = review("pet")
                consent()
                click("#priority")
                until(hidden)
                until(lambda: js("!el('human-recovery-resume').disabled"), seconds=15)
                click("#human-recovery-resume")
                until(lambda: js("!companyMuted&&!pending"))
                raw_confirm(p, "d" * 24)
                assert ("habitat", "pet", "Habitat name") in facts()
                page = open_memory()
                p = review("pet")
                js("el('studio-private-forget-panel').closest('details').open=false")
                until(hidden)
                until(lambda: js("qaForget.in.at(-1).result.status==='cancelled'"))
                raw_confirm(p, "e" * 24)
                assert ("habitat", "pet", "Habitat name") in facts()
                turn("Company off", "Company is off")
                page = open_memory()
                assert (
                    page["context"] is None
                    and not any("private_forget_digest" in x for x in page["facts"])
                    and hidden()
                )
                turn("Company on habitat", "Company is on in habitat")
                leave()
                stop(False)
                no_external()
                mark("fresh-reboot-other-fact-context-retained-mute-collapse-normal-scope")

            with runtime(directory, "normal", 0, "private-forget-connected-excluded", exits) as (url, stop):
                connect(url)
                page = open_memory()
                assert (
                    page["context"] == "habitat"
                    and not any("private_forget_digest" in f for f in page["facts"])
                    and hidden()
                )
                leave()
                stop(False)
                no_external()
                mark("normal-connected-no-private-forget-authority")

            with runtime(directory, "owner", 0, "private-forget-revoke", exits) as (url, stop):
                connect(url)
                open_memory()
                p = review("pet")
                consent()
                with store.db() as db:
                    db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
                js("studioRefresh()")
                until(hidden, seconds=15)
                assert ("habitat", "pet", "Habitat name") in facts()
                stop(False)
                no_external()
                mark("actual-revoke-clears-reviewed-content-no-delete")

            with runtime(crew_dir, "crew", 0, "private-forget-crew-excluded", exits) as (url, stop):
                connect(url)
                turn("Company on drycrew", "Context: drycrew.", s=crew, account=CREW_ACCOUNT)
                turn("Remember pet: Crew fact", "Remembered in drycrew only", s=crew, account=CREW_ACCOUNT)
                page = open_memory()
                assert not any("private_forget_digest" in f for f in page["facts"]) and hidden()
                leave()
                stop(False)
                no_external()
                mark("separate-crew-no-private-forget-authority")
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
