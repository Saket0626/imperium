"""Actual browser preparation cancellation of the local trial launcher."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit

from imperium.pilot.model_runtime import WindowsLifetime
import run_shared_voice_studio as studio
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT=Path(__file__).resolve().parents[1]


def run(output,chrome):
    output.mkdir(parents=True,exist_ok=False)
    report={"complete":False,"spend":0,"provider_calls":0,"stages":[]}
    startup=output/"startup.url"
    target=output/"session.url"
    log=output/"child.log"
    prior=set(studio.PRIVATE.glob("flash-voice-trial-*"))
    child=None
    port=None
    lifetime=WindowsLifetime()
    try:
        env=studio.isolated_environment()
        if os.name=="nt" and os.environ.get("PROCESSOR_ARCHITECTURE"):
            env["PROCESSOR_ARCHITECTURE"]=os.environ["PROCESSOR_ARCHITECTURE"]
        env["PYTHONPATH"]=str(ROOT/"prototype")+";"+str(ROOT/"ops")
        python,env=studio.python_executable(env)
        with log.open("wb") as capture:
            child=subprocess.Popen([python,"-B",str(ROOT/"ops/run_flash_voice_trial.py"),
                                    "--minutes","3","--no-browser","--quick-seed","--preview-audio",
                                    "--url-file",str(target),"--startup-url-file",str(startup)],
                                   cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=capture,
                                   stderr=capture,close_fds=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            def ready():
                if child.poll() is not None:
                    raise RuntimeError("startup-cancel-child-exited")
                return startup.is_file() and startup.stat().st_size>0
            with browser(chrome,output,profile_prefix="vance-flash-startup-cancel-") as (rpc,js,click,screenshot):
                until(ready,seconds=20)
                url=urlsplit(startup.read_text(encoding="ascii"))
                port=url.port
                rpc("Page.navigate",url=url.geturl())
                until(lambda:js("['model','check'].includes(document.body.dataset.phase)&&!document.getElementById('cancel').disabled"),seconds=45)
                report["cancelled_during"]=js("document.body.dataset.phase")
                screenshot("01-before-startup-cancel")
                report["stages"].append("actual-model-preparation")
                began=time.monotonic()
                click("#cancel")
                until(lambda:js("document.body.dataset.phase==='cancelled'&&document.getElementById('state').textContent.includes('Preparation cancelled')&&document.getElementById('cancel').disabled"),seconds=5)
                report["browser_confirmation_ms"]=round(1000*(time.monotonic()-began),1)
                screenshot("02-cancel-confirmed")
                report["stages"].append("authenticated-cancel-before-handoff")
            child.wait(timeout=25)
            assert child.returncode==0 and not target.exists() and not startup.exists() and studio.socket_closed(port)
            assert set(studio.PRIVATE.glob("flash-voice-trial-*"))==prior
            assert "local cleanup completed" in log.read_text(encoding="utf8")
            report["stages"].append("no-session-or-disposable-state-retained")
    finally:
        if child is not None and child.poll() is None:
            studio.stop_process(child,cooperative=False,timeout=5)
        lifetime.close()
        markers=[json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"]=len(markers)==1 and markers[0]["verified_closed"] and markers[0]["after"]["active"]==0 and markers[0]["root_wait"]==0
        report["startup_port_closed"]=port is not None and studio.socket_closed(port)
        report["child_reaped"]=child is not None and child.poll() is not None
        report["log_sha256"]=sha256(log.read_bytes()).hexdigest() if log.is_file() else None
        report["complete"]=len(report["stages"])==3 and all(report.get(k) for k in ("chrome_closed","startup_port_closed","child_reaped"))
        (output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    assert report["complete"]
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--chrome",type=Path,default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args=parser.parse_args()
    run(studio.private_file(args.output),args.chrome)
