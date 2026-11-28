"""One owned Chromium, disposable exact Contacts read, Activity and isolation."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot import (
    google_contacts_provider as contacts,
    canvas_provider as canvas,
    local_review,
    studio_activity,
    studio_connections,
    studio_state,
)
from imperium.pilot.local_voice import LocalVoiceSession
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_offline_owner import LocalModel
from test_pilot_reasoning import Response
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_canvas_provider as canvas_fixture
import test_pilot_google_contacts_provider as fixture
import test_pilot_google_contacts_workflow as workflow


PEER_IDS = [
    "studio-canvas",
    "studio-drive",
    "studio-github",
    "studio-notion",
    "studio-microsoft",
    "studio-slack",
    "studio-sheets",
]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    evidence = {
        "complete": False,
        "real_provider_calls": 0,
        "carrier_sends": 0,
        "spend": 0,
        "browser_processes_launched": 1,
    }

    def mark(**fields):
        evidence.update(fields)
        (output / "partial-report.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")

    test = workflow.ContactsWorkflowTests()
    test.setUp()
    f = test.f
    sheets = test.peer
    slack = sheets.peer
    notion = slack.n
    g = notion.g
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
        notion.publish()
        slack.publish_todo()
        slack.publish()
        sheets.publish()
        test.manager.publish(
            f.account,
            expected_revision=test.manager.revision(f.account),
            expected_epoch=test.epoch(),
            credentials={
                "subject": fixture.SUBJECT,
                "scopes": sorted(contacts.SCOPES),
                "contacts": [{"resource_name": fixture.RESOURCE, "source_id": fixture.PIN}],
                "access_token": fixture.TOKEN,
                "expires_at": f.now + 3600,
            },
        )
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        grants = test.peers()
        epochs = sheets.peer_epochs() + (sheets.epoch(),)
        with f.store.read_db() as db:
            mail_contacts = [tuple(row) for row in db.execute("SELECT * FROM mail_contacts")]

        def transport(endpoint, payload, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return f.reasoning.post(endpoint, json=payload, headers=headers, timeout=timeout)

        def connect_room(lab, rpc, js, click):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                ),
                seconds=30,
            )
            click("#setup-skip")
            js(
                "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
            )
            until(lambda: js("!document.getElementById('send').disabled"), seconds=30)

        def turn(prompt, js, click):
            until(lambda: js("!document.getElementById('send').disabled"), seconds=30)
            js(f"document.getElementById('text').value={json.dumps(prompt)}")
            click("#send")

        def leave(js, click):
            click("#leave")
            until(
                lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"),
                seconds=20,
            )

        def private_hidden(js):
            return js(
                "!document.getElementById('studio-people')&&document.getElementById('studio-read-connections').hidden&&(!document.getElementById('studio-tasks').children.length)&&!document.body.textContent.includes('first@example.test')&&!document.body.textContent.includes('Private <img src=x> name')"
            )

        with (
            patch("imperium.pilot.reasoning._stream_local", side_effect=transport),
            test.server() as http,
            browser(chrome, output, profile_prefix="vance-contacts-chrome-") as (rpc, js, click, screenshot),
        ):
            with room(f.pilot) as lab:
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        f"{json.dumps(PEER_IDS + ['studio-people'])}.every(id=>document.getElementById(id)?.textContent==='Saved authorization')"
                    ),
                    seconds=20,
                )
                js("document.getElementById('studio-read-connections').open=true")
                click('[data-setup-guide="google-contacts"]')
                until(
                    lambda: js(
                        "document.getElementById('studio-connection-guide-body').textContent.includes('vance-google-contacts-setup.ps1')&&document.getElementById('studio-connection-guide-body').textContent.includes('-PickContact')&&document.getElementById('studio-connection-guide-body').textContent.includes('-ContactBinding <resource=source-id>')&&document.getElementById('studio-connection-guide-body').textContent.includes('No name search runs in Studio or authorizes sending')"
                    )
                )
                screenshot("contacts-setup-guide")
                mark(directory_guide=True, eight_fixture_grants=True)
                click("#studio-connection-guide-close")
                before = len(f.reasoning.calls)
                turn(workflow.EXACT.replace(fixture.RESOURCE, fixture.OTHER), js, click)
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes(\"isn't available under your separate saved Google Contacts read authorization\")"
                    ),
                    seconds=20,
                )
                assert len(f.reasoning.calls) == before and g.action_count() == 0 and not http.calls
                mark(unadmitted_zero_model_provider=True)
                f.reasoning.response = Response(
                    {"reply": "", "action": {"name": contacts.CONTACT_GET, "arguments": fixture.ARGS}}
                )
                turn(workflow.EXACT, js, click)
                try:
                    until(
                        lambda: js(
                            "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                        ),
                        seconds=30,
                    )
                except TimeoutError:
                    screenshot("contacts-review-timeout")
                    mark(review_timeout=True, model_calls=len(f.reasoning.calls), actions=g.action_count())
                    raise
                payload = js(
                    "Object.fromEntries(Array.from(document.querySelectorAll('.action-payload > div'),e=>[e.querySelector('dt').textContent,e.querySelector('dd').textContent]))"
                )
                assert payload == {"resource name": fixture.RESOURCE}, payload
                assert not http.calls
                screenshot("contacts-exact-review")
                mark(exact_visible_review=True, preapproval_gets=0)
                action = js(
                    "document.getElementById('studio-action-region').innerText.match(/Action ID: ([a-f0-9]{32})/)[1]"
                )
                click(".action-controls button.primary")
                until(
                    lambda: js(
                        "document.querySelector('.action-result h4')?.textContent==='Verified receipt'"
                    ),
                    seconds=25,
                )
                assert js(
                    "document.querySelector('#studio-action-region section.action-result').innerText.includes('2 email fields')&&!document.querySelector('#studio-action-region section.action-result').textContent.includes('first@example.test')&&!document.getElementById('thread').textContent.includes('Private <img src=x> name')&&!document.getElementById('thread').textContent.includes('first@example.test')"
                )
                assert [call["path"] for call in http.calls] == [
                    fixture.IDENTITY_PATH,
                    fixture.PATH,
                    fixture.IDENTITY_PATH,
                ]
                assert all(
                    call["method"] == "GET" and call["authorization"] == "Bearer " + fixture.TOKEN
                    for call in http.calls
                )
                assert http.calls[1]["params"] == {
                    "personFields": [contacts.FIELDS],
                    "sources": [contacts.SOURCE_TYPE],
                }
                saved = f.store.task(action)
                data = saved["result"]["data"]
                assert saved["state"] == "verified" and all(
                    data[key] is False
                    for key in ("contact_verified", "recipient_bound", "recipient_authorized", "auto_import")
                )
                mark(verified_counts_receipt=True, official_shaped_gets=3, no_recipient_binding=True)
                until(
                    lambda: js(
                        "Boolean(document.querySelector('#studio-tasks .task-state[data-state=verified]')&&document.querySelector('.task-detail-toggle'))"
                    ),
                    seconds=20,
                )
                click(".task-detail-toggle")
                until(
                    lambda: js("Boolean(document.querySelector('.task-detail .source-preview h3'))"),
                    seconds=15,
                )
                assert js(
                    "(()=>{const p=document.querySelector('.task-detail .source-preview');return p.textContent.includes('Private <img src=x> name')&&p.textContent.includes('first@example.test')&&p.textContent.includes('second@example.test')&&p.textContent.includes('+1 (555) 555-0101')&&p.textContent.includes('No recipient was selected, authorized or imported')&&!p.querySelector('img')&&!p.querySelector('a');})()"
                )
                js("document.querySelector('.task-detail .source-preview').scrollIntoView({block:'center'})")
                screenshot("contacts-inert-activity")
                for literal in (
                    workflow.PRIVATE,
                    workflow.ADDRESS,
                    "second@example.test",
                    "+1 (555) 555-0101",
                ):
                    assert literal not in json.dumps(f.reasoning.calls) and literal not in json.dumps(
                        f.store.history(f.account, for_reasoning=True)
                    )
                with f.store.read_db() as db:
                    assert [tuple(row) for row in db.execute("SELECT * FROM mail_contacts")] == mail_contacts
                mark(inert_activity=True, no_raw_model_or_routine_reply=True, no_mail_contact_import=True)
                turn("Company on habitat", js, click)
                try:
                    until(lambda: private_hidden(js), seconds=20)
                except TimeoutError:
                    screenshot("contacts-private-timeout")
                    diagnostic = js(
                        "(()=>({peopleBadge:Boolean(document.getElementById('studio-people')),directoryHidden:document.getElementById('studio-read-connections').hidden,taskRows:document.getElementById('studio-tasks').children.length,hasContactAddress:document.body.textContent.includes('first@example.test'),hasContactName:document.body.textContent.includes('Private <img src=x> name'),companyReply:document.getElementById('thread').textContent.includes('Context: habitat')}))()"
                    )
                    mark(private_timeout=diagnostic)
                    raise
                screenshot("contacts-private-hidden")
                assert len(http.calls) == 3
                mark(private_context_hidden=True)
                turn("Company off", js, click)
                until(
                    lambda: js(
                        "document.getElementById('studio-people')?.textContent==='Saved authorization'"
                    ),
                    seconds=20,
                )
                leave(js, click)
            prior = test.manager.load(f.account)
            model = LocalModel()
            offline = build_owner_pilot(
                {"state_directory": str(f.path)},
                f.store,
                model,
                f.account,
                daily_model_calls=30,
                allow_local_only=True,
                offline=True,
            )
            try:
                with patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected offline provider call")
                ) as outbound:
                    with room(offline) as lab:
                        connect_room(lab, rpc, js, click)
                        until(
                            lambda: js(
                                "document.getElementById('studio-account-note').textContent.includes('offline')"
                            )
                        )
                        assert private_hidden(js)
                        turn(workflow.EXACT, js, click)
                        until(
                            lambda: js(
                                "document.getElementById('thread').textContent.includes(\"can't access connected apps\")"
                            ),
                            seconds=20,
                        )
                        assert not model.calls and private_hidden(js)
                        screenshot("contacts-offline-isolation")
                        leave(js, click)
                    assert outbound.call_count == 0
            finally:
                offline.close()
            assert test.manager.load(f.account) == prior and test.peers() == grants and len(http.calls) == 3
            mark(offline_zero_model_provider=True)
            with room(f.pilot) as lab:
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        "document.getElementById('studio-people')?.textContent==='Saved authorization'"
                    )
                )
                js("document.getElementById('studio-read-connections').open=true")
                selector = '#studio-read-connection-list button[data-namespace="google-contacts-read"]'
                click(selector)
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-connection-review').hidden&&document.getElementById('studio-read-connection-target').textContent==='Google Contacts'"
                    )
                )
                click("#studio-read-connection-cancel")
                assert test.manager.load(f.account) == prior and len(http.calls) == 3
                click(selector)
                until(lambda: js("!document.getElementById('studio-read-connection-confirm').disabled"))
                screenshot("contacts-exact-revoke-review")
                click("#studio-read-connection-confirm")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=25,
                )
                assert not js("document.body.textContent.includes('first@example.test')")
            assert (
                test.manager.load(f.account) is None
                and f.store.task(action)["result"] is None
                and test.peers() == grants
                and sheets.peer_epochs() + (sheets.epoch(),) == epochs
            )
            mark(exact_revoke_and_result_retired=True, peer_grants_unchanged=True)
            with room(f.pilot) as lab:
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        f"document.getElementById('studio-people')?.textContent==='Not connected'&&{json.dumps(PEER_IDS)}.every(id=>document.getElementById(id)?.textContent==='Saved authorization')"
                    ),
                    seconds=20,
                )
                screenshot("contacts-peers-preserved")
                leave(js, click)
            assert len(http.calls) == 3
            mark(peer_directory_preserved=True, body_completed=True)
        # Leaving the one browser context must satisfy strict owned closure.
        markers = list(output.glob("browser-ownership-*.json"))
        assert len(markers) == 1
        ownership = json.loads(markers[0].read_text())
        assert ownership["verified_closed"] and ownership["state"] == "closed"
        if ownership["mechanism"] == "windows-child-job":
            assert ownership["after"]["active"] == 0 and ownership["root_wait"] == 0
        with f.store.read_db() as db:
            assert [tuple(row) for row in db.execute("SELECT * FROM mail_contacts")] == mail_contacts
            assert db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0] == 0
        assert not f.sent and not f.google_http.calls
        mark(complete=True, owned_closure_verified=True)
        (output / "report.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        return evidence
    finally:
        test.doCleanups()


def run_host_contract(output):
    """Production host privacy/removal contracts without a browser or real provider."""
    output.mkdir(parents=True, exist_ok=False)
    test = workflow.ContactsWorkflowTests()
    test.setUp()
    f = test.f
    session = None
    offline = None
    private = None
    removal = None
    try:
        f.pilot.sms_adapter = None
        session = LocalVoiceSession(f.pilot, f.account)
        session.local_review_enabled = True
        grants = test.peers()
        epochs = test.peer.peer_epochs() + (test.peer.epoch(),)
        with f.store.read_db() as db:
            mail = [tuple(row) for row in db.execute("SELECT * FROM mail_contacts")]
        f.reasoning.response = Response(
            {"reply": "", "action": {"name": contacts.CONTACT_GET, "arguments": fixture.ARGS}}
        )

        def transport(endpoint, payload, headers, timeout, cancellation, **kwargs):
            cancellation.check()
            return f.reasoning.post(endpoint, json=payload, headers=headers, timeout=timeout)

        with patch("imperium.pilot.reasoning._stream_local", side_effect=transport), test.server() as http:
            reply = session.generate(workflow.EXACT, *session.begin(workflow.EXACT))
            action = reply["action_id"]
            exact = local_review.prepare(session, action)
            assert exact["arguments"] == fixture.ARGS and not http.calls
            assert local_review.approve(
                session, action, exact["digest"]
            ) == "approved" and local_review.run_approved(f.pilot, f.account, action)
            assert (
                len(http.calls) == 3
                and studio_state.snapshot(session, external_execution=True)["connection_directory"][
                    "visibility"
                ]
                == "normal"
            )
            assert studio_activity.detail(session, action, session.context_generation()) is not None
            company = session.generate("Company on habitat", *session.begin("Company on habitat"))
            scope = session.context_generation()
            assert company["company"]["active"]
            hidden = studio_state.snapshot(session, external_execution=True)
            assert (
                hidden["connection_directory"]["visibility"] == "private"
                and not hidden["connection_directory"]["entries"]
                and not hidden["tasks"]
                and "google_contacts" not in hidden
            )
            assert (
                studio_activity.detail(session, action, scope) is None
                and studio_connections.prepare(session, contacts.NAMESPACE, scope) is None
            )
            assert len(http.calls) == 3
            session.generate("Company off", *session.begin("Company off"))
            scope = session.context_generation()
            assert (
                studio_state.snapshot(session, external_execution=True)["connection_directory"]["visibility"]
                == "normal"
            )
        session.close()
        session = None
        prior = test.manager.load(f.account)
        model = LocalModel()
        offline = build_owner_pilot(
            {"state_directory": str(f.path)},
            f.store,
            model,
            f.account,
            daily_model_calls=30,
            allow_local_only=True,
            offline=True,
        )
        private = LocalVoiceSession(offline, f.account)
        private.local_review_enabled = True
        hidden = studio_state.snapshot(private, external_execution=True)
        assert (
            hidden["connection_directory"]["visibility"] == "offline"
            and not hidden["connection_directory"]["entries"]
            and not hidden["tasks"]
            and "google_contacts" not in hidden
        )
        assert (
            studio_activity.detail(private, action, private.context_generation()) is None
            and studio_connections.prepare(private, contacts.NAMESPACE, private.context_generation()) is None
        )
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected offline provider call")
        ) as outbound:
            answer = private.generate(workflow.EXACT, *private.begin(workflow.EXACT))
            assert "connected apps" in answer["text"] and not model.calls and not outbound.call_count
        private.close()
        private = None
        offline.close()
        offline = None
        assert test.manager.load(f.account) == prior and test.peers() == grants
        removal = LocalVoiceSession(f.pilot, f.account)
        removal.local_review_enabled = True
        scope = removal.context_generation()
        review = studio_connections.prepare(removal, contacts.NAMESPACE, scope)
        assert review["namespace"] == contacts.NAMESPACE and test.manager.load(f.account) == prior
        assert (
            studio_connections.confirm(removal, contacts.NAMESPACE, scope, "f" * 64) == "changed"
            and test.manager.load(f.account) == prior
        )
        assert (
            studio_connections.confirm(removal, contacts.NAMESPACE, scope, review["digest"])
            == "removed-local"
        )
        assert (
            test.manager.load(f.account) is None
            and f.store.task(action)["result"] is None
            and test.peers() == grants
            and test.peer.peer_epochs() + (test.peer.epoch(),) == epochs
        )
        with f.store.read_db() as db:
            assert [tuple(row) for row in db.execute("SELECT * FROM mail_contacts")] == mail
        result = {
            "actual_host_contract": True,
            "private_company_scope_hidden": True,
            "offline_directory_and_activity_hidden": True,
            "offline_zero_model_provider": True,
            "exact_digest_revokes_only_contacts": True,
            "peer_grants_unchanged": True,
            "mail_contacts_unchanged": True,
            "fixture_gets": 3,
            "real_provider_calls": 0,
            "browser": False,
        }
        (output / "host-report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result
    finally:
        for item in (session, private, offline, removal):
            if item is not None:
                item.close()
        test.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--host-only", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            run_host_contract(args.output) if args.host_only else run(args.chrome, args.output), indent=2
        )
    )
