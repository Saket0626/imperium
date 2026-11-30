"""Actual private local home draft discard, retained replay fence and crew priority."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot import presence
from imperium.pilot.crew_mute import publish_request, request_path, read_request
from imperium.pilot.store import Store
from test_voice_studio_habitat_reboot import ROOT, CREW_ACCOUNT, runtime
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaDiscard={in:[],out:[],home:[],homeOut:[],ready:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='ready')qaDiscard.ready++;if(v.type==='studio-home-discard-result')qaDiscard.in.push(v);if(v.type==='home-drafts'||v.type==='home-drafts-error')qaDiscard.home.push(v);});}send(data){if(typeof data==='string'){const v=JSON.parse(data);if(v.type==='studio-home-discard')qaDiscard.out.push(v);if(v.type==='home-drafts')qaDiscard.homeOut.push(v);}return super.send(data);}};})()"""
P = {"to": "fixture@example.test", "subject": "A note home", "body": "Literal <home>\nSecond line"}
KEEP = {"to": "other@example.test", "subject": "Keep this", "body": "Not selected"}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / v
        for v in (
            "studio_home_discard.py",
            "presence.py",
            "local_voice.py",
            "company_controls.py",
            "crew_mute.py",
            "voice_lab/home-discard-panel.js",
            "voice_lab/home-discard.css",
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

        def drafts(s=owner):
            return [
                (a, b, json.loads(c), d)
                for a, b, c, d in rows(
                    "SELECT context,id,payload,state FROM home_drafts ORDER BY created,id", s=s
                )
            ]

        def retired(s=owner):
            return rows("SELECT account_id,context,id FROM home_draft_retired ORDER BY id", s=s)

        def effects(s=owner):
            return {
                t: rows(f"SELECT * FROM {t} ORDER BY rowid", s=s)
                for t in (
                    "messages",
                    "memories",
                    "company_facts",
                    "tasks",
                    "receipts",
                    "usage",
                    "studio_offline_handoff",
                    "studio_company_routine",
                )
            }

        def journal(s=owner):
            with s.read_db() as db:
                return "\n".join(db.iterdump())

        def no_external():
            for s, path in ((owner, directory), (crew, crew_dir)):
                assert not (path / "forbidden-attempt.log").exists()
                with s.read_db() as db:
                    assert (
                        db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                        and db.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == 0
                        and db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    )

        with browser(chrome, output, profile_prefix="vance-home-discard-chrome-") as (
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
                        "['Private local session','Session muted'].includes(document.getElementById('studio-header-state')?.textContent)&&typeof el==='function'&&qaDiscard.ready>0"
                    ),
                    seconds=20,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
                until(lambda: js("!el('studio-room').hidden"))

            def turn(text, expected, *, s=owner, account="owner"):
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

            def open_home():
                until(lambda: js("!el('home-drafts').hidden"))
                js("el('home-drafts').open=true")
                until(lambda: js("!homeRequest&&!el('home-to').disabled"))

            def save(payload):
                open_home()
                click("#home-new")
                for k, v in payload.items():
                    js(
                        f"el('home-{k}').value={json.dumps(v)};el('home-{k}').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                n = js("qaDiscard.homeOut.length")
                click("#home-save")
                until(
                    lambda: js(
                        f"qaDiscard.homeOut.length>{n}&&!!homeDraft&&!homeRequest&&homeDraft.payload.subject==={json.dumps(payload['subject'])}"
                    )
                )
                return js("({...homeDraft})"), js(
                    f"qaDiscard.homeOut.slice({n}).find(x=>x.operation==='save')"
                )

            def reopen(draft_id):
                open_home()
                until(
                    lambda: js(
                        f"Array.from(el('home-list').options).some(x=>x.value==={json.dumps(draft_id)})"
                    )
                )
                js(f"el('home-list').value={json.dumps(draft_id)}")
                n = js("qaDiscard.homeOut.length")
                click("#home-open")
                until(
                    lambda: js(
                        f"qaDiscard.homeOut.length>{n}&&!homeRequest&&homeDraft?.id==={json.dumps(draft_id)}"
                    )
                )
                return js("({...homeDraft})")

            def start_review():
                until(lambda: js("!el('home-discard-panel').hidden&&!el('home-discard-start').disabled"))
                n = js("qaDiscard.in.length")
                click("#home-discard-start")
                until(
                    lambda: js(
                        f"qaDiscard.in.length>{n}&&qaDiscard.in.at(-1).result.status==='review'&&!el('home-discard-review').hidden"
                    )
                )
                return js("qaDiscard.in.at(-1)")

            def consent():
                click("#home-discard-consent")
                assert js("!el('home-discard-confirm').disabled")

            def hidden():
                return js(
                    "el('home-discard-panel').hidden&&el('home-discard-review').hidden&&!el('home-discard-body').textContent"
                )

            def raw(prior, req, expected="unavailable", confirmed=True):
                f = {
                    "type": "studio-home-discard",
                    "operation": "confirm",
                    "request": req,
                    "scope": prior["scope"],
                    "generation": prior["generation"],
                    "token": prior["result"]["token"],
                    "confirmed": confirmed,
                }
                js(f"ws.send(JSON.stringify({json.dumps(f)}))")
                until(
                    lambda: js(
                        f"qaDiscard.in.some(x=>x.request==={json.dumps(req)}&&x.result.status==={json.dumps(expected)})"
                    )
                )

            def raw_preview(d, req, expected):
                f = {
                    "type": "studio-home-discard",
                    "operation": "preview",
                    "request": req,
                    "scope": js("companyScope"),
                    "generation": js("generation"),
                    "id": d["id"],
                    "version": d["version"],
                }
                js(f"ws.send(JSON.stringify({json.dumps(f)}))")
                until(
                    lambda: js(
                        f"qaDiscard.in.some(x=>x.request==={json.dumps(req)}&&x.result.status==={json.dumps(expected)})"
                    )
                )

            def leave():
                click("#leave")
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()

            with runtime(directory, "normal", 0, "home-discard-before-reboot", exits) as (url, stop):
                connect(url)
                turn("Company on habitat", "Context: habitat.")
                turn("Company offline", "offline")
                assert hidden()
                keep, _ = save(KEEP)
                d, replay = save(P)
                assert d["discardable"] and len(drafts()) == 2
                # Dirty editor cannot silently delete the saved copy.
                js(
                    "el('home-body').value='Unsaved fixture';el('home-body').dispatchEvent(new Event('input',{bubbles:true}))"
                )
                assert hidden()
                reopen(d["id"])
                before = journal()
                p = start_review()
                assert (
                    p["result"]["draft"]["payload"] == P
                    and journal() == before
                    and js("el('home-discard-confirm').disabled&&!el('home-discard-consent').checked")
                )
                raw(p, "a" * 24, confirmed=False)
                assert journal() == before
                click("#home-discard-cancel")
                until(lambda: js("el('home-discard-review').hidden"))
                raw(p, "b" * 24)
                assert journal() == before
                p = start_review()
                consent()
                js("el('home-discard-review').scrollIntoView({block:'center'})")
                screenshot("home-discard-review-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=568,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('home-discard-confirm').scrollIntoView({block:'center'})")
                assert js(
                    "document.documentElement.scrollWidth<=innerWidth&&el('home-discard-confirm').getBoundingClientRect().height>=44"
                )
                screenshot("home-discard-review-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                # Independent current journal correction invalidates exact old review.
                changed = presence.browser_home_drafts(
                    owner,
                    "owner",
                    {
                        "type": "home-drafts",
                        "operation": "update",
                        "scope": p["scope"],
                        "request": "c" * 24,
                        "id": d["id"],
                        "version": d["version"],
                        "payload": P | {"subject": "Corrected saved note"},
                    },
                    lambda _: True,
                )["draft"]
                n = js("qaDiscard.out.length")
                click("#home-discard-confirm")
                until(
                    lambda: js(
                        f"qaDiscard.out.slice({n}).filter(v=>v.operation==='confirm').some(v=>qaDiscard.in.some(r=>r.request===v.request&&r.result.status==='changed'))"
                    )
                )
                assert retired() == [] and any(
                    row[2]["subject"] == "Corrected saved note" for row in drafts()
                )
                current = reopen(d["id"])
                assert current["version"] == changed["version"]
                p = start_review()
                consent()
                other = effects()
                scope = js("companyScope")
                click("#home-discard-confirm")
                until(
                    lambda: js(
                        "qaDiscard.in.some(x=>x.result.status==='discarded')&&el('home-status').textContent.includes('Exact local draft discarded')&&!homeRequest"
                    )
                )
                assert (
                    drafts() == [("habitat", keep["id"], KEEP, "queued-local")]
                    and retired() == [("owner", "habitat", d["id"])]
                    and effects() == other
                    and js("companyScope") == scope
                )
                raw(p, "d" * 24)
                assert drafts() == [("habitat", keep["id"], KEEP, "queued-local")]
                stop()
                until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert hidden()
                no_external()
                mark("exact-local-review-no-write-unchecked-cancel-stale-version-mobile-discard-abrupt")

            with runtime(directory, "normal", 0, "home-discard-reopen", exits) as (url, stop):
                connect(url)
                open_home()
                assert js(
                    f"Array.from(el('home-list').options,x=>x.value).includes({json.dumps(keep['id'])})"
                ) and retired() == [("owner", "habitat", d["id"])]
                turn("Company online", "online")
                open_home()
                old = {**replay, "scope": js("companyScope")}
                js(f"ws.send(JSON.stringify({json.dumps(old)}))")
                until(
                    lambda: js(
                        f"qaDiscard.home.some(x=>x.request==={json.dumps(old['request'])}&&x.code==='home-draft-unavailable')"
                    )
                )
                assert drafts() == [("habitat", keep["id"], KEEP, "queued-local")]
                origin, _ = save(P | {"subject": "Linked origin"})
                copy = presence.browser_home_drafts(
                    owner,
                    "owner",
                    {
                        "type": "home-drafts",
                        "operation": "copy",
                        "scope": js("companyScope"),
                        "request": "e" * 24,
                        "id": origin["id"],
                        "version": origin["version"],
                        "payload": P | {"subject": "Linked copy"},
                    },
                    lambda _: True,
                )["draft"]
                # Explicit list reopen so the new linked copy can be inspected.
                js("el('home-drafts').open=false")
                open_home()
                assert not reopen(origin["id"])["discardable"] and hidden()
                raw_preview(origin, "f" * 24, "not-discardable")
                assert not reopen(copy["id"])["discardable"] and hidden()
                raw_preview(copy, "1" * 24, "not-discardable")
                frozen, _ = save(P | {"subject": "Frozen"})
                with owner.db() as db:
                    db.execute(
                        "UPDATE home_drafts SET state='review-proposed',review_id=? WHERE id=?",
                        ("2" * 32, frozen["id"]),
                    )
                assert not reopen(frozen["id"])["discardable"]
                raw_preview(frozen, "3" * 24, "not-discardable")
                turn("Company on personal", "Context: personal.")
                personal, _ = save(P | {"subject": "Personal"})
                raw_preview(keep, "4" * 24, "not-discardable")
                turn("Company on habitat", "Context: habitat.")
                raw_preview(personal, "5" * 24, "not-discardable")
                assert len(drafts()) == 5 and len(retired()) == 1
                leave()
                stop(False)
                no_external()
                mark("reconnect-restart-old-save-replay-refused-linked-frozen-cross-context-preserved")

            with runtime(directory, "owner", 0, "home-discard-offline-excluded", exits) as (url, stop):
                connect(url)
                assert js("el('home-drafts').hidden") and hidden()
                raw_preview(keep, "6" * 24, "unavailable")
                leave()
                stop(False)
                no_external()
                mark("credential-free-offline-notes-lane-excluded")

            with runtime(crew_dir, "crew", 0, "home-discard-crew", exits) as (url, stop):
                connect(url)
                turn("Company on drycrew", "Context: drycrew.", s=crew, account=CREW_ACCOUNT)
                dcrew, _ = save(P | {"subject": "Crew local"})
                p = start_review()
                consent()
                publish_request(request_path(crew.path))
                signal = read_request(request_path(crew.path))
                until(
                    lambda: (
                        js("companyMuted")
                        and bool(
                            rows(
                                "SELECT 1 FROM crew_priority_signals WHERE account_id=? AND request_id=?",
                                (CREW_ACCOUNT, signal),
                                crew,
                            )
                        )
                    )
                )
                assert hidden() and retired(crew) == []
                until(lambda: js("!el('human-recovery-resume').disabled"), seconds=15)
                click("#human-recovery-resume")
                until(lambda: js("!companyMuted&&!pending"))
                raw(p, "7" * 24)
                assert len(drafts(crew)) == 1
                reopen(dcrew["id"])
                p = start_review()
                consent()
                click("#home-discard-confirm")
                until(lambda: js("qaDiscard.in.some(x=>x.result.status==='discarded')&&!homeRequest"))
                assert drafts(crew) == [] and retired(crew) == [(CREW_ACCOUNT, "drycrew", dcrew["id"])]
                leave()
                stop(False)
                no_external()
                mark("separate-crew-new-operator-mute-invalidates-review-fresh-explicit-discard")

            with runtime(directory, "normal", 0, "home-discard-revoke", exits) as (url, stop):
                connect(url)
                reopen(keep["id"])
                p = start_review()
                consent()
                with owner.db() as db:
                    db.execute("UPDATE accounts SET enabled=0 WHERE id='owner'")
                js("studioRefresh()")
                until(hidden, seconds=15)
                assert any(x[1] == keep["id"] for x in drafts())
                stop(False)
                no_external()
                mark("actual-revoke-clears-reviewed-content-no-delete")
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
