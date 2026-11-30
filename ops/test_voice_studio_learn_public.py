"""Actual authenticated Studio public-docs review with pinned official SDK fixture child."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from imperium.pilot import learn_public_provider as learn
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_learn_public_mcp import command, SDK, QUERY
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "live": False,
        "spend": 0,
        "stages": [],
        "sdk_fixture_children": 0,
        "real_provider_calls": 0,
        "model_calls": 0,
    }
    base = Path(learn.__file__).parent
    files = (
        [
            base / x
            for x in (
                "learn_public_provider.py",
                "learn_public_mcp_worker.py",
                "learn_public_plan.py",
                "studio_learn_public.py",
                "studio_public_research_intent.py",
                "local_voice.py",
            )
        ]
        + [
            base / "voice_lab" / x
            for x in (
                "learn-public-docs-panel.js",
                "public-research-intent.js",
                "studio.js",
                "voice.js",
                "index.html",
            )
        ]
        + [
            Path(__file__),
            Path(__file__).with_name("learn_public_mcp_fixture_child.py"),
            base.parent.parent / "tests/test_pilot_learn_public_mcp.py",
        ]
    )

    def hashes():
        return {str(p.name): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}

    pins = hashes()

    def save(stage=None, **values):
        if stage:
            report["stages"].append(stage)
        report.update(values)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    save("armed", source_sha256=pins)
    assert learn.sdk_available(SDK)
    original_init = BrowserVoiceLab.__init__

    def init(self, *args, **kwargs):
        return original_init(self, *args, learn_public_sdk_root=SDK, **kwargs)

    def worker(root, target):
        report["sdk_fixture_children"] += 1
        return command(root, target)

    def model(**context):
        report["model_calls"] += 1
        raise AssertionError("public research may not call model")

    try:
        with TemporaryDirectory(prefix="vance-public-learn-") as folder:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register(
                "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")

            def counts():
                with store.read_db() as db:
                    return tuple(
                        db.execute(f"SELECT count(*) FROM {x}").fetchone()[0]
                        for x in ("messages", "tasks", "memories", "schedules")
                    )

            baseline = counts()
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                SimpleNamespace(respond=model),
                "owner",
                allow_local_only=True,
                daily_model_calls=20,
            )
            try:
                with (
                    patch.object(BrowserVoiceLab, "__init__", init),
                    patch.object(learn, "_worker_command", worker),
                    browser(chrome, output, profile_prefix="vance-public-learn-chrome-") as (
                        rpc,
                        js,
                        click,
                        shot,
                    ),
                    room(pilot, lifetime=180) as lab,
                ):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=20,
                    )
                    if js("!document.getElementById('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js(
                        "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.learnRequests=[];window.learnResponses=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type?.startsWith('learn-public-docs-'))learnResponses.push(v);}catch{}});const old=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type?.startsWith('learn-public-docs-'))learnRequests.push(v);}catch{}return old.call(this,raw);};"
                    )
                    root = "document.getElementById('studio-learn-public-docs-panel')"
                    until(
                        lambda: js(
                            "!document.getElementById('studio-learn-public-docs').hidden&&!document.getElementById('studio-learn-public-docs-open').disabled"
                        ),
                        seconds=20,
                    )
                    typed = f'Search Microsoft Learn public docs for "{QUERY}"'
                    js(
                        f"(()=>{{const e=document.getElementById('text');e.value={json.dumps(typed)};e.dispatchEvent(new Event('input',{{bubbles:true}}));}})()"
                    )
                    until(lambda: js("!document.getElementById('send').disabled"))
                    click("#send")
                    until(
                        lambda: js(
                            "!!document.getElementById('studio-public-research-open')&&!document.getElementById('studio-public-research-open').disabled"
                        )
                    )
                    assert js(f"document.getElementById('text').value==={json.dumps(typed)}&&{root}.hidden")
                    assert counts() == baseline and report["sdk_fixture_children"] == 0
                    click("#studio-public-research-open")
                    until(
                        lambda: js(
                            f"!{root}.hidden&&{root}.querySelector('input[type=text]').value==={json.dumps(QUERY)}"
                        )
                    )
                    save("exact-composer-prepares-only")

                    def control(label):
                        expression = f"Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)})"
                        until(lambda: js(f"Boolean({expression}&&!{expression}.disabled)"))
                        js(f"{expression}.click()")

                    control("Review exact public question")
                    until(
                        lambda: js(
                            f"Array.from({root}.querySelectorAll('button')).some(b=>b.textContent==='Confirm public docs search')"
                        )
                    )
                    assert js(
                        f"{root}.querySelector('input[type=checkbox]').checked===false&&Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==='Confirm public docs search').disabled"
                    )
                    assert counts() == baseline and report["sdk_fixture_children"] == 0
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=True,
                    )
                    js(f"{root}.scrollIntoView({{block:'start'}})")
                    shot("exact-public-learn-review-mobile")
                    save("unchecked-review-no-network")
                    js(
                        f"(()=>{{const c={root}.querySelector('input[type=checkbox]');c.checked=true;c.dispatchEvent(new Event('change',{{bubbles:true}}));}})()"
                    )
                    control("Confirm public docs search")
                    until(
                        lambda: js("learnResponses.some(v=>v.type==='learn-public-docs-result')"), seconds=65
                    )
                    result = js("learnResponses.filter(v=>v.type==='learn-public-docs-result').at(-1)")
                    assert result["status"] == "verified", result["status"]
                    view = result["view"]
                    assert (
                        view["query"] == QUERY
                        and view["sources"][0]["title"] == "Synthetic <i>documentation</i>"
                    )
                    assert (
                        report["sdk_fixture_children"] == 1
                        and report["model_calls"] == 0
                        and counts() == baseline
                    )
                    assert js(
                        f"{root}.textContent.includes('Synthetic <i>documentation</i>')&&!{root}.querySelector('i,img,script,a')&&!{root}.textContent.includes('wrong.invalid')&&!{root}.textContent.includes('Unrequested raw body')"
                    )
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    with store.read_db() as db:
                        audit = [
                            json.loads(row[0])
                            for row in db.execute(
                                "SELECT detail FROM activity WHERE event='public-learn-verified'"
                            )
                        ]
                        journal = "\n".join(db.iterdump())
                    assert audit == [
                        {
                            "provider": learn.PROVIDER,
                            "operation": learn.SEARCH,
                            "verified": True,
                            "retrieved_at": view["retrieved_at"],
                            "provider_metadata_persisted": False,
                        }
                    ]
                    assert (
                        QUERY not in journal
                        and view["sources"][0]["title"] not in journal
                        and result["review_id"] not in journal
                    )
                    js(f"{root}.scrollIntoView({{block:'start'}})")
                    shot("verified-public-learn-references-mobile")
                    rpc("Emulation.clearDeviceMetricsOverride")
                    shot("verified-public-learn-references-desktop")
                    save(
                        "one-official-sdk-fixture-query-and-transient-refs",
                        verified=True,
                        display_ms=result["display_ms"],
                    )
                    click("#stop")
                    until(lambda: js(f"{root}.hidden&&{root}.children.length===0"))
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        ),
                        seconds=15,
                    )
                    assert (
                        counts() == baseline
                        and report["sdk_fixture_children"] == 1
                        and report["model_calls"] == 0
                    )
                    save("cleared-and-ended", no_durable_query_or_source=True, no_retry=True)
            finally:
                pilot.close()
    finally:
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        closed = len(markers) == 1 and markers[0].get("verified_closed") is True
        if closed and markers[0]["mechanism"] == "windows-child-job":
            closed = markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
        stable = hashes() == pins
        complete = bool(closed and stable and "cleared-and-ended" in report["stages"])
        save(
            "closed" if complete else "incomplete",
            complete=complete,
            strict_browser_closed=closed,
            source_unchanged=stable,
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.chrome, args.output)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["complete"] else 1)
