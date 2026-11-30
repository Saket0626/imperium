"""Actual authenticated Chrome Studio verified Gmail read -> exact reply -> synthetic Gmail mailbox."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot.google import GoogleConnector
from test_pilot_local_review import LocalReviewTests
from test_pilot_studio_gmail_reply import source_message
from test_voice_studio_calendar_entry import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, output):
    root = Path(__file__).resolve().parents[1]
    paths = [
        "ops/test_voice_studio_gmail_reply.py",
        "prototype/tests/test_pilot_studio_gmail_reply.py",
        *[
            "prototype/imperium/pilot/" + name
            for name in (
                "studio_gmail_reply.py",
                "studio_calendar_offer.py",
                "studio_calendar_entry.py",
                "engine.py",
                "google.py",
                "store.py",
                "local_voice.py",
                "local_review.py",
                "revisions.py",
                "voice_conversation.py",
                "voice_lab/gmail-reply-panel.js",
                "voice_lab/index.html",
                "voice_lab/studio.js",
                "voice_lab/voice.js",
                "voice_lab/studio.css",
            )
        ],
    ]

    def hashes():
        return {p: sha256((root / p).read_bytes()).hexdigest() for p in paths}

    frozen = hashes()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "evidence": "Authenticated actual isolated Chrome Studio with disposable GoogleHTTP mailbox; no live reads/sends or physical audio.",
        "source_sha256": frozen,
        "stages": [],
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    f = LocalReviewTests()
    f.setUp()
    f.session.close()
    try:
        f.now = time.time()
        f.store.clock = time.time
        f.tokens.save("owner", f.tokens.load("owner") | {"expires_at": f.now + 3600})
        f.pilot.connector = lambda account: GoogleConnector(
            account, f.tokens, session=f.http, clock=time.time
        )
        f.http.messages["source1"] = source_message()
        f.model.plan = {"reply": "", "action": {"name": "gmail.read", "arguments": {"message_id": "source1"}}}
        with (
            patch("requests.Session.send", side_effect=AssertionError("real network request")) as network,
            room(f.pilot) as lab,
            browser(chrome, output, profile_prefix="vance-gmail-reply-chrome-") as (rpc, js, click, shot),
        ):
            rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!document.getElementById('studio-onboarding').hidden"):
                click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.replyReviews=[];window.replies=[];window.details=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)replyReviews.push(v.review);if(v.type==='reply')replies.push(v);if(v.type==='studio-action-detail')details.push(v)}catch{}})"
            )

            def review(operation):
                until(
                    lambda: js(
                        f"replyReviews.some(r=>r.operation==={json.dumps(operation)})&&!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                    ),
                    seconds=25,
                )
                return js(f"replyReviews.filter(r=>r.operation==={json.dumps(operation)}).at(-1)")

            js(
                "document.getElementById('text').value='Read Gmail message source1.';document.getElementById('text').dispatchEvent(new Event('input'))"
            )
            click("#send")
            original = review("gmail.read")
            source = original["action_id"]
            assert f.store.task(source)["state"] == "proposed" and not f.http.calls
            click(".action-controls button.primary")
            until(lambda: f.store.task(source)["state"] == "verified", seconds=25)
            until(
                lambda: js(
                    "document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"
                ),
                seconds=20,
            )
            before = deepcopy(f.http.calls)
            model_count = len(f.model.contexts)
            assert len(before) == 1 and f.http.send_count == 0
            click('[data-workspace-destination="activity"]')
            until(
                lambda: js(
                    f"[...document.querySelectorAll('#studio-tasks li')].some(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(source)}))"
                ),
                seconds=25,
            )
            js(
                f"(()=>{{const r=[...document.querySelectorAll('#studio-tasks li')].find(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(source)}));const b=r.querySelector('.task-detail-toggle');if(b.getAttribute('aria-expanded')==='true')b.click();}})()"
            )
            js(
                f"(()=>{{const r=[...document.querySelectorAll('#studio-tasks li')].find(x=>[...x.querySelectorAll('code')].some(c=>c.textContent==={json.dumps(source)}));r.querySelector('.task-detail-toggle').click();}})()"
            )
            control = "[...document.querySelectorAll('#studio-tasks button')].find(b=>b.textContent==='Reply to this email')"
            try:
                until(lambda: js("!!(" + control + ")"), seconds=25)
            except TimeoutError:
                shot("diagnostic-source-panel-timeout")
                print(
                    json.dumps(
                        js(
                            "({details,header:document.getElementById('studio-header-state').textContent,activity:document.getElementById('studio-tasks').innerText})"
                        ),
                        indent=2,
                    )
                )
                raise
            js("(" + control + ").click()")
            until(
                lambda: js(
                    "!document.querySelector('#studio-gmail-reply').hidden&&!!document.querySelector('#studio-gmail-reply-body')"
                )
            )
            assert js(
                "document.querySelector('#studio-gmail-reply').innerText.includes('reply@example.test')"
            ) and js("document.querySelector('#studio-gmail-reply').innerText.includes('Schedule')")
            shot("01-verified-reply-source")
            body = "Yes, next week works.\nPlease confirm the day."
            js(
                f"document.querySelector('#studio-gmail-reply-body').value={json.dumps(body)};document.querySelector('#studio-gmail-reply-body').dispatchEvent(new Event('input'))"
            )
            prep = "[...document.querySelectorAll('#studio-gmail-reply button')].find(b=>b.textContent==='Review exact reply')"
            until(lambda: js("!!(" + prep + ")&&! (" + prep + ").disabled"))
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("document.querySelector('#studio-gmail-reply').scrollIntoView({block:'center'})")
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            shot("02-mobile-owner-edited-reply")
            rpc("Emulation.clearDeviceMetricsOverride")
            js(
                "document.querySelector('#text').value='Unsent draft';document.querySelector('#text').dispatchEvent(new Event('input'))"
            )
            js("(" + prep + ").click()")
            assert js("document.querySelector('#text').value==='Unsent draft'") and f.http.calls == before
            js(
                "document.querySelector('#text').value='';document.querySelector('#text').dispatchEvent(new Event('input'))"
            )
            js("(" + prep + ").click()")
            proposal = review("gmail.reply")
            action = proposal["action_id"]
            payload = proposal["arguments"]
            assert payload == {
                "message_id": "source1",
                "to": "reply@example.test",
                "subject": "Schedule",
                "body": body,
            }
            assert (
                f.store.task(action)["state"] == "proposed"
                and f.http.calls == before
                and len(f.model.contexts) == model_count
            )
            assert js("replies.at(-1).timing.model_ms===0")
            assert js(
                "document.getElementById('thread').textContent.includes('Review my reply to this email:')&&!document.getElementById('thread').textContent.includes('source_digest')"
            )
            shot("03-separate-exact-reply-review")
            mark(
                "verified source pinned; edited reply preserved; review has no provider/model side effects",
                model_calls_after_read=0,
                writes_before_approval=0,
            )
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"] == "verified", seconds=25)
            until(
                lambda: js(
                    "document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"
                ),
                seconds=20,
            )
            sent = f.http.parsed("sent1")
            assert (
                f.http.send_count == 1
                and str(sent["To"]) == payload["to"]
                and str(sent["Subject"]) == payload["subject"]
                and str(sent["In-Reply-To"]) == "<source@example.test>"
                and str(sent["References"]) == "<ancestor@example.test> <source@example.test>"
                and sent.get_body().get_content().replace("\r\n", "\n").rstrip("\n") == body
                and f.http.messages["sent1"]["threadId"] == "thread-source"
            )
            assert not f.pilot.run_once() and not network.called
            shot("04-verified-reply-receipt")
            mark(
                "one approved reply independently verified in fixture sent mailbox",
                normalized_mime_exact=True,
                thread_exact=True,
                write_count=1,
            )
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
            assert js("document.querySelector('#studio-gmail-reply').hidden")
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
        assert frozen == hashes(), "Source changed during browser run; repeat after shared edits settle"
        mark("closed", complete=True, owned_browser_closed=True, source_unchanged=True)
    finally:
        f.doCleanups()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
