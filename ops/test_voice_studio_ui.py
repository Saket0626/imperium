"""Exercise the shared Studio's presentation and controls in Chromium.

The fixture serves the production HTML/CSS/studio.js and substitutes only the
one authenticated controller's callback seam. No provider or actual review is
invoked; real BrowserVoiceLab authorization/playback is tested separately.
"""

from __future__ import annotations

import argparse
import base64
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
from urllib.request import urlopen

from websockets.sync.client import connect


ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "prototype/imperium/pilot/voice_lab"
FIXTURE = """'use strict';
window.calls=[];window.media=[];window.idle=true;
const e=id=>document.getElementById(id);
const studio=window.VanceStudio;
const original=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
navigator.mediaDevices.getUserMedia=async options=>{const stream=await original(options);window.media.push(stream);return stream;};
studio.setRefresh(()=>calls.push(['refresh']));studio.setSend(value=>calls.push(['text',value]));
studio.setReview(value=>calls.push(['review',value]));studio.setMediaIdle(()=>window.idle);
e('send').disabled=false;e('mic').disabled=false;e('stop').disabled=false;e('status').textContent='Ready. Microphone is off.';
window.summary={account_kind:'owner',enabled:true,provisioned:true,wording_profile:'friend',time_zone:'America/Chicago',google:{state:'unavailable'},channel:{kind:'sms',bound:false},external_execution:false,scope:0,tasks:[{id:'1'.repeat(32),operation:'calendar.create',state:'accepted',approval_required:false,updated_at:'2026-11-25T01:00:00Z'},{id:'2'.repeat(32),operation:'calendar.availability',state:'verified',approval_required:false,updated_at:'2026-11-25T01:00:00Z'}]};
studio.onMessage({type:'ready',studio:window.summary,local_review:true,company:{scope:0,muted:false}});
e('patience').oninput=()=>calls.push(['pace',e('patience').value]);e('leave').onclick=()=>studio.onMessage({type:'connection-ended'});
"""
FILES = {
    "/": (UI / "index.html", "text/html"),
    "/studio.js": (UI / "studio.js", "text/javascript"),
    "/company-game-panel.js": (UI / "company_game_panel.js", "text/javascript; charset=utf-8"),
    "/company-letter-panel.js": (UI / "company_letter_panel.js", "text/javascript; charset=utf-8"),
    "/company-quiet-panel.js": (UI / "company_quiet_panel.js", "text/javascript; charset=utf-8"),
    "/company-routine-panel.js": (UI / "company-routine-panel.js", "text/javascript; charset=utf-8"),
    "/company-routine.css": (UI / "company-routine.css", "text/css"),
    "/session-timer-panel.js": (UI / "session-timer-panel.js", "text/javascript; charset=utf-8"),
    "/session-timer.css": (UI / "session-timer.css", "text/css"),
    "/company-reflection-panel.js": (UI / "company-reflection-panel.js", "text/javascript; charset=utf-8"),
    "/company-reflection.css": (UI / "company-reflection.css", "text/css"),
    "/offline-library-panel.js": (UI / "offline-library-panel.js", "text/javascript; charset=utf-8"),
    "/offline-library.css": (UI / "offline-library.css", "text/css"),
    "/company-forget-panel.js": (UI / "company-forget-panel.js", "text/javascript; charset=utf-8"),
    "/company-forget.css": (UI / "company-forget.css", "text/css"),
    "/home-discard-panel.js": (UI / "home-discard-panel.js", "text/javascript; charset=utf-8"),
    "/home-discard.css": (UI / "home-discard.css", "text/css"),
    "/home-reconnect-panel.js": (UI / "home-reconnect-panel.js", "text/javascript; charset=utf-8"),
    "/home-reconnect.css": (UI / "home-reconnect.css", "text/css"),
    "/offline-handoff-panel.js": (UI / "offline_handoff_panel.js", "text/javascript; charset=utf-8"),
    "/private-context-export.js": (UI / "private_context_export.js", "text/javascript; charset=utf-8"),
    "/checkin-schedule-panel.js": (UI / "checkin_schedule_panel.js", "text/javascript; charset=utf-8"),
    "/setup-voice-audition.js": (UI / "setup_voice_audition.js", "text/javascript; charset=utf-8"),
    "/stock-voice-comparison.js": (UI / "stock_voice_comparison.js", "text/javascript; charset=utf-8"),
    "/channel-wording-panel.js": (UI / "channel_wording_panel.js", "text/javascript; charset=utf-8"),
    "/quiet-hours-panel.js": (UI / "quiet_hours_panel.js", "text/javascript; charset=utf-8"),
    "/quick-action-launcher.js": (UI / "quick_action_launcher.js", "text/javascript; charset=utf-8"),
    "/workspace-overview.js": (UI / "workspace_overview.js", "text/javascript; charset=utf-8"),
    "/lead-followup-panel.js": (UI / "lead-followup-panel.js", "text/javascript; charset=utf-8"),
    "/reminder-entry-panel.js": (UI / "reminder-entry-panel.js", "text/javascript; charset=utf-8"),
    "/calendar-entry.js": (UI / "calendar-entry.js", "text/javascript; charset=utf-8"),
    "/conversation-activity-panel.js": (UI / "conversation-activity-panel.js", "text/javascript; charset=utf-8"),
    "/recent-dialogue-panel.js": (UI / "recent-dialogue-panel.js", "text/javascript; charset=utf-8"),
    "/saved-briefing-panel.js": (UI / "saved-briefing-panel.js", "text/javascript; charset=utf-8"),
    "/nws-public-forecast-panel.js": (UI / "nws-public-forecast-panel.js", "text/javascript; charset=utf-8"),
    "/crossref-public-doi-panel.js": (UI / "crossref-public-doi-panel.js", "text/javascript; charset=utf-8"),
    "/local-checklist-panel.js": (UI / "local-checklist-panel.js", "text/javascript; charset=utf-8"),
    "/reminder-series-panel.js": (UI / "reminder-series-panel.js", "text/javascript; charset=utf-8"),
    "/tasks-create-entry-panel.js": (UI / "tasks-create-entry-panel.js", "text/javascript; charset=utf-8"),
    "/buffered-stock-gain.js": (UI / "buffered-stock-gain.js", "text/javascript; charset=utf-8"),
    "/studio.css": (UI / "studio.css", "text/css"),
    "/human-recovery.css": (UI / "human-recovery.css", "text/css"),
    "/human-recovery-panel.js": (UI / "human-recovery-panel.js", "text/javascript; charset=utf-8"),
    "/assets/assistant-workspace.jpg": (UI / "assets/assistant-workspace.jpg", "image/jpeg"),
    "/assets/sound-study.jpg": (UI / "assets/sound-study.jpg", "image/jpeg"),
    "/assets/rhythm-study.jpg": (UI / "assets/rhythm-study.jpg", "image/jpeg"),
    "/assets/ibm-plex-sans-latin.woff2": (UI / "assets/ibm-plex-sans-latin.woff2", "font/woff2"),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/voice.js":
            content, kind = FIXTURE.encode(), "text/javascript"
        elif self.path in FILES:
            path, kind = FILES[self.path]
            content = path.read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *_):
        pass


