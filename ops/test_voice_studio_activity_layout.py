"""Actual Chromium layout comparison, with only authenticated UI frames as fixtures.

The unchanged production Studio JS renders exact review and Activity. No
approval, model, microphone, provider or owner data is involved.
"""

import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

from test_voice_studio_ui import Handler, UI, until
from test_voice_studio_workflow import browser


ACTION = "a" * 32
DIGEST = "b" * 64
ARGS = {"spreadsheet_id": "fixture-layout", "sheet_title": "Project estimates", "range": "A1:B20"}
RECEIPT = "I read user-entered values in A1:B20. 40 of the 40 requested cells returned entered values. I didn't retrieve calculated values. Open Activity for the exact returned cells."


def frames():
    cells = [
        {
            "cell": f"{column}{row}",
            "kind": "text",
            "value": f"Synthetic layout item {row} {column}. Check the exact values here.",
            "truncated": False,
        }
        for row in range(1, 21)
        for column in "AB"
    ]
    result = {
        "provider": "google-sheets",
        "operation": "sheets.range.read",
        "verified": True,
        "external_id": "fixture-layout",
        "retrieved_at": "2026-11-27T15:00:00Z",
        "data": {
            "sheet_title": "Project estimates",
            "range": "A1:B20",
            "requested_cells": 40,
            "entered_cells": 40,
            "truncated_cells": 0,
            "cells": cells,
        },
    }
    review = {
        "action_id": ACTION,
        "digest": DIGEST,
        "operation": "sheets.range.read",
        "arguments": ARGS,
        "state": "proposed",
        "expires_at": time.time() + 600,
    }
    activity = review | {
        "state": "verified",
        "verified": True,
        "receipt": RECEIPT,
        "result": result,
        "read_only": True,
        "scope": 0,
    }
    task = {
        "id": ACTION,
        "operation": "sheets.range.read",
        "state": "verified",
        "details_available": True,
        "approval_required": False,
        "updated_at": "2026-11-27T15:00:00Z",
    }
    return review, activity, task


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    css = (UI / "studio.css").read_text(encoding="utf-8")
    # Remove only the candidate's three consecutive rules, retaining the
    # existing default sticky behavior and all unrelated production CSS.
    start = css.index("  .conversation:has(#studio-action-region:not([hidden]) .action-result)")
    end = css.index("\n}", start)
    baseline = css[:start] + css[end:]

    class LayoutHandler(Handler):
        def do_GET(self):
            if self.path != "/studio.css":
                return super().do_GET()
            body = (css if self.server.candidate else baseline).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/css")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    report = {
        "complete": False,
        "evidence": "Actual Chromium; production Studio renderer with synthetic UI frames",
    }

    def mark(**fields):
        report.update(fields)
        (output / "partial-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    review, activity, task = frames()
    with ThreadingHTTPServer(("127.0.0.1", 0), LayoutHandler) as server:
        server.candidate = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with browser(chrome, output, profile_prefix="vance-activity-layout-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ):

                def viewport(width, height):
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=width,
                        height=height,
                        deviceScaleFactor=1,
                        mobile=False,
                    )

                def load(candidate):
                    server.candidate = candidate
                    viewport(1440, 1100)
                    rpc("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/")
                    until(
                        lambda: js(
                            "Boolean(window.summary)&&document.fonts.status==='loaded'&&Array.from(document.images).every(i=>i.complete&&i.naturalWidth>0)"
                        ),
                        seconds=20,
                    )
                    click("#setup-skip")
                    until(lambda: js("document.body.dataset.stage==='room'"))
                    # Use the normal Studio renderer and real callback seam.
                    js("""window.VanceStudio.setDetail(value=>{window.lastDetail=value;return true});
                    for(const [cls,content] of [['entry owner','Read the entered values in my project estimate.'],['entry','Please review the exact spreadsheet and range.'],['entry','The entered values are ready in Activity.']]){const e=document.createElement('div');e.className=cls;e.textContent=content;document.getElementById('thread').append(e);}""")
                    js("VanceStudio.onMessage({type:'turn',generation:1})")
                    js(
                        f"VanceStudio.onMessage({json.dumps({'type': 'local-review', 'generation': 1, 'review': review})})"
                    )
                    js(
                        f"VanceStudio.onMessage({json.dumps({'type': 'local-review-result', 'action_id': ACTION, 'status': 'Verified', 'activity': activity})})"
                    )
                    js(
                        f"window.summary.tasks=[{json.dumps(task)}];VanceStudio.onMessage({{type:'studio-state',studio:window.summary}})"
                    )
                    until(lambda: js("Boolean(document.querySelector('.task-detail-toggle'))"))
                    click(".task-detail-toggle")
                    js(
                        f"VanceStudio.onMessage({{...{json.dumps({'type': 'studio-action-detail', 'scope': 0, 'action_id': ACTION, 'detail': activity})},request:window.lastDetail.request}})"
                    )
                    until(
                        lambda: js("document.querySelectorAll('.task-detail .source-preview li').length===40")
                    )
                    assert js(
                        "document.querySelector('#studio-action-region .action-result h4').textContent==='Verified receipt'"
                    )

                def scroll_activity():
                    js(
                        "document.querySelector('.task-detail .source-preview li:nth-child(30)').scrollIntoView({block:'center'})"
                    )
                    until(lambda: js("scrollY>800"))

                def metrics():
                    return js(
                        """(()=>{const pick=sel=>{const e=document.querySelector(sel),r=e.getBoundingClientRect(),s=getComputedStyle(e);return {top:Math.round(r.top),bottom:Math.round(r.bottom),left:Math.round(r.left),right:Math.round(r.right),height:Math.round(r.height),scrollHeight:e.scrollHeight,clientHeight:e.clientHeight,overflow:s.overflowY,position:s.position,visible:r.top>=0&&r.bottom<=innerHeight&&r.left>=0&&r.right<=innerWidth};};return {width:innerWidth,height:innerHeight,scrollY:Math.round(scrollY),horizontal:document.documentElement.scrollWidth>innerWidth,conversation:pick('.conversation'),thread:pick('#thread'),composer:pick('#form'),stop:pick('#stop'),priority:pick('#priority'),receipt:pick('#studio-action-region'),activity:pick('.task-detail .source-preview li:nth-child(30)'),columns:getComputedStyle(document.querySelector('.room-grid')).gridTemplateColumns};})()"""
                    )

                load(False)
                scroll_activity()
                before = metrics()
                screenshot("desktop-before-activity-scroll")
                assert (
                    before["conversation"]["position"] == "static"
                    and not before["composer"]["visible"]
                    and before["conversation"]["bottom"] < 0
                ), before
                load(True)
                scroll_activity()
                after = metrics()
                screenshot("desktop-after-activity-scroll")
                assert (
                    after["conversation"]["position"] == "sticky"
                    and all(
                        after[key]["visible"]
                        for key in ("composer", "stop", "priority", "thread", "activity")
                    )
                    and not after["horizontal"]
                ), after
                assert (
                    after["receipt"]["scrollHeight"] > after["receipt"]["clientHeight"]
                    and after["receipt"]["overflow"] == "auto"
                )
                mark(desktop_before=before, desktop_after=after)
                # Structured terminal content remains available; keyboard focus
                # traverses from the open summary into Check status without
                # forcing the entire conversation/Activity off the viewport.
                js(
                    "const d=document.querySelector('#studio-action-region details.action-result');d.open=true;d.querySelector('summary').focus()"
                )
                rpc("Input.dispatchKeyEvent", type="keyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9)
                rpc("Input.dispatchKeyEvent", type="keyUp", key="Tab", code="Tab", windowsVirtualKeyCode=9)
                until(lambda: js("document.activeElement?.textContent==='Check status'"))
                focus = metrics()
                assert (
                    focus["composer"]["visible"]
                    and focus["stop"]["visible"]
                    and js("document.getElementById('studio-action-region').scrollTop>0")
                ), focus
                screenshot("desktop-keyboard-terminal-details")
                mark(keyboard_terminal_reachable=True)
                # Explicit pending review restores normal flow, no overflow pane.
                pending = {
                    "action_id": "c" * 32,
                    "digest": "d" * 64,
                    "operation": "gmail.send",
                    "arguments": {
                        "to": "fixture@example.invalid",
                        "subject": "Exact payload",
                        "body": "Long exact payload. " * 42 + "END SENTINEL",
                    },
                    "state": "proposed",
                    "expires_at": time.time() + 600,
                }
                js("VanceStudio.onMessage({type:'turn',generation:2})")
                js(
                    f"VanceStudio.onMessage({json.dumps({'type': 'local-review', 'generation': 2, 'review': pending})})"
                )
                assert js(
                    "getComputedStyle(document.querySelector('.conversation')).position==='static'&&getComputedStyle(document.getElementById('studio-action-region')).overflowY==='visible'&&document.getElementById('studio-action-region').textContent.includes('END SENTINEL')"
                )
                js("document.querySelector('#studio-action-region .action-controls .primary').focus()")
                assert js(
                    "(()=>{const r=document.activeElement.getBoundingClientRect();return document.activeElement.textContent==='Approve exact action'&&r.top>=0&&r.bottom<=innerHeight})()"
                )
                assert js("calls.filter(x=>x[0]==='review').length===0")
                screenshot("desktop-pending-review-unchanged")
                mark(pending_review_normal_flow=True)
                # Restore synthetic terminal review, then exercise excluded draft
                # and alternate transcript sections without any context changes.
                js("VanceStudio.onMessage({type:'turn',generation:3})")
                js(
                    f"VanceStudio.onMessage({json.dumps({'type': 'local-review', 'generation': 3, 'review': review})})"
                )
                js(
                    f"VanceStudio.onMessage({json.dumps({'type': 'local-review-result', 'action_id': ACTION, 'status': 'Verified', 'activity': activity})})"
                )
                js("(()=>{const d=document.getElementById('home-drafts');d.hidden=false;d.open=true})()")
                assert js("getComputedStyle(document.querySelector('.conversation')).position==='static'")
                js(
                    "(()=>{const d=document.getElementById('home-drafts');d.open=false;d.hidden=true;document.getElementById('transcript-shadow').hidden=false})()"
                )
                assert js("getComputedStyle(document.querySelector('.conversation')).position==='static'")
                js("document.getElementById('transcript-shadow').hidden=true")
                mark(draft_and_transcript_normal_flow=True)
                for w, h in ((1024, 900), (1024, 768), (390, 844), (320, 640)):
                    viewport(w, h)
                    js("document.querySelector('#studio-action-region details.action-result').open=false")
                    scroll_activity()
                    m = metrics()
                    expected = "sticky" if h >= 900 and w >= 900 else "static"
                    assert (
                        m["conversation"]["position"] == expected
                        and not m["horizontal"]
                        and m["activity"]["visible"]
                    ), m
                    screenshot(f"viewport-{w}x{h}-activity")
                    if expected == "sticky":
                        assert (
                            m["composer"]["visible"] and m["stop"]["visible"] and m["priority"]["visible"]
                        ), m
                    else:
                        # Mobile and short desktop retain ordinary document
                        # scroll; scrolling to the composer and then focusing
                        # it does not require a sticky or trapped overlay.
                        assert m["receipt"]["overflow"] == "visible"
                        js(
                            "(()=>{const input=document.getElementById('text');input.blur();input.scrollIntoView({block:'center'});input.focus({preventScroll:true})})()"
                        )
                        until(
                            lambda: js(
                                "(()=>{const e=document.getElementById('text'),r=e.getBoundingClientRect();return document.activeElement===e&&r.top>=0&&r.bottom<=innerHeight})()"
                            )
                        )
                        screenshot(f"viewport-{w}x{h}-composer")
                    if w < 790:
                        assert len(m["columns"].split()) == 1, m
                    mark(**{f"viewport_{w}x{h}": m})
                rpc(
                    "Emulation.setEmulatedMedia",
                    features=[{"name": "prefers-reduced-motion", "value": "reduce"}],
                )
                viewport(1440, 1100)
                scroll_activity()
                m = metrics()
                assert (
                    m["composer"]["visible"]
                    and m["stop"]["visible"]
                    and js("matchMedia('(prefers-reduced-motion: reduce)').matches")
                )
                mark(reduced_motion=True)
                assert js("calls.filter(x=>x[0]==='review').length===0")
                mark(review_requests=0, body_completed=True)
        finally:
            server.shutdown()
            thread.join(2)
    markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
    assert (
        len(markers) == 1
        and markers[0].get("verified_closed") is True
        and markers[0].get("body_state") == "completed"
    ), markers
    if markers[0].get("mechanism") == "windows-child-job":
        assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0, markers[0]
    mark(complete=True, owned_browser_closures=1)
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)
    print("Activity layout comparison passed.")
