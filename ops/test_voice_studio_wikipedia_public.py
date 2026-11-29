"""Actual authenticated Studio public-title review, disposable HTTP boundary only."""

from __future__ import annotations
import argparse
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import requests
from websockets.sync.server import serve
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from run_shared_voice_studio import socket_closed
from test_pilot_wikipedia_public_provider import WikipediaPublicTests, ARGS, UA
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
BASE = "studio-wikipedia-public-article-"
WIRE = "wikipedia-public-article-"
SOURCES = (
    "ops/test_voice_studio_wikipedia_public.py",
    "ops/run_shared_voice_studio.py",
    *(
        "prototype/imperium/pilot/" + v
        for v in (
            "wikipedia_public_provider.py",
            "wikipedia_public_plan.py",
            "studio_wikipedia_public.py",
            "local_voice.py",
            "voice_lab/wikipedia-public-article-panel.js",
            "voice_lab/index.html",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
        )
    ),
)


@contextmanager
def room(pilot, ua, result):
    lab = BrowserVoiceLab(
        pilot, "owner", port=0, lifetime=300, local_reviews=True, wikipedia_public_user_agent=ua
    )
    try:
        with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield lab
            finally:
                if lab.connection is not None:
                    lab.connection.close()
                idle = lab.idle.wait(10)
                server.shutdown()
                thread.join(5)
                result["thread_closed"] = not thread.is_alive()
                result["host_cleanup"] = dict(lab.cleanup_stats)
                assert idle and result["thread_closed"]
    finally:
        result["port_closed"] = lab.port > 0 and socket_closed(lab.port)


