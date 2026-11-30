"""Real authenticated Chrome local journal status across a three-day simulated outage."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot import presence
from imperium.pilot.crew_mute import publish_request, request_path
from imperium.pilot.store import Store, utc
from test_pilot_studio_home_reconnect import seed, receipt
from test_voice_studio_habitat_reboot import ROOT, CREW_ACCOUNT, runtime
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

OBSERVE = r"""(()=>{const Native=window.WebSocket;window.qaReconnect={in:[],out:[],ready:0};window.WebSocket=class extends Native{constructor(...a){super(...a);this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const v=JSON.parse(data);if(v.type==='ready')qaReconnect.ready++;if(v.type==='studio-home-reconnect-result')qaReconnect.in.push(v);});}send(data){if(typeof data==='string'){const v=JSON.parse(data);qaReconnect.out.push(v.type);}return super.send(data);}};})()"""
P = {"to": "fixture@example.test", "subject": "Synthetic note", "body": "Private message home"}
DELAY = 3 * 86400


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [
        ROOT / "prototype/imperium/pilot" / v
        for v in (
            "studio_home_reconnect.py",
            "presence.py",
            "work_status.py",
            "revisions.py",
            "receipts.py",
            "store.py",
            "local_voice.py",
            "voice_lab/home-reconnect-panel.js",
            "voice_lab/home-reconnect.css",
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

        def journal(s=owner):
            with s.read_db() as db:
                return "\n".join(db.iterdump())

        with browser(chrome, output, profile_prefix="vance-home-reconnect-chrome-") as (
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
                        "['Private local session','Session muted'].includes(document.getElementById('studio-header-state')?.textContent)&&typeof el==='function'&&qaReconnect.ready>0"
                    ),
                    seconds=20,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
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

            def open_home():
                until(lambda: js("!el('home-drafts').hidden"))
                js("el('home-drafts').open=true")
                until(lambda: js("!homeRequest&&!el('home-to').disabled"))

            def save(subject):
                open_home()
                click("#home-new")
                for key, val in (P | {"subject": subject}).items():
                    js(
                        f"el('home-{key}').value={json.dumps(val)};el('home-{key}').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                click("#home-save")
                until(
                    lambda: js(
                        f"!!homeDraft&&!homeRequest&&homeDraft.payload.subject==={json.dumps(subject)}"
                    )
                )
                return js("({...homeDraft})")

            def reopen(d):
                open_home()
                until(
                    lambda: js(
                        f"Array.from(el('home-list').options).some(x=>x.value==={json.dumps(d['id'])})"
                    )
                )
                js(f"el('home-list').value={json.dumps(d['id'])}")
                click("#home-open")
                until(
                    lambda: js(
                        f"!homeRequest&&homeDraft?.id==={json.dumps(d['id'])}&&!el('home-reconnect-start').disabled"
                    )
                )

            def status(d, outcome, s=owner):
                reopen(d)
                before = journal(s)
                n = js("qaReconnect.in.length")
                click("#home-reconnect-start")
                until(lambda: js(f"qaReconnect.in.length>{n}"))
                r = js("qaReconnect.in.at(-1).result")
                assert r["status"] == "inspected" and r["outcome"] == outcome, r
                until(lambda: js("!el('home-reconnect-card').hidden"))
                assert journal(s) == before
                assert js(
                    "el('home-reconnect-note').textContent.includes('No provider check, approval or send')"
                )
                return r

            def hidden():
                return js(
                    "el('home-reconnect-panel').hidden&&el('home-reconnect-card').hidden&&!el('home-reconnect-message').textContent"
                )

            with runtime(directory, "normal", 0, "before-delay", exits) as (url, stop):
                connect(url)
                turn("Company on habitat", "Context: habitat.")
                turn("Company online", "online")
                local = save("Local draft")
                pending = save("Earlier review")
                issued = save("Interrupted send")
                verified = save("Saved sent folder")
                wrong = save("Malformed receipt")
                before_at = time.time()
                seed(owner, "owner", pending, "proposed")
                seed(owner, "owner", issued, "running", "issuing")
                seed(owner, "owner", verified, "verified", "issuing", receipt(verified, before_at))
                seed(owner, "owner", wrong, "verified", "issuing", receipt(verified, before_at))
                assert status(local, "local-only")["link_marker"] == "this-session"
                assert status(verified, "verified-saved")["receipt_at"] == utc(before_at)
                assert status(wrong, "unconfirmed")["receipt_at"] is None
                reopen(local)
                status(local, "local-only")
                js(
                    "el('home-body').value='Unsaved fixture';el('home-body').dispatchEvent(new Event('input',{bubbles:true}))"
                )
                assert hidden()
                mark("pre-delay-saved-journal-read-only-dirty-editor")
                stop()
            with runtime(directory, "normal", DELAY, "browser-only-restart", exits) as (url, stop):
                connect(url)
                assert js("qaReconnect.in.length===0")
                old = status(local, "local-only")
                assert old["link"] == "online" and old["link_marker"] == "prior-session"
                stop()
            mark("browser-only-restart-prior-marker-not-fresh")
            # Actual startup worker recovery, no worker thread/connector/token store.
            delayed = Store(owner.path, clock=lambda: time.time() + DELAY)
            presence.recover_home_link(delayed)
            states = rows("SELECT state,stage FROM tasks ORDER BY state,stage")
            assert (
                ("cancelled", "ready") in states
                and ("uncertain", "issuing") in states
                and states.count(("verified", "issuing")) == 2
            ), states
            with runtime(directory, "normal", DELAY, "worker-recovered", exits) as (url, _stop):
                connect(url)
                assert js("qaReconnect.in.length===0")
                assert status(local, "local-only")["link"] == "unknown"
                assert status(pending, "review-required")["task"]["state"] == "cancelled"
                assert status(issued, "uncertain")["task"]["stage"] == "issuing"
                r = status(verified, "verified-saved")
                assert (
                    r["receipt_at"] == utc(before_at) and "Recipient delivery is unconfirmed" in r["message"]
                )
                js("el('home-reconnect-card').scrollIntoView({block:'center'})")
                screenshot("saved-reconnect-status")
                assert status(wrong, "unconfirmed")["receipt_at"] is None
                turn("Company online", "online")
                assert status(issued, "uncertain")["link_marker"] == "this-session"
                assert rows("SELECT state,stage FROM tasks ORDER BY state,stage") == states
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=320,
                    height=720,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                assert js(
                    "el('home-reconnect-refresh').getBoundingClientRect().height>=44&&document.documentElement.scrollWidth<=innerWidth"
                )
                js("el('home-reconnect-card').scrollIntoView({block:'start'})")
                screenshot("saved-reconnect-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                turn("Company on personal", "Context: personal.")
                assert hidden()
                assert js("!qaReconnect.out.includes('studio-home-reconnect-review')")
                mark(
                    "multi-day-worker-recovery-no-replay-exact-receipt-mobile-cross-context",
                    task_states=states,
                )
            with runtime(crew_dir, "crew", 0, "crew-before", exits) as (url, stop):
                connect(url)
                turn("Company on drycrew", "Context: drycrew.", crew, CREW_ACCOUNT)
                turn("Company online", "online", crew, CREW_ACCOUNT)
                d = save("Crew separate note")
                r = status(d, "local-only", crew)
                assert r["route"] == "local-profile-no-send"
                stop()
            with runtime(crew_dir, "crew", DELAY, "crew-restarted", exits) as (url, _stop):
                connect(url)
                r = status(d, "local-only", crew)
                assert r["link"] == "unknown" and r["route"] == "local-profile-no-send"
                publish_request(request_path(crew.path))
                until(hidden, seconds=15)
                mark("separate-crew-restart-human-priority-clears-card")
            for store, path in ((owner, directory), (crew, crew_dir)):
                assert not (path / "forbidden-attempt.log").exists()
                assert rows("SELECT COUNT(*) FROM usage", s=store) == [(0,)]
                assert rows("PRAGMA integrity_check", s=store) == [("ok",)]
            assert rows("SELECT COUNT(*) FROM tasks") == [(4,)] and rows(
                "SELECT COUNT(*) FROM tasks", s=crew
            ) == [(0,)]
        assert pins == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
        mark(
            "closed",
            complete=True,
            provider_calls=0,
            model_calls=0,
            synthetic_saved_tasks=4,
            external_dispatches=0,
            browser_closed=True,
            source_pin_unchanged=True,
            delay_seconds=DELAY,
        )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
