"""Actual authenticated Studio NWS public forecast; only disposable loopback HTTP."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

import requests

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_nws_public_provider import ARGS, ForecastFixture, GRID, POINT
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual authenticated Chromium and disposable NWS-shaped loopback HTTP, no real provider connection",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    fixture = ForecastFixture()
    fixture.setUp()
    real_send = requests.Session.send
    model_calls = []

    def model(**context):
        model_calls.append(context)
        return {"reply": "Synthetic unrelated local conversation.", "action": None}, {}

    def loopback_only(session, request, **kwargs):
        parsed = urlsplit(request.url)
        assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
        return real_send(session, request, **kwargs)

    with TemporaryDirectory(prefix="vance-nws-browser-fixture-") as folder:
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
                    db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                    for table in ("messages", "tasks", "memories", "schedules")
                )

        def audit_rows():
            with store.read_db() as db:
                return [
                    json.loads(row[0])
                    for row in db.execute(
                        "SELECT detail FROM activity WHERE account_id='owner' AND event='public-forecast-verified'"
                    )
                ]

        def durable_absence(extra=()):
            with store.read_db() as db:
                journal = "\n".join(db.iterdump())
            for value in (
                ARGS["latitude"],
                ARGS["longitude"],
                POINT,
                GRID,
                "Forecast period 1",
                "Partly cloudy <literal>",
                "Private fixture omitted",
                "fixture.invalid",
                *extra,
            ):
                assert value not in journal, f"Unexpected durable forecast literal: {value}"

        pilot = build_owner_pilot(
            {"state_directory": folder},
            store,
            SimpleNamespace(respond=model),
            "owner",
            allow_local_only=True,
            daily_model_calls=20,
        )
        try:
            assert (
                pilot.connector is None
                and pilot.sms_adapter is None
                and pilot.local_token_store is None
                and not pilot.has_external_read_service
            )
            baseline = counts()
            with (
                patch.object(requests.Session, "send", loopback_only),
                fixture.server(fixture.row(fixture.points), fixture.row(fixture.forecast)),
                browser(chrome, output, profile_prefix="vance-nws-public-forecast-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                root = "document.getElementById('studio-nws-public-forecast-panel')"
                outer = "document.getElementById('studio-nws-public-forecast')"

                def enter(lab, *, offline=False):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=20,
                    )
                    if js("!document.getElementById('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js("""document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));
                        window.nwsRequests=[];window.nwsResponses=[];
                        ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type?.startsWith('nws-public-forecast-'))nwsResponses.push(v);}catch{}});
                        const old=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type?.startsWith('nws-public-forecast-'))nwsRequests.push(v);}catch{}return old.call(this,raw);};""")
                    until(
                        lambda: js(
                            "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                        ),
                        seconds=20,
                    )
                    if offline:
                        assert js(f"{outer}.hidden&&{root}.hidden")
                    else:
                        until(
                            lambda: js(
                                f"!{outer}.hidden&&!document.getElementById('studio-nws-public-forecast-open').disabled"
                            )
                        )
                        assert js(f"{root}.hidden&&nwsRequests.length===0")

                def control(text, *, allowed=True):
                    target = f"Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==={json.dumps(text)})"
                    until(lambda: js(f"Boolean({target})"))
                    if allowed:
                        assert js(f"!{target}.disabled")
                    js(f"{target}.click()")

                def preview():
                    click("#studio-nws-public-forecast-open")
                    try:
                        until(lambda: js(f"!{root}.hidden"))
                    except TimeoutError:
                        diagnostic = js(
                            f"""({{scope:companyScope,generation,hidden:document.hidden,outerHidden:{outer}.hidden,panelHidden:{root}.hidden,expanded:document.getElementById('studio-nws-public-forecast-open').getAttribute('aria-expanded'),binding:nwsPublicForecastBinding()}})"""
                        )
                        (output / "preview-open-diagnostic.json").write_text(
                            json.dumps(diagnostic, indent=2), encoding="utf8"
                        )
                        raise
                    js(
                        f"""(()=>{{const r={root},fields=r.querySelectorAll('input[type=text]'),periods=r.querySelector('select');fields[0].value={json.dumps(ARGS["latitude"])};fields[1].value={json.dumps(ARGS["longitude"])};periods.value='2';for(const input of [...fields,periods])input.dispatchEvent(new Event('input',{{bubbles:true}}));}})()"""
                    )
                    control("Check exact coordinates")
                    until(
                        lambda: js(
                            f"Array.from({root}.querySelectorAll('button')).some(b=>b.textContent==='Confirm public forecast read')"
                        )
                    )
                    sent = js("nwsRequests.filter(x=>x.type==='nws-public-forecast-preview').at(-1)")
                    received = js("nwsResponses.filter(x=>x.type==='nws-public-forecast-preview').at(-1)")
                    assert (
                        sent["args"] == ARGS
                        and received["review"]["args"] == ARGS
                        and received["request"] == sent["request"]
                    )
                    assert js(
                        f"{root}.textContent.includes('https://api.weather.gov')&&{root}.textContent.includes('No account connection')"
                    )
                    assert js(
                        f"{root}.querySelector('input[type=checkbox]').checked===false&&Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==='Confirm public forecast read').disabled"
                    )
                    return sent, received

                def leave():
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        ),
                        seconds=15,
                    )

                def turn(text):
                    js(
                        f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                    )
                    click("#send")
                    until(lambda: js("!document.getElementById('send').disabled"), seconds=20)

                review_id = None
                with room(pilot) as lab:
                    enter(lab)
                    assert not fixture.calls and counts() == baseline and not audit_rows()
                    sent, received = preview()
                    review_id = received["review"]["review_id"]
                    control("Confirm public forecast read", allowed=False)
                    assert not fixture.calls and counts() == baseline and not audit_rows() and not model_calls
                    assert js("nwsRequests.filter(x=>x.type==='nws-public-forecast-confirm').length===0")
                    js(f"{root}.scrollIntoView({{block:'center',behavior:'instant'}})")
                    screenshot("nws-exact-public-review")
                    mark("local-exact-preview-no-http-or-implicit-consent", initial_calls=0, preview_calls=0)
                    js(
                        f"(()=>{{const c={root}.querySelector('input[type=checkbox]');c.checked=true;c.dispatchEvent(new Event('change',{{bubbles:true}}));}})()"
                    )
                    control("Confirm public forecast read")
                    until(
                        lambda: js(f"{root}.textContent.includes('Verified public grid forecast')"),
                        seconds=20,
                    )
                    result = js("nwsResponses.filter(x=>x.type==='nws-public-forecast-result').at(-1)")
                    assert (
                        result["status"] == "verified"
                        and result["review_id"] == review_id
                        and result["view"]["forecast"]["returned_periods"] == 2
                    )
                    assert (
                        result["view"]["forecast"]["omitted_periods"] == 2
                        and 0 < result["display_ms"] <= 60000
                    )
                    confirm = js("nwsRequests.filter(x=>x.type==='nws-public-forecast-confirm').at(-1)")
                    assert (
                        confirm["args"] == ARGS
                        and confirm["preview_request"] == sent["request"]
                        and confirm["review_id"] == review_id
                        and confirm["public_location_reviewed"] is True
                    )
                    assert [x[0] for x in fixture.calls] == [POINT, GRID]
                    assert all(
                        x[1] == "VANCE-Pilot/1.0"
                        and x[2] is None
                        and x[3] is None
                        and x[4] == "application/geo+json"
                        for x in fixture.calls
                    )
                    assert counts() == baseline and not model_calls
                    audits = audit_rows()
                    assert len(audits) == 1 and set(audits[0]) == {
                        "provider",
                        "operation",
                        "verified",
                        "retrieved_at",
                        "provider_metadata_persisted",
                    }
                    assert (
                        audits[0]["provider"] == "nws-public"
                        and audits[0]["operation"] == "nws.forecast.get"
                        and audits[0]["verified"] is True
                        and audits[0]["provider_metadata_persisted"] is False
                    )
                    durable_absence((review_id, sent["request"], confirm["request"]))
                    assert js(
                        f"{root}.textContent.includes('Partly cloudy <literal>')&&{root}.textContent.includes('Prediction, not live observed conditions or warnings')&&{root}.textContent.includes('Verified cache freshness until')&&{root}.textContent.includes('2 of 2 requested periods')&&!{root}.querySelector('img,script,a')&&!{root}.textContent.includes('Private fixture omitted')"
                    )
                    js(f"{root}.scrollIntoView({{block:'center',behavior:'instant'}})")
                    screenshot("nws-verified-grid-forecast-desktop")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=True,
                    )
                    js(
                        f"{root}.querySelector('.nws-forecast-result').scrollIntoView({{block:'start',behavior:'instant'}})"
                    )
                    assert js("document.documentElement.scrollWidth<=window.innerWidth")
                    screenshot("nws-verified-grid-forecast-mobile")
                    rpc("Emulation.clearDeviceMetricsOverride")
                    mark(
                        "confirmed-two-fixed-get-transient-facts-generic-audit",
                        exact_get_count=2,
                        verified_audit_count=1,
                        no_model_or_broker_task=True,
                        mobile_no_overflow=True,
                    )
                    js(
                        "window.oldForecastFrame=nwsResponses.filter(x=>x.type==='nws-public-forecast-result').at(-1);window.oldForecastConfirm=nwsRequests.filter(x=>x.type==='nws-public-forecast-confirm').at(-1)"
                    )
                    click("#stop")
                    until(lambda: js(f"{root}.hidden&&{root}.children.length===0"))
                    until(lambda: js("generation>oldForecastConfirm.generation"))
                    js(
                        "ws.dispatchEvent(new MessageEvent('message',{data:JSON.stringify(oldForecastFrame)}));ws.send(JSON.stringify(oldForecastConfirm))"
                    )
                    assert js(f"{root}.hidden&&{root}.children.length===0")
                    until(
                        lambda: js(
                            f"!{outer}.hidden&&!document.getElementById('studio-nws-public-forecast-open').disabled"
                        )
                    )
                    preview()
                    js(
                        "Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
                    )
                    until(lambda: js(f"{root}.hidden&&{root}.children.length===0"))
                    js(
                        "Object.defineProperty(document,'hidden',{value:false,configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
                    )
                    until(
                        lambda: js(
                            f"!{outer}.hidden&&!document.getElementById('studio-nws-public-forecast-open').disabled"
                        )
                    )
                    preview()
                    turn("Company on private-fixture")
                    until(
                        lambda: js(f"{outer}.hidden&&{root}.hidden&&{root}.children.length===0"), seconds=20
                    )
                    js(
                        "ws.dispatchEvent(new MessageEvent('message',{data:JSON.stringify(oldForecastFrame)}))"
                    )
                    assert js(f"{root}.hidden&&{root}.children.length===0")
                    turn("Company off")
                    until(lambda: js(f"!{outer}.hidden&&{root}.hidden"), seconds=20)
                    leave()
                    assert len(fixture.calls) == 2 and len(audit_rows()) == 1 and not model_calls
                    durable_absence((review_id,))
                    mark("stop-hidden-private-and-late-frame-retirement")
                with room(pilot) as lab:
                    enter(lab)
                    assert js(f"{root}.hidden&&{root}.children.length===0")
                    leave()
                offline = build_owner_pilot(
                    {"state_directory": folder},
                    store,
                    SimpleNamespace(respond=model),
                    "owner",
                    allow_local_only=True,
                    daily_model_calls=20,
                    offline=True,
                )
                try:
                    assert (
                        offline.connector is None
                        and offline.sms_adapter is None
                        and offline.local_token_store is None
                    )
                    with room(offline) as lab:
                        enter(lab, offline=True)
                        assert js("nwsRequests.length===0")
                        leave()
                finally:
                    offline.close()
                assert len(fixture.calls) == 2 and len(audit_rows()) == 1 and not model_calls
                durable_absence((review_id,))
                mark("normal-rejoin-empty-and-offline-feature-absent")
            markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
            assert (
                len(markers) == 1
                and markers[0]["verified_closed"]
                and markers[0]["body_state"] == "completed"
            )
            if markers[0]["mechanism"] == "windows-child-job":
                assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
            mark(
                "closed",
                complete=True,
                real_provider_calls=0,
                model_calls=0,
                no_forecast_coordinates_or_content_durable=True,
                strict_browser_closed=True,
            )
        finally:
            pilot.close()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
