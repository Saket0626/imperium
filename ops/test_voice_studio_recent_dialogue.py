"""Actual owner Studio recent dialogue, disposable Telegram and local journal."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

import requests

from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_telegram_transport import NOW, ROUTE, fixture, message, sender, update
import test_pilot_telegram_channel as tg
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


FIRST = "First synthetic text"
SECOND = "Exact authenticated reply"
EARLIER = "A synthetic Studio message <img src=x>"
CURRENT = "Another synthetic Studio greeting"
OFFLINE = "New offline synthetic greeting"


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual authenticated Chromium, disposable Telegram loopback transport and owner Studio journals",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    h = tg.TelegramChannelTests()
    h.setUp()
    real_send = requests.Session.send

    def loopback_only(session, request, **kwargs):
        parsed = urlsplit(request.url)
        assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
        return real_send(session, request, **kwargs)

    try:
        captured = {}
        with (
            patch.object(requests.Session, "send", loopback_only),
            fixture(tg.polled([update(100, text=FIRST, message_id=5)]) + tg.send_reply(6, captured)) as (
                client,
                calls,
                queue,
            ),
        ):
            pilot, channel = h.create(client)
            try:
                assert channel.poll_once(wait=0) == ("accepted",)
                h.drain(pilot)
                prior = message(6, captured[6], **{"from": sender(ROUTE.bot_id, True), "date": NOW})
                queue.extend(
                    tg.polled([update(101, text=SECOND, message_id=8, date=NOW, reply_to_message=prior)])
                    + tg.send_reply(9, captured)
                )
                assert channel.poll_once(wait=0) == ("accepted",)
                h.drain(pilot)
                assert not queue and not h.sms_calls
                h.store.register(
                    "peer",
                    "+13125550103",
                    "+13125550104",
                    "123457",
                    "America/Chicago",
                    sms_provider="bandwidth",
                )
                h.store.set_provisioned("peer", verified=True)
                with h.store.db() as db:
                    db.execute("UPDATE accounts SET enabled=1 WHERE id='peer'")
                    db.execute(
                        "INSERT INTO messages(account_id,event_id,role,content,created) VALUES('peer','peer-fixture','user','Synthetic peer secret',?)",
                        (h.now,),
                    )
                    db.execute("INSERT INTO normal_turns VALUES('peer','peer-fixture',0)")

                def counts():
                    return h.rows(
                        "SELECT account_id,kind,COUNT(*) AS count FROM tasks GROUP BY account_id,kind ORDER BY account_id,kind"
                    )

                baseline = counts()
                offline_calls = []
                with browser(chrome, output, profile_prefix="vance-recent-dialogue-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ):

                    def enter(lab):
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            ),
                            seconds=20,
                        )
                        if js("!document.getElementById('studio-onboarding').hidden"):
                            click("#setup-skip")
                        js(
                            """el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));window.dialogueRequests=[];window.dialogueResponses=[];ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type==='studio-recent-dialogue')dialogueResponses.push(v);}catch{}});const original=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type==='studio-recent-dialogue')dialogueRequests.push(v);}catch{}return original.call(this,data);};"""
                        )
                        until(
                            lambda: js(
                                "!el('studio-recent-dialogue').hidden&&!el('studio-recent-dialogue-open').disabled"
                            ),
                            seconds=20,
                        )
                        js("el('studio-recent-dialogue').closest('details').open=true")
                        assert js(
                            "dialogueRequests.length===0&&el('studio-recent-dialogue-body').hidden&&el('studio-recent-dialogue-rows').children.length===0"
                        )

                    def turn(text, settled=True):
                        js(
                            f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                        )
                        click("#send")
                        until(lambda: js("!pending&&!el('send').disabled"), seconds=20)
                        if settled:
                            until(
                                lambda: bool(
                                    h.rows(
                                        "SELECT 1 FROM local_voice_turns t JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.event_id AND m.role='user' WHERE m.content=? AND t.state='displayed'",
                                        (text,),
                                    )
                                ),
                                seconds=15,
                            )

                    def inspect(expected, offline=False):
                        before = (len(h.contexts), len(offline_calls), len(calls), counts())
                        response_count = js("dialogueResponses.length")
                        click("#studio-recent-dialogue-open")
                        until(
                            lambda: js(
                                f"dialogueResponses.length>{response_count}&&!el('studio-recent-dialogue-status').textContent.startsWith('Reading')"
                            )
                        )
                        actual = js("dialogueResponses.at(-1).view")
                        assert (
                            actual["coverage"]
                            == ("current-offline-session" if offline else "recent-confirmed-scope")
                            and actual["complete"] is False
                        )
                        rows = [
                            (row["owner_text"], row["channel"], row["origin"], row["presentation"])
                            for row in actual["entries"]
                        ]
                        assert rows == expected, rows
                        assert js(
                            "Array.from(document.querySelectorAll('#studio-recent-dialogue-rows>li')).length"
                        ) == len(expected)
                        assert js(
                            "!el('studio-recent-dialogue-rows').querySelector('img,script,a,button,input')&&!el('studio-recent-dialogue').textContent.includes('Synthetic peer secret')"
                        )
                        for row in actual["entries"]:
                            assert js(
                                f"Array.from(document.querySelectorAll('#studio-recent-dialogue-rows .recent-dialogue-text')).some(e=>e.textContent==={json.dumps(row['owner_text'])})"
                            )
                            assert js(
                                f"Array.from(document.querySelectorAll('#studio-recent-dialogue-rows .recent-dialogue-text')).some(e=>e.textContent==={json.dumps(row['reply_text'])})"
                            )
                        assert (len(h.contexts), len(offline_calls), len(calls), counts()) == before
                        return actual

                    def close_panel():
                        click("#studio-recent-dialogue-close")
                        assert js(
                            "el('studio-recent-dialogue-body').hidden&&el('studio-recent-dialogue-rows').children.length===0"
                        )

                    def leave():
                        click("#leave")
                        until(
                            lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=10
                        )

                    text_rows = [
                        (SECOND, "telegram", "authenticated-text", "reply-recorded-delivery-unverified"),
                        (FIRST, "telegram", "authenticated-text", "delivery-verified"),
                    ]
                    with room(pilot) as lab:
                        enter(lab)
                        inspect(text_rows)
                        assert js(
                            "el('studio-recent-dialogue-rows').textContent.includes('not proof it was read')&&el('studio-recent-dialogue-rows').textContent.includes('delivery not verified')"
                        )
                        close_panel()
                        turn(EARLIER)
                        inspect([(EARLIER, "studio", "current-studio", "displayed")] + text_rows)
                        assert js("el('studio-recent-dialogue-rows').textContent.includes('<img src=x>')")
                        close_panel()
                        leave()
                        mark("telegram-authenticated-delivery-vs-recorded-and-current-studio-literal")

                    with room(pilot) as lab:
                        enter(lab)
                        expected = [(EARLIER, "studio", "earlier-studio", "displayed")] + text_rows
                        inspect(expected)
                        close_panel()
                        turn(CURRENT)
                        expected = [(CURRENT, "studio", "current-studio", "displayed")] + expected
                        inspect(expected)
                        assert js(
                            "el('studio-recent-dialogue-rows').textContent.includes('Earlier Studio session')&&el('studio-recent-dialogue-rows').textContent.includes('This Studio session')"
                        )
                        js("el('text').value='Unsent owner draft';true")
                        before = (len(h.contexts), len(calls), counts())
                        old_request = js("dialogueRequests.at(-1).request")
                        click("#studio-recent-dialogue-refresh")
                        until(
                            lambda: js(
                                f"dialogueResponses.at(-1).request!=={json.dumps(old_request)}&&!el('studio-recent-dialogue-status').textContent.startsWith('Reading')"
                            )
                        )
                        assert js(
                            "el('text').value==='Unsent owner draft'&&el('studio-recent-dialogue-rows').children.length===4"
                        )
                        assert (len(h.contexts), len(calls), counts()) == before
                        js(
                            "const p=el('studio-recent-dialogue'),rail=document.querySelector('.workspace-jump-rail');window.scrollTo({top:window.scrollY+p.getBoundingClientRect().top-rail.getBoundingClientRect().height-14,behavior:'instant'});true"
                        )
                        screenshot("01-desktop-recent-dialogue")
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            deviceScaleFactor=1,
                            mobile=False,
                        )
                        js(
                            "{const p=el('studio-recent-dialogue'),rail=document.querySelector('.workspace-jump-rail');window.scrollTo({top:window.scrollY+p.getBoundingClientRect().top-rail.getBoundingClientRect().height-14,behavior:'instant'});}true"
                        )
                        assert js(
                            "document.documentElement.scrollWidth<=innerWidth&&Array.from(document.querySelectorAll('.recent-dialogue-text')).every(e=>e.scrollWidth<=e.clientWidth)"
                        )
                        screenshot("02-mobile-recent-dialogue")
                        rpc("Emulation.clearDeviceMetricsOverride")
                        mark("earlier-marked-studio-rejoin-refresh-preserves-composer-mobile-no-overflow")
                        js("window.oldDialogueFrame=dialogueResponses.at(-1);el('text').value='';true")
                        turn("Company on private-fixture", settled=False)
                        until(
                            lambda: js(
                                "el('studio-recent-dialogue').hidden&&el('studio-recent-dialogue-rows').children.length===0"
                            )
                        )
                        js(
                            "ws.dispatchEvent(new MessageEvent('message',{data:JSON.stringify(oldDialogueFrame)}))"
                        )
                        assert js("el('studio-recent-dialogue-rows').children.length===0")
                        turn("Company off", settled=False)
                        until(lambda: js("!el('studio-recent-dialogue').hidden"), seconds=20)
                        inspect([])
                        close_panel()
                        leave()
                        mark("private-scope-retirement-late-frame-refused-new-scope-empty")

                    def offline_reply(**context):
                        offline_calls.append(context)
                        return {"reply": "A local synthetic response.", "action": None}, {}

                    local = build_owner_pilot(
                        {"state_directory": str(h.root)},
                        h.store,
                        SimpleNamespace(respond=offline_reply),
                        "owner",
                        allow_local_only=True,
                        daily_model_calls=20,
                        offline=True,
                    )
                    try:
                        with room(local) as lab:
                            enter(lab)
                            inspect([], offline=True)
                            close_panel()
                            turn(OFFLINE)
                            inspect([(OFFLINE, "studio", "current-studio", "displayed")], offline=True)
                            leave()
                        with room(local) as lab:
                            enter(lab)
                            inspect([], offline=True)
                            leave()
                        mark("offline-active-session-only-rejoin-clears")
                    finally:
                        local.close()
                assert counts() == baseline and h.rows(
                    "SELECT content FROM messages WHERE account_id='peer'"
                ) == [{"content": "Synthetic peer secret"}]
                markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
                assert (
                    len(markers) == 1
                    and markers[0]["verified_closed"]
                    and markers[0]["body_state"] == "completed"
                )
                mark(
                    "closed",
                    complete=True,
                    no_model_provider_or_task_on_inspection=True,
                    peer_preserved=True,
                    strict_browser_closed=True,
                )
            finally:
                pilot.close()
    finally:
        h.doCleanups()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
