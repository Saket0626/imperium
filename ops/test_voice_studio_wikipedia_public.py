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
            "studio_public_research_intent.py",
            "voice_lab/public-research-intent.js",
            "voice_lab/crossref-public-doi-panel.js",
            "voice_lab/nws-public-forecast-panel.js",
            "voice_lab/studio.css",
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


def run(chrome, output, composer_intent=False):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "composer_intent": composer_intent,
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
                            "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.articleFrames=[];window.intentFrames=[];window.publicWire=[];ws.addEventListener('message',e=>{try{let v=JSON.parse(e.data);if(v.type.startsWith('wikipedia-public-article-'))articleFrames.push(v);if(v.type==='studio-public-research-prepared')intentFrames.push(v)}catch{}});const oldPublicSend=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{let v=JSON.parse(raw);if(v.type.startsWith('studio-public-research-')||v.type.startsWith('crossref-public-doi-')||v.type.startsWith('nws-public-forecast-')||v.type.startsWith('wikipedia-public-article-')||v.type==='text')publicWire.push(v)}catch{}return oldPublicSend.call(this,raw)};true"
                        )

                    def leave():
                        click("#leave")
                        until(
                            lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=10
                        )

                    wiki_command = 'Read English Wikipedia introduction for title "' + ARGS["title"] + '"'
                    doi_command = 'Read Crossref metadata for DOI "10.5555/example"'
                    nws_command = "Read NWS forecast for public coordinates 39.7456, -97.0892 for 2 periods"
                    suggestion = "el('studio-public-research-suggestion')"

                    def edit_composer(text):
                        js(
                            f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                        )

                    def composer_prepare(text, expected, *, wire=True):
                        before = js("intentFrames.length")
                        count = js("publicWire.length")
                        edit_composer(text)
                        click("#send")
                        until(
                            lambda: js(
                                f"!{suggestion}.hidden&&{suggestion}.textContent.includes({json.dumps(expected)})"
                            ),
                            seconds=10,
                        )
                        assert js("el('text').value") == text
                        assert not report["http_fixture_calls"]
                        if wire:
                            assert js("intentFrames.length") > before
                            frame = js("intentFrames.at(-1)")
                            assert js("publicWire.filter(v=>v.type==='text').length===0")
                            return frame
                        assert js("intentFrames.length") == before and js("publicWire.length") == count
                        return None

                    def open_prefill(kind, section, inputs):
                        frame = js("intentFrames.at(-1)")
                        assert (
                            frame["suggestion"]["kind"] == kind and frame["suggestion"]["status"] == "ready"
                        )
                        before = js("publicWire.filter(v=>v.type.endsWith('-preview')).length")
                        click("#studio-public-research-open")
                        root_exp = f"el({json.dumps(section)})"
                        until(
                            lambda: js(f"!{root_exp}.hidden&&el('text').value===''&&{suggestion}.hidden"),
                            seconds=10,
                        )
                        assert (
                            js(
                                f"Array.from({root_exp}.querySelectorAll('input[type=text],select'),v=>v.value)"
                            )
                            == inputs
                        )
                        assert js("publicWire.filter(v=>v.type.endsWith('-preview')).length") == before
                        assert not report["http_fixture_calls"]
                        return root_exp

                    def panel_button(root_exp, label):
                        expr = f"Array.from({root_exp}.querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)})"
                        until(lambda: js(f"!!{expr}&&!{expr}.disabled"), seconds=8)
                        js(expr + ".click();true")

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
                        if composer_intent:
                            frame = composer_prepare(wiki_command, "review is unavailable in this session")
                            assert (
                                frame["suggestion"]["status"] == "unavailable"
                                and frame["suggestion"]["args"] is None
                            )
                            assert counts() == baseline and report["model_calls"] == 0
                            click("#studio-public-research-cancel")
                            edit_composer("")
                            save("composer-missing-operator-contact-preserves-text-no-journal")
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
                        if composer_intent:
                            composer_prepare(
                                'Read Crossref metadata for DOI "https://doi.org/10.5555/example"',
                                "not a supported exact public research request",
                                wire=False,
                            )
                            click("#studio-public-research-cancel")
                            edit_composer("")
                            composer_prepare(doi_command, "Ready to open the exact local review")
                            js(f"{suggestion}.scrollIntoView({{block:'center'}});true")
                            shot("00-composer-exact-doi-suggestion")
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=390,
                                height=844,
                                mobile=False,
                                deviceScaleFactor=1,
                            )
                            js(f"{suggestion}.scrollIntoView({{block:'center'}});true")
                            assert js("document.documentElement.scrollWidth<=innerWidth")
                            shot("00b-mobile-composer-exact-doi-suggestion")
                            rpc("Emulation.clearDeviceMetricsOverride")
                            doi_root = open_prefill(
                                "crossref-doi", "studio-crossref-public-doi-panel", ["10.5555/example"]
                            )
                            panel_button(doi_root, "Review exact DOI")
                            until(
                                lambda: js(
                                    f"{doi_root}.textContent.includes('Review exact public DOI')||{doi_root}.textContent.includes('Confirm public DOI read')"
                                ),
                                seconds=10,
                            )
                            panel_button(doi_root, "Close")
                            assert not report["http_fixture_calls"]
                            composer_prepare(nws_command, "Ready to open the exact local review")
                            forecast_root = open_prefill(
                                "nws-forecast",
                                "studio-nws-public-forecast-panel",
                                ["39.7456", "-97.0892", "2"],
                            )
                            panel_button(forecast_root, "Check exact coordinates")
                            until(
                                lambda: js(
                                    f"{forecast_root}.textContent.includes('Review exact public location')"
                                ),
                                seconds=10,
                            )
                            panel_button(forecast_root, "Close")
                            assert not report["http_fixture_calls"] and counts() == baseline
                            composer_prepare(wiki_command, "Ready to open the exact local review")
                            js("window.retiredResearchOpen=el('studio-public-research-open');true")
                            edit_composer("A different unsent draft")
                            assert js(f"{suggestion}.hidden")
                            js("retiredResearchOpen.click();true")
                            assert js(
                                "el('studio-wikipedia-public-article-panel').hidden&&el('text').value==='A different unsent draft'"
                            )
                            save("composer-doi-nws-prefill-review-only-malformed-and-edited-stale-refusal")
                        root = "el('studio-wikipedia-public-article-panel')"

                        def by_text(label):
                            return f"Array.from({root}.querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)})"

                        def button(label):
                            expr = by_text(label)
                            until(lambda: js(f"!!{expr}&&!{expr}.disabled"), seconds=8)
                            js(expr + ".click();true")

                        def review():
                            if composer_intent:
                                composer_prepare(wiki_command, "Ready to open the exact local review")
                                open_prefill(
                                    "wikipedia-article",
                                    "studio-wikipedia-public-article-panel",
                                    [ARGS["title"]],
                                )
                            else:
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
                        if composer_intent:
                            # Ordinary conversation still uses the actual normal model route.
                            ordinary = "What is an echo?"
                            ordinary_reply = "An echo is reflected sound."
                            original = model.respond

                            def ordinary_fixture(**context):
                                report["ordinary_fixture_model_calls"] = (
                                    report.get("ordinary_fixture_model_calls", 0) + 1
                                )
                                assert context["history"][-1]["content"] == ordinary
                                return {"reply": ordinary_reply, "action": None}, {"total_tokens": 12}

                            model.respond = ordinary_fixture
                            try:
                                edit_composer(ordinary)
                                click("#send")
                                until(
                                    lambda: js(
                                        f"el('thread').textContent.includes({json.dumps(ordinary_reply)})&&!el('send').disabled"
                                    ),
                                    seconds=15,
                                )
                            finally:
                                model.respond = original
                            assert report.get("ordinary_fixture_model_calls") == 1
                            assert not report["model_calls"]
                            with store.read_db() as db:
                                journal = "\n".join(db.iterdump())
                            assert all(
                                t not in journal
                                for t in (wiki_command, doi_command, nws_command, ARGS["title"])
                            )
                            until(
                                lambda: (
                                    lab.session is not None
                                    and not lab.session.busy
                                    and lab.session.reply is None
                                ),
                                seconds=12,
                            )
                            baseline = counts()
                            save("ordinary-composer-still-routes-real-model-contract")
                            edit_composer("Company on workshop")
                            click("#send")
                            until(lambda: js("studioCompanyActive===true&&!el('send').disabled"), seconds=12)
                            until(
                                lambda: (
                                    lab.session is not None
                                    and not lab.session.busy
                                    and lab.session.reply is None
                                ),
                                seconds=12,
                            )
                            private_before = counts()
                            wire_before = js("publicWire.length")
                            edit_composer(doi_command)
                            click("#send")
                            until(
                                lambda: js(
                                    f"!{suggestion}.hidden&&{suggestion}.textContent.includes('unavailable in this session')"
                                ),
                                seconds=10,
                            )
                            assert (
                                js("el('text').value") == doi_command
                                and js("publicWire.length") == wire_before
                                and counts() == private_before
                            )
                            # Even an exact raw forged local frame cannot reveal args or authorize a read in Company.
                            js(
                                f"send({{type:'studio-public-research-prepare',request:'{'b' * 24}',scope:companyScope,generation,text:{json.dumps(doi_command)}}});true"
                            )
                            until(
                                lambda: js(
                                    "intentFrames.some(v=>v.request==='bbbbbbbbbbbbbbbbbbbbbbbb'&&v.suggestion?.status==='unavailable'&&v.suggestion.args===null)"
                                ),
                                seconds=10,
                            )
                            report["company_no_effect_counts"] = {
                                "before": private_before,
                                "after": counts(),
                                "http": len(report["http_fixture_calls"]),
                            }
                            save()
                            assert counts() == private_before and len(report["http_fixture_calls"]) == 1
                            edit_composer("Company off")
                            click("#send")
                            until(lambda: js("studioCompanyActive===false&&!el('send').disabled"), seconds=12)
                            until(
                                lambda: (
                                    lab.session is not None
                                    and not lab.session.busy
                                    and lab.session.reply is None
                                ),
                                seconds=12,
                            )
                            baseline = counts()
                            save("company-local-denial-and-host-raw-frame-unavailable")
                        leave()
                    info = {}
                    report["sessions"].append(info)
                    with room(offline, UA, info) as lab:
                        enter(lab)
                        assert js(
                            "el('studio-wikipedia-public-article').hidden&&el('studio-wikipedia-public-article-open').disabled"
                        )
                        if composer_intent:
                            before = counts()
                            edit_composer(doi_command)
                            click("#send")
                            until(
                                lambda: js(
                                    f"!{suggestion}.hidden&&{suggestion}.textContent.includes('unavailable in this session')"
                                ),
                                seconds=10,
                            )
                            assert (
                                js("el('text').value") == doi_command
                                and js("publicWire.length===0")
                                and counts() == before
                            )
                            js(
                                f"send({{type:'studio-public-research-prepare',request:'{'c' * 24}',scope:companyScope,generation,text:{json.dumps(doi_command)}}});true"
                            )
                            until(
                                lambda: js(
                                    "intentFrames.some(v=>v.request==='cccccccccccccccccccccccc'&&v.suggestion?.status==='unavailable'&&v.suggestion.args===null)"
                                ),
                                seconds=10,
                            )
                            assert counts() == before and len(report["http_fixture_calls"]) == 1
                            edit_composer("")
                            save("offline-composer-refusal-no-wire-no-journal")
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
    p.add_argument("--composer-intent", action="store_true")
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output, a.composer_intent), indent=2))
