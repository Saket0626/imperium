"""Actual authenticated human-channel recovery across abrupt owner restart and crew contact loss."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from imperium.pilot.crew_mute import publish_request, read_request, request_path
from imperium.pilot.store import Store
from test_voice_studio_habitat_reboot import ROOT, CREW_ACCOUNT, runtime
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


OBSERVE = r"""(()=>{
const Native=window.WebSocket;window.qaHuman={in:[],out:[],hold:false,held:[],dropHeartbeat:false};
window.WebSocket=class extends Native{
  constructor(...a){super(...a);this.addEventListener('message',ev=>{if(typeof ev.data!=='string')return;const v=JSON.parse(ev.data);qaHuman.in.push({type:v.type,request:v.request??null,control:v.control??null,scope:v.company?.scope??null});});}
  set onmessage(fn){const self=this;super.onmessage=function(ev){const v=typeof ev.data==='string'?JSON.parse(ev.data):{};if(qaHuman.dropHeartbeat&&v.type==='crew-keepalive')return;if(qaHuman.hold&&(v.type==='priority-stop'||(v.type==='context-changed'&&v.control))){qaHuman.held.push(()=>fn.call(self,ev));return;}fn.call(self,ev);};}
  send(data){if(typeof data==='string'){const v=JSON.parse(data);qaHuman.out.push({type:v.type,request:v.request??null,scope:v.scope??null,generation:v.generation??null});}return super.send(data);}
};})()"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    sources = [ROOT / "prototype/imperium/pilot" / path for path in ("local_voice.py", "studio_human_recovery.py", "presence.py", "crew_mute.py", "studio_owner_role.py", "voice_lab/voice.js", "voice_lab/index.html", "voice_lab/human-recovery-panel.js", "voice_lab/human-recovery.css")]
    pins = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sources}
    exits = []
    report = {"complete": False, "spend": 0, "stages": [], "process_exits": exits, "source_sha256": pins}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-habitat-boot-") as folder:
        directory = Path(folder)
        owner = Store(directory / "pilot.sqlite3", clock=time.time)
        owner.register("owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth")
        owner.set_provisioned("owner", verified=True)
        with owner.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        crew_dir = directory / "vance-habitat-boot-crew"
        crew_dir.mkdir()
        crew = Store(crew_dir / "pilot.sqlite3", clock=time.time)
        crew.register_local(CREW_ACCOUNT, "America/Chicago")

        def state(store, account):
            with store.read_db() as db:
                row = db.execute("SELECT context,enabled,muted,generation FROM company_state WHERE account_id=?", (account,)).fetchone()
                return tuple(row) if row else None

        def resumes(store, account):
            with store.read_db() as db:
                return db.execute("SELECT COUNT(*) FROM messages WHERE account_id=? AND role='user' AND content='Resume company'", (account,)).fetchone()[0]

        def signal_saved(value):
            with crew.read_db() as db:
                row = db.execute("SELECT request_id FROM crew_priority_signals WHERE account_id=?", (CREW_ACCOUNT,)).fetchone()
                return row is not None and row[0] == value

        def no_external():
            for store, path in ((owner, directory), (crew, crew_dir)):
                assert not (path / "forbidden-attempt.log").exists()
                with store.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                    assert db.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == 0
                    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

        with browser(chrome, output, profile_prefix="vance-human-recovery-chrome-") as (rpc, js, click, screenshot):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

            def connect(url):
                rpc("Page.navigate", url="about:blank")
                until(lambda: js("location.href==='about:blank'"))
                rpc("Page.navigate", url=url)
                until(lambda: js("['Private local session','Session muted'].includes(document.getElementById('studio-header-state')?.textContent)&&typeof el==='function'&&qaHuman.in.some(x=>x.type==='ready')"), seconds=20)
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
                until(lambda: js("!el('studio-room').hidden"))

            def turn(text, expected):
                until(lambda: js("!el('send').disabled"))
                js(f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))")
                click("#send")
                until(lambda: js(f"el('thread').textContent.includes({json.dumps(expected)})&&!pending"), seconds=12)

            def paused():
                return js("!el('human-recovery').hidden&&!el('human-recovery-resume').disabled&&!el('human-recovery-resume').hidden&&companyMuted&&!el('speak').checked&&el('mic').disabled")

            def ended():
                return js("el('studio-header-state').textContent==='Session ended'&&!el('human-recovery').hidden&&el('human-recovery-resume').disabled&&el('human-recovery-resume').hidden")

            def hidden():
                return js("el('human-recovery').hidden&&el('human-recovery-resume').disabled")

            def frames():
                return js("qaHuman.out.filter(x=>x.type==='studio-human-resume').length")

            with runtime(directory, "owner", 0, "owner-before-loss", exits) as (url, stop):
                connect(url)
                turn("Company on habitat", "Company is on in habitat")
                assert hidden()
                click("#priority")
                until(paused, seconds=15)
                before = state(owner, "owner")
                assert before[:3] == ("habitat", 1, 1)
                saved = js("({scope:companyScope,generation})")
                js("el('text').value='Untouched private unsent fixture';el('text').dispatchEvent(new Event('input',{bubbles:true}))")
                assert js("el('human-recovery-resume').disabled&&el('text').value==='Untouched private unsent fixture'") and frames() == 0
                js("el('text').value='';el('text').dispatchEvent(new Event('input',{bubbles:true}))")
                until(paused)
                screenshot("owner-human-priority")
                rpc("Emulation.setDeviceMetricsOverride",width=320,height=568,deviceScaleFactor=1,mobile=False)
                js("el('human-recovery-resume').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth&&el('human-recovery-resume').getBoundingClientRect().height>=44")
                screenshot("owner-human-priority-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                stop()
                until(ended)
                assert state(owner,"owner") == before and resumes(owner,"owner")==0
                screenshot("owner-loss-fresh-session-required")
                no_external()
                mark("owner-explicit-saved-mute-unsent-draft-mobile-abrupt-exit")

            with runtime(directory, "owner", 0, "owner-immediate-reopen", exits) as (url, stop):
                connect(url)
                try:
                    until(paused, seconds=10)
                except TimeoutError:
                    mark("reopen-diagnostic", readystate=js("({state:humanRecoveryState(),resolved:humanRecoveryScope,mode:humanRecoveryMode,hidden:el('human-recovery').hidden,disabled:el('human-recovery-resume').disabled,companyMuted,sendDisabled:el('send').disabled,studioOwnerWorkspace,studioOwnerOffline,room:el('studio-room').hidden,crew:!!crewContact,reply:!!reply,pending,wire:!!wireCapture,mic:el('mic').disabled,speak:el('speak').checked,body:document.body.dataset.stage})"))
                    raise
                assert state(owner,"owner") == before and frames()==0
                old = {"type":"studio-human-resume","request":"a"*24,**saved}
                js(f"ws.send(JSON.stringify({json.dumps(old)}))")
                until(lambda: js("qaHuman.in.some(x=>x.type==='error'&&x.request==='aaaaaaaaaaaaaaaaaaaaaaaa')"))
                assert state(owner,"owner") == before and resumes(owner,"owner")==0
                until(paused)
                click("#human-recovery-resume")
                until(lambda: state(owner,"owner")[2]==0 and hidden(), seconds=15)
                assert resumes(owner,"owner")==1 and frames()==2
                assert js("!el('speak').checked&&!stream&&!micStarting")
                click("#leave")
                until(ended)
                stop(False)
                no_external()
                mark("immediate-owner-restart-stale-frame-denied-exact-manual-text-resume")

            with runtime(crew_dir, "crew", 0, "crew-current-contact", exits) as (url, stop):
                connect(url)
                turn("Company on drycrew", "Context: drycrew.")
                publish_request(request_path(crew.path))
                initial = read_request(request_path(crew.path))
                until(lambda: signal_saved(initial) and paused(), seconds=15)
                assert frames()==0
                # Hold just the new operator notice in the synthetic browser. The
                # actual host sees the newer saved operator mute first.
                js("qaHuman.hold=true")
                publish_request(request_path(crew.path))
                latest = read_request(request_path(crew.path))
                assert latest!=initial
                until(lambda: signal_saved(latest) and js("qaHuman.held.length>=2"), seconds=15)
                assert paused()
                click("#human-recovery-resume")
                assert frames()==1
                assert resumes(crew,CREW_ACCOUNT)==0 and state(crew,CREW_ACCOUNT)[2]==1
                js("qaHuman.hold=false;qaHuman.held.splice(0).forEach(f=>f())")
                until(paused, seconds=15)
                # New acknowledged operator mute requires its own explicit click.
                click("#human-recovery-resume")
                until(lambda: state(crew,CREW_ACCOUNT)[2]==0 and hidden(), seconds=15)
                assert resumes(crew,CREW_ACCOUNT)==1 and frames()==2
                assert js("!el('speak').checked&&!stream&&!micStarting")
                publish_request(request_path(crew.path))
                final_signal=read_request(request_path(crew.path))
                until(lambda: signal_saved(final_signal) and paused(), seconds=15)
                js("qaHuman.dropHeartbeat=true")
                until(ended, seconds=10)
                assert js("el('human-recovery-title').textContent==='Local contact lost'&&!stream&&!el('speak').checked")
                assert state(crew,CREW_ACCOUNT)[2]==1 and resumes(crew,CREW_ACCOUNT)==1
                screenshot("drycrew-contact-loss")
                stop(False)
                no_external()
                mark("drycrew-new-operator-mute-stale-click-barred-fresh-ack-manual-resume-contact-loss")

            with runtime(crew_dir, "crew", 0, "crew-fresh-contact", exits) as (url, stop):
                connect(url)
                until(paused, seconds=15)
                assert state(crew,CREW_ACCOUNT)[2]==1 and frames()==0
                screenshot("drycrew-confirmed-mute-reopen")
                click("#human-recovery-resume")
                until(lambda: state(crew,CREW_ACCOUNT)[2]==0 and hidden(), seconds=15)
                assert resumes(crew,CREW_ACCOUNT)==2 and frames()==1
                click("#leave")
                until(ended)
                stop(False)
                no_external()
                mark("fresh-crew-contact-explicit-resume-no-owner-scope-bleed")

        marker = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        assert len(marker)==1 and marker[0]["verified_closed"] and marker[0]["body_state"]=="completed"
        assert pins == {str(p.relative_to(ROOT)):sha256(p.read_bytes()).hexdigest() for p in sources}
        mark("closed",complete=True,browser_closed=True,source_pin_unchanged=True,provider_calls=0,model_calls=0,external_tasks=0)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(run(args.chrome,args.output),indent=2))
