"""Prove the real authenticated Studio-to-Google workflow in Chromium.

Only the reasoner's plan and Google's HTTP boundary are fixtures. The page,
voice controller, WebSocket, exact-review protocol, persistence, Gmail MIME
encoding and provider read-back are production code. No external credentials,
network provider calls, carrier messages or actual email are used.
"""

from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch
from urllib.request import urlopen

from websockets.sync.client import connect
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from test_voice_studio_ui import until
from studio_fixture_process import owned_process

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "prototype" / "tests"))
import test_pilot_local_review as review_fixture  # noqa: E402
from imperium.pilot.local_voice import BrowserVoiceLab  # noqa: E402


def _request_browser_close(profile):
    """Gracefully close only the exact private fixture's browser CDP target."""
    try:
        with (Path(profile) / "DevToolsActivePort").open("rb") as stream:
            raw = stream.read(1025)
        if len(raw) > 1024:
            return "invalid-endpoint"
        lines = raw.decode("ascii").splitlines()
        if (
            len(lines) != 2
            or not lines[0].isdigit()
            or not 1 <= int(lines[0]) <= 65535
            or not re.fullmatch(r"/devtools/browser/[a-fA-F0-9-]{36}", lines[1])
        ):
            return "invalid-endpoint"
        address = f"ws://127.0.0.1:{int(lines[0])}{lines[1]}"
    except (OSError, ValueError, UnicodeError):
        return "endpoint-unavailable"
    sent = False
    try:
        with connect(address, proxy=None, open_timeout=2, close_timeout=2, max_size=65536) as client:
            client.send('{"id":1,"method":"Browser.close"}')
            sent = True
            try:
                result = json.loads(client.recv(timeout=2))
                if type(result) is dict and result.get("id") == 1 and "result" in result:
                    return "acknowledged"
            except (TimeoutError, ConnectionClosed, ValueError):
                pass
            return "sent"
    except Exception:
        return "sent" if sent else "request-unavailable"


def _startup_devtools_port(path):
    """A newly owned Chrome may expose its port file before completing it.

    Poll only the exact private profile's endpoint, never an existing Chrome
    or another port. Windows can briefly lock the file while writing it.
    """
    try:
        with path.open("rb") as stream:
            raw = stream.read(1025)
        if len(raw) > 1024:
            return None
        lines = raw.decode("ascii").splitlines()
        if (
            len(lines) != 2
            or not lines[0].isdigit()
            or not 1 <= int(lines[0]) <= 65535
            or not re.fullmatch(r"/devtools/browser/[a-fA-F0-9-]{36}", lines[1])
        ):
            return None
        return int(lines[0])
    except (OSError, ValueError, UnicodeError):
        return None


@contextmanager
def _owned_browser_profile(chrome, output, profile_prefix, *, mute_audio=True, on_root=None):
    if type(profile_prefix) is not str or not re.fullmatch(r"vance-[a-z0-9-]{1,64}-", profile_prefix):
        raise ValueError("invalid fixture profile prefix")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=profile_prefix, ignore_cleanup_errors=True) as profile:
        marker = output / ("browser-ownership-" + Path(profile).name + ".json")
        report = {
            "profile": Path(profile).name,
            "root_pid": None,
            "verified_closed": False,
            "state": "starting",
            "body_state": "not-started",
        }

        def record():
            marker.write_text(json.dumps(report, indent=2), encoding="utf-8")

        record()
        command = [
            str(chrome),
            "--headless=new",
            "--no-first-run",
            "--disable-background-networking",
            "--disable-component-update",
            *(["--mute-audio"] if mute_audio else []),
            "--remote-debugging-port=0",
            f"--user-data-dir={profile}",
            "about:blank",
        ]
        process = None
        body_error = None
        try:
            process = owned_process(command)
            report.update(root_pid=process.pid, state="running", body_state="running")
            record()
            if on_root is not None:
                on_root(process.pid)
            yield profile
            report["body_state"] = "completed"
        except BaseException as error:
            body_error = error
            if process is not None:
                report["body_state"] = "failed"
            raise
        finally:
            cleanup_error = None
            if process is None:
                report["state"] = "startup-failed"
            else:
                try:
                    report["browser_close"] = _request_browser_close(profile)
                except BaseException as error:
                    report["browser_close"] = "interrupted"
                    cleanup_error = error
                try:
                    report.update(
                        process.close(graceful_wait=report["browser_close"] in {"sent", "acknowledged"})
                    )
                    report["state"] = "closed"
                except BaseException as error:
                    report.update(getattr(process, "close_report", {}))
                    report["state"] = "cleanup-unverified"
                    cleanup_error = cleanup_error or error
            try:
                record()
            except BaseException as error:
                cleanup_error = cleanup_error or error
            if cleanup_error is not None:
                if body_error is not None:
                    body_error.add_note(
                        f"Owned browser cleanup also failed ({type(cleanup_error).__name__}); marker: {marker.name}"
                    )
                else:
                    raise cleanup_error


