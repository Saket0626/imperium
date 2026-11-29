"""Actual disposable owner Studio latest-dialogue deletion, no provider."""

import argparse
import json
from pathlib import Path
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_voice_studio_workflow import browser
from test_voice_studio_ui import until
from test_voice_studio_reminders import room
from test_pilot_local_voice import Model
from imperium.pilot.privacy import blocked
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot


EARLIER = "How do old telescopes work?"
EARLIER_ANSWER = "A brass telescope has a long and interesting history."
DELETE = "What about this other telescope <img src=x>?"
DELETE_ANSWER = "A copper mount is attractive <script>literal</script>."
NEXT = "Tell me about an observatory."
OFFLINE = "Do you like a clear night sky?"


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual owned Chromium and disposable local owner journal",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    with TemporaryDirectory(prefix="vance-dialogue-delete-fixture-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3", clock=time.time)
        for owner, phone, line, pin in (
            ("owner", "+13125550101", "+13125550102", "123456"),
            ("peer", "+13125550103", "+13125550104", "123457"),
        ):
            store.register(owner, phone, line, pin, "America/Chicago", sms_provider="bandwidth")
            store.set_provisioned(owner, verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1")
            db.execute(
                "INSERT INTO messages(account_id,event_id,role,content,created) VALUES('peer','peer-fixture','user','Unrelated peer fixture',?)",
                (time.time(),),
            )
            db.execute("INSERT INTO normal_turns VALUES('peer','peer-fixture',0)")
        store.remember(
            "owner", "kept fact", "Independent owner fixture", "independent-fixture", owner_explicit=True
        )
        model = Model()
        normal = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", allow_local_only=True, daily_model_calls=20
        )
        offline = build_owner_pilot(
            {"state_directory": folder},
            store,
            model,
            "owner",
            allow_local_only=True,
            daily_model_calls=20,
            offline=True,
        )

        def read(sql, args=()):
            with store.read_db() as db:
                return [tuple(row) for row in db.execute(sql, args)]

        def model_plan(text):
            model.plan = {"reply": text, "action": None}

        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
                ) as outbound,
                browser(chrome, output, profile_prefix="vance-dialogue-erase-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):

                def enter(lab):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=20,
                    )
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js(
                        "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.eraseFrames=[];ws.addEventListener('message',e=>{try{let v=JSON.parse(e.data);if(v.type.startsWith('studio-dialogue-erase'))eraseFrames.push(v)}catch{}});el('studio-dialogue-erase').closest('details').open=true;true"
                    )
                    until(
                        lambda: js(
                            "!el('studio-dialogue-erase').hidden&&!el('studio-dialogue-erase-open').disabled"
                        ),
                        seconds=15,
                    )
                    assert js("eraseFrames.length===0&&el('studio-dialogue-erase-body').hidden")

                def turn(text, answer, *, settled=True):
                    model_plan(answer)
                    js(
                        f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                    )
                    click("#send")
                    until(lambda: js("!pending&&!el('send').disabled"), seconds=20)
                    if not settled:
                        return None
                    until(
                        lambda: bool(
                            read(
                                "SELECT t.event_id FROM local_voice_turns t JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.event_id AND m.role='user' WHERE m.content=? AND t.state='displayed'",
                                (text,),
                            )
                        ),
                        seconds=15,
                    )
                    return read(
                        "SELECT event_id FROM messages WHERE account_id='owner' AND content=? AND role='user'",
                        (text,),
                    )[-1][0]

                def preview(expect=True):
                    count = js("eraseFrames.length")
                    click("#studio-dialogue-erase-open")
                    until(lambda: js(f"eraseFrames.length>{count}"), seconds=10)
                    actual = js("eraseFrames.at(-1).review")
                    if expect:
                        assert actual is not None
                        until(lambda: js("!el('studio-dialogue-erase-confirm').disabled"), seconds=8)
                        assert js("!el('studio-dialogue-erase-pair').querySelector('img,script,a')")
                    else:
                        assert actual is None
                    return actual

                def cancel():
                    click("#studio-dialogue-erase-cancel")
                    assert js(
                        "el('studio-dialogue-erase-body').hidden&&!el('studio-dialogue-erase-owner').textContent&&!el('studio-dialogue-erase-reply').textContent"
                    )

                def leave():
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=10)

                with room(normal) as lab:
                    enter(lab)
                    preview(expect=False)
                    older = turn(EARLIER, EARLIER_ANSWER)
                    event = turn(DELETE, DELETE_ANSWER)
                    baseline = (
                        len(model.contexts),
                        read("SELECT COUNT(*) FROM tasks"),
                        read("SELECT * FROM usage"),
                    )
                    js("el('text').value='Unsent owner composer fixture';true")
                    actual = preview()
                    assert (actual["owner_text"], actual["reply_text"]) == (DELETE, DELETE_ANSWER)
                    assert read("SELECT count(*) FROM messages WHERE event_id=?", (event,)) == [(2,)]
                    cancel()
                    # A stale direct confirmation after explicit cancellation cannot delete.
                    js(
                        f"send({json.dumps({'type': 'studio-dialogue-erase-confirm', 'request': 'e' * 24, 'scope': actual['scope'], 'generation': actual['generation'], 'token': actual['token'], 'digest': actual['digest'], 'confirmed': True})});true"
                    )
                    until(lambda: js("eraseFrames.at(-1)?.type==='studio-dialogue-erase-result'"))
                    assert js("eraseFrames.at(-1).result.status==='unavailable'")
                    assert read("SELECT count(*) FROM messages WHERE event_id=?", (event,)) == [(2,)]
                    preview()
                    js(
                        "{const p=el('studio-dialogue-erase'),rail=document.querySelector('.workspace-jump-rail');window.scrollTo({top:window.scrollY+p.getBoundingClientRect().top-rail.getBoundingClientRect().height-12,behavior:'instant'});}true"
                    )
                    screenshot("01-desktop-exact-deletion-review")
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js(
                        "{const p=el('studio-dialogue-erase'),rail=document.querySelector('.workspace-jump-rail');window.scrollTo({top:window.scrollY+p.getBoundingClientRect().top-rail.getBoundingClientRect().height-12,behavior:'instant'});}true"
                    )
                    assert js(
                        "document.documentElement.scrollWidth<=innerWidth&&Array.from(el('studio-dialogue-erase').querySelectorAll('.recent-dialogue-text')).every(e=>e.scrollWidth<=e.clientWidth)"
                    )
                    screenshot("02-mobile-exact-deletion-review")
                    rpc("Emulation.clearDeviceMetricsOverride")
                    mark("exact-preview-cancel-replay-refused-responsive")
                    click("#studio-dialogue-erase-confirm")
                    until(
                        lambda: js(
                            "el('studio-dialogue-erase-status').textContent==='Deleted from the active local journal.'"
                        ),
                        seconds=10,
                    )
                    assert js(
                        f"el('thread').textContent.includes({json.dumps(EARLIER)})&&el('thread').textContent.includes({json.dumps(EARLIER_ANSWER)})&&!el('thread').textContent.includes({json.dumps(DELETE)})&&!el('thread').textContent.includes({json.dumps(DELETE_ANSWER)})&&el('text').value==='Unsent owner composer fixture'&&presentedReply===null&&reply===''&&el('studio-dialogue-erase-body').hidden"
                    )
                    assert read("SELECT role,content FROM messages WHERE event_id=?", (event,)) == []
                    assert len(read("SELECT role,content FROM messages WHERE event_id=?", (older,))) == 2
                    with store.read_db() as db:
                        assert blocked(db, "owner", event)
                    assert (
                        len(model.contexts),
                        read("SELECT COUNT(*) FROM tasks"),
                        read("SELECT * FROM usage"),
                    ) == baseline
                    assert not outbound.called
                    mark("exact-confirm-two-rows-tombstone-no-model-provider-task-composer-preserved")
                    click("#studio-recent-dialogue-open")
                    until(
                        lambda: js("el('studio-recent-dialogue-status').textContent.includes('partial view')")
                    )
                    assert js(
                        f"el('studio-recent-dialogue-rows').textContent.includes({json.dumps(EARLIER)})&&!el('studio-recent-dialogue-rows').textContent.includes({json.dumps(DELETE)})"
                    )
                    click("#studio-recent-dialogue-close")
                    turn(NEXT, "An observatory can be a wonderful quiet place.")
                    history = json.dumps(model.contexts[-1]["history"], ensure_ascii=False)
                    assert DELETE not in history and DELETE_ANSWER not in history and EARLIER in history
                    preview()
                    js("window.oldEraseFrame=eraseFrames.at(-1);true")
                    turn("Company on private-fixture", "Unused", settled=False)
                    until(
                        lambda: js(
                            "el('studio-dialogue-erase').hidden&&el('studio-dialogue-erase-body').hidden"
                        )
                    )
                    js(
                        "ws.dispatchEvent(new MessageEvent('message',{data:JSON.stringify(oldEraseFrame)}));true"
                    )
                    assert js(
                        "!el('studio-dialogue-erase-owner').textContent&&el('studio-dialogue-erase-confirm').disabled"
                    )
                    turn("Company off", "Unused", settled=False)
                    until(lambda: js("!el('studio-dialogue-erase').hidden"), seconds=15)
                    leave()
                    mark("next-reasoning-no-deleted-pair-private-retirement-late-frame-refused")

                with room(offline) as lab:
                    enter(lab)
                    preview(expect=False)
                    event = turn(OFFLINE, "A clear night is a beautiful sight.")
                    preview()
                    click("#studio-dialogue-erase-confirm")
                    until(
                        lambda: js(
                            "el('studio-dialogue-erase-status').textContent==='Deleted from the active local journal.'"
                        )
                    )
                    assert read("SELECT count(*) FROM messages WHERE event_id=?", (event,)) == [(0,)]
                    leave()
                    mark("offline-current-only-explicit-review-actual-deletion")
                assert read("SELECT content FROM messages WHERE account_id='peer'") == [
                    ("Unrelated peer fixture",)
                ]
                assert store.memories("owner")[0]["content"] == "Independent owner fixture"
                assert not outbound.called
        finally:
            normal.close()
            offline.close()
    markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
    assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
    mark(
        "closed",
        complete=True,
        strict_browser_closed=True,
        peer_and_independent_fact_preserved=True,
        provider_requests=0,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
