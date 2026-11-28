"""Actual Chromium fixture for Studio panel navigation, no owner/model/provider."""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import threading

from test_voice_studio_ui import Handler, until
from test_voice_studio_workflow import browser


def directory(visibility="normal"):
    groups = [
        {"id": "work", "label": "Work & planning"},
        {"id": "school", "label": "School"},
        {"id": "developer", "label": "Developer"},
    ]
    apps = [
        ("google", "work", "Google account", "Gmail & Calendar", "G", "google"),
        ("google-workspace-read", "work", "Google Workspace", "Drive and Docs", "W", "drive"),
        ("google-sheets-read", "work", "Google Sheets", "Exact spreadsheet reads", "GS", "sheets"),
        ("google-contacts-read", "work", "Google Contacts", "Exact contact records", "GC", "people"),
        ("google-tasks-read", "work", "Google Tasks", "Task metadata", "GT", "tasks"),
        ("outlook-mail-read", "work", "Outlook Mail", "Folder metadata", "OM", "outlook"),
        ("dropbox-read", "work", "Dropbox", "File metadata", "DB", "dropbox"),
        ("notion-read", "work", "Notion", "Page text", "N", "notion"),
        ("microsoft-todo-read", "work", "Microsoft To Do", "Exact task lists", "T", "microsoft"),
        ("canvas", "school", "Canvas LMS", "Courses and assignments", "C", "canvas"),
        ("discord-read", "school", "Discord", "Exact channel reads", "D", "discord"),
        ("github-read", "developer", "GitHub", "Repository metadata", "GH", "github"),
    ]
    entries = [
        {
            "namespace": ns,
            "group": group,
            "label": label,
            "summary": summary,
            "mark": mark,
            "authorization": "not-configured",
            "reachability": "not-checked",
            "apps": [{"id": app, "label": label, "authorization": "not-configured"}],
            "removable": False,
            "setup_guide": None,
        }
        for ns, group, label, summary, mark, app in apps
    ]
    return {"version": "vance-connections-v1", "visibility": visibility, "groups": groups, "entries": entries}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    results = {}
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with browser(chrome, output, profile_prefix="vance-workspace-nav-chrome-") as (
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

                def bounds(selector):
                    return js(
                        f"""(()=>{{const e=document.querySelector({json.dumps(selector)}),r=e.getBoundingClientRect();return {{top:Math.round(r.top),bottom:Math.round(r.bottom),left:Math.round(r.left),right:Math.round(r.right),height:Math.round(r.height),visible:r.top>=0&&r.bottom<=innerHeight&&r.left>=0&&r.right<=innerWidth}};}})()"""
                    )

                def inspect():
                    return {
                        "scrollY": js("Math.round(scrollY)"),
                        "nav": bounds(".workspace-jump-nav"),
                        "composer": bounds("#form"),
                        "stop": bounds("#stop"),
                        "priority": bounds("#priority"),
                        "horizontal": js("document.documentElement.scrollWidth>innerWidth"),
                        "active": js(
                            "document.activeElement?.id||document.activeElement?.textContent?.trim()"
                        ),
                    }

                def navigate(key, focus_expression, selector):
                    # Real pointer input hits the sticky rail, not DOM .click().
                    button = bounds(f'[data-workspace-destination="{key}"]')
                    assert button["visible"], button
                    x = (button["left"] + button["right"]) / 2
                    y = (button["top"] + button["bottom"]) / 2
                    rpc(
                        "Input.dispatchMouseEvent",
                        type="mousePressed",
                        button="left",
                        buttons=1,
                        x=x,
                        y=y,
                        clickCount=1,
                    )
                    rpc(
                        "Input.dispatchMouseEvent",
                        type="mouseReleased",
                        button="left",
                        buttons=0,
                        x=x,
                        y=y,
                        clickCount=1,
                    )
                    until(lambda: js(focus_expression), seconds=12)
                    values = inspect()
                    values["target"] = bounds(selector)
                    assert values["nav"]["visible"] and not values["horizontal"], values
                    assert values["target"]["top"] >= values["nav"]["bottom"] - 2 or key == "chat", values
                    assert values["target"]["top"] < js("innerHeight") and values["target"]["bottom"] > 0, (
                        values
                    )
                    return values

                def state(visibility, scope, *, ready=False):
                    snap = {
                        "connection_directory": directory(visibility),
                        "scope": scope,
                        "tasks": [] if visibility != "normal" else None,
                    }
                    encoded = json.dumps(snap)
                    js(
                        f"(()=>{{const next={encoded};window.summary.connection_directory=next.connection_directory;window.summary.scope=next.scope;if(next.tasks!==null)window.summary.tasks=next.tasks;}})()"
                    )
                    if ready:
                        js(
                            "VanceStudio.onMessage({type:'ready',studio:window.summary,local_review:true,studio_read_connection_controls:true,company:{scope:window.summary.scope,muted:false}})"
                        )
                    else:
                        js("VanceStudio.onMessage({type:'studio-state',studio:window.summary})")

                viewport(1440, 1100)
                rpc("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/")
                until(lambda: js("Boolean(window.summary)&&document.fonts.status==='loaded'"), seconds=20)
                state("normal", 0, ready=True)
                click("#setup-skip")
                until(
                    lambda: js(
                        "document.body.dataset.stage==='room'&&document.querySelectorAll('[data-workspace-destination]').length===5"
                    )
                )
                until(lambda: js("document.querySelectorAll('.connection-directory-row').length===12"))
                assert js(
                    "document.querySelector('.workspace-jump-nav').getAttribute('aria-label')==='Workspace navigation'&&Array.from(document.querySelectorAll('[data-workspace-destination]')).every(b=>!b.disabled&&b.getBoundingClientRect().height>=44)"
                )
                screenshot("desktop-workspace-navigation")
                desktop_initial = inspect()
                desktop_voice = navigate(
                    "voice",
                    "document.activeElement===document.querySelector('#studio-workspace-voice>summary')",
                    "#studio-workspace-voice>summary",
                )
                assert desktop_voice["scrollY"] > desktop_initial["scrollY"] + 300, desktop_voice
                assert all(desktop_voice[key]["visible"] for key in ("composer", "stop", "priority")), (
                    desktop_voice
                )
                screenshot("desktop-direct-voice")
                desktop_activity = navigate(
                    "activity",
                    "document.activeElement===document.getElementById('studio-work-heading')",
                    "#studio-work-heading",
                )
                assert all(desktop_activity[key]["visible"] for key in ("composer", "stop", "priority")), (
                    desktop_activity
                )
                screenshot("desktop-direct-activity")
                js("document.getElementById('studio-read-connections').open=false")
                # Actual native keyboard activation, not onclick simulation.
                js("document.querySelector('[data-workspace-destination=connections]').focus()")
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
                    until(
                        lambda: js(
                            "document.getElementById('studio-read-connections').open&&document.activeElement===document.querySelector('#studio-read-connections>summary')"
                        )
                    )
                except TimeoutError:
                    (output / "keyboard-failure.json").write_text(
                        json.dumps(
                            {
                                "open": js("document.getElementById('studio-read-connections').open"),
                                "active": js("document.activeElement?.outerHTML?.slice(0,300)"),
                                "nav": inspect(),
                            },
                            indent=2,
                        ),
                        encoding="utf8",
                    )
                    raise
                desktop_connections = inspect()
                screenshot("desktop-keyboard-connections")
                results.update(
                    desktop_initial=desktop_initial,
                    desktop_voice=desktop_voice,
                    desktop_activity=desktop_activity,
                    desktop_connections=desktop_connections,
                )
                # Privacy is a real native details section; opening it must
                # never inspect memory or create a task.
                js("document.getElementById('studio-workspace-privacy').open=false")
                navigate(
                    "privacy",
                    "document.activeElement===document.querySelector('#studio-workspace-privacy>summary')",
                    "#studio-workspace-privacy>summary",
                )
                assert js("document.getElementById('studio-workspace-privacy').open")
                chat = navigate(
                    "chat", "document.activeElement===document.getElementById('thread')", "#thread"
                )
                results["desktop_chat"] = chat

                viewport(390, 844)
                js("window.scrollTo({top:0,left:0,behavior:'instant'})")
                until(lambda: js("innerWidth===390"))
                screenshot("mobile-initial-navigation")
                mobile_voice = navigate(
                    "voice",
                    "document.activeElement===document.querySelector('#studio-workspace-voice>summary')",
                    "#studio-workspace-voice>summary",
                )
                assert mobile_voice["scrollY"] > 800, mobile_voice
                screenshot("mobile-direct-voice")
                mobile_chat = navigate(
                    "chat", "document.activeElement===document.getElementById('thread')", "#thread"
                )
                screenshot("mobile-back-to-chat")
                assert (
                    mobile_chat["scrollY"] < mobile_voice["scrollY"] - 500
                    and mobile_chat["target"]["visible"]
                ), mobile_chat
                assert js(
                    "Array.from(document.querySelectorAll('[data-workspace-destination]')).every(b=>b.getBoundingClientRect().height>=44)"
                )
                results.update(mobile_voice=mobile_voice, mobile_chat=mobile_chat)

                # Private/offline visibility comes from the real renderer;
                # navigation must never re-open hidden provider data.
                for visibility, scope in (("private", 1), ("offline", 2)):
                    state(visibility, scope)
                    until(
                        lambda: js(
                            "document.getElementById('studio-read-connections').hidden&&document.querySelectorAll('.connection-directory-row').length===0"
                        )
                    )
                    fallback = navigate(
                        "connections",
                        "document.activeElement===document.getElementById('studio-account-heading')",
                        "#studio-account-heading",
                    )
                    assert js("document.getElementById('studio-read-connections').hidden")
                    results[visibility + "_fallback"] = fallback
                js("VanceStudio.onMessage({type:'priority-stop',company:{scope:3,muted:true}})")
                until(
                    lambda: js(
                        "Array.from(document.querySelectorAll('[data-workspace-destination]')).every(b=>b.dataset.workspaceDestination==='chat'||b.disabled)"
                    )
                )
                assert js(
                    "document.getElementById('studio-read-connections').hidden&&document.getElementById('studio-tasks').children.length===0"
                )
                screenshot("mobile-muted-navigation")
                js("VanceStudio.onMessage({type:'reply',company:{scope:3,muted:false}})")
                until(
                    lambda: js(
                        "Array.from(document.querySelectorAll('[data-workspace-destination]')).every(b=>!b.disabled)"
                    )
                )
                js("VanceStudio.onMessage({type:'connection-ended'})")
                until(
                    lambda: js(
                        "Array.from(document.querySelectorAll('[data-workspace-destination]')).every(b=>b.dataset.workspaceDestination==='chat'||b.disabled)"
                    )
                )
                assert js("!window.calls.some(call=>['text','review','pace'].includes(call[0]))")
                results.update(
                    private_offline_no_hidden_data=True,
                    muted_and_ended_fenced=True,
                    no_text_review_or_work=True,
                    keyboard_connections=True,
                    all_touch_targets=True,
                )
        finally:
            server.shutdown()
            worker.join(timeout=2)
    results["evidence"] = (
        "actual production Studio HTML/CSS/studio.js with isolated fixture controller and owned Chromium; no live provider/model"
    )
    (output / "report.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
