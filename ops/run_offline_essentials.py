"""Open existing private owner local controls without model, ASR, or providers.

This is an explicitly selected degraded-mode workspace, not a replacement
assistant. Reuses the exact Studio/worker locks and owner Offline browser host.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
import importlib.util
import json
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

import run_shared_voice_studio as studio
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.supervision import RuntimeLock


def parser():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--config",type=Path,required=True, dest="owner_config")
    p.add_argument("--account",required=True,dest="owner_account")
    p.add_argument("--minutes",type=int,choices=range(1,31),default=30)
    p.add_argument("--open-browser",action="store_true")
    p.add_argument("--monitor-binding",help="exact current local reminder-monitor admission fence")
    p.add_argument("--url-file",type=Path)
    p.add_argument("--stop-file",type=Path)
    p.add_argument("--report-file",type=Path)
    return p


def check_monitor_binding(args,state):
    expected=getattr(args,"monitor_binding",None)
    if expected is None:
        return
    from hmac import compare_digest
    from imperium.pilot.studio_reminder_monitor import ReminderMonitor
    try:
        if not re.fullmatch(r"[a-f0-9]{64}",expected):
            raise ValueError()
        fresh=ReminderMonitor(state/"pilot.sqlite3",args.owner_account)
        if not compare_digest(fresh.launch_binding(),expected):
            raise ValueError()
    except (ValueError,TypeError,OSError):
        raise studio.StudioError("reminder-monitor-admission-changed") from None


def run(args,stop,report):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",args.owner_account):
        raise studio.StudioError("invalid-owner-account")
    if sys.platform!="win32" or importlib.util.find_spec("websockets") is None:
        raise studio.StudioError("local-essentials-runtime-unavailable")
    start=time.monotonic()
    with ExitStack() as guards:
        guard=RuntimeLock(studio.STUDIO/"studio.lock")
        if not guard.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        guards.callback(guard.close)
        state=studio.read_owner_state(args.owner_config,args.owner_account)
        worker=RuntimeLock(state/"runtime/worker.lock")
        if not worker.claim():
            raise studio.StudioError("owner-dispatch-worker-is-active")
        guards.callback(worker.close)
        if state!=studio.read_owner_state(args.owner_config,args.owner_account):
            raise studio.StudioError("owner-state-changed")
        check_monitor_binding(args,state)
        run_dir=studio.STUDIO/"runs"/uuid4().hex
        run_dir.mkdir(parents=True,exist_ok=False)
        url=studio.private_file(args.url_file or run_dir/"session.url")
        stop_path=studio.private_file(args.stop_file or run_dir/"stop.request")
        if len({url,stop_path,args.report_file.resolve() if args.report_file else None})!=3:
            raise studio.StudioError("distinct-studio-output-paths-required")
        config=run_dir/"essentials.json"
        # Do not copy the actual owner's configuration or any provider field.
        config.write_text(json.dumps({"version":1,"state_directory":str(state)}),encoding="utf8")
        port,=studio.ports(1)
        if not studio.socket_closed(port):
            raise studio.StudioError("selected-loopback-port-unavailable")
        if stop.is_set():
            raise studio.StudioStopped
        env=studio.isolated_environment()
        python,env=studio.python_executable(env)
        command=[python,"-m","imperium.pilot.local_voice","--config",str(config),
                 "--account",args.owner_account,"--port",str(port),"--minutes",str(args.minutes),
                 "--no-model","--owner-local-review","--owner-offline","--local-essentials",
                 "--url-file",str(url),"--stop-file",str(stop_path)]
        lifetime=WindowsLifetime()
        child=None
        try:
            if getattr(args,"monitor_binding",None) is not None:
                if state!=studio.read_owner_state(args.owner_config,args.owner_account):
                    raise studio.StudioError("owner-state-changed")
                check_monitor_binding(args,state)
            child=studio.start_process(command,env)
            link=studio.wait_until(lambda:studio.private_url(url,port),[child],stop,20,
                                   "local-essentials-browser-not-ready")
            report.update(ready=True,launch_ms=round((time.monotonic()-start)*1000))
            print("VANCE Local Essentials: private text and local controls only. No conversation model, microphone, native speech engine, or provider connection started. Optional system-installed text playback remains available.",flush=True)
            if args.open_browser:
                import webbrowser
                try:
                    opened=webbrowser.open(link,new=1,autoraise=True)
                except (OSError,webbrowser.Error):
                    opened=False
                if not opened:
                    print("Open the private session URL from: "+str(url),flush=True)
            else:
                print("Private Essentials session URL file: "+str(url),flush=True)
            print("Stop request file: "+str(stop_path),flush=True)
            while not stop.wait(.2):
                if child.poll() is not None:
                    if child.returncode:
                        raise studio.StudioError("local-essentials-browser-exited")
                    break
                if stop_path.exists():
                    break
        finally:
            try:
                if child is not None and child.poll() is None:
                    stop_path.touch(exist_ok=True)
                studio.stop_process(child,cooperative=True,timeout=12)
            finally:
                reaped=child is None or child.poll() is not None
                cleanup=studio.confirm_port_cleanup({"browser-voice":port if child is not None else None})
                report.update(children_reaped=reaped,port_cleanup=cleanup,ports_closed=cleanup["closed"])
                if not (reaped and cleanup["closed"]):
                    raise studio.StudioError("owned-essentials-cleanup-unverified")
                lifetime.close()
                # A surviving URL may only be retired when it matches our exact
                # port/session. Never remove an unrelated replaced file.
                if child is not None:
                    try:
                        if studio.private_url(url,port):
                            url.unlink(missing_ok=True)
                    except studio.StudioError:
                        pass
                stop_path.unlink(missing_ok=True)
                report["url_retired"]=not url.exists()


def main(argv=None):
    args=parser().parse_args(argv)
    report={"mode":"owner-local-essentials","ready":False,"spend":0,
            "model_started":False,"recognition_started":False,"native_speech_started":False,
            "provider_workers_started":0,"external_execution":False}
    path=None
    try:
        if args.report_file:
            path=studio.private_file(args.report_file)
        with stop_event() as stop:
            run(args,stop,report)
        report["outcome"]="stopped"
        return 0
    except studio.StudioStopped:
        report["outcome"]="stopped"
        return 0
    except (studio.StudioError,OSError,ValueError,RuntimeError) as exc:
        code=str(exc) if isinstance(exc,studio.StudioError) else "local-essentials-runtime-failure"
        report["outcome"]=code
        print("Local Essentials stopped: "+code,file=sys.stderr,flush=True)
        return 2
    finally:
        if path:
            with path.open("x",encoding="utf8") as f:
                json.dump(report,f,indent=2)


if __name__=="__main__":
    raise SystemExit(main())