@contextmanager
def browser(chrome, output, *, profile_prefix="vance-workflow-chrome-", mute_audio=True, on_root=None):
    with _owned_browser_profile(chrome, output, profile_prefix, mute_audio=mute_audio, on_root=on_root) as profile:
        try:
            port_file = Path(profile) / "DevToolsActivePort"
            # A cold Chromium start on a loaded Windows host can exceed the
            # ordinary UI assertion timeout. No retry/second browser is
            # created; the exact owned job remains bounded and is reaped.
            port = until(lambda: _startup_devtools_port(port_file), seconds=30)
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as page_list:
                address = next(
                    page["webSocketDebuggerUrl"] for page in json.load(page_list) if page["type"] == "page"
                )
            with connect(address, proxy=None, max_size=8 * 1024 * 1024) as client:
                serial, errors = 0, []

                def rpc(method, **parameters):
                    nonlocal serial
                    serial += 1
                    client.send(json.dumps({"id": serial, "method": method, "params": parameters}))
                    while True:
                        response = json.loads(client.recv(timeout=12))
                        if response.get("method") == "Runtime.exceptionThrown":
                            errors.append(response["params"]["exceptionDetails"])
                        if response.get("id") == serial:
                            assert "error" not in response, response
                            return response["result"]

                def js(expression):
                    result = rpc(
                        "Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True
                    )
                    assert "exceptionDetails" not in result, result
                    return result["result"].get("value")

                def click(selector):
                    assert js(
                        f"Boolean(document.querySelector({json.dumps(selector)})&&!document.querySelector({json.dumps(selector)}).disabled)"
                    ), selector
                    js(f"document.querySelector({json.dumps(selector)}).click()")

                def screenshot(name):
                    data = rpc("Page.captureScreenshot", format="png")["data"]
                    (output / f"{name}.png").write_bytes(base64.b64decode(data))

                rpc("Page.enable")
                rpc("Runtime.enable")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=1100,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                yield rpc, js, click, screenshot
                assert not errors, errors
        finally:
            # Profile context reaps the unique owned tree even when the
            # debugger endpoint, page, or assertion fails.
            pass


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=True)
    fixture = review_fixture.LocalReviewTests()
    fixture.setUp()
    try:
        # The review expiry is displayed and checked against the browser clock.
        # Adjust the fixture's deterministic epoch to actual local time; no
        # artificial client expiry bypass or stale authorization is involved.
        token = fixture.tokens.load("owner")
        fixture.now = time.time()
        fixture.tokens.save("owner", {**token, "expires_at": fixture.now + 3600})
        lab = BrowserVoiceLab(fixture.pilot, "owner", port=0, lifetime=120, local_reviews=True)
        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
            ) as outbound,
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with browser(chrome, output) as (rpc, js, click, screenshot):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        )
                    )
                    assert js("location.hash===''"), "Launch token should no longer be in address bar"
                    click("#setup-skip")
                    js(
                        "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
                    )
                    until(lambda: js("!document.getElementById('send').disabled"))

                    def propose(arguments, text, previous=None, plan_arguments=None):
                        sends_before = fixture.http.send_count
                        fixture.model.plan = {
                            "reply": "",
                            "action": {"name": "gmail.send", "arguments": plan_arguments or arguments},
                        }
                        js(f"document.getElementById('text').value={json.dumps(text)}")
                        click("#send")
                        try:
                            until(
                                lambda: js(
                                    "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                                    + (
                                        f"&&!document.getElementById('studio-action-region').innerText.includes('{previous}')"
                                        if previous
                                        else ""
                                    )
                                )
                            )
                        except TimeoutError as error:
                            raise AssertionError(js("document.body.innerText.slice(-6500)")) from error
                        payload = js(
                            "Object.fromEntries(Array.from(document.querySelectorAll('.action-payload > div'),e=>[e.querySelector('dt').textContent,e.querySelector('dd').textContent]))"
                        )
                        assert all(payload.get(key) == value for key, value in arguments.items()), payload
                        action = js(
                            "document.getElementById('studio-action-region').innerText.match(/Action ID: ([a-f0-9]{32})/)[1]"
                        )
                        digest = js(
                            "document.getElementById('studio-action-region').innerText.match(/Payload digest: ([a-f0-9]{64})/)[1]"
                        )
                        assert fixture.store.task(action)["action_digest"] == digest
                        assert fixture.http.send_count == sends_before
                        return action, digest

                    original = {
                        "to": "first@example.test",
                        "subject": "Crew practice",
                        "body": "Meet Thursday at noon.",
                    }
                    old, old_digest = propose(
                        original,
                        'Send an email to first@example.test with subject "Crew practice" and body "Meet Thursday at noon."',
                    )
                    js("window.fixtureStaleApprove=document.querySelector('.action-controls button.primary')")
                    before = len(fixture.http.calls)
                    click("#studio-refresh")
                    until(
                        lambda: js(f"document.getElementById('studio-tasks').textContent.includes('{old}')")
                    )
                    assert len(fixture.http.calls) == before, "Refresh must not trigger provider work"
                    revised = {
                        "to": "second@example.test",
                        "subject": "Crew practice revised",
                        "body": "Meet Friday at noon. Bring the <checklist>.",
                    }
                    model_calls = len(fixture.model.contexts)
                    action, new_digest = propose(
                        revised,
                        'Actually, send an email to second@example.test with subject "Crew practice revised" and body "Meet Friday at noon. Bring the <checklist>." instead.',
                        previous=old,
                    )
                    assert action != old
                    assert new_digest != old_digest
                    assert len(fixture.model.contexts) == model_calls, (
                        "Literal correction should not need a model call"
                    )
                    assert fixture.store.task(old)["state"] == "cancelled"
                    assert js("!window.fixtureStaleApprove.isConnected")
                    assert js(
                        "!document.getElementById('studio-action-region').innerText.includes('Meet Thursday at noon.')"
                    )
                    js("window.fixtureStaleApprove.click()")
                    assert fixture.http.send_count == 0
                    js("document.getElementById('studio-action-region').scrollIntoView({block:'center'})")
                    screenshot("exact-review")
                    click(".action-controls button.primary")
                    until(
                        lambda: js(
                            "document.querySelector('.action-result h4')?.textContent==='Verified receipt'"
                        ),
                        seconds=15,
                    )
                    assert fixture.http.send_count == 1
                    assert fixture.store.task(action)["state"] == "verified"
                    assert fixture.store.task(old)["state"] != "verified"
                    message = fixture.http.parsed("sent1")
                    assert str(message["To"]) == revised["to"]
                    assert str(message["Subject"]) == revised["subject"]
                    assert message.get_body().get_content().strip().replace("\r\n", "\n") == revised["body"]
                    receipt = js("document.querySelector('.action-result p')?.textContent")
                    assert receipt == (
                        'I sent your email to second@example.test. Subject: "Crew practice revised". '
                        "Confirmed in Gmail's Sent folder; recipient delivery is unconfirmed."
                    ), receipt
                    print(f"Displayed natural receipt: {receipt}")
                    assert js(
                        "document.querySelector('.action-result summary')?.textContent==='Structured result'"
                    )
                    assert js("!document.querySelector('.action-controls button.primary')")
                    until(
                        lambda: js(
                            f"Array.from(document.querySelectorAll('#studio-tasks li')).some(i=>i.textContent.includes('{action}')&&i.querySelector('[data-state=verified]'))"
                        )
                    )
                    assert js(
                        f"Array.from(document.querySelectorAll('#studio-tasks li')).find(i=>i.textContent.includes('{action}')).innerText.includes('Verified')"
                    )
                    assert js(
                        f"!Array.from(document.querySelectorAll('#studio-tasks li')).find(i=>i.textContent.includes('{action}')).innerText.includes('issuing')"
                    )
                    js("document.getElementById('studio-action-region').scrollIntoView({block:'center'})")
                    screenshot("verified-receipt")
                    checks = len(fixture.http.calls)
                    js(
                        "Array.from(document.querySelectorAll('.action-controls button')).find(b=>b.textContent==='Check status').click()"
                    )
                    click("#studio-refresh")
                    until(
                        lambda: js(
                            "document.querySelector('.action-result h4')?.textContent==='Verified receipt'&&!document.querySelector('.action-controls button').disabled"
                        )
                    )
                    assert fixture.http.send_count == 1 and len(fixture.http.calls) == checks

                    # Ambiguous repair must cancel the proposed payload and ask
                    # for details, never quietly execute it. Explicitly drop
                    # that revision before beginning a separate request.
                    pending_args = {
                        "to": "pending@example.test",
                        "subject": "Hold",
                        "body": "Hold the draft.",
                    }
                    pending, _ = propose(
                        pending_args,
                        'Send an email to pending@example.test with subject "Hold" and body "Hold the draft."',
                    )

                    def send_turn(text):
                        js(f"document.getElementById('text').value={json.dumps(text)}")
                        click("#send")
                        until(
                            lambda: js(
                                "(()=>{const rows=Array.from(document.querySelectorAll('#thread .entry'));"
                                f"return rows.at(-2)?.textContent==={json.dumps('You: ' + text)}&&!rows.at(-1)?.classList.contains('owner');}})()"
                            )
                        )
                        return js(
                            "Array.from(document.querySelectorAll('#thread .entry:not(.owner)')).at(-1).textContent"
                        )

                    fixture.model.plan = {"reply": "What exact change should I use?", "action": None}
                    clarification = send_turn("Actually, change the recipient and message.")
                    assert "What exact change" in clarification, clarification
                    assert fixture.store.task(pending)["state"] == "cancelled"
                    assert js("document.getElementById('studio-action-region').hidden")
                    send_turn("Let's drop it")
                    new_args = {
                        "to": "new@example.test",
                        "subject": "Separate request",
                        "body": "Do not dispatch this test.",
                    }
                    separate, _ = propose(
                        new_args,
                        'Send an email to new@example.test with subject "Separate request" and body "Do not dispatch this test."',
                    )
                    js(
                        "Array.from(document.querySelectorAll('.action-controls button')).find(b=>b.textContent==='Cancel action').click()"
                    )
                    until(lambda: fixture.store.task(separate)["state"] == "cancelled")
                    assert fixture.http.send_count == 1
                    fixture.assert_no_carrier()
                    assert not outbound.called
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state').textContent==='Session ended'"
                        )
                    )
                    assert js("document.getElementById('studio-action-region').hidden")
                    # A new authenticated session must not reconstruct old
                    # approval authority. Its activity can inspect the exact
                    # saved evidence only when the current context permits it.
                    assert lab.idle.wait(5)
                    next_lab = BrowserVoiceLab(
                        fixture.pilot, "owner", port=0, lifetime=120, local_reviews=True
                    )
                    with serve(
                        next_lab.handle, "127.0.0.1", 0, process_request=next_lab.request, close_timeout=0.2
                    ) as next_server:
                        next_lab.port = next_server.socket.getsockname()[1]
                        next_lab.origin = f"http://127.0.0.1:{next_lab.port}"
                        next_thread = threading.Thread(target=next_server.serve_forever, daemon=True)
                        next_thread.start()
                        try:
                            rpc("Page.navigate", url=f"{next_lab.origin}/#{next_lab.token}")
                            until(
                                lambda: js(
                                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                                )
                            )
                            click("#setup-skip")
                            until(lambda: js("!document.getElementById('send').disabled"))
                            assert js("document.getElementById('studio-action-region').hidden")
                            task_row = f"Array.from(document.querySelectorAll('#studio-tasks li')).find(i=>i.textContent.includes('{action}'))"
                            until(lambda: js(f"Boolean(({task_row})?.querySelector('.task-detail-toggle'))"))
                            previous_requests = len(fixture.http.calls)
                            js(f"({task_row}).querySelector('.task-detail-toggle').click()")
                            until(
                                lambda: js(
                                    "document.querySelector('.task-detail .activity-receipt')?.textContent.includes('second@example.test')"
                                )
                            )
                            assert js(
                                "document.querySelector('.task-detail').innerText.includes('Read-only saved activity')"
                            )
                            assert js(
                                "document.querySelector('.task-detail').innerText.includes('Meet Friday at noon. Bring the <checklist>.')"
                            )
                            assert js("!document.querySelector('.task-detail button')")
                            assert js("document.getElementById('studio-action-region').hidden")
                            screenshot("rejoined-read-only-activity")
                            assert (
                                len(fixture.http.calls) == previous_requests and fixture.http.send_count == 1
                            )
                            send_turn("Company on habitat")
                            until(
                                lambda: js(
                                    "!document.querySelector('.task-detail')&&!document.getElementById('studio-tasks').innerText.includes('second@example.test')"
                                )
                            )
                            assert len(fixture.http.calls) == previous_requests
                            click("#leave")
                            until(
                                lambda: js(
                                    "document.getElementById('studio-header-state').textContent==='Session ended'"
                                )
                            )
                        finally:
                            next_server.shutdown()
                            next_thread.join(3)
                    print(
                        "Real Studio workflow passed: authenticated review, stale review retirement, exact one-message fixture effect, verified receipt, read-only rejoin and refresh without replay. No live provider calls."
                    )
            finally:
                server.shutdown()
                thread.join(3)
                if lab.local_review_worker:
                    lab.local_review_worker.join(5)
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    run(arguments.chrome, arguments.out)
