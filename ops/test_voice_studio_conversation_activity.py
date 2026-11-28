"""Actual owner Chromium recent conversation metadata, synthetic Telegram only."""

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


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "evidence": "actual authenticated Chromium, provider-shaped disposable Telegram HTTP and Studio journal",
    }

    def mark(stage, **details):
        report["stages"].append(stage)
        report.update(details)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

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
            fixture(
                tg.polled([update(100, text="Synthetic astronomy topic", message_id=5)])
                + tg.send_reply(6, captured)
            ) as (client, calls, queue),
        ):
            pilot, channel = h.create(client)
            try:
                assert channel.poll_once(wait=0) == ("accepted",)
                h.drain(pilot)
                assert captured and not queue and not h.sms_calls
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
                with browser(chrome, output, profile_prefix="vance-conversation-activity-chrome-") as (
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
                        js("""document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));
                          window.activityRequests=[];window.activityResponses=[];
                          ws.addEventListener('message',event=>{try{const v=JSON.parse(event.data);if(v.type==='studio-conversation-activity')activityResponses.push(v);}catch{}});
                          const old=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{const v=JSON.parse(data);if(v.type==='studio-conversation-activity')activityRequests.push(v);}catch{}return old.call(this,data);};""")
                        until(
                            lambda: js(
                                "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled&&!document.getElementById('studio-conversation-activity').hidden"
                            ),
                            seconds=20,
                        )
                        js(
                            "document.getElementById('studio-conversation-activity').closest('details').open=true"
                        )
                        until(
                            lambda: js(
                                "!document.getElementById('studio-conversation-activity-open').disabled"
                            )
                        )

                    def inspect(expected):
                        assert js("document.getElementById('studio-conversation-activity-body').hidden")
                        before = (len(h.contexts), len(offline_calls), len(calls), counts())
                        responses_before = js("activityResponses.length")
                        click("#studio-conversation-activity-open")
                        until(
                            lambda: js(
                                f"activityResponses.length>{responses_before}&&activityResponses.at(-1).request===activityRequests.at(-1).request&&!document.getElementById('studio-conversation-activity-status').textContent.startsWith('Reading')"
                            )
                        )
                        rows = js("activityResponses.at(-1).page.entries.map(r=>[r.channel,r.status])")
                        assert rows == expected, rows
                        assert (len(h.contexts), len(offline_calls), len(calls), counts()) == before
                        assert js(
                            "Array.from(document.querySelectorAll('#studio-conversation-activity-rows li')).length"
                        ) == len(expected)
                        assert js(
                            "!document.getElementById('studio-conversation-activity').textContent.includes('Synthetic')"
                        )

                    def close_panel():
                        click("#studio-conversation-activity-close")
                        assert js(
                            "document.getElementById('studio-conversation-activity-rows').children.length===0"
                        )

                    def turn(text, *, settled=True):
                        js(
                            f"document.getElementById('text').value={json.dumps(text)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))"
                        )
                        click("#send")
                        until(lambda: js("!document.getElementById('send').disabled"), seconds=20)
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

                    def leave():
                        click("#leave")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state').textContent==='Session ended'"
                            ),
                            seconds=15,
                        )

                    with room(pilot) as lab:
                        enter(lab)
                        assert js("activityRequests.length===0")
                        inspect([["telegram", "reply-recorded-delivery-unverified"]])
                        close_panel()
                        prior = message(6, captured[6], **{"from": sender(ROUTE.bot_id, True), "date": NOW})
                        queue.extend(
                            tg.polled(
                                [
                                    update(
                                        101,
                                        text="Synthetic authenticated reply",
                                        message_id=8,
                                        date=NOW,
                                        reply_to_message=prior,
                                    )
                                ]
                            )
                            + tg.send_reply(9, captured)
                        )
                        assert channel.poll_once(wait=0) == ("accepted",)
                        h.drain(pilot)
                        baseline = counts()
                        turn("A synthetic Studio greeting")
                        inspect(
                            [
                                ["studio", "displayed"],
                                ["telegram", "reply-recorded-delivery-unverified"],
                                ["telegram", "delivery-verified"],
                            ]
                        )
                        assert counts() == baseline
                        assert js(
                            "!document.getElementById('studio-conversation-activity').textContent.includes('peer')"
                        )
                        js(
                            "document.getElementById('studio-conversation-activity').scrollIntoView({block:'center',behavior:'instant'})"
                        )
                        until(
                            lambda: js(
                                "document.getElementById('studio-conversation-activity').getBoundingClientRect().top>=0&&document.getElementById('studio-conversation-activity').getBoundingClientRect().bottom<=window.innerHeight"
                            )
                        )
                        screenshot("conversation-activity-desktop")
                        rpc(
                            "Emulation.setDeviceMetricsOverride",
                            width=390,
                            height=844,
                            deviceScaleFactor=1,
                            mobile=True,
                        )
                        assert js("document.documentElement.scrollWidth<=window.innerWidth")
                        js(
                            "document.getElementById('studio-conversation-activity').scrollIntoView({block:'center',behavior:'instant'})"
                        )
                        until(
                            lambda: js(
                                "document.getElementById('studio-conversation-activity').getBoundingClientRect().top>=0&&document.getElementById('studio-conversation-activity').getBoundingClientRect().bottom<=window.innerHeight"
                            )
                        )
                        screenshot("conversation-activity-mobile")
                        mark(
                            "normal-telegram-to-studio-metadata-only-mobile",
                            no_automatic_request=True,
                            mobile_no_overflow=True,
                            no_model_or_task_on_inspection=True,
                        )
                        rpc("Emulation.clearDeviceMetricsOverride")
                        js("window.oldActivityFrame=activityResponses.at(-1)")
                        turn("Company on private-fixture", settled=False)
                        until(
                            lambda: js(
                                "document.getElementById('studio-conversation-activity').hidden&&document.getElementById('studio-conversation-activity-rows').children.length===0"
                            )
                        )
                        js(
                            "ws.dispatchEvent(new MessageEvent('message',{data:JSON.stringify(oldActivityFrame)}))"
                        )
                        assert js(
                            "document.getElementById('studio-conversation-activity-rows').children.length===0"
                        )
                        turn("Company off", settled=False)
                        until(
                            lambda: js("!document.getElementById('studio-conversation-activity').hidden"),
                            seconds=20,
                        )
                        assert js("document.getElementById('studio-conversation-activity-body').hidden")
                        leave()
                        mark("private-scope-and-late-frame-retirement")

                    def offline_response(**context):
                        offline_calls.append(context)
                        return {"reply": "A local synthetic response.", "action": None}, {}

                    offline_model = SimpleNamespace(respond=offline_response)
                    local = build_owner_pilot(
                        {"state_directory": str(h.root)},
                        h.store,
                        offline_model,
                        "owner",
                        allow_local_only=True,
                        daily_model_calls=20,
                        offline=True,
                    )
                    try:
                        with room(local) as lab:
                            enter(lab)
                            inspect([])
                            close_panel()
                            turn("New offline synthetic greeting")
                            inspect([["studio", "displayed"]])
                            assert js("activityResponses.at(-1).page.coverage==='current-offline-session'")
                            leave()
                        with room(local) as lab:
                            enter(lab)
                            inspect([])
                            leave()
                        mark("offline-current-session-only-and-rejoin-clears")
                    finally:
                        local.close()
                assert counts() == baseline
                assert h.rows("SELECT content FROM messages WHERE account_id='peer'") == [
                    {"content": "Synthetic peer secret"}
                ]
                marker = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
                assert (
                    len(marker) == 1
                    and marker[0]["verified_closed"]
                    and marker[0]["body_state"] == "completed"
                )
                mark(
                    "closed",
                    complete=True,
                    model_calls_during_inspection=0,
                    new_broker_tasks=0,
                    provider_calls_during_inspection=0,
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
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
