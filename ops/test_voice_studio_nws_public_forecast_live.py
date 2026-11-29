"""One bounded live NWS public read via actual authenticated disposable Studio.

No credentials, owner's location, retry, model, other provider, or spend. Only
the coordinates published in NWS's official API documentation are used:
https://www.weather.gov/documentation/services-web-api. On any provider failure
report the sanitized status and stop; do not adapt production validation.
"""

import argparse
import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

import requests

from imperium.pilot import nws_public_provider as nws
from imperium.pilot.contracts import ProviderError
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ARGS = {"latitude": "39.7456", "longitude": "-97.0892", "periods": 2}
POINT = "/points/39.7456,-97.0892"
GRID = re.compile(r"/gridpoints/[A-Z]{3}/[0-9]{1,5},[0-9]{1,5}/forecast\Z")
DOC = "https://www.weather.gov/documentation/services-web-api"


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "live_verified": False,
        "spend": 0,
        "source": DOC,
        "location": "NWS public documentation example; not owner location",
        "evidence": "actual authenticated disposable Chromium; one bounded live NWS public read chain",
        "stages": [],
        "http": [],
        "provider_error": None,
        "model_calls": 0,
    }
    path = output / "report.json"

    def save(stage=None, **details):
        if stage:
            report["stages"].append(stage)
        report.update(details)
        path.write_text(json.dumps(report, indent=2), encoding="utf8")

    real_send = requests.Session.send
    real_execute = nws.NwsForecastConnector.execute

    def trace_send(session, request, **kw):
        parsed = urlsplit(request.url)
        # The actual production adapter already validates the fixed origin and
        # mapping. This independent fixture fence allows no redirect, retry,
        # other request, authentication or proxy workaround.
        calls = report["http"]
        assert parsed.scheme == "https" and parsed.netloc == "api.weather.gov"
        assert not parsed.query and not parsed.fragment and request.method == "GET"
        assert (not calls and parsed.path == POINT) or (len(calls) == 1 and GRID.fullmatch(parsed.path))
        assert kw.get("allow_redirects") is False and kw.get("verify") is True
        assert session.trust_env is False and session.auth is None and not session.proxies
        assert session.get_adapter(request.url).max_retries.total == 0
        assert request.headers.get("User-Agent") == "VANCE-Pilot/1.0"
        assert request.headers.get("Accept") == "application/geo+json"
        assert request.headers.get("Accept-Encoding") == "identity"
        assert not any(name in request.headers for name in ("Authorization", "Cookie", "Proxy-Authorization"))
        row = {"route": "points" if not calls else "mapped-grid-forecast"}
        calls.append(row)
        started = time.monotonic()
        try:
            response = real_send(session, request, **kw)
            row.update(
                status=response.status_code,
                date_header_present="Date" in response.headers,
                cache_control_present="Cache-Control" in response.headers,
                expires_header_present="Expires" in response.headers,
                geojson_media_type=response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                == "application/geo+json",
            )
            return response
        except requests.RequestException as error:
            row["transport_error"] = type(error).__name__
            raise
        finally:
            row["elapsed_ms"] = round((time.monotonic() - started) * 1000)
            save()

    def trace_execute(connector, *args, **kw):
        try:
            return real_execute(connector, *args, **kw)
        except ProviderError as error:
            # Closed production error code only, never raw provider data.
            report["provider_error"] = (
                error.code
                if re.fullmatch(r"(?:nws-[a-z-]{1,64}|permission-revoked)", error.code)
                else "other"
            )
            save()
            raise

    def model(**_context):
        report["model_calls"] += 1
        raise AssertionError("The explicit public forecast must not call a model")

    def timestamp(value):
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()

    source_files = [
        Path(nws.__file__),
        Path(nws.__file__).with_name("studio_nws_public.py"),
        Path(nws.__file__).with_name("local_voice.py"),
        Path(nws.__file__).parent / "voice_lab" / "nws-public-forecast-panel.js",
    ]
    hashes = {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in source_files}
    save("single-live-probe-armed", source_sha256=hashes)
    pilot = None
    try:
        with TemporaryDirectory(prefix="vance-nws-public-live-") as folder:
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

            def audits():
                with store.read_db() as db:
                    return [
                        json.loads(row[0])
                        for row in db.execute(
                            "SELECT detail FROM activity WHERE account_id='owner' AND event='public-forecast-verified'"
                        )
                    ]

            baseline = counts()
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                SimpleNamespace(respond=model),
                "owner",
                allow_local_only=True,
                daily_model_calls=20,
            )
            assert pilot.connector is None and pilot.sms_adapter is None and pilot.local_token_store is None
            assert not pilot.has_external_read_service
            with (
                patch.object(requests.Session, "send", trace_send),
                patch.object(nws.NwsForecastConnector, "execute", trace_execute),
                browser(chrome, output, profile_prefix="vance-nws-public-live-chrome-") as (
                    rpc,
                    js,
                    click,
                    _shot,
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
                js("""document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));
                    window.nwsRequests=[];window.nwsResponses=[];
                    ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type?.startsWith('nws-public-forecast-'))nwsResponses.push(v);}catch{}});
                    const old=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type?.startsWith('nws-public-forecast-'))nwsRequests.push(v);}catch{}return old.call(this,raw);};""")
                root = "document.getElementById('studio-nws-public-forecast-panel')"
                outer = "document.getElementById('studio-nws-public-forecast')"
                until(
                    lambda: js(
                        f"!{outer}.hidden&&!document.getElementById('studio-nws-public-forecast-open').disabled&&!document.getElementById('send').disabled"
                    ),
                    seconds=20,
                )
                assert js(f"{root}.hidden&&nwsRequests.length===0")
                assert (
                    not report["http"] and not report["model_calls"] and counts() == baseline and not audits()
                )
                click("#studio-nws-public-forecast-open")
                until(lambda: js(f"!{root}.hidden"))
                js(
                    f"""(()=>{{const r={root},fields=r.querySelectorAll('input[type=text]'),periods=r.querySelector('select');fields[0].value={json.dumps(ARGS["latitude"])};fields[1].value={json.dumps(ARGS["longitude"])};periods.value='2';for(const input of [...fields,periods])input.dispatchEvent(new Event('input',{{bubbles:true}}));}})()"""
                )

                def control(label):
                    target = f"Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)})"
                    until(lambda: js(f"Boolean({target}&&!{target}.disabled)"))
                    js(f"{target}.click()")

                control("Check exact coordinates")
                until(
                    lambda: js(
                        f"Array.from({root}.querySelectorAll('button')).some(b=>b.textContent==='Confirm public forecast read')"
                    )
                )
                sent = js("nwsRequests.filter(x=>x.type==='nws-public-forecast-preview').at(-1)")
                reviewed = js("nwsResponses.filter(x=>x.type==='nws-public-forecast-preview').at(-1)")
                assert (
                    sent["args"] == ARGS
                    and reviewed["review"]["args"] == ARGS
                    and reviewed["request"] == sent["request"]
                )
                assert js(
                    f"{root}.querySelector('input[type=checkbox]').checked===false&&Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==='Confirm public forecast read').disabled"
                )
                assert js(
                    f"{root}.textContent.includes('https://api.weather.gov')&&{root}.textContent.includes('No account connection')"
                )
                assert (
                    not report["http"] and not report["model_calls"] and counts() == baseline and not audits()
                )
                save("exact-local-preview-and-explicit-consent-required", preconfirmation_http=0)

                js(
                    f"(()=>{{const c={root}.querySelector('input[type=checkbox]');c.checked=true;c.dispatchEvent(new Event('change',{{bubbles:true}}));}})()"
                )
                control("Confirm public forecast read")
                # One chain only, even after an unavailable result or timeout.
                until(lambda: js("nwsResponses.some(x=>x.type==='nws-public-forecast-result')"), seconds=32)
                result = js("nwsResponses.filter(x=>x.type==='nws-public-forecast-result').at(-1)")
                confirm = js("nwsRequests.filter(x=>x.type==='nws-public-forecast-confirm').at(-1)")
                assert confirm["args"] == ARGS and confirm["preview_request"] == sent["request"]
                assert confirm["public_location_reviewed"] is True
                assert (
                    result["request"] == confirm["request"]
                    and result["review_id"] == confirm["review_id"] == reviewed["review"]["review_id"]
                )
                assert js("nwsRequests.filter(x=>x.type==='nws-public-forecast-confirm').length===1")
                assert 1 <= len(report["http"]) <= 2 and counts() == baseline and not report["model_calls"]
                report["host_status"] = result["status"]
                sensitive = [
                    ARGS["latitude"],
                    ARGS["longitude"],
                    POINT,
                    sent["request"],
                    confirm["request"],
                    confirm["review_id"],
                ]
                if result["status"] == "verified":
                    view, audit = result["view"], audits()
                    assert len(report["http"]) == 2 and all(row["status"] == 200 for row in report["http"])
                    f = view["forecast"]
                    assert (view["latitude"], view["longitude"]) == (ARGS["latitude"], ARGS["longitude"])
                    assert (
                        f["requested_periods"] == 2 and 1 <= f["returned_periods"] == len(f["periods"]) <= 2
                    )
                    assert f["source_periods"] == f["returned_periods"] + f["omitted_periods"]
                    assert f["requested_count_available"] is (f["returned_periods"] == 2)
                    assert (
                        timestamp(f["updated_at"])
                        <= timestamp(f["generated_at"])
                        <= timestamp(view["retrieved_at"]) + 5
                    )
                    assert (
                        timestamp(view["retrieved_at"]) < timestamp(view["fresh_until"])
                        and 0 < result["display_ms"] <= 60000
                    )
                    assert (
                        not view["observations_retrieved"]
                        and not view["alerts_retrieved"]
                        and not view["safety_authority"]
                    )
                    assert view["metadata_retention"] == "transient-only" and view["source"] == nws.SOURCE
                    assert audit == [
                        {
                            "provider": "nws-public",
                            "operation": "nws.forecast.get",
                            "verified": True,
                            "retrieved_at": view["retrieved_at"],
                            "provider_metadata_persisted": False,
                        }
                    ]
                    assert js(
                        f"{root}.textContent.includes('Verified public grid forecast')&&{root}.textContent.includes('Prediction, not live observed conditions or warnings')&&{root}.textContent.includes('Verified cache freshness until')&&!{root}.querySelector('img,script,a')"
                    )
                    # Only sanitized freshness and coverage/count metadata in
                    # the probe report. No raw forecast or coordinate copies.
                    for period in f["periods"]:
                        sensitive.extend([period["start"], period["end"]])
                    save(
                        "live-facts-and-freshness-verified",
                        live_verified=True,
                        coverage={
                            k: f[k]
                            for k in (
                                "requested_periods",
                                "returned_periods",
                                "source_periods",
                                "omitted_periods",
                                "requested_count_available",
                            )
                        },
                        freshness={
                            "source_updated_at": f["updated_at"],
                            "generated_at": f["generated_at"],
                            "retrieved_at": view["retrieved_at"],
                            "fresh_until": view["fresh_until"],
                            "display_ms": result["display_ms"],
                        },
                        generic_verified_audit=True,
                    )
                else:
                    assert result["status"] in {"unavailable", "throttled", "uncertain", "cancelled"}
                    assert result["view"] is None and result["display_ms"] == 0 and not audits()
                    assert js(f"{root}.hidden&&{root}.children.length===0")
                    save("live-read-not-verified-no-retry", generic_verified_audit=False)
                with store.read_db() as db:
                    journal = "\n".join(db.iterdump())
                assert all(value not in journal for value in sensitive)
                click("#stop")
                until(lambda: js(f"{root}.hidden&&{root}.children.length===0"))
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=15,
                )
                assert counts() == baseline and report["model_calls"] == 0 and len(report["http"]) <= 2
                save(
                    "cleared-and-session-ended",
                    no_durable_coordinates_or_forecast=True,
                    no_conversation_or_work_records=True,
                    no_retry=True,
                )
            pilot.close()
            pilot = None
    finally:
        if pilot is not None:
            pilot.close()
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        closed = len(markers) == 1 and markers[0].get("verified_closed") is True
        if closed and markers[0]["mechanism"] == "windows-child-job":
            closed = markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
        stable = hashes == {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in source_files}
        complete = closed and stable and "cleared-and-session-ended" in report["stages"]
        save(
            "closed" if complete else "incomplete",
            complete=complete,
            strict_browser_closed=closed,
            source_unchanged=stable,
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = run(args.chrome, args.output)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["complete"] and report["live_verified"] else 1)
