"""Real muted Chromium ordinary reply copy; scripted clipboard, no OS write.

The draft, reasoner and clipboard seam are disposable fixtures. Production
Studio, authenticated host protocol, exact journal proof, focus and scope
retirement run unchanged. No native inference, provider or user clipboard.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import threading
from unittest.mock import patch

from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from imperium.pilot.local_voice import BrowserVoiceLab
from websockets.sync.server import serve
import test_pilot_local_voice as local_fixture
from test_pilot_voice_repeat import snapshot


LITERAL = "Hello Sam,\nI hope your day goes smoothly.\n— Zoë ✨"
QUESTION = "Compose a friendly note to Sam wishing him a smooth day."


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    fixture = local_fixture.LocalVoiceTests()
    fixture.setUp()
    fixture.session.close()
    fixture.model.plan = {"reply": LITERAL, "action": None}
    lab = BrowserVoiceLab(fixture.pilot, "owner", port=0, lifetime=240)
    rows = []
    try:
        with (
            patch("requests.Session.send", side_effect=AssertionError("unexpected provider")) as outbound,
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with browser(chrome, output, profile_prefix="vance-copy-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        )
                    )
                    click("#setup-skip")
                    js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
                    assert js("replyCopyProtocol&&el('reply-copy-bar').hidden")
                    # Instrument an explicit local clipboard seam; never touch
                    # the real operating-system clipboard or its permissions.
                    js(
                        "window.copied=[];window.clipboardMode='denied';Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>{if(clipboardMode==='denied')throw new DOMException('fixture blocked','NotAllowedError');copied.push(text);}}})"
                    )

                    def ask(text):
                        js(f"el('text').value={json.dumps(text)}")
                        click("#send")

                    def available():
                        until(
                            lambda: js(
                                "!el('reply-copy-bar').hidden&&!el('reply-copy').disabled&&el('thread').lastElementChild.textContent.includes('Zoë')"
                            ),
                            seconds=8,
                        )

                    def hidden():
                        until(lambda: js("el('reply-copy-bar').hidden&&el('reply-copy').disabled"))

                    ask(QUESTION)
                    available()
                    assert js("copied.length===0")
                    screenshot("copy-draft-desktop")
                    snapshot_before = snapshot(fixture.store)
                    calls_before = len(fixture.model.contexts)
                    click("#reply-copy")
                    until(lambda: js("el('reply-copy-status').textContent.includes('blocked')"))
                    assert js("copied.length===0&&!el('reply-copy').disabled")
                    rows.append("explicit-clipboard-denial-honest-retry")
                    screenshot("copy-permission-fallback")
                    js(
                        "clipboardMode='allowed';window.copyKeyEvents=[];for(const kind of ['keydown','keyup','click'])el('reply-copy').addEventListener(kind,e=>copyKeyEvents.push({kind,key:e.key??null,trusted:e.isTrusted}));el('reply-copy').scrollIntoView({block:'center'});el('reply-copy').focus()"
                    )
                    assert js("document.activeElement===el('reply-copy')")
                    rpc(
                        "Input.dispatchKeyEvent",
                        type="keyDown",
                        key="Enter",
                        code="Enter",
                        text="\r",
                        unmodifiedText="\r",
                        windowsVirtualKeyCode=13,
                        nativeVirtualKeyCode=13,
                    )
                    rpc(
                        "Input.dispatchKeyEvent",
                        type="keyUp",
                        key="Enter",
                        code="Enter",
                        windowsVirtualKeyCode=13,
                        nativeVirtualKeyCode=13,
                    )
                    try:
                        until(lambda: js("el('reply-copy-status').textContent==='Copied.'"))
                    except TimeoutError:
                        partial = js(
                            "({events:copyKeyEvents,button_disabled:el('reply-copy').disabled,bar_hidden:el('reply-copy-bar').hidden,copy_status:el('reply-copy-status').textContent,writes:copied.length,focused:document.activeElement===el('reply-copy'),pending:!!replyCopyPending})"
                        )
                        (output / "keyboard-partial.json").write_text(
                            json.dumps(partial, indent=2), encoding="utf-8"
                        )
                        screenshot("keyboard-partial")
                        raise
                    assert js("copied") == [LITERAL]
                    assert snapshot(fixture.store) == snapshot_before
                    assert len(fixture.model.contexts) == calls_before
                    rows.append("desktop-keyboard-exact-literal-no-journal-change")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=320,
                        height=680,
                        deviceScaleFactor=1,
                        mobile=True,
                    )
                    js("el('reply-copy').scrollIntoView({block:'center'});el('reply-copy').focus()")
                    assert js(
                        "document.activeElement===el('reply-copy')&&document.documentElement.scrollWidth<=innerWidth&&el('reply-copy').getBoundingClientRect().width>0"
                    )
                    click("#reply-copy")
                    until(lambda: js("copied.length===2&&el('reply-copy-status').textContent==='Copied.'"))
                    assert js("copied") == [LITERAL, LITERAL]
                    assert snapshot(fixture.store) == snapshot_before
                    rows.append("mobile-copy-focus-layout-and-explicit-click")
                    screenshot("copy-draft-mobile")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=1440,
                        height=1100,
                        deviceScaleFactor=1,
                        mobile=False,
                    )

                    ask("Say that again")
                    until(
                        lambda: js(
                            "el('thread').lastElementChild?.textContent.startsWith('VANCE · repeated text:')"
                        )
                    )
                    hidden()
                    assert js("copied.length===2")
                    rows.append("repeat-not-copyable")
                    ask(QUESTION)
                    available()
                    click("#stop")
                    hidden()
                    rows.append("stop-retires-copy")

                    ask(QUESTION)
                    available()
                    # A newer other-channel input invalidates the proof even
                    # before the next Studio turn. No clipboard write.
                    fixture.store.receive("owner", "copy-new-other-channel", "Another normal input")
                    click("#reply-copy")
                    hidden()
                    assert js("copied.length===2")
                    rows.append("click-rechecks-newer-journal")

                    ask(QUESTION)
                    available()
                    ask("Company on habitat")
                    until(lambda: js("studioCompanyActive===true&&!pending"))
                    hidden()
                    assert js("!el('thread').textContent.includes('Zoë')")
                    ask("Let's have a private chat.")
                    until(
                        lambda: js("!pending&&el('thread').lastElementChild?.textContent.startsWith('VANCE')")
                    )
                    hidden()
                    rows.append("private-scope-no-copy")
                    ask("Company off")
                    until(lambda: js("studioCompanyActive===false&&!pending"))
                    hidden()
                    ask(QUESTION)
                    available()
                    click("#priority")
                    hidden()
                    assert js("!el('thread').textContent.includes('Zoë')&&copied.length===2")
                    rows.append("priority-mute-retires-copy-and-private-dom")
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                    hidden()
                assert lab.idle.wait(5)
            finally:
                server.shutdown()
                thread.join(5)
            assert not outbound.called
        markers = [
            json.loads(path.read_text(encoding="utf-8")) for path in output.glob("browser-ownership-*.json")
        ]
        assert len(markers) == 1 and markers[0]["verified_closed"]
        source_dir = Path(__file__).resolve().parents[1] / "prototype/imperium/pilot"
        sources = {
            path: hashlib.sha256((source_dir / path).read_bytes()).hexdigest()
            for path in (
                "local_voice.py",
                "voice_lab/voice.js",
                "voice_lab/index.html",
                "voice_lab/studio.css",
            )
        }
        report = dict(
            passed=rows,
            source_sha256=sources,
            scripted_clipboard_writes=2,
            actual_clipboard=False,
            native_model=False,
            provider_requests=0,
            chrome_owned_closed=True,
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.out)