def until(callback, seconds=8):
    finish = time.monotonic() + seconds
    while time.monotonic() < finish:
        result = callback()
        if result:
            return result
        time.sleep(0.1)
    raise TimeoutError("studio browser fixture deadline")


def run(chrome: Path, output: Path):
    output.mkdir(parents=True, exist_ok=True)
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
        TemporaryDirectory(prefix="vance-shared-studio-chrome-", ignore_cleanup_errors=True) as profile,
    ):
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        command = [
            str(chrome),
            "--headless=new",
            "--no-first-run",
            "--disable-background-networking",
            "--disable-component-update",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            "--mute-audio",
            "--remote-debugging-port=0",
            f"--user-data-dir={profile}",
            "about:blank",
        ]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603
        try:
            port_file = Path(profile) / "DevToolsActivePort"
            until(port_file.exists)
            port = int(port_file.read_text(encoding="utf-8").splitlines()[0])
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=4) as page_list:
                websocket = next(
                    page["webSocketDebuggerUrl"] for page in json.load(page_list) if page["type"] == "page"
                )
            errors = []
            with connect(websocket, proxy=None, max_size=8 * 1024 * 1024) as client:
                serial = 0

                def rpc(method, **parameters):
                    nonlocal serial
                    serial += 1
                    request = serial
                    client.send(json.dumps({"id": request, "method": method, "params": parameters}))
                    while True:
                        response = json.loads(client.recv(timeout=12))
                        if response.get("method") == "Runtime.exceptionThrown":
                            errors.append(response["params"]["exceptionDetails"])
                        if response.get("id") == request:
                            assert "error" not in response, response
                            return response["result"]

                def js(expression):
                    result = rpc(
                        "Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True
                    )
                    assert "exceptionDetails" not in result, result
                    return result["result"].get("value")

                def click(identity):
                    assert js(f"!document.getElementById('{identity}').disabled"), identity
                    js(f"document.getElementById('{identity}').click()")

                def screenshot(name):
                    data = rpc("Page.captureScreenshot", format="png")["data"]
                    (output / f"{name}.png").write_bytes(base64.b64decode(data))

                rpc("Page.enable")
                rpc("Runtime.enable")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1240,
                    height=900,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                rpc("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/")
                until(
                    lambda: js(
                        "Boolean(window.summary)&&document.fonts.status==='loaded'&&Array.from(document.images).every(i=>i.complete&&i.naturalWidth>0)"
                    )
                )
                assert js(
                    "document.body.dataset.stage==='welcome'&&!document.getElementById('studio-onboarding').hidden"
                )
                screenshot("welcome")
                click("setup-next")
                assert js("document.body.dataset.stage==='audio'")
                click("mic-check")
                until(lambda: js("window.media.some(s=>s.getTracks().some(t=>t.readyState==='live'))"))
                until(
                    lambda: js("document.getElementById('mic-check-status').textContent.includes('detected')")
                )
                click("speaker-check")
                until(
                    lambda: js(
                        "document.getElementById('speaker-check-status').textContent.includes('Browser playback finished')&&!document.getElementById('speaker-check-feedback').hidden"
                    )
                )
                screenshot("sound")
                click("setup-next")
                assert js("window.media.every(s=>s.getTracks().every(t=>t.readyState==='ended'))")
                js("document.querySelector('[value=quick][name=setup-pace]').click()")
                screenshot("rhythm")
                click("setup-next")
                assert js(
                    "document.body.dataset.stage==='room'&&!document.getElementById('studio-room').hidden"
                )
                assert js(
                    "typeof window.VanceConversationActivity?.create==='function'&&document.getElementById('studio-conversation-activity').hidden&&document.getElementById('studio-conversation-activity-body').hidden"
                )
                assert js("typeof window.VanceNwsPublicForecastPanel?.create==='function'&&document.getElementById('studio-nws-public-forecast').hidden&&document.getElementById('studio-nws-public-forecast-panel').hidden")
                assert js("typeof window.VanceCrossrefPublicDoiPanel?.create==='function'&&document.getElementById('studio-crossref-public-doi').hidden&&document.getElementById('studio-crossref-public-doi-panel').hidden")
                assert js("typeof window.VanceTasksCreateEntryPanel?.create==='function'&&document.getElementById('studio-tasks-create-control').hidden&&document.getElementById('studio-tasks-create-entry-panel').hidden")
                assert js(
                    "document.getElementById('patience').value==='800'&&calls.some(x=>x[0]==='pace'&&x[1]==='800')"
                )
                assert js("document.getElementById('studio-google').textContent==='Verification unavailable'")
                assert js("document.getElementById('studio-profile').textContent==='Friend'")
                js(
                    "VanceStudio.onMessage({type:'studio-state',studio:{...window.summary,workspace:{state:'connected',reason:'Saved Workspace read grant; not a live provider check.',apps:{drive:'connected',docs:'disconnected'},operations:['drive.search']}}})"
                )
                assert js(
                    "document.getElementById('studio-drive').textContent==='Saved authorization'&&document.getElementById('studio-docs').textContent==='Not connected'"
                )
                assert js(
                    "document.getElementById('studio-connection-note').textContent.includes('not a live provider check')"
                )
                js("VanceStudio.onMessage({type:'studio-state',studio:window.summary})")
                assert js("!document.getElementById('studio-drive')&&!document.getElementById('studio-docs')")
                assert js(
                    "Array.from(document.querySelectorAll('.task-state')).map(x=>x.textContent).join(',')==='Accepted,Verified'"
                )
                js("document.getElementById('studio-wording').value='butler'")
                click("studio-style-preview")
                click("studio-style-apply")
                click("studio-style-reset")
                assert js(
                    "JSON.stringify(calls.filter(x=>x[0]==='text'))===JSON.stringify([['text','preview style butler'],['text','style butler'],['text','style reset']])"
                )
                screenshot("workspace")
                js("window.idle=false;VanceStudio.setMediaIdle(()=>window.idle)")
                assert js("document.getElementById('setup-again').disabled")
                js("window.idle=true;VanceStudio.setMediaIdle(()=>window.idle)")
                click("setup-again")
                click("setup-skip")
                assert js("document.getElementById('patience').value==='800'")
                long_body = "Long exact body. " * 30 + "END SENTINEL"
                review = {
                    "action_id": "3" * 32,
                    "digest": "a" * 64,
                    "operation": "gmail.send",
                    "arguments": {
                        "recipient": "fixture@example.invalid",
                        "body": long_body,
                        "subject": "<exact text>",
                    },
                    "state": "proposed",
                    "expires_at": time.time() + 600,
                }
                js("VanceStudio.onMessage({type:'turn',generation:1})")
                js(
                    f"VanceStudio.onMessage({json.dumps({'type': 'local-review', 'generation': 1, 'review': review})})"
                )
                assert js(
                    "document.getElementById('studio-action-region').textContent.includes('END SENTINEL')&&document.getElementById('studio-action-region').textContent.includes('fixture@example.invalid')&&document.getElementById('studio-action-region').textContent.includes('<exact text>')"
                )
                js("document.querySelector('.action-controls button.primary').click()")
                sent = js("calls.filter(x=>x[0]==='review').at(-1)[1]")
                assert sent == {
                    "operation": "approve",
                    "action_id": review["action_id"],
                    "digest": review["digest"],
                }
                assert js(
                    "Array.from(document.querySelectorAll('.action-controls button')).every(b=>b.disabled)"
                )
                js(
                    "VanceStudio.onMessage({type:'context-changed',company:{scope:1,muted:false}});VanceStudio.onMessage({type:'studio-state',studio:window.summary});"
                )
                assert js(
                    "document.getElementById('studio-action-region').hidden&&!document.getElementById('studio-action-region').textContent.includes('END SENTINEL')"
                )
                assert js("document.getElementById('studio-tasks').children.length===0")
                js("VanceStudio.onMessage({type:'studio-state',studio:{...window.summary,scope:1,tasks:[]}})")
                assert js(
                    "document.getElementById('studio-task-note').textContent.includes('No work recorded')"
                )
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                time.sleep(0.2)
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("mobile-workspace")
                click("setup-again")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("mobile-welcome")
                click("setup-skip")
                click("leave")
                assert js("document.getElementById('studio-header-state').textContent==='Session ended'")
                assert not errors, errors
                print(
                    "Studio UI: setup/audio cleanup, pace, authenticated state presentation, profile commands, exact review binding, context retirement, revisit and mobile layout passed. Fixture controller only."
                )
        finally:
            process.terminate()
            with suppress(subprocess.TimeoutExpired):
                process.wait(4)
            if process.poll() is None:
                process.kill()
                process.wait(3)
            server.shutdown()
            thread.join(3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.out)
