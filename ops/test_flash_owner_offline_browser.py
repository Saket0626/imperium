"""Real experimental owner-Offline alternate voice launcher, synthetic owner only."""
from argparse import ArgumentParser
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.store import Store
import run_shared_voice_studio as studio
from test_voice_studio_clock_native import INSTRUMENT_ATTRIBUTION
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT=Path(__file__).resolve().parents[1]
PINNED=("ops/run_flash_voice_trial.py","ops/flash_lab_speech.py","ops/test_flash_owner_offline_browser.py",
        "prototype/imperium/pilot/local_voice.py","prototype/imperium/pilot/offline_owner.py",
        "prototype/imperium/pilot/studio_owner.py","prototype/imperium/pilot/engine.py",
        "prototype/imperium/pilot/store.py","prototype/imperium/pilot/voice_lab/voice.js",
        "prototype/imperium/pilot/voice_lab/studio.js","prototype/imperium/pilot/voice_lab/index.html")


def pins():
    return {name:sha256((ROOT/name).read_bytes()).hexdigest() for name in PINNED}


def run(output,chrome,prefer_warm=False):
    output.mkdir(parents=True,exist_ok=False)
    state=output/"synthetic-state"
    store=Store(state/"pilot.sqlite3")
    store.register("fixture-owner","+13125550101","+13125550102","AC"+"1"*32,"America/Chicago")
    store.set_provisioned("fixture-owner",verified=True)
    with store.db() as db:
        db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture-owner'")
    config=output/"owner.json"
    config.write_text(json.dumps({"version":1,"state_directory":str(state)}),encoding="utf8")
    url,startup,log=(output/name for name in ("session.url","startup.url","child.log"))
    prior=set(studio.PRIVATE.glob("flash-voice-trial-*"))
    report={"complete":False,"spend":0,"actual_owner":False,"physical_mic":False,
            "physical_hearing":False,"provider_calls":0,"stages":[],"source_sha256":pins(),"warm_lease_expected":bool(prefer_warm)}
    child=None
    port=preparation_port=None
    life=WindowsLifetime()
    try:
        env=studio.isolated_environment()
        if os.name=="nt" and os.environ.get("PROCESSOR_ARCHITECTURE"):
            env["PROCESSOR_ARCHITECTURE"]=os.environ["PROCESSOR_ARCHITECTURE"]
        env["PYTHONPATH"]=str(ROOT/"prototype")+";"+str(ROOT/"ops")
        python,env=studio.python_executable(env)
        command=[python,"-B",str(ROOT/"ops/run_flash_voice_trial.py"),
                 "--owner-config",str(config),"--owner-account","fixture-owner","--minutes","4",
                 "--quick-seed","--preview-audio","--no-browser","--url-file",str(url),"--startup-url-file",str(startup)]
        if prefer_warm:
            command.append("--prefer-warm-model")
        with log.open("wb") as capture:
            began=time.monotonic()
            child=subprocess.Popen(command,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=capture,
                                   stderr=capture,close_fds=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            def ready(path):
                if child.poll() is not None:
                    raise RuntimeError("alternate-owner-launcher-exited-before-ready")
                return path.is_file() and path.stat().st_size>0
            with browser(chrome,output,profile_prefix="vance-alternate-owner-chrome-") as (rpc,js,click,screenshot):
                rpc("Page.addScriptToEvaluateOnNewDocument",source=INSTRUMENT_ATTRIBUTION)
                until(lambda:ready(startup),seconds=30)
                p=urlsplit(startup.read_text(encoding="ascii"))
                preparation_port=p.port
                assert p.hostname=="127.0.0.1" and p.fragment
                rpc("Page.navigate",url=p.geturl())
                until(lambda:js("document.body.dataset.mode==='offline'&&['prepare','model','check','audio'].includes(document.body.dataset.phase)"),seconds=20)
                report["preparation_visible_seconds"]=round(time.monotonic()-began,3)
                screenshot("01-alternate-owner-private-preparation")
                until(lambda:ready(url),seconds=180)
                target=urlsplit(url.read_text(encoding="ascii"))
                port=target.port
                assert port!=preparation_port and target.hostname=="127.0.0.1" and target.fragment
                until(lambda:js("document.title==='VANCE — Experimental Offline voice'&&document.getElementById('studio-header-state')?.textContent==='Private local session'"),seconds=30)
                report["authenticated_seconds"]=round(time.monotonic()-began,3)
                assert js("document.querySelector('.lead').textContent.includes('authorized local context stays available')&&studioOwnerOffline===true&&studioLocalReview===true")
                report["stages"].append("exact-owner-offline-native-startup-and-private-handoff")
                screenshot("02-alternate-owner-welcome")
                if js("!document.getElementById('studio-onboarding').hidden"):
                    click("#setup-skip")
                until(lambda:js("!!neuralKey&&neuralStreaming&&recognitionAvailable&&studioLocalReview&&studioOwnerOffline&&!pending&&document.body.dataset.stage==='room'"),seconds=25)
                assert js("document.querySelector('.room-intro').textContent.includes('Regular Offline Studio retains its stock voice')")
                screenshot("03-alternate-owner-room-desktop")
                for width in (390,320):
                    rpc("Emulation.setDeviceMetricsOverride",width=width,height=844,deviceScaleFactor=1,mobile=True)
                    assert js("document.documentElement.scrollWidth<=innerWidth&&document.querySelector('.room-intro').getBoundingClientRect().right<=innerWidth")
                    screenshot(f"03-alternate-owner-room-{width}")
                rpc("Emulation.clearDeviceMetricsOverride")
                rpc("Runtime.evaluate",expression="window.VancePcmSpeech.prepare()",userGesture=True,returnByValue=True)
                until(lambda:js("window.VancePcmSpeech.ready()"),seconds=12)
                model_ms=[]
                questions=[
                    ("Imagine a little lighthouse with a red door. What color is the door? Answer in one word.","red"),
                    ("Actually, make the door blue. What color is it now? Answer in one word.","blue"),
                ]
                for i,(request,expected) in enumerate(questions,1):
                    js("document.getElementById('text').value="+json.dumps(request))
                    click("#send")
                    until(lambda:js(f"qa.clockFrames.length==={i}"),seconds=90)
                    frame=js("qa.clockFrames.at(-1)")
                    assert frame["action"] is None and frame["timing"]["model_ms"]>0
                    words=frame["text"].strip().casefold().strip(".! ")
                    assert expected in words.split() and (i==1 or words not in ("red","the door is red"))
                    model_ms.append(frame["timing"]["model_ms"])
                    generation=frame["generation"]
                    until(lambda:js(f"qa.presentationAcks.some(a=>a.type==='played'&&a.generation==={generation}&&a.complete===true)&&!pending&&!replyIsPlaying()"),seconds=40)
                assert js("qa.nodes.filter(n=>n.signalAt!==null).length>=2&&qa.media.every(m=>m.closed)")
                report["actual_model_ms"]=model_ms
                report["stages"].append("two-real-model-turns-correction-and-native-digital-playback")
                screenshot("04-alternate-owner-conversation")
                js("document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))")
                click('[data-workspace-destination="activity"]')
                until(lambda:js("!document.getElementById('studio-reminders-panel').hidden&&!document.getElementById('studio-reminder-new').disabled"),seconds=20)
                click("#studio-reminder-new")
                until(lambda:js("!document.getElementById('studio-reminder-entry-panel').hidden&&!!document.querySelector('#studio-reminder-entry-panel input[type=date]')"),seconds=10)
                z=ZoneInfo("America/Chicago")
                local=(datetime.now(timezone.utc).astimezone(z)+timedelta(days=1)).replace(hour=14,minute=0,second=0,microsecond=0)
                inputs={"input[type=date]":local.date().isoformat(),"input[type=time]":"14:00","textarea":"Read the synthetic alternate-voice note"}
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
                report["stages"].append("exact-shared-owner-local-reminder-verified")
                screenshot("05-alternate-owner-local-reminder")
                click("#leave")
                until(lambda:js("document.getElementById('studio-header-state').textContent==='Session ended'"),seconds=15)
                report["stages"].append("explicit-private-session-end")
            child.wait(timeout=40)
            assert child.returncode==0
            if prefer_warm:
                transcript=log.read_text(encoding="utf8",errors="replace")
                assert "Warm lease authenticated transport and idle slot verified" in transcript
                assert "Verified warm lease retired and native slot reset; warm host not stopped." in transcript
                report["warm_lease_reset_verified"]=True
            # The existing synthetic owner database survives the disposable
            # model/renderer state, with actual conversation and local receipt.
            reopened=Store(state/"pilot.sqlite3")
            with reopened.read_db() as db:
                messages=[r[0] for r in db.execute("SELECT content FROM messages WHERE account_id='fixture-owner' AND role='user' ORDER BY rowid")]
                assert all(q[0] in messages for q in questions)
                assert db.execute("SELECT COUNT(*) FROM studio_reminders WHERE state='scheduled'").fetchone()[0]==1
                assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='sms'").fetchone()[0]==0
            assert not url.exists() and not startup.exists() and studio.socket_closed(port) and studio.socket_closed(preparation_port)
            assert set(studio.PRIVATE.glob("flash-voice-trial-*"))==prior
            report["stages"].append("persistent-owner-context-and-all-owned-native-resources-closed")
    finally:
        if child is not None and child.poll() is None:
            studio.stop_process(child,cooperative=False,timeout=12)
        life.close()
        markers=[json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"]=len(markers)==1 and markers[0]["verified_closed"] and markers[0]["after"]["active"]==0 and markers[0]["root_wait"]==0
        report["child_reaped"]=child is not None and child.poll() is not None
        report["port_closed"]=port is not None and studio.socket_closed(port)
        report["preparation_port_closed"]=preparation_port is not None and studio.socket_closed(preparation_port)
        report["urls_retired"]=not url.exists() and not startup.exists()
        report["temp_state_retired"]=set(studio.PRIVATE.glob("flash-voice-trial-*"))==prior
        report["source_unchanged"]=pins()==report["source_sha256"]
        report["complete"]=len(report["stages"])==5 and all(report[k] for k in ("chrome_closed","child_reaped","port_closed","preparation_port_closed","urls_retired","temp_state_retired","source_unchanged"))
        report["log_sha256"]=sha256(log.read_bytes()).hexdigest() if log.exists() else None
        (output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    assert report["complete"]
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--chrome",type=Path,default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args=parser.parse_args()
    run(studio.private_file(args.output),args.chrome)
