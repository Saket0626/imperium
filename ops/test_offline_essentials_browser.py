"""Real local no-model launcher + authenticated Chrome, isolated synthetic owner."""
from argparse import ArgumentParser
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.store import Store
import run_shared_voice_studio as studio
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT=Path(__file__).resolve().parents[1]

PINNED=("ops/run_offline_essentials.py","ops/test_offline_essentials_browser.py",
        "ops/install-vance-studio-shortcuts.ps1","prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/offline_owner.py","prototype/imperium/pilot/voice_lab/studio.js",
        "prototype/imperium/pilot/voice_lab/index.html","prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/store.py","prototype/imperium/pilot/local_review.py",
        "prototype/imperium/pilot/engine.py")


def pins():
    return {name:sha256((ROOT/name).read_bytes()).hexdigest() for name in PINNED}


def run(output,chrome):
    output.mkdir(parents=True,exist_ok=False)
    state=output/"synthetic-state"
    store=Store(state/"pilot.sqlite3")
    store.register("fixture-owner","+13125550101","+13125550102","AC"+"1"*32,"America/Chicago")
    store.set_provisioned("fixture-owner",verified=True)
    with store.db() as db:
        db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture-owner'")
    config=output/"owner.json"
    config.write_text(json.dumps({"version":1,"state_directory":str(state)}),encoding="utf8")
    url,stop,runtime,log=(output/name for name in ("session.url","stop.request","runtime.json","child.log"))
    report={"complete":False,"spend":0,"actual_owner":False,"physical_hearing":False,"stages":[],"source_sha256":pins()}
    child=None
    port=None
    life=WindowsLifetime()
    try:
        env=studio.isolated_environment()
        python,env=studio.python_executable(env)
        command=[python,"-B",str(ROOT/"ops/run_offline_essentials.py"),"--config",str(config),
                 "--account","fixture-owner","--minutes","3","--url-file",str(url),"--stop-file",str(stop),"--report-file",str(runtime)]
        with log.open("wb") as capture:
            began=time.monotonic()
            child=subprocess.Popen(command,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=capture,
                                   stderr=capture,close_fds=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            def ready():
                if child.poll() is not None:
                    raise RuntimeError("essentials-launcher-exited-before-ready")
                return url.is_file() and url.stat().st_size>0
            with browser(chrome,output,profile_prefix="vance-essentials-chrome-") as (rpc,js,click,screenshot):
                until(ready,seconds=30)
                link=urlsplit(url.read_text(encoding="ascii"))
                assert link.hostname=="127.0.0.1" and link.fragment
                port=link.port
                rpc("Page.navigate",url=link.geturl())
                until(lambda:js("!!document.getElementById('studio-essentials-note')&&studioOwnerOffline===true"),seconds=20)
                report["authenticated_mode_seconds"]=round(time.monotonic()-began,3)
                if js("!document.getElementById('studio-onboarding').hidden"):
                    click("#setup-skip")
                until(lambda:js("document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"),seconds=20)
                report["room_usable_seconds"]=round(time.monotonic()-began,3)
                assert js("!recognitionAvailable&&!neuralKey&&document.getElementById('studio-essentials-note').textContent.includes('No conversational model or microphone')&&document.querySelector('.room-top h1').textContent==='Local essentials.'&&!document.getElementById('studio-starter-list').textContent.includes('Think it through')")
                js("document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))")
                screenshot("01-local-essentials-desktop")
                report["stages"].append("actual-no-model-no-mic-owner-offline-ready")
                for width in (390,320):
                    rpc("Emulation.setDeviceMetricsOverride",width=width,height=844,deviceScaleFactor=1,mobile=True)
                    assert js("document.documentElement.scrollWidth<=innerWidth&&document.getElementById('studio-essentials-note').getBoundingClientRect().right<=innerWidth&&document.getElementById('studio-essentials-note').getBoundingClientRect().bottom<=document.querySelector('.conversation-stage').getBoundingClientRect().top")
                    screenshot(f"01-local-essentials-{width}")
                rpc("Emulation.clearDeviceMetricsOverride")
                js("document.getElementById('text').value='Tell me an original story about a blue piano.'")
                click("#send")
                until(lambda:js("document.getElementById('thread').textContent.includes('Open conversation needs the local model')&&!pending"),seconds=15)
                report["stages"].append("ordinary-conversation-honestly-unavailable")
                # Actual existing local reminder form: explicit future date/time,
                # separate exact approval and real local durable schedule only.
                click('[data-workspace-destination="activity"]')
                until(lambda:js("!document.getElementById('studio-reminders-panel').hidden&&!document.getElementById('studio-reminder-new').disabled"),seconds=20)
                click("#studio-reminder-new")
                until(lambda:js("!document.getElementById('studio-reminder-entry-panel').hidden&&!!document.querySelector('#studio-reminder-entry-panel input[type=date]')"),seconds=10)
                z=ZoneInfo("America/Chicago")
                local=(datetime.now(timezone.utc).astimezone(z)+timedelta(days=1)).replace(hour=14,minute=0,second=0,microsecond=0)
                inputs={"input[type=date]":local.date().isoformat(),"input[type=time]":"14:00","textarea":"Read the synthetic essentials note"}
                js("(()=>{const panel=document.getElementById('studio-reminder-entry-panel'),items="+json.dumps(inputs)+";for(const [selector,value] of Object.entries(items)){const c=panel.querySelector(selector);c.value=value;c.dispatchEvent(new Event('input',{bubbles:true}));}})()")
                click("#studio-reminder-entry-panel .controls button.primary")
                until(lambda:js("Array.from(document.querySelectorAll('#studio-reminder-entry-panel button')).some(x=>x.textContent==='Request exact review'&&!x.disabled)"),seconds=15)
                js("Array.from(document.querySelectorAll('#studio-reminder-entry-panel button')).find(b=>b.textContent==='Request exact review').click()")
                until(lambda:js("!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"),seconds=20)
                with store.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM studio_reminders").fetchone()[0]==0
                click(".action-controls button.primary")
                until(lambda:js("document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"),seconds=20)
                with store.read_db() as db:
                    row=db.execute("SELECT * FROM studio_reminders").fetchone()
                    assert row is not None and row["state"]=="scheduled" and row["due_at"]==local.timestamp()
                    action=row["action_id"]
                    assert db.execute("SELECT COUNT(*) FROM studio_reminders").fetchone()[0]==1
                    assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0]==0
                task=store.task(action)
                assert task["state"]=="verified" and task["result"]["notification"]=="local-visual-only"
                assert js("document.querySelector('.action-result p')?.textContent.includes('No text or call is scheduled.')")
                screenshot("02-local-only-reminder-verified")
                report["stages"].append("exact-local-reminder-reviewed-verified-no-model")
                click("#leave")
                until(lambda:js("document.getElementById('studio-header-state').textContent==='Session ended'"),seconds=15)
                report["stages"].append("explicit-private-session-end")
            child.wait(timeout=35)
            assert child.returncode==0 and not url.exists() and not stop.exists()
            r=json.loads(runtime.read_text(encoding="utf8"))
            assert r["mode"]=="owner-local-essentials" and r["ready"] and r["children_reaped"] and r["ports_closed"] and r["url_retired"]
            assert all(r[k] is False for k in ("model_started","recognition_started","native_speech_started","external_execution")) and r["provider_workers_started"]==0 and r["spend"]==0
            assert studio.socket_closed(port)
            report["launcher_ready_seconds"]=r["launch_ms"]/1000
            report["stages"].append("all-owned-resources-closed")
    finally:
        if child is not None and child.poll() is None:
            stop.touch(exist_ok=True)
            studio.stop_process(child,cooperative=True,timeout=15)
        life.close()
        markers=[json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"]=len(markers)==1 and markers[0]["verified_closed"] and markers[0]["after"]["active"]==0 and markers[0]["root_wait"]==0
        report["child_reaped"]=child is not None and child.poll() is not None
        report["port_closed"]=port is not None and studio.socket_closed(port)
        report["url_retired"]=not url.exists()
        report["source_unchanged"]=pins()==report["source_sha256"]
        report["complete"]=len(report["stages"])==5 and all(report[k] for k in ("chrome_closed","child_reaped","port_closed","url_retired","source_unchanged"))
        report["runtime_report_sha256"]=sha256(runtime.read_bytes()).hexdigest() if runtime.is_file() else None
        (output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    assert report["complete"]
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--chrome",type=Path,default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args=parser.parse_args()
    run(studio.private_file(args.output),args.chrome)
