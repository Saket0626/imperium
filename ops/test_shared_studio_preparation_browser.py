"""Actual owner-offline Studio preparation, handoff, voice and cancellation proof.

Isolated synthetic owner account only; never open or modify the real owner profile.
"""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time
from urllib.parse import urlsplit

from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.store import Store
from imperium.pilot.studio_warm_model import warm_host_active
import run_shared_voice_studio as studio
from test_voice_studio_clock_native import INSTRUMENT_ATTRIBUTION
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT=Path(__file__).resolve().parents[1]


def run(output,chrome,cancel=False,cancel_stage='model'):
    output.mkdir(parents=True,exist_ok=False)
    report={"complete":False,"spend":0,"physical_hearing":False,"actual_owner":False,"stages":[]}
    state=output/"synthetic-state"
    store=Store(state/"pilot.sqlite3")
    store.register("fixture-owner","+13125550101","+13125550102","AC"+"1"*32,"America/Chicago")
    store.set_provisioned("fixture-owner",verified=True)
    with store.db() as db:
        db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture-owner'")
    config=output/"fixture-owner.json"
    config.write_text(json.dumps({"version":1,"state_directory":str(state)}),encoding="utf8")
    startup=output/"startup.url"
    target=output/"session.url"
    stop_file=output/"stop.request"
    runtime=output/"runtime-report.json"
    log=output/"child.log"
    child=None
    startup_port=voice_port=None
    lifetime=WindowsLifetime()
    try:
        if warm_host_active(studio.STUDIO/"warm-model"):
            raise RuntimeError("existing-warm-host-not-used-for-fixture")
        env=studio.isolated_environment()
        if os.name=="nt" and os.environ.get("PROCESSOR_ARCHITECTURE"):
            env["PROCESSOR_ARCHITECTURE"]=os.environ["PROCESSOR_ARCHITECTURE"]
        env["PYTHONPATH"]=str(ROOT/"prototype")+";"+str(ROOT/"ops")
        python,env=studio.python_executable(env)
        args=[python,"-B",str(ROOT/"ops/run_shared_voice_studio.py"),
              "--owner-config",str(config),"--owner-account","fixture-owner","--owner-local-review",
              "--owner-offline","--minutes","3","--threads","6","--context-size","4096","--device","vulkan",
              "--prefer-warm-model","--startup-url-file",str(startup),"--url-file",str(target),
              "--stop-file",str(stop_file),"--report-file",str(runtime)]
        with log.open("wb") as capture:
            began=time.monotonic()
            child=subprocess.Popen(args,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=capture,
                                   stderr=capture,close_fds=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            def ready(path):
                if child.poll() is not None:
                    raise RuntimeError("studio-child-exited-before-ready")
                return path.is_file() and path.stat().st_size>0
            with browser(chrome,output,profile_prefix="vance-studio-preparation-chrome-") as (rpc,js,click,screenshot):
                rpc("Page.addScriptToEvaluateOnNewDocument",source=INSTRUMENT_ATTRIBUTION)
                until(lambda:ready(startup),seconds=30)
                first=urlsplit(startup.read_text(encoding="ascii"))
                startup_port=first.port
                assert first.hostname=="127.0.0.1" and first.fragment
                rpc("Page.navigate",url=first.geturl())
                until(lambda:js("['prepare','model','check','audio'].includes(document.body.dataset.phase)&&!document.getElementById('cancel').disabled"),seconds=20)
                visible=round(time.monotonic()-began,3)
                assert js("document.title==='VANCE — Prepare private Studio'&&document.body.dataset.mode==='offline'&&document.querySelector('.intro').textContent.includes('No connected service credentials')")
                report["preparation_visible_seconds"]=visible
                screenshot("01-offline-owner-preparation")
                for width in (390,320):
                    rpc("Emulation.setDeviceMetricsOverride",width=width,height=844,deviceScaleFactor=1,mobile=True)
                    assert js("document.documentElement.scrollWidth<=innerWidth&&document.getElementById('cancel').getBoundingClientRect().right<=innerWidth&&document.querySelector('header span:first-child').getBoundingClientRect().height<40")
                    screenshot(f"01-offline-owner-preparation-{width}")
                rpc("Emulation.clearDeviceMetricsOverride")
                report["stages"].append("actual-private-offline-preparation-and-mobile")
                if cancel:
                    phase_test = "document.body.dataset.phase==='audio'" if cancel_stage=='audio' else "['model','check'].includes(document.body.dataset.phase)"
                    until(lambda:js(phase_test+"&&!document.getElementById('cancel').disabled")
                          and "Starting pinned local Qwen" in log.read_text(encoding="utf8",errors="replace"),seconds=180 if cancel_stage=='audio' else 35)
                    report["cancelled_during"]=js("document.body.dataset.phase")
                    start=time.monotonic()
                    click("#cancel")
                    until(lambda:js("document.body.dataset.phase==='cancelled'&&document.getElementById('state').textContent.includes('No new work was sent')"),seconds=6)
                    report["cancellation_confirmation_ms"]=round(1000*(time.monotonic()-start),1)
                    screenshot("02-cancel-confirmed")
                    report["stages"].append("actual-audio-preparation-cancelled-before-handoff" if cancel_stage=="audio" else "actual-model-start-cancelled-before-handoff")
                else:
                    until(lambda:ready(target),seconds=225)
                    url=target.read_text(encoding="utf8")
                    parts=urlsplit(url)
                    voice_port=parts.port
                    assert voice_port!=startup_port and parts.hostname=="127.0.0.1" and parts.fragment
                    until(lambda:js(f"location.href.startsWith({json.dumps(url.split('#')[0])})"),seconds=15)
                    until(lambda:js("document.getElementById('studio-header-state')?.textContent==='Private local session'&&studioOwnerOffline===true"),seconds=20)
                    screenshot("02-authenticated-owner-offline")
                    report["stages"].append("automatic-real-offline-owner-handoff")
                    click("#setup-skip")
                    until(lambda:js("!!neuralKey&&neuralStreaming&&el('speak').checked&&recognitionAvailable&&!pending"),seconds=20)
                    rpc("Runtime.evaluate",expression="window.VancePcmSpeech.prepare()",userGesture=True,returnByValue=True)
                    until(lambda:js("window.VancePcmSpeech.ready()"),seconds=12)
                    js("el('text').value='What color do you get by mixing blue and yellow?';true")
                    click("#send")
                    until(lambda:js("qa.clockFrames.length===1"),seconds=90)
                    frame=js("qa.clockFrames.at(-1)")
                    assert "green" in frame["text"].lower() and frame["action"] is None and frame["timing"]["model_ms"]>0
                    until(lambda:js("qa.nodes.some(n=>n.signalAt!==null)&&qa.presentationAcks.some(a=>a.type==='played'&&a.complete===true)&&qa.media.every(m=>m.closed)"),seconds=40)
                    report["actual_model_ms"]=frame["timing"]["model_ms"]
                    report["stages"].append("actual-model-and-native-stock-playback")
                    screenshot("03-native-owner-offline-reply")
                    click("#leave")
                    until(lambda:js("document.getElementById('studio-header-state').textContent==='Session ended'"),seconds=12)
                    report["stages"].append("explicit-private-session-end")
            child.wait(timeout=40)
            assert child.returncode==0 and not startup.exists() and not target.exists()
            assert studio.socket_closed(startup_port)
            runtime_proof=json.loads(runtime.read_text(encoding="utf8"))
            assert runtime_proof["preparation_port_closed"] is True and runtime_proof["startup_url_retired"] is True
            assert runtime_proof["children_reaped"] and runtime_proof["ports_closed"] and runtime_proof["spend"]==0
            assert runtime_proof["mode"]=="owner-offline" and runtime_proof["provider_workers_started"]==0 and not runtime_proof["external_execution"]
            assert runtime_proof["ready"] is not cancel
            if voice_port is not None:
                assert studio.socket_closed(voice_port)
            with closing(sqlite3.connect((state/"pilot.sqlite3").resolve().as_uri()+"?mode=ro",uri=True)) as db:
                assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]==0
                assert db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0]==0
            report["launch_ms"]=runtime_proof.get("launch_ms")
            report["runtime_proof_sha256"]=sha256(runtime.read_bytes()).hexdigest()
            report["stages"].append("all-owned-children-and-ports-closed-no-work")
    finally:
        if child is not None and child.poll() is None:
            studio.stop_process(child,cooperative=False,timeout=8)
        lifetime.close()
        markers=[json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"]=len(markers)==1 and markers[0]["verified_closed"] and markers[0]["after"]["active"]==0 and markers[0]["root_wait"]==0
        report["child_reaped"]=child is not None and child.poll() is not None
        report["startup_port_closed"]=startup_port is not None and studio.socket_closed(startup_port)
        report["url_retired"]=not startup.exists() and not target.exists()
        report["complete"]=len(report["stages"])==(3 if cancel else 5) and all(report.get(k) for k in ("chrome_closed","child_reaped","startup_port_closed","url_retired"))
        report["log_sha256"]=sha256(log.read_bytes()).hexdigest() if log.is_file() else None
        (output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    assert report["complete"]
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--chrome",type=Path,default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    parser.add_argument("--cancel",action="store_true")
    parser.add_argument("--cancel-stage",choices=("model","audio"),default="model")
    args=parser.parse_args()
    run(studio.private_file(args.output),args.chrome,args.cancel,args.cancel_stage)
