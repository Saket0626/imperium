"""Actual disposable Studio DOI panel. Opt-in live mode sends one public DOI.

Default is a captured HTTP fixture. Neither mode uses real owner information,
credentials, carrier, model, external work, or retries. Live mode is explicitly
selected and uses one independently published historical physics DOI.
"""

import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import requests

from imperium.pilot import crossref_public_provider as cr
from imperium.pilot.contracts import ProviderError
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_crossref_public_provider import CrossrefPublicTests
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


LIVE_DOI = "10.1103/physrev.47.777"
SOURCE = "https://journals.aps.org/pr/abstract/10.1103/PhysRev.47.777"
FIXTURE_DOI = "10.5555/fixture.2026/a-1"


def run(chrome, output, live=False):
    output.mkdir(parents=True, exist_ok=False)
    doi = LIVE_DOI if live else FIXTURE_DOI
    report = {
        "complete": False,
        "verified": False,
        "live": live,
        "spend": 0,
        "source": SOURCE if live else "disposable synthetic metadata fixture",
        "stages": [],
        "http": [],
        "model_calls": 0,
    }

    def save(stage=None, **values):
        if stage:
            report["stages"].append(stage)
        report.update(values)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    base = Path(cr.__file__).parent
    source_files = [
        base / n
        for n in (
            "crossref_public_provider.py",
            "crossref_public_plan.py",
            "studio_crossref_public.py",
            "local_voice.py",
        )
    ]
    source_files += [
        base / "voice_lab" / n
        for n in ("crossref-public-doi-panel.js", "index.html", "studio.js", "voice.js")
    ]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}
    save("armed", source_sha256=hashes)
    real_send, real_execute = requests.Session.send, cr.CrossrefDoiConnector.execute

    def trace_send(session, request, **kwargs):
        parsed = urlsplit(request.url)
        assert not report["http"] and parsed.scheme == "https" and parsed.netloc == "api.crossref.org"
        assert (
            parsed.path == "/v1/works"
            and not parsed.fragment
            and request.method == "GET"
            and request.body is None
        )
        assert parse_qs(parsed.query) == {"filter": ["doi:" + doi], "rows": ["1"], "select": [cr.SELECT]}
        assert kwargs.get("allow_redirects") is False and kwargs.get("verify") is True
        assert session.trust_env is False and session.auth is None and not session.proxies
        assert session.get_adapter(request.url).max_retries.total == 0
        assert request.headers.get("User-Agent") == "VANCE-Pilot/1.0"
        assert request.headers.get("Accept") == "application/json"
        assert request.headers.get("Accept-Encoding") == "identity"
        assert not any(k in request.headers for k in ("Authorization", "Cookie", "Proxy-Authorization"))
        row = {"route": "exact-doi-selected-fields"}
        report["http"].append(row)
        start = time.monotonic()
        try:
            if live:
                response = real_send(session, request, **kwargs)
            else:
                f = CrossrefPublicTests()
                f.setUp()
                payload = json.dumps(f.response(), ensure_ascii=False).encode("utf8")
                response = requests.Response()
                response.status_code = 200
                response.headers["Content-Type"] = "application/json"
                response.headers["Content-Length"] = str(len(payload))
                response.raw = BytesIO(payload)
            row.update(
                status=response.status_code,
                json_type=response.headers.get("Content-Type", "").split(";", 1)[0],
                date_header_present="Date" in response.headers,
            )
            return response
        except requests.RequestException as exc:
            row["transport_error"] = type(exc).__name__
            raise
        finally:
            row["elapsed_ms"] = round((time.monotonic() - start) * 1000)
            save()

    def trace_execute(connector, *args, **kw):
        try:
            return real_execute(connector, *args, **kw)
        except ProviderError as exc:
            report["provider_error"] = exc.code if exc.code.startswith("crossref-") else "other"
            save()
            raise

    def model(**_context):
        report["model_calls"] += 1
        raise AssertionError("Public DOI read may not call a model")

    pilot = None
    try:
        with TemporaryDirectory(prefix="vance-public-doi-") as folder:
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
                        for row in db.execute("SELECT detail FROM activity WHERE event='public-doi-verified'")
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
                patch.object(cr.CrossrefDoiConnector, "execute", trace_execute),
                browser(chrome, output, profile_prefix="vance-public-doi-chrome-") as (rpc, js, click, shot),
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
                   window.doiRequests=[];window.doiResponses=[];
                   ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type?.startsWith('crossref-public-doi-'))doiResponses.push(v);}catch{}});
                   const old=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type?.startsWith('crossref-public-doi-'))doiRequests.push(v);}catch{}return old.call(this,raw);};""")
                root = "document.getElementById('studio-crossref-public-doi-panel')"
                outer = "document.getElementById('studio-crossref-public-doi')"
                until(
                    lambda: js(
                        f"!{outer}.hidden&&!document.getElementById('studio-crossref-public-doi-open').disabled"
                    ),
                    seconds=20,
                )
                assert js(f"{root}.hidden&&doiRequests.length===0") and not report["http"]

                def control(label):
                    target = f"Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)})"
                    until(lambda: js(f"Boolean({target}&&!{target}.disabled)"))
                    js(f"{target}.click()")

                click("#studio-crossref-public-doi-open")
                until(lambda: js(f"!{root}.hidden"))
                js(
                    f"(()=>{{const e={root}.querySelector('input[type=text]');e.value={json.dumps(doi)};e.dispatchEvent(new Event('input',{{bubbles:true}}));}})()"
                )
                control("Review exact DOI")
                until(
                    lambda: js(
                        f"Array.from({root}.querySelectorAll('button')).some(b=>b.textContent==='Confirm public DOI read')"
                    )
                )
                sent = js("doiRequests.filter(x=>x.type==='crossref-public-doi-preview').at(-1)")
                reviewed = js("doiResponses.filter(x=>x.type==='crossref-public-doi-preview').at(-1)")
                assert sent["args"] == reviewed["review"]["args"] == {"doi": doi}
                assert reviewed["request"] == sent["request"]
                assert js(
                    f"{root}.querySelector('input[type=checkbox]').checked===false&&Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==='Confirm public DOI read').disabled"
                )
                assert js(
                    f"{root}.textContent.includes('https://api.crossref.org')&&{root}.textContent.includes('network IP address')"
                )
                assert not report["http"] and counts() == baseline and not audits()
                if not live:
                    shot("exact-doi-review")
                save("explicit-local-review-no-request", preconfirmation_http=0)
                js(
                    f"(()=>{{const c={root}.querySelector('input[type=checkbox]');c.checked=true;c.dispatchEvent(new Event('change',{{bubbles:true}}));}})()"
                )
                control("Confirm public DOI read")
                until(lambda: js("doiResponses.some(x=>x.type==='crossref-public-doi-result')"), seconds=35)
                result = js("doiResponses.filter(x=>x.type==='crossref-public-doi-result').at(-1)")
                confirm = js("doiRequests.filter(x=>x.type==='crossref-public-doi-confirm').at(-1)")
                assert confirm["args"] == {"doi": doi} and confirm["preview_request"] == sent["request"]
                assert confirm["public_doi_reviewed"] is True and result["request"] == confirm["request"]
                assert result["review_id"] == confirm["review_id"] == reviewed["review"]["review_id"]
                assert (
                    result["review_digest"] == confirm["review_digest"] == reviewed["review"]["review_digest"]
                )
                assert len(report["http"]) == 1 and not report["model_calls"] and counts() == baseline
                report["host_status"] = result["status"]
                sensitive = [
                    doi,
                    sent["request"],
                    confirm["request"],
                    confirm["review_id"],
                    confirm["review_digest"],
                ]
                if result["status"] == "verified":
                    view, audit = result["view"], audits()
                    record = view["record"]
                    assert report["http"][0]["status"] == 200 and view["doi"] == doi
                    assert (
                        view["metadata_retention"] == "transient-only"
                        and view["paper_content_retrieved"] is False
                    )
                    assert 0 < result["display_ms"] <= 60000 and view["source"] == cr.SOURCE
                    assert audit == [
                        {
                            "provider": "crossref-public",
                            "operation": "crossref.doi.get",
                            "verified": True,
                            "retrieved_at": view["retrieved_at"],
                            "provider_metadata_persisted": False,
                        }
                    ]
                    if live:
                        assert record["issued_year"] == 1935 and record["authors_reported"] == 3
                        assert [a["family"] for a in record["authors"]] == ["Einstein", "Podolsky", "Rosen"]
                        assert (
                            record["title"]
                            == "Can Quantum-Mechanical Description of Physical Reality Be Considered Complete?"
                        )
                    else:
                        assert (
                            record["title"] == "A literal <i>synthetic title</i>"
                            and record["authors_omitted"] == 2
                        )
                    assert js(
                        f"{root}.textContent.includes('Exact Crossref bibliographic metadata')&&!{root}.querySelector('img,script,a,i')"
                    )
                    assert js(f"{root}.textContent.includes({json.dumps(record['title'])})")
                    sensitive.append(record["title"])
                    save(
                        "verified-exact-metadata-and-generic-audit",
                        verified=True,
                        author_count=record["authors_reported"],
                        authors_shown=len(record["authors"]),
                        authors_omitted=record["authors_omitted"],
                        issued_year=record["issued_year"],
                        retrieved_at=view["retrieved_at"],
                        display_ms=result["display_ms"],
                    )
                    if not live:
                        shot("exact-metadata-desktop")
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            deviceScaleFactor=1,
                            mobile=False,
                        )
                        js(f"{root}.scrollIntoView({{block:'center'}})")
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        shot("exact-metadata-mobile")
                        rpc("Emulation.clearDeviceMetricsOverride")
                else:
                    assert live and result["view"] is None and result["display_ms"] == 0 and not audits()
                    save("live-unavailable-no-retry")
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
                assert counts() == baseline and not report["model_calls"] and len(report["http"]) == 1
                save(
                    "cleared-and-ended", no_durable_doi_or_metadata=True, no_work_or_model=True, no_retry=True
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
        stable = hashes == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}
        complete = closed and stable and "cleared-and-ended" in report["stages"]
        save(
            "closed" if complete else "incomplete",
            complete=complete,
            strict_browser_closed=closed,
            source_unchanged=stable,
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--live-synthetic-doi", action="store_true")
    args = parser.parse_args()
    report = run(args.chrome, args.output, args.live_synthetic_doi)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["complete"] and report["verified"] else 1)
