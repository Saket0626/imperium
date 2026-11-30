"""Actual authenticated local on-demand briefing, fixture Calendar GET only."""

import argparse
import base64
from math import ceil
from pathlib import Path
from hashlib import sha256
import json
from unittest.mock import patch
from test_pilot_studio_briefing_now import BriefingNowTests
from test_voice_studio_reminders import room
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until

ROOT = Path(__file__).resolve().parents[1]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    files = [
        ROOT / "prototype/imperium/pilot" / p
        for p in (
            "studio_briefing_now.py",
            "studio_saved_briefing.py",
            "engine.py",
            "local_voice.py",
            "store.py",
            "privacy.py",
            "work_status.py",
            "local_review.py",
            "voice_conversation.py",
            "revisions.py",
            "voice_lab/index.html",
            "voice_lab/studio.js",
            "voice_lab/voice.js",
            "voice_lab/saved-briefing-panel.js",
        )
    ]
    pins = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}
    evidence = {"complete": False, "spend": 0, "real_provider_calls": 0, "stages": [], "source_sha256": pins}

    def mark(stage, **data):
        evidence["stages"].append(stage)
        evidence.update(data)
        (output / "report.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")

    f = BriefingNowTests()
    f.setUp()
    f.session.close()

    def latest():
        with f.store.read_db() as db:
            row = db.execute(
                "SELECT id,state FROM tasks WHERE kind='action' AND json_extract(args,'$.name')='briefing.prepare' ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            return dict(row) if row else None

    try:
        with (
            patch("requests.Session.send", side_effect=AssertionError("no actual network")),
            patch.object(f.f.model, "respond", side_effect=AssertionError("no model")),
        ):
            with browser(chrome, output, profile_prefix="vance-briefing-now-chrome-") as (
                rpc,
                js,
                click,
                shot,
            ):
                rpc(
                    "Page.addScriptToEvaluateOnNewDocument",
                    source=f"window.fixtureClock={int(f.f.now * 1000)};Date.now=()=>window.fixtureClock;",
                )
                with room(f.pilot, lifetime=1800) as lab:
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=25,
                    )
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js("""el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));
                    window.reviewFrames=[];window.savedBriefings=[];window.reviewResults=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)reviewFrames.push(v.review);if(v.type==='local-review-result')reviewResults.push(v);if(v.type==='studio-saved-briefing')savedBriefings.push(v);}catch{}});""")
                    until(
                        lambda: js("document.body.dataset.stage==='room'&&!el('send').disabled"), seconds=20
                    )
                    click('[data-workspace-destination="activity"]')
                    until(
                        lambda: js(
                            "!el('studio-briefing-now').disabled&&!el('studio-briefing-control').hidden"
                        ),
                        seconds=20,
                    )
                    assert f.f.http.calls == [] and latest() is None

                    def crop(selector, name):
                        expr = f"document.querySelector({json.dumps(selector)})"
                        viewport = js("({width:innerWidth,height:innerHeight})")
                        height = js(f"{expr}.getBoundingClientRect().height")
                        extended = viewport["width"] == 390 and height > viewport["height"] - 180
                        if extended:
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=390,
                                height=ceil(height) + 220,
                                deviceScaleFactor=1,
                                mobile=False,
                            )
                        js(f'{expr}.scrollIntoView({{block:"center"}})')
                        rect = js(
                            f"(()=>{{const r={expr}.getBoundingClientRect();return {{x:r.left,y:r.top,width:r.width,height:r.height,viewportWidth:innerWidth,viewportHeight:innerHeight}}}})()"
                        )
                        assert (
                            rect["x"] >= 0
                            and rect["y"] >= 60
                            and rect["x"] + rect["width"] <= rect["viewportWidth"] + 1
                            and rect["y"] + rect["height"] <= rect["viewportHeight"] + 1
                        ), rect
                        data = rpc("Page.captureScreenshot", format="png")["data"]
                        # Pixel crop only: use actual screenshot bytes and the
                        # measured card rectangle, no rendering/reflow/content edits.
                        cropped = js(
                            f"""(async()=>{{const bytes=Uint8Array.from(atob({json.dumps(data)}),c=>c.charCodeAt(0));const bm=await createImageBitmap(new Blob([bytes],{{type:'image/png'}}));const r={json.dumps(rect)},scale=bm.width/r.viewportWidth,x=Math.floor(r.x*scale),y=Math.floor(r.y*scale),w=Math.ceil((r.x+r.width)*scale)-x,h=Math.ceil((r.y+r.height)*scale)-y;const c=new OffscreenCanvas(w,h),ctx=c.getContext('2d');ctx.drawImage(bm,x,y,w,h,0,0,w,h);const out=new Uint8Array(await (await c.convertToBlob({{type:'image/png'}})).arrayBuffer());let binary='';for(let i=0;i<out.length;i+=8192)binary+=String.fromCharCode(...out.subarray(i,i+8192));return btoa(binary)}})()"""
                        )
                        (output / (name + ".png")).write_bytes(base64.b64decode(cropped))
                        if extended:
                            rpc(
                                "Emulation.setDeviceMetricsOverride",
                                width=390,
                                height=viewport["height"],
                                deviceScaleFactor=1,
                                mobile=False,
                            )

                    def button(label, root="#studio-action-region"):
                        expr = f"[...document.querySelectorAll('{root} button')].find(b=>b.textContent==={json.dumps(label)})"
                        until(lambda: js(f"!!({expr})&&!({expr}).disabled"), seconds=15)
                        js(f"({expr}).click()")

                    click("#studio-briefing-now")
                    until(
                        lambda: js(
                            "[...el('studio-action-region').querySelectorAll('button')].some(b=>b.textContent==='Approve exact action'&&!b.disabled)"
                        ),
                        seconds=20,
                    )
                    first = latest()
                    assert first["state"] == "proposed" and f.f.http.calls == []
                    assert js(
                        "el('studio-action-region').textContent.includes('Prepare local briefing')&&el('studio-action-region').textContent.includes('Primary Calendar')&&el('studio-action-region').textContent.includes('no message or schedule')"
                    )
                    crop("#studio-action-region", "briefing-now-review-desktop")
                    button("Cancel action")
                    until(lambda: f.store.task(first["id"])["state"] == "cancelled", seconds=15)
                    assert f.f.http.calls == []
                    mark("first_exact_review_cancel_no_reads")
                    until(lambda: js("!el('send').disabled"), seconds=15)
                    js(
                        "el('text').value='Prepare a briefing now';el('text').dispatchEvent(new Event('input',{bubbles:true}))"
                    )
                    click("#send")
                    until(
                        lambda: (
                            latest() and latest()["id"] != first["id"] and latest()["state"] == "proposed"
                        ),
                        seconds=20,
                    )
                    expired = latest()["id"]
                    until(
                        lambda: js(
                            "[...el('studio-action-region').querySelectorAll('button')].some(b=>b.textContent==='Approve exact action'&&!b.disabled)"
                        ),
                        seconds=20,
                    )
                    old_digest = js("reviewFrames.at(-1).digest")
                    click('[data-workspace-destination="activity"]')
                    assert js("el('studio-briefing-now').disabled")
                    f.f.now += 601
                    js("window.fixtureClock+=601000")
                    try:
                        until(lambda: js("!el('studio-briefing-now').disabled"), seconds=15)
                    except TimeoutError:
                        diagnostics = js(
                            "({binding:briefingBinding(),now:Date.now(),sendDisabled:el('send').disabled,composer:el('text').value,pending,stream,playing:replyIsPlaying(),status:el('status').textContent,review:reviewFrames.at(-1),expired:VanceActionReviewDeadline.expired(reviewFrames.at(-1)),card:el('studio-action-region').textContent})"
                        )
                        (output / "expiry-diagnostic.json").write_text(
                            json.dumps(diagnostics, indent=2), encoding="utf8"
                        )
                        raise
                    until(
                        lambda: js(
                            "[...el('studio-action-region').querySelectorAll('button')].some(b=>b.textContent==='Approve exact action'&&b.disabled)"
                        ),
                        seconds=8,
                    )
                    js(
                        f"ws.send(JSON.stringify({json.dumps({'type': 'local-review-approve', 'action_id': expired, 'digest': old_digest})}))"
                    )
                    until(
                        lambda: js(
                            f"reviewResults.some(v=>v.action_id==={json.dumps(expired)}&&v.status==='unavailable')"
                        ),
                        seconds=15,
                    )
                    assert f.store.task(expired)["approved_until"] is None and f.f.http.calls == []
                    mark("expired_unapproved_review_released_no_stale_approval")
                    click("#studio-briefing-now")
                    until(
                        lambda: latest() and latest()["id"] != expired and latest()["state"] == "proposed",
                        seconds=20,
                    )
                    second = latest()["id"]
                    until(
                        lambda: js(
                            "[...el('studio-action-region').querySelectorAll('button')].some(b=>b.textContent==='Approve exact action'&&!b.disabled)"
                        ),
                        seconds=20,
                    )
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js("el('studio-action-region').scrollIntoView({block:'start'})")
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    crop("#studio-action-region", "briefing-now-review-mobile")
                    assert f.f.http.calls == []
                    button("Approve exact action")
                    until(
                        lambda: f.store.task(second)["state"] in ("verified", "failed", "uncertain"),
                        seconds=20,
                    )
                    assert f.store.task(second)["state"] == "verified", f.store.task(second)["error"]
                    until(
                        lambda: js(f"el('studio-action-region').textContent.includes({json.dumps(f.title)})"),
                        seconds=15,
                    )
                    assert len(f.f.http.calls) == 1 and f.f.http.calls[0][0] == "GET"
                    f.assert_no_external_writes()
                    crop("#studio-action-region", "briefing-now-result-mobile")
                    mark(
                        "fresh_exact_review_after_expiry_one_fixture_get",
                        fixture_calendar_gets=1,
                        mobile_no_overflow=True,
                    )
                    click('[data-workspace-destination="activity"]')
                    until(
                        lambda: js(
                            "!el('studio-saved-briefing-control').hidden&&!el('studio-saved-briefing-open').disabled"
                        ),
                        seconds=15,
                    )
                    click("#studio-saved-briefing-open")
                    until(
                        lambda: js(
                            f"el('studio-saved-briefing-body').textContent.includes({json.dumps(f.title)})"
                        ),
                        seconds=15,
                    )
                    assert js(
                        "el('studio-saved-briefing-body').textContent.includes('Source retrieved')&&el('studio-saved-briefing-body').textContent.includes('No live refresh')&&!el('studio-saved-briefing-body').querySelector('literal')"
                    )
                    assert len(f.f.http.calls) == 1
                    crop("#studio-saved-briefing-control", "briefing-now-saved-mobile")
                    mark("latest_saved_exact_source_no_second_read")
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=15)
        f.assert_no_external_writes()
        assert pins == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in files}
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert (
            len(markers) == 1
            and markers[0]["verified_closed"] is True
            and markers[0]["body_state"] == "completed"
        ), markers
        if markers[0]["mechanism"] == "windows-child-job":
            assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
        mark("closed", complete=True)
        return evidence
    finally:
        f.doCleanups()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))