def pins():
    return {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in SOURCES}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "model_calls": 0,
        "http_fixture_calls": [],
        "stages": [],
        "source_sha256": pins(),
        "sessions": [],
    }

    def save(stage=None):
        if stage:
            report["stages"].append(stage)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    save("armed")
    f = WikipediaPublicTests()
    f.setUp()

    def send_fixture(session, request, **kwargs):
        parsed = urlsplit(request.url)
        assert (
            not report["http_fixture_calls"]
            and parsed.scheme == "https"
            and parsed.netloc == "en.wikipedia.org"
            and parsed.path == "/w/api.php"
            and request.method == "GET"
            and request.body is None
        )
        expected = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "titles": ARGS["title"],
            "prop": "info|extracts|pageprops",
            "exintro": "1",
            "explaintext": "1",
            "exchars": "600",
            "exlimit": "1",
            "ppprop": "disambiguation",
            "meta": "siteinfo",
            "siprop": "rightsinfo",
        }
        assert parse_qs(parsed.query) == {k: [v] for k, v in expected.items()}
        assert (
            kwargs["allow_redirects"] is False
            and session.verify is True
            and session.trust_env is False
            and session.auth is None
            and not session.proxies
        )
        assert session.get_adapter(request.url).max_retries.total == 0
        assert (
            request.headers["User-Agent"] == UA
            and request.headers["Accept"] == "application/json"
            and request.headers["Accept-Encoding"] == "identity"
        )
        assert not any(k in request.headers for k in ("Authorization", "Cookie", "Proxy-Authorization"))
        payload = json.dumps(f.response(), ensure_ascii=False).encode("utf8")
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "application/json; charset=utf-8"
        response.headers["Content-Length"] = str(len(payload))
        response.raw = BytesIO(payload)
        report["http_fixture_calls"].append(
            {"exact_closed_title_params": True, "status": 200, "fixture": True}
        )
        save()
        return response

    def forbidden(**_ctx):
        report["model_calls"] += 1
        raise AssertionError("Public article read must never use the model")

    try:
        with TemporaryDirectory(prefix="vance-article-fixture-") as directory:
            store = Store(Path(directory) / "pilot.sqlite3")
            store.register(
                "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1")
            model = SimpleNamespace(respond=forbidden)
            normal = build_owner_pilot(
                {"state_directory": directory},
                store,
                model,
                "owner",
                allow_local_only=True,
                daily_model_calls=10,
            )
            offline = build_owner_pilot(
                {"state_directory": directory},
                store,
                model,
                "owner",
                allow_local_only=True,
                offline=True,
                daily_model_calls=10,
            )

            def counts():
                with store.read_db() as db:
                    return tuple(
                        db.execute("SELECT count(*) FROM " + t).fetchone()[0]
                        for t in ("messages", "tasks", "memories", "schedules", "usage")
                    )

            def audits():
                with store.read_db() as db:
                    return [
                        json.loads(r[0])
                        for r in db.execute(
                            "SELECT detail FROM activity WHERE event='public-article-verified'"
                        )
                    ]

            baseline = counts()
            try:
                with (
                    patch.object(requests.Session, "send", autospec=True, side_effect=send_fixture),
                    browser(chrome, output, profile_prefix="vance-wikipedia-chrome-") as (
                        rpc,
                        js,
                        click,
                        shot,
                    ),
                ):

                    def enter(lab):
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            ),
                            seconds=20,
                        )
                        if js("!el('studio-onboarding').hidden"):
                            click("#setup-skip")
                        js(
                            "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.articleFrames=[];ws.addEventListener('message',e=>{try{let v=JSON.parse(e.data);if(v.type.startsWith('wikipedia-public-article-'))articleFrames.push(v)}catch{}});true"
                        )

                    def leave():
                        click("#leave")
                        until(
                            lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=10
                        )

                    info = {}
                    report["sessions"].append(info)
                    with room(normal, None, info) as lab:
                        enter(lab)
                        until(
                            lambda: js(
                                "!el('studio-wikipedia-public-article').hidden&&!el('studio-wikipedia-public-article-availability').hidden&&el('studio-wikipedia-public-article-open').disabled"
                            ),
                            seconds=12,
                        )
                        assert not report["http_fixture_calls"]
                        leave()
                    save("operator-contact-missing-visible-unavailable-no-http")
                    info = {}
                    report["sessions"].append(info)
                    with room(normal, UA, info) as lab:
                        enter(lab)
                        until(
                            lambda: js(
                                "!el('studio-wikipedia-public-article-open').disabled&&el('studio-wikipedia-public-article-availability').hidden"
                            ),
                            seconds=12,
                        )
                        root = "el('studio-wikipedia-public-article-panel')"

                        def by_text(label):
                            return f"Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)})"

                        def button(label):
                            expr = by_text(label)
                            until(lambda: js(f"!!{expr}&&!{expr}.disabled"), seconds=8)
                            js(expr + ".click();true")

                        def review():
                            click("#" + BASE + "open")
                            js(
                                f"{root}.querySelector('input[type=text]').value={json.dumps(ARGS['title'])};{root}.querySelector('input[type=text]').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                            )
                            button("Review exact article title")
                            until(lambda: js(f"!!{by_text('Confirm public article read')}"), seconds=10)
                            value = js(
                                "articleFrames.filter(v=>v.type==='wikipedia-public-article-preview').at(-1)"
                            )
                            assert value["review"]["args"] == ARGS and js(
                                f"{by_text('Confirm public article read')}.disabled"
                            )
                            assert (
                                js(f"{root}.textContent.includes('network IP address')")
                                and not report["http_fixture_calls"]
                            )
                            return value

                        cancelled = review()
                        button("Close")
                        stale = {
                            "type": WIRE + "confirm",
                            "request": "a" * 24,
                            "scope": cancelled["scope"],
                            "generation": cancelled["generation"],
                            "preview_request": cancelled["request"],
                            "review_id": cancelled["review"]["review_id"],
                            "review_digest": cancelled["review"]["review_digest"],
                            "args": ARGS,
                            "public_title_reviewed": True,
                        }
                        js(f"send({json.dumps(stale)});true")
                        until(
                            lambda: js(
                                "articleFrames.some(v=>v.request==='aaaaaaaaaaaaaaaaaaaaaaaa'&&v.status==='unavailable')"
                            ),
                            seconds=10,
                        )
                        assert not report["http_fixture_calls"] and not audits()
                        save("review-cancel-stale-confirm-no-http")
                        reviewed = review()
                        js(f"{root}.scrollIntoView({{block:'center'}});true")
                        shot("01-exact-public-title-review")
                        js(
                            f"{root}.querySelector('input[type=checkbox]').checked=true;{root}.querySelector('input[type=checkbox]').dispatchEvent(new Event('change',{{bubbles:true}}));true"
                        )
                        button("Confirm public article read")
                        try:
                            until(
                                lambda: js(
                                    f"{root}.textContent.includes('Exact English Wikipedia article introduction')"
                                ),
                                seconds=15,
                            )
                        except TimeoutError:
                            report["synthetic_terminal_frames"] = js(
                                "articleFrames.map(v=>({type:v.type,status:v.status,has_view:!!v.view}))"
                            )
                            report["synthetic_panel_status"] = js(f"{root}.textContent")
                            save()
                            raise
                        result = js(
                            "articleFrames.filter(v=>v.type==='wikipedia-public-article-result'&&v.status==='verified').at(-1)"
                        )
                        v = result["view"]
                        r = v["record"]
                        assert (
                            result["review_id"] == reviewed["review"]["review_id"]
                            and result["review_digest"] == reviewed["review"]["review_digest"]
                            and v["title"] == ARGS["title"]
                        )
                        assert len(report["http_fixture_calls"]) == 1 and 0 < result["display_ms"] <= 120000
                        assert js(
                            f"{root}.textContent.includes({json.dumps(f.page['extract'])})&&!{root}.querySelector('literal,img,script')"
                        )
                        anchors = js(
                            f"Array.from({root}.querySelectorAll('a'),a=>[a.getAttribute('href'),a.getAttribute('rel')])"
                        )
                        assert {a[0] for a in anchors} == {
                            r["source_url"],
                            r["observed_revision_url"],
                            r["license_url"],
                        } and all(a[1] == "noopener noreferrer" for a in anchors)
                        assert audits() == [
                            {
                                "provider": "wikipedia-public",
                                "operation": "wikipedia.article.get",
                                "verified": True,
                                "retrieved_at": v["retrieved_at"],
                                "provider_metadata_persisted": False,
                            }
                        ]
                        assert counts() == baseline and report["model_calls"] == 0
                        with store.read_db() as db:
                            journal = "\n".join(db.iterdump())
                        assert all(
                            x not in journal
                            for x in (
                                ARGS["title"],
                                f.page["extract"],
                                reviewed["review"]["review_id"],
                                reviewed["review"]["review_digest"],
                                UA,
                            )
                        )
                        shot("02-exact-attributed-intro")
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            mobile=False,
                            deviceScaleFactor=1,
                        )
                        js(f"{root}.scrollIntoView({{block:'center'}});true")
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        shot("03-article-mobile")
                        rpc("Emulation.clearDeviceMetricsOverride")
                        save("exact-one-fixture-get-literal-attribution-generic-audit-mobile")
                        click("#stop")
                        until(lambda: js(f"{root}.hidden&&{root}.children.length===0"), seconds=10)
                        leave()
                    info = {}
                    report["sessions"].append(info)
                    with room(offline, UA, info) as lab:
                        enter(lab)
                        assert js(
                            "el('studio-wikipedia-public-article').hidden&&el('studio-wikipedia-public-article-open').disabled"
                        )
                        leave()
                    assert (
                        counts() == baseline
                        and report["model_calls"] == 0
                        and len(report["http_fixture_calls"]) == 1
                    )
                    save("stop-clears-result-offline-denied-no-model-or-durable-copy")
            finally:
                normal.close()
                offline.close()
        markers = [json.loads(x.read_text(encoding="utf8")) for x in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["after"]["active"] == 0 and markers[0]["verified_closed"]
        assert pins() == report["source_sha256"] and all(
            v["thread_closed"] and v["port_closed"] for v in report["sessions"]
        )
        report.update(complete=True, strict_browser_closed=True, sources_unchanged=True)
        save("closed")
    except BaseException as exc:
        import traceback

        report["failure_type"] = type(exc).__name__
        report["failure_location"] = traceback.format_exc(limit=5)
        save()
        raise
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))
