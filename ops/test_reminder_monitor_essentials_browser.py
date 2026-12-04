"""Actual native monitor selection -> real isolated Essentials runner / Chromium fixture.

No installed owner configuration or visible automatic browser; intercept only
OpenBrowser handoff so exact fixture URL remains in an owned headless test.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time
import tkinter as tk
from urllib.parse import urlsplit
from unittest.mock import Mock, patch

from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.model_runtime import WindowsLifetime
from test_local_reminder_monitor_ui import UI
from test_pilot_studio_reminders import StudioReminderTests
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import run_shared_voice_studio as studio

ROOT = Path(__file__).resolve().parents[1]
PINNED = (
    "ops/vance-local-reminder-monitor.py",
    "ops/run_offline_essentials.py",
    "ops/test_reminder_monitor_essentials_browser.py",
    "prototype/imperium/pilot/studio_reminder_monitor.py",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/offline_owner.py",
    "prototype/imperium/pilot/voice_lab/studio.js",
    "prototype/imperium/pilot/voice_lab/index.html",
    "prototype/imperium/pilot/voice_lab/voice.js",
)
LITERAL = "Read the synthetic monitor reminder"


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)

    def pins():
        return {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in PINNED}

    frozen = pins()
    report = {
        "complete": False,
        "spend": 0,
        "actual_owner": False,
        "real_provider_calls": 0,
        "stages": [],
        "source_sha256": frozen,
    }

    def mark(stage, **values):
        report["stages"].append(stage)
        report.update(values)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    f = StudioReminderTests()
    f.setUp()
    root = None
    window = None
    child = None
    port = None
    url, stop, runtime = (output / name for name in ("session.url", "stop.request", "runtime.json"))
    life = WindowsLifetime()
    try:
        # Create one previously approved local due schedule in a disposable
        # journal with a real current clock and a fake, verified owner route.
        f.session.close()
        f.fixture.now = time.time() - 120
        f.session = f.fixture.session = LocalVoiceSession(
            f.pilot, "owner", browser_live=lambda: True, studio_origin=True
        )
        f.session.local_review_enabled = True
        f.session.local_reminders_enabled = True
        action, digest, due, _ = f.schedule(text=LITERAL)
        f.session.close()
        f.fixture.now = time.time()
        config = Path(f.store.path).parent / "monitor-fixture-config.json"
        config.write_text(json.dumps({"version": 1, "state_directory": "."}), encoding="utf8")
        root = tk.Tk()
        root.withdraw()
        regular = Mock(side_effect=AssertionError("normal Offline requested"))
        window = UI.MonitorWindow(
            root, "owner", config, "vulkan", desktop=lambda: True, launch=regular, clock=time.time
        )
        assert not window.essentials.instate(["!disabled"]) and window.child is None
        window.toggle.invoke()
        assert window.status.cget("text") == "A reminder is ready"
        assert LITERAL not in window.status.cget("text") + window.detail.cget("text") and window.child is None
        assert f.events(action, "due") == 0 and f.events(action, "acknowledged") == 0
        mark("actual Tk opt-in generic cue only; previous reviewed schedule not journaled or read by monitor")
        expected = window.monitor.launch_binding()
        spawn0 = subprocess.Popen

        def owned_spawn(cmd, **kwargs):
            nonlocal child
            assert cmd == [
                str(ROOT / ".vance/activity-env/Scripts/python.exe"),
                str(ROOT / "ops/run_offline_essentials.py"),
                "--account",
                "owner",
                "--config",
                str(config.resolve()),
                "--monitor-binding",
                expected,
                "--open-browser",
            ]
            assert "PYTHONPATH" in kwargs["env"] and not any(k.startswith("VANCE_") for k in kwargs["env"])
            # Production selection identical except open the URL in owned
            # headless Chrome rather than a user-visible default browser.
            controlled = cmd[:-1] + [
                "--minutes",
                "3",
                "--url-file",
                str(url),
                "--stop-file",
                str(stop),
                "--report-file",
                str(runtime),
            ]
            child = spawn0(controlled, **kwargs)
            return child

        with patch.object(UI.subprocess, "Popen", side_effect=owned_spawn):
            window.essentials.invoke()
        assert child is not None and window.child is child
        assert not window.open.instate(["!disabled"]) and not window.essentials.instate(["!disabled"])
        assert "Local Essentials has been requested" in window.detail.cget("text") and not regular.called
        mark(
            "explicit actual Tk Local Essentials button selected exact account/config/fence and isolated child; Offline mutually disabled"
        )

        def ready():
            if child.poll() is not None:
                raise RuntimeError("essentials-launcher-exited-before-ready")
            return url.is_file() and url.stat().st_size > 0

        with browser(chrome, output, profile_prefix="vance-monitor-essentials-chrome-") as (
            rpc,
            js,
            click,
            shot,
        ):
            until(ready, seconds=25)
            link = urlsplit(url.read_text(encoding="ascii"))
            port = link.port
            assert link.hostname == "127.0.0.1" and link.fragment
            rpc("Page.navigate", url=link.geturl())
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=25,
            )
            if js("!el('studio-onboarding').hidden"):
                click("#setup-skip")
            until(
                lambda: js(
                    "!el('studio-reminders-panel').hidden&&el('studio-essentials-note')?.textContent.includes('Local Essentials')"
                ),
                seconds=20,
            )
            until(
                lambda: js(f"el('studio-reminder-due').textContent.includes({json.dumps(LITERAL)})"),
                seconds=20,
            )
            assert (
                f.events(action, "due") == 1
                and f.events(action, "acknowledged") == 0
                and f.store.task(action)["state"] == "verified"
            )
            js("el('studio-reminders-panel').scrollIntoView({block:'center'})")
            shot("01-essentials-verified-due-in-private-studio")
            mark(
                "authenticated no-model Essentials shows exact prior local due reminder only inside private Studio; no auto acknowledgement"
            )
            click("#leave")
            until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=15)
        child.wait(timeout=35)
        assert child.returncode == 0 and not url.exists() and not stop.exists()
        result = json.loads(runtime.read_text(encoding="utf8"))
        assert (
            result["ready"] and result["children_reaped"] and result["ports_closed"] and result["url_retired"]
        )
        assert result["mode"] == "owner-local-essentials" and result["provider_workers_started"] == 0
        assert all(
            result[k] is False
            for k in ("model_started", "recognition_started", "native_speech_started", "external_execution")
        )
        assert studio.socket_closed(port)
        assert f.events(action, "due") == 1 and f.events(action, "acknowledged") == 0
        window._stop_timer()
        window.refresh()
        assert window.open.instate(["!disabled"]) and window.essentials.instate(["!disabled"])
        f.no_external()
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
        assert frozen == pins()
        mark(
            "one local due occurrence, no external effects; explicit Leave closed child/browser/port/link; both launch choices available again",
            complete=True,
            owned_browser_closed=True,
            source_unchanged=True,
            children_reaped=True,
            port_closed=True,
            url_retired=True,
            scheduled_count=1,
            due_occurrences=1,
            acknowledgements=0,
            launcher_ready_seconds=result["launch_ms"] / 1000,
        )
    finally:
        if child is not None and child.poll() is None:
            stop.touch(exist_ok=True)
            studio.stop_process(child, cooperative=True, timeout=15)
        if window is not None:
            window.pause()
        if root is not None:
            root.destroy()
        life.close()
        f.doCleanups()
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--chrome", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, studio.private_file(a.output)), indent=2))
