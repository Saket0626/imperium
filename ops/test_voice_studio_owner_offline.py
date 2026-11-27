"""Actual browser offline owner isolation with three saved fixture providers."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from test_voice_studio_reminders import room
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until
import test_pilot_offline_owner as offline_fixture
import test_pilot_canvas_provider as canvas_fixture
from imperium.pilot import canvas_provider as canvas
from imperium.pilot.company_controls import configure, settings
from imperium.pilot.store import utc


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    fixture = offline_fixture.OfflineOwnerTests()
    fixture.setUp()
    f, g = fixture.f, fixture.g
    try:
        f.now = time.time()
        f.publish(expires_at=f.now + 3600)
        g.canvas.publish(
            f.account,
            expected_revision=g.canvas.revision(f.account),
            expected_epoch=f.store.canvas_owner_epoch(f.account),
            origin=canvas_fixture.ORIGIN,
            canvas_user_id=canvas_fixture.PRINCIPAL,
            scopes=(canvas.COURSES_SCOPE,),
            access_token=canvas_fixture.TOKEN,
            expires_at=f.now + 3600,
        )
        g.publish()
        old = fixture.old_provider_receipt()
        fixture.remember("Project", "Cedar")
        f.store.remember(f.account, "Unknown", "Unknown provenance data", "unknown-source")
        f.store.remember(f.account, "Imported", "Provider memory data", "github:fixture")
        # Seed a real prior private draft only through authenticated fixture
        # intake. It must not be shown/read/changed by the offline UI.
        for text in (
            "Company on personal",
            'HOME QUEUE {"to":"home@example.test","subject":"Prior private draft","body":"Old private home body must stay hidden"}',
            "Company off",
        ):
            assert f.ingest(text) == "accepted"
            f.drain()
        configure(f.store, f.account, "personal", "Company check-ins daily at 18:00 America/Chicago")
        checkins_before = settings(f.store, f.account, "personal")
        assert checkins_before["cadence"] == "daily"
        with f.store.read_db() as db:
            prior_draft = dict(
                db.execute(
                    "SELECT * FROM home_drafts WHERE account_id=? AND context='personal'", (f.account,)
                ).fetchone()
            )
        online, pending = fixture.old_local_approved()
        before_pending = f.store.task(pending)
        before_epochs = fixture.peer_epochs()
        before_sent = len(f.sent)
        fixture.build_offline()
        fixture.session.close()
        fixture.model.plan = {"reply": "The local project is Cedar.", "action": None}

        def connect_room(lab, rpc, js, click):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                )
            )
            click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
            )

        def turn(text, js, click):
            until(lambda: js("!document.getElementById('send').disabled"))
            js(f"document.getElementById('text').value={json.dumps(text)}")
            click("#send")

        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected offline provider call")
        ) as outbound:
            with room(fixture.pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        "document.getElementById('studio-account-note').textContent.includes('offline')&&document.getElementById('studio-google').textContent==='Offline · not loaded'"
                    )
                )
                assert js(
                    "!document.getElementById('studio-github')&&!document.getElementById('studio-canvas')&&!document.getElementById('studio-drive')&&document.getElementById('studio-read-connections').hidden"
                )
                assert js("document.getElementById('studio-tasks').children.length===0")
                screenshot("actual-offline-studio")
                turn("What do you remember about my local project?", js, click)
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes('The local project is Cedar.')"
                    )
                )
                call = fixture.model.calls[-1]
                assert [row["content"] for row in call["memories"]] == ["Cedar"]
                assert [row["content"] for row in call["history"]] == [
                    "What do you remember about my local project?"
                ]
                assert "Provider body" not in json.dumps(fixture.model.calls, default=str)
                before = len(fixture.model.calls)
                turn("Check my GitHub issue #42 in example/widget", js, click)
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes("
                        + json.dumps("can't access connected apps")
                        + ")"
                    )
                )
                assert len(fixture.model.calls) == before
                js("document.getElementById('studio-memory-panel').closest('details').open=true")
                until(lambda: js("!document.getElementById('studio-memory-open').disabled"))
                click("#studio-memory-open")
                until(
                    lambda: js("document.getElementById('studio-memory-facts').textContent.includes('Cedar')")
                )
                assert js(
                    "!document.getElementById('studio-memory-facts').textContent.includes('Provider memory')&&!document.getElementById('studio-memory-facts').textContent.includes('Unknown provenance')"
                )
                click("#studio-memory-add")
                js(
                    "document.getElementById('studio-memory-name').value='New local fact';document.getElementById('studio-memory-value').value='Orchid';"
                )
                click("#studio-memory-save")
                until(
                    lambda: any(
                        m["name"] == "New local fact" and m["content"] == "Orchid"
                        for m in f.store.memories(f.account)
                    )
                )
                until(lambda: js("document.getElementById('studio-memory-content').hidden"))
                fixture.model.plan = {
                    "reply": "",
                    "action": {
                        "name": "reminder.create",
                        "arguments": {"at": utc(f.now + 900), "text": "Review notes"},
                    },
                }
                turn("Remind me in five minutes to review notes.", js, click)
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    )
                )
                assert js(
                    "document.getElementById('studio-action-region').textContent.toLowerCase().includes('review notes')"
                )
                click(".action-controls button.primary")
                until(
                    lambda: js(
                        "document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"
                    ),
                    seconds=20,
                )
                screenshot("offline-local-reminder-verified")
                assert not js("document.body.textContent.includes('Provider body must stay online')")
                fixture.model.plan = {"reply": "A local private reply.", "action": None}
                turn("Company on personal", js, click)
                until(
                    lambda: js(
                        "document.getElementById('company-state').textContent.includes('Context: personal')"
                    )
                )
                assert js(
                    "document.getElementById('home-drafts').hidden&&document.getElementById('checkin-preview').disabled&&document.getElementById('checkin-off').disabled&&!document.getElementById('studio-offline-company-note').hidden"
                )
                assert js("document.getElementById('company-state').textContent.includes('Check-ins: off')")
                assert settings(f.store, f.account, "personal") == checkins_before
                turn("Company check-ins daily at 21:00 America/Chicago", js, click)
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes('That Company or home-draft control')"
                    )
                )
                turn("HOME STATUS " + prior_draft["id"], js, click)
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.match(/That Company or home-draft control/g)?.length===2"
                    )
                )
                assert not js("document.body.textContent.includes('Old private home body must stay hidden')")
                assert settings(f.store, f.account, "personal") == checkins_before
                with f.store.read_db() as db:
                    assert (
                        dict(
                            db.execute(
                                "SELECT * FROM home_drafts WHERE id=?", (prior_draft["id"],)
                            ).fetchone()
                        )
                        == prior_draft
                    )
                screenshot("offline-company-connected-controls-disabled")
                click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
            assert outbound.call_count == 0
        assert fixture.peer_epochs() == before_epochs
        assert f.store.task(pending) == before_pending
        assert f.store.task(old)["state"] == "verified" and f.store.task(old)["result"] is not None
        assert len(f.sent) == before_sent
        assert all(manager.status(f.account)["connected"] for manager in [g.canvas, f.manager, g.manager])
        assert settings(f.store, f.account, "personal") == checkins_before
        online.close()
        f.pilot.sms_adapter = None
        with room(f.pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
            connect_room(lab, rpc, js, click)
            until(
                lambda: js(
                    "['studio-canvas','studio-drive','studio-github'].every(id=>document.getElementById(id)?.textContent==='Saved authorization')"
                )
            )
            # The fresh normal runtime preserves all provider grants and can
            # explicitly leave the retained private context via its ordinary
            # Company off control. Offline itself didn't stop its schedule.
            turn("Company off", js, click)
            until(
                lambda: js("document.getElementById('company-state').textContent.includes('Company is off')")
            )
            screenshot("online-grants-preserved-after-offline")
            click("#leave")
            until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
        with f.store.read_db() as db:
            assert (
                db.execute("SELECT count(*) FROM studio_reminders WHERE state='scheduled'").fetchone()[0] == 1
            )
        report = {
            "actual_offline_browser": True,
            "three_fixture_grants_preserved": True,
            "prior_provider_history_and_unknown_memory_hidden": True,
            "explicit_local_fact_read_and_save": True,
            "connected_read_refused": True,
            "local_reminder_verified": True,
            "old_pending_external_action_unchanged": True,
            "offline_company_home_drafts_hidden_and_checkins_disabled": True,
            "saved_private_draft_and_checkin_settings_unchanged_offline": True,
            "zero_offline_provider_or_carrier_calls": True,
            "spend": 0,
        }
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)
