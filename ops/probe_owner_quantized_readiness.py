"""Readiness-only probe of an installed cold offline Studio shortcut.

No owner utterance, microphone, browser, provider credentials, work request,
shortcut change, or saved voice preference edit. Existing owner/warm
processes cause refusal. Only redacted readiness/owned-cleanup evidence is
published; the actual shortcut recipe and one-use URL remain private.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from unittest.mock import patch
from urllib.parse import urlsplit

import run_shared_voice_studio as studio
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import lock_held
from studio_fixture_process import _WindowsOwned
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def parse_shortcut(arguments, target, shell, mode="quantized"):
    require(mode in {"standard", "quantized"}, "unexpected-speech-mode")
    require(Path(target).resolve() == Path(shell).resolve(), "unexpected-shortcut-target")

    def arg(pattern):
        values = re.findall(pattern, arguments, re.I)
        require(len(values) == 1, "unexpected-shortcut-recipe")
        return values[0]

    wrapper = arg(r'(?:^|\s)-File\s+"([^"]+)"')
    account = arg(r'(?:^|\s)-Account\s+"([A-Za-z0-9_-]{1,64})"')
    config = arg(r'(?:^|\s)-Config\s+"([^"]+)"')
    device = arg(r"(?:^|\s)-Device\s+(cpu|vulkan)(?=\s|$)")
    require(
        Path(wrapper).resolve() == (ROOT / "ops/vance-owner-studio.ps1").resolve(),
        "unexpected-shortcut-launcher",
    )
    require(Path(config).is_file(), "shortcut-config-unavailable")
    require(
        re.search(r"(?:^|\s)-Offline(?=\s|$)", arguments, re.I)
        and bool(re.search(r"(?:^|\s)-QuantizeSpeech(?=\s|$)", arguments, re.I)) == (mode == "quantized"),
        "shortcut-not-explicit-offline-trial",
    )
    require(
        not re.search(r"(?:^|\s)-(?:ReconnectGoogle|WarmModel|PreferWarmModel)(?=\s|$)", arguments, re.I),
        "shortcut-not-explicit-offline-trial",
    )
    return shell, wrapper, account, config, device


def shortcut_recipe(mode="quantized"):
    require(mode in {"standard", "quantized"}, "unexpected-speech-mode")
    shell = shutil.which("pwsh")
    require(bool(shell), "powershell-unavailable")
    script = r"""
