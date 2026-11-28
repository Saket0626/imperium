"""Actual Chromium pending-reply controls with delayed disposable model fixture."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


class HeldModel:
    def __init__(self):
        self.started = [threading.Event() for _ in range(4)]
        self.release = [threading.Event() for _ in range(4)]
        self.calls = 0

    def respond(self, **_context):
        index = self.calls
        self.calls += 1
        if index >= len(self.started):
            raise AssertionError("unexpected additional model request")
        self.started[index].set()
        if not self.release[index].wait(30):
            raise AssertionError("fixture did not release model")
        return {"reply": f"Fixture response {index + 1}.", "action": None}, {"total_tokens": 8}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual authenticated Chromium and deliberately held local model fixture; no native inference/provider",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-pending-reply-fixture-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3", clock=time.time)
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        model = HeldModel()
        pilot = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", daily_model_calls=20, allow_local_only=True
        )
        assert pilot.connector is None and pilot.sms_adapter is None
        try:
            with browser(chrome, output, profile_prefix="vance-pending-reply-chrome-") as (
                rpc,
                js,
                click,
                screenshot,
            ):
                with room(pilot) as lab:
                    try:
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            ),
                            seconds=25,
                        )
                        if js("!document.getElementById('studio-onboarding').hidden"):
                            click("#setup-skip")
                        js("""document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));
                        window.fixtureFrames=[];window.fixtureSent=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(['turn','progress','reply','error'].includes(v.type))fixtureFrames.push(v);}catch{}});const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);fixtureSent.push(v);}catch{}return original.call(this,data);};""")
                        until(
                            lambda: js(
                                "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                            ),
                            seconds=20,
                        )
                        assert js("document.getElementById('studio-pending-reply').hidden")

                        def set_composer(value):
                            js(
                                f"document.getElementById('text').value={json.dumps(value)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                            )

                        def turn(value, index):
                            set_composer(value)
                            click("#send")
                            assert model.started[index].wait(10)
                            until(
                                lambda: js("!document.getElementById('studio-pending-reply').hidden"),
                                seconds=10,
                            )
                            assert js(
                                "!document.querySelector('#thread .entry:not(.owner)')&&!document.getElementById('studio-pending-reply').closest('#thread')"
                            )

                        def stopped(index):
                            assert js(
                                "document.getElementById('studio-pending-reply').hidden&&!document.querySelector('#thread .entry:not(.owner)')"
                            )
                            assert js(
                                "document.getElementById('status').textContent.includes('Pending work has not been cancelled')"
                            )
                            assert js("fixtureSent.some(v=>v.type==='cancel-reply')")
                            model.release[index].set()
                            until(lambda: js("!document.getElementById('send').disabled"), seconds=10)

                        original = "Think through a picnic plan in two sentences."
                        turn(original, 0)
                        until(
                            lambda: js(
                                "document.getElementById('studio-pending-phase').textContent==='Still waiting for a reply…'"
                            ),
                            seconds=12,
                        )
                        assert js("fixtureFrames.some(v=>v.type==='progress'&&v.stage==='reply')")
                        screenshot("pending-reply-desktop")
                        click("#studio-pending-correct")
                        assert js(
                            f"document.getElementById('text').value==={json.dumps(original)}&&document.activeElement.id==='text'"
                        )
                        assert js("fixtureSent.filter(v=>v.type==='text').length===1")
                        stopped(0)
                        mark("host-progress-and-correct-editable-copy", no_pseudo_message=True)

                        corrected = "Think through an indoor picnic plan instead."
                        turn(corrected, 1)
                        draft = "My unsent correction draft"
                        set_composer(draft)
                        js(
                            "document.getElementById('text').focus();document.getElementById('text').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))"
                        )
                        assert js(f"document.getElementById('text').value==={json.dumps(draft)}")
                        stopped(1)
                        mark("keyboard-stop-preserves-unsent-draft")

                        turn("Consider a quiet weekend plan.", 2)
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            deviceScaleFactor=1,
                            mobile=False,
                        )
                        js("document.getElementById('studio-pending-reply').scrollIntoView({block:'center'})")
                        assert js("document.documentElement.scrollWidth<=innerWidth")
                        screenshot("pending-reply-mobile")
                        click("#studio-pending-stop")
                        stopped(2)
                        mark("touch-sized-stop-and-mobile-layout", mobile_no_overflow=True)

                        turn("Give me the final picnic idea.", 3)
                        model.release[3].set()
                        until(
                            lambda: js(
                                "document.getElementById('studio-pending-reply').hidden&&document.getElementById('thread').textContent.includes('Fixture response 4.')"
                            ),
                            seconds=15,
                        )
                        assert js(
                            "document.querySelectorAll('#thread .entry:not(.owner)').length===1&&![1,2,3].some(n=>document.getElementById('thread').textContent.includes('Fixture response '+n+'.'))"
                        )
                        mark("only-current-real-reply-rendered", model_calls=4, no_cancelled_reply=True)
                        click("#leave")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state').textContent==='Session ended'&&document.getElementById('studio-pending-reply').hidden"
                            )
                        )
                    finally:
                        for event in model.release:
                            event.set()
            with store.read_db() as db:
                dump = "\n".join(db.iterdump())
                assert not any(f"Fixture response {n}." in dump for n in (1, 2, 3))
                assert not db.execute("SELECT 1 FROM tasks WHERE kind IN ('action','sms')").fetchone()
            markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
            assert (
                len(markers) == 1
                and markers[0]["verified_closed"] is True
                and markers[0]["body_state"] == "completed"
            )
            if markers[0]["mechanism"] == "windows-child-job":
                assert markers[0]["after"]["active"] == 0 and markers[0]["root_wait"] == 0
            mark("closed", complete=True, action_count=0, provider_calls=0, owner_browser_closed=True)
            return report
        finally:
            for event in model.release:
                event.set()
            pilot.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
