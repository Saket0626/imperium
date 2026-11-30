"""Actual disposable Studio ISBN workflow. Captures exact HTTP; never live source."""

import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import requests
from imperium.pilot import openlibrary_public_provider as ol
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_openlibrary_public_provider import ARGS, OpenLibraryPublicTests
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "verified": False,
        "live": False,
        "spend": 0,
        "source": "disposable synthetic exact ISBN metadata",
        "stages": [],
        "http": [],
        "model_calls": 0,
    }
    base = Path(ol.__file__).parent
    source_files = (
        [
            base / n
            for n in (
                "openlibrary_public_provider.py",
                "openlibrary_public_plan.py",
                "studio_openlibrary_public.py",
                "studio_public_research_intent.py",
                "local_voice.py",
            )
        ]
        + [
            base / "voice_lab" / n
            for n in (
                "openlibrary-public-isbn-panel.js",
                "public-research-intent.js",
                "index.html",
                "studio.js",
                "voice.js",
            )
        ]
        + [Path(__file__), Path(OpenLibraryPublicTests.__module__.replace(".", "/") + ".py")]
    )
    # Pin the fixture source as well, independent of test invocation directory.
    source_files[-1] = base.parent.parent / "tests" / "test_pilot_openlibrary_public_provider.py"

    def hashes():
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}

    pins = hashes()

    def save(stage=None, **values):
        if stage:
            report["stages"].append(stage)
        report.update(values)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    save("armed", source_sha256=pins)

    def trace_send(session, request, **kwargs):
        url = urlsplit(request.url)
        assert not report["http"] and url.scheme == "https" and url.netloc == "openlibrary.org"
        assert (
            url.path == "/api/books" and not url.fragment and request.method == "GET" and request.body is None
        )
        assert parse_qs(url.query) == {
            "bibkeys": ["ISBN:" + ARGS["isbn"]],
            "jscmd": ["data"],
            "format": ["json"],
        }
        assert kwargs.get("allow_redirects") is False and kwargs.get("verify") is True
        assert session.trust_env is False and session.auth is None and not session.proxies
        assert session.get_adapter(request.url).max_retries.total == 0
        assert request.headers.get("User-Agent") == "VANCE-Pilot/1.0"
        assert request.headers.get("Accept") == "application/json"
        assert request.headers.get("Accept-Encoding") == "identity"
        assert not any(k in request.headers for k in ("Authorization", "Cookie", "Proxy-Authorization"))
        fixture = OpenLibraryPublicTests()
        fixture.setUp()
        payload = json.dumps(fixture.response(), ensure_ascii=False).encode("utf8")
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "application/json"
        response.headers["Content-Length"] = str(len(payload))
        response.raw = BytesIO(payload)
        report["http"].append(
            {"route": "exact-isbn-catalog", "fixture_status": 200, "body_bytes": len(payload)}
        )
        save()
        return response

    def model(**_context):
        report["model_calls"] += 1
        raise AssertionError("An ISBN public review may not call a model")

    pilot = None
    try:
        with TemporaryDirectory(prefix="vance-public-isbn-") as folder:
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
                            "SELECT detail FROM activity WHERE event='public-isbn-verified'"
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
                browser(chrome, output, profile_prefix="vance-public-isbn-chrome-") as (rpc, js, click, shot),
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
                   window.isbnRequests=[];window.isbnResponses=[];
                   ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type?.startsWith('openlibrary-public-isbn-')||v.type?.startsWith('studio-public-research-'))isbnResponses.push(v);}catch{}});
                   const old=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type?.startsWith('openlibrary-public-isbn-')||v.type?.startsWith('studio-public-research-'))isbnRequests.push(v);}catch{}return old.call(this,raw);};""")
                root = "document.getElementById('studio-openlibrary-public-isbn-panel')"
                outer = "document.getElementById('studio-openlibrary-public-isbn')"
                until(
                    lambda: js(
                        f"!{outer}.hidden&&!document.getElementById('studio-openlibrary-public-isbn-open').disabled"
                    ),
                    seconds=20,
                )
                assert js(f"{root}.hidden&&isbnRequests.length===0") and not report["http"]
                typed = 'Read Open Library metadata for ISBN "978-0-14-032872-1"'
                js(
                    f"""(()=>{{const e=document.getElementById('text');e.value={json.dumps(typed)};e.dispatchEvent(new Event('input',{{bubbles:true}}));}})()"""
                )
                until(lambda: js("!document.getElementById('send').disabled"))
                click("#send")
                until(
                    lambda: js(
                        "!!document.getElementById('studio-public-research-open')&&!document.getElementById('studio-public-research-open').disabled"
                    )
                )
                assert js(f"document.getElementById('text').value==={json.dumps(typed)}&&{root}.hidden")
                assert not report["http"] and not audits() and counts() == baseline
                click("#studio-public-research-open")
                until(
                    lambda: js(
                        f"!{root}.hidden&&{root}.querySelector('input[type=text]').value==='9780140328721'"
                    )
                )
                assert js("document.getElementById('text').value===''") and not report["http"]
                save("composer-local-suggestion-opens-exact-isbn-entry")

                def control(label):
                    expression = f"Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)})"
                    until(lambda: js(f"Boolean({expression}&&!{expression}.disabled)"))
                    js(f"{expression}.click()")

                control("Review exact ISBN")
                until(
                    lambda: js(
                        f"Array.from({root}.querySelectorAll('button')).some(b=>b.textContent==='Confirm public ISBN read')"
                    )
                )
                sent = js("isbnRequests.filter(x=>x.type==='openlibrary-public-isbn-preview').at(-1)")
                reviewed = js("isbnResponses.filter(x=>x.type==='openlibrary-public-isbn-preview').at(-1)")
                assert sent["args"] == reviewed["review"]["args"] == ARGS
                assert js(
                    f"{root}.querySelector('input[type=checkbox]').checked===false&&Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==='Confirm public ISBN read').disabled"
                )
                assert js(
                    f"{root}.textContent.includes('https://openlibrary.org')&&{root}.textContent.includes('network IP')"
                )
                assert not report["http"] and counts() == baseline and not audits()
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js(f"{root}.scrollIntoView({{block:'center'}})")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                shot("exact-isbn-review-mobile")
                save("explicit-unchecked-review-no-request", preconfirmation_http=0)
                js(
                    f"""(()=>{{const c={root}.querySelector('input[type=checkbox]');c.checked=true;c.dispatchEvent(new Event('change',{{bubbles:true}}));}})()"""
                )
                control("Confirm public ISBN read")
                until(
                    lambda: js("isbnResponses.some(x=>x.type==='openlibrary-public-isbn-result')"), seconds=35
                )
                result = js("isbnResponses.filter(x=>x.type==='openlibrary-public-isbn-result').at(-1)")
                confirm = js("isbnRequests.filter(x=>x.type==='openlibrary-public-isbn-confirm').at(-1)")
                assert result["status"] == "verified"
                assert confirm["args"] == ARGS and confirm["preview_request"] == sent["request"]
                assert confirm["public_isbn_reviewed"] is True and result["request"] == confirm["request"]
                assert result["review_id"] == confirm["review_id"] == reviewed["review"]["review_id"]
                assert (
                    result["review_digest"] == confirm["review_digest"] == reviewed["review"]["review_digest"]
                )
                assert len(report["http"]) == 1 and not report["model_calls"] and counts() == baseline
                view, record = result["view"], result["view"]["record"]
                assert view["isbn"] == ARGS["isbn"] and view["source"] == ol.SOURCE
                assert (
                    view["metadata_retention"] == "transient-only" and view["book_content_requested"] is False
                )
                assert (
                    record["title"] == "Synthetic <i>literal book title</i>"
                    and record["edition_id"] == "OL7353617M"
                )
                assert record["number_of_pages"] == 96 and record["authors_omitted"] == 2
                assert (
                    record["publishers"] == ["Example Publisher"]
                    and record["publication_date"] == "October 1, 1988"
                )
                assert 0 < result["display_ms"] <= 60000 and audits() == [
                    {
                        "provider": ol.PROVIDER,
                        "operation": ol.ISBN_GET,
                        "verified": True,
                        "retrieved_at": view["retrieved_at"],
                        "provider_metadata_persisted": False,
                    }
                ]
                assert js(
                    f"{root}.textContent.includes('Open Library ISBN catalog record')&&!{root}.querySelector('img,script,a,i')"
                )
                assert js(f"{root}.textContent.includes({json.dumps(record['title'])})")
                assert not js(
                    f"{root}.textContent.includes('Unrequested body text')||{root}.textContent.includes('never-follow.invalid')"
                )
                assert js("document.documentElement.scrollWidth<=innerWidth")
                js(f"{root}.scrollIntoView({{block:'start'}})")
                shot("verified-isbn-metadata-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                shot("verified-isbn-metadata-desktop")
                save(
                    "one-exact-fixture-read-literal-transient-audit",
                    verified=True,
                    author_count=record["authors_reported"],
                    authors_shown=len(record["authors"]),
                    authors_omitted=record["authors_omitted"],
                    display_ms=result["display_ms"],
                    retrieved_at=view["retrieved_at"],
                )
                with store.read_db() as db:
                    journal = "\n".join(db.iterdump())
                for value in (
                    ARGS["isbn"],
                    record["title"],
                    confirm["review_id"],
                    confirm["review_digest"],
                    confirm["request"],
                    sent["request"],
                    "Unrequested body text",
                ):
                    assert value not in journal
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
                    "cleared-and-ended",
                    no_durable_isbn_or_metadata=True,
                    no_work_or_model=True,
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
        stable = pins == hashes()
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
    args = parser.parse_args()
    report = run(args.chrome, args.output)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["complete"] and report["verified"] else 1)