$ErrorActionPreference='Stop'
$p=Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)) 'VANCE Studio\VANCE Studio - Quantized voice trial (Offline).lnk'
if (!(Test-Path -LiteralPath $p -PathType Leaf)) { throw 'trial shortcut unavailable' }
$w=New-Object -ComObject WScript.Shell
try {
  $s=$w.CreateShortcut($p)
  [pscustomobject]@{arguments=$s.Arguments;target=$s.TargetPath} | ConvertTo-Json -Compress
} finally { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($w) }
"""
    if mode == "standard":
        script = script.replace(
            "VANCE Studio - Quantized voice trial (Offline).lnk", "VANCE Studio - Offline.lnk"
        )
    result = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", script],
        cwd=ROOT,
        env=studio.isolated_environment(),
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    require(result.returncode == 0, "shortcut-read-failed")
    record = json.loads(result.stdout)
    return parse_shortcut(record["arguments"], record["target"], shell, mode)


def root_done(job):
    result = job.kernel.WaitForSingleObject(job.root, 0)
    require(result in (0, 258), "owned-root-wait-unverified")
    return result == 0


def recognition_state(value):
    return value if value in ("preparing", "ready", "unavailable") else "unknown"


def ready_projection(ready):
    """Whitelist only capability/readiness booleans and public stock IDs."""
    state = ready.get("studio") or {}
    voice_ids = {item.get("id") for item in (ready.get("stock_voice") or {}).get("voices", [])}
    recog = ready.get("recognition") or {}

    def exact_bool(value):
        return value if type(value) is bool else None

    return {
        "owner_offline": state.get("offline") is True and state.get("account_kind") == "owner",
        "owner_local_review": ready.get("local_review") is True,
        "local_reminders": ready.get("local_reminders") is True,
        "external_execution": exact_bool(ready.get("external_execution")),
        "provider_connection_controls": exact_bool(ready.get("studio_read_connection_controls")),
        "channel_available": exact_bool((state.get("channel") or {}).get("available")),
        "stock_voice_count": len(voice_ids),
        "exact_four_stock_voices": voice_ids
        == {"pocket-alba", "pocket-anna", "pocket-george", "pocket-marius"},
        "local_speech_key_present": bool(ready.get("local_speech_key")),
        "expressive_stream": ready.get("local_speech_stream") == "vance-local-pcm-v1",
        "work_media": ready.get("work_speech_media_protocol") == "vance-work-speech-media-v1",
        "capture_protocol": ready.get("capture_protocol") == "vance-capture-v2",
        "copy_protocol": ready.get("copy_protocol") == "vance-reply-copy-v1",
        "initial_recognition": recognition_state(recog.get("state")),
    }


def supervisor_projection(raw):
    """The native report is already redacted; narrow recorded fields again."""

    def enum(key, values):
        value = raw.get(key)
        return value if value in values else "unknown"

    def number(value):
        return value if type(value) in (int, float) and value >= 0 else None

    speech = raw.get("speech_probe") or {}
    return {
        "supervisor_ready": raw.get("ready") is True,
        "supervisor_mode": enum("mode", ("owner-offline",)),
        "speech_mode": enum(
            "expressive_speech_mode", ("pocket-int8-trial", "pocket-default", "system-installed")
        ),
        "model_mode": enum("model_mode", ("cold-owned", "warm-lease")),
        "provider_workers_started": number(raw.get("provider_workers_started")),
        "supervisor_external_execution": raw.get("external_execution")
        if type(raw.get("external_execution")) is bool
        else None,
        "supervisor_outcome": enum("outcome", ("stopped", "completed")),
        "launch_ms": number(raw.get("launch_ms")),
        "speech_probe": {key: number(speech.get(key)) for key in ("sample_rate", "frames", "elapsed_ms")},
        "supervisor_ports_closed": raw.get("ports_closed") is True,
        "supervisor_children_reaped": raw.get("children_reaped") is True,
        "port_cleanup_roles": len((raw.get("port_cleanup") or {}).get("roles", {})),
    }


def run(output, mode="quantized"):
    summary = {
        "complete": False,
        "spend": 0,
        "owner_turns_submitted": 0,
        "actions_requested": 0,
        "browser_started": False,
        "mic_used": False,
        "requested_speech_mode": mode,
    }

    def save(**updates):
        summary.update(updates)
        (output / "readiness-redacted.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    url_file = output / "session.url"
    stop_file = output / "stop.request"
    report_file = output / "owner-report.json"
    job = None
    error = None
    try:
        require(not lock_held(studio.STUDIO / "studio.lock"), "existing-studio-active")
        require(not warm_host_active(studio.STUDIO / "warm-model"), "existing-warm-host-active")
        shell, wrapper, account, config, device = shortcut_recipe(mode)
        save(
            existing_runtime_guard_clear=True,
            actual_installed_offline_shortcut_recipe=True,
            actual_installed_trial_shortcut_recipe=(mode == "quantized"),
        )
        # Recheck immediately before launch; the supervisor claims its own
        # exact guard and will itself refuse any concurrent owner/warm work.
        require(not lock_held(studio.STUDIO / "studio.lock"), "existing-studio-active")
        require(not warm_host_active(studio.STUDIO / "warm-model"), "existing-warm-host-active")
        child_env = studio.isolated_environment()
        command = [
            shell,
            "-NoProfile",
            "-NonInteractive",
            "-File",
            wrapper,
            "-Account",
            account,
            "-Config",
            config,
            "-Device",
            device,
            "-Offline",
            *(["-QuantizeSpeech"] if mode == "quantized" else []),
            "-Minutes",
            "5",
            "-ReportFile",
            str(report_file),
            "-UrlFile",
            str(url_file),
            "-StopFile",
            str(stop_file),
        ]
        started = time.monotonic()
        # Only during CreateProcessW in this separate disposable probe. The
        # owned wrapper inherits the allowlist; restore this probe's env even
        # if creation fails. No user's/global environment is changed.
        with patch.dict(os.environ, child_env, clear=True):
            job = _WindowsOwned(command)
        del command, account, config, device
        deadline = started + 240
        value = None
        while time.monotonic() < deadline:
            require(not root_done(job), "wrapper-exited-before-readiness")
            if url_file.is_file():
                candidate = url_file.read_text(encoding="utf-8").strip()
                parts = urlsplit(candidate)
                if parts.port:
                    value = studio.private_url(url_file, parts.port)
                    if value:
                        break
            time.sleep(0.15)
        require(value is not None, "startup-readiness-timeout")
        save(start_to_url_ms=round((time.monotonic() - started) * 1000, 1))
        parts = urlsplit(value)
        auth_started = time.monotonic()
        with connect(
            f"ws://{parts.netloc}/session",
            origin=f"http://{parts.netloc}",
            proxy=None,
            open_timeout=10,
            close_timeout=3,
        ) as socket:
            socket.send(
                json.dumps(
                    {
                        "token": parts.fragment,
                        "studio_protocol": "vance-studio-v1",
                        "playback_protocol": "vance-status-playback-v1",
                        "work_progress_protocol": "vance-foreground-work-v1",
                        "work_result_protocol": "vance-foreground-result-v1",
                        "work_speech_media_protocol": "vance-work-speech-media-v1",
                        "company_status_protocol": "vance-company-status-v1",
                        "transcript_shadow_protocol": "vance-transcript-shadow-v1",
                        "pronunciation_protocol": "vance-local-pronunciations-v1",
                        "copy_protocol": "vance-reply-copy-v1",
                    }
                )
            )
            value = None
            del parts, candidate
            ready = json.loads(socket.recv(timeout=15))
            require(ready.get("type") == "ready", "authenticated-ready-unavailable")
            recog = ready.get("recognition") or {}
            save(
                authenticated_ready=True,
                authentication_ms=round((time.monotonic() - auth_started) * 1000, 1),
                **ready_projection(ready),
            )
            # Never persist the ready payload or unsolicited reminder/task
            # messages: only fixed readiness fields above.
            del ready
            require(
                summary["owner_offline"]
                and summary["external_execution"] is False
                and summary["channel_available"] is False
                and summary["provider_connection_controls"] is False,
                "owner-offline-scope-unverified",
            )
            require(
                summary["owner_local_review"]
                and summary["local_reminders"]
                and summary["expressive_stream"]
                and summary["work_media"]
                and summary["capture_protocol"]
                and summary["copy_protocol"]
                and summary["exact_four_stock_voices"],
                "owner-local-capability-unverified",
            )
            until = time.monotonic() + 45
            while recog.get("state") == "preparing" and time.monotonic() < until:
                try:
                    event = json.loads(socket.recv(timeout=min(2, max(0.1, until - time.monotonic()))))
                except TimeoutError:
                    continue
                if event.get("type") == "recognition-state":
                    recog = {k: event.get(k) for k in ("state", "elapsed_ms", "reason")}
                del event
            save(
                recognition_ready=recog.get("state") == "ready",
                recognition_elapsed_ms=recog.get("elapsed_ms")
                if isinstance(recog.get("elapsed_ms"), (int, float))
                else None,
                recognition_reason_present=bool(recog.get("reason")),
            )
            require(summary["recognition_ready"], "native-recognition-not-ready")
    except Exception as exc:
        error = exc
        # Use only fixed diagnostics generated in this file, or class.
        save(
            failure=str(exc)
            if isinstance(exc, RuntimeError)
            and str(exc)
            in {
                "existing-studio-active",
                "existing-warm-host-active",
                "shortcut-read-failed",
                "unexpected-shortcut-target",
                "unexpected-shortcut-recipe",
                "unexpected-shortcut-launcher",
                "shortcut-config-unavailable",
                "shortcut-not-explicit-offline-trial",
                "wrapper-exited-before-readiness",
                "startup-readiness-timeout",
                "authenticated-ready-unavailable",
                "owner-offline-scope-unverified",
                "owner-local-capability-unverified",
                "native-recognition-not-ready",
                "owned-root-wait-unverified",
            }
            else type(exc).__name__
        )
    finally:
        if job is not None:
            # A stop/wait failure may not bypass closure of the exact owned
            # job. Preserve original body failure independently.
            try:
                if not root_done(job):
                    stop_file.touch(exist_ok=True)
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline and not (root_done(job) and job.counts()["active"] == 0):
                    time.sleep(0.15)
            except Exception as exc:
                error = error or exc
                summary["cooperative_wait_failure_type"] = type(exc).__name__
            try:
                closure = job.close(graceful_wait=True)
                save(
                    owned_job_closed=closure["verified_closed"],
                    forced_job_termination=closure["forced_job_termination"],
                    owned_active_after=closure["after"]["active"],
                    root_wait=closure["root_wait"],
                    wrapper_exit_code=closure["root_exit_code"],
                )
            except Exception as exc:
                error = error or exc
                save(owned_job_closed=False, cleanup_failure_type=type(exc).__name__)
            if report_file.is_file():
                try:
                    raw = json.loads(report_file.read_text(encoding="utf-8"))
                    save(**supervisor_projection(raw))
                except (OSError, ValueError, TypeError, AttributeError) as exc:
                    error = error or exc
                    save(supervisor_report_failure_type=type(exc).__name__)
            save(url_removed_by_supervisor=not url_file.exists(), stop_file_removed=not stop_file.exists())
            if url_file.exists() and summary.get("owned_job_closed"):
                url_file.unlink()
        success = (
            error is None
            and summary.get("authenticated_ready")
            and summary.get("recognition_ready")
            and summary.get("owned_job_closed")
            and not summary.get("forced_job_termination")
            and summary.get("owned_active_after") == 0
            and summary.get("root_wait") == 0
            and summary.get("wrapper_exit_code") == 0
            and summary.get("supervisor_ports_closed")
            and summary.get("supervisor_children_reaped")
            and summary.get("supervisor_ready")
            and summary.get("supervisor_mode") == "owner-offline"
            and summary.get("speech_mode")
            == ("pocket-int8-trial" if mode == "quantized" else "pocket-default")
            and summary.get("model_mode") == "cold-owned"
            and summary.get("supervisor_outcome") == "stopped"
            and summary.get("provider_workers_started") == 0
            and summary.get("supervisor_external_execution") is False
            and summary.get("port_cleanup_roles") == 3
            and (summary.get("speech_probe") or {}).get("sample_rate") == 24000
            and bool((summary.get("speech_probe") or {}).get("frames"))
            and summary.get("url_removed_by_supervisor")
            and summary.get("stop_file_removed")
        )
        save(complete=bool(success))
        print(json.dumps(summary, indent=2), flush=True)
    return 0 if summary["complete"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="New private directory under .vance")
    parser.add_argument("--speech-mode", choices=("standard", "quantized"), default="quantized")
    args = parser.parse_args()
    output = studio.private_file(args.out)
    output.mkdir()
    return run(output, args.speech_mode)


if __name__ == "__main__":
    raise SystemExit(main())
