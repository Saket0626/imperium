"""One owned Chromium: reviewed Tasks page, literal Activity, privacy and removal."""

import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot import (
    canvas_provider as canvas,
    google_contacts_provider as contacts,
    google_tasks_provider as tasks,
)
from imperium.pilot.read_providers import READ_PROVIDERS
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_offline_owner import LocalModel
from test_pilot_reasoning import Response
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_canvas_provider as canvas_fixture
import test_pilot_google_contacts_provider as contacts_fixture
import test_pilot_google_tasks_provider as fixture
import test_pilot_google_tasks_workflow as workflow


TASKS_BADGE = "studio-google-tasks"
PEER_IDS = [
    "studio-canvas",
    "studio-drive",
    "studio-github",
    "studio-notion",
    "studio-microsoft",
    "studio-slack",
    "studio-sheets",
    "studio-people",
]
PRIVATE_LITERALS = (
    workflow.LITERAL,
    fixture.PRIVATE_TITLE,
    "Private task",
    "tasks-injected-fixture",
    fixture.CONTINUATION,
)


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

    test = workflow.TasksWorkflowTests()
    test.setUp()
    f = test.f
    contact_test = test.peer
    sheets = contact_test.peer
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
        contact_test.manager.publish(
            f.account,
            expected_revision=contact_test.manager.revision(f.account),
            expected_epoch=contact_test.epoch(),
            credentials={
                "subject": contacts_fixture.SUBJECT,
                "scopes": sorted(contacts.SCOPES),
                "contacts": [{"resource_name": contacts_fixture.RESOURCE, "source_id": contacts_fixture.PIN}],
                "access_token": contacts_fixture.TOKEN,
                "expires_at": f.now + 3600,
            },
        )
        test.manager.publish(
            f.account,
            expected_revision=test.manager.revision(f.account),
            expected_epoch=test.epoch(),
            credentials=test.credentials(),
        )
        f.pilot.sync_external_read_connections(f.account)
        f.pilot.sms_adapter = None
        grants = test.peers()

        def peer_epochs():
            return {
                spec.namespace: f.store.read_admission_epoch(spec.namespace, f.account)
                for spec in READ_PROVIDERS
                if spec.namespace != tasks.NAMESPACE
            }

        epochs = peer_epochs()
        assert all(grant is not None for grant in grants)

        def non_imported():
            with f.store.read_db() as db:
                return {
                    table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                    if db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
                    ).fetchone()
                    else []
                    for table in ("memories", "mail_contacts", "schedules", "studio_reminders")
                }

        before_non_imported = non_imported()

        def continuation_absent():
            journal = Path(f.store.path)
            return all(
                fixture.CONTINUATION.encode() not in path.read_bytes()
                for path in (journal, Path(str(journal) + "-wal"), Path(str(journal) + "-journal"))
                if path.is_file()
            )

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

        def absent_from_dom(js):
            return js(
                f"{json.dumps(PRIVATE_LITERALS)}.every(value=>!document.body.textContent.includes(value))"
            )

        def private_hidden(js):
            return js(
                "document.querySelectorAll('#studio-tasks').length===1&&!document.getElementById('studio-google-tasks')&&document.getElementById('studio-read-connections').hidden&&!document.getElementById('studio-tasks').children.length"
            ) and absent_from_dom(js)

        def all_saved(js):
            return js(
                f"{json.dumps(PEER_IDS + [TASKS_BADGE])}.every(id=>document.getElementById(id)?.textContent==='Saved authorization')&&document.querySelectorAll('#studio-tasks').length===1&&document.querySelector('#studio-tasks')?.tagName==='UL'&&document.querySelectorAll('#studio-google-tasks').length===1"
            )

        mark(prepared=True)
        with (
            patch("imperium.pilot.reasoning._stream_local", side_effect=transport),
            test.server() as http,
            browser(chrome, output, profile_prefix="vance-tasks-chrome-") as (rpc, js, click, screenshot),
        ):
            with room(f.pilot) as lab:
                connect_room(lab, rpc, js, click)
                until(lambda: all_saved(js), seconds=25)
                js("document.getElementById('studio-read-connections').open=true")
                click('[data-setup-guide="google-tasks"]')
                until(
                    lambda: js(
                        "(()=>{const text=document.getElementById('studio-connection-guide-body').textContent;return ['vance-google-tasks-setup.ps1','-PickTaskLists','-TaskListId <list-id>','at most 20 list metadata entries','No task contents, modifications or local imports during setup','not local reminders'].every(value=>text.includes(value));})()"
                    ),
                    seconds=20,
                )
                assert not http.calls
                screenshot("tasks-metadata-only-setup-guide")
                mark(
                    nine_fixture_grants=True,
                    unique_activity_and_tasks_badge=True,
                    metadata_only_picker_guide=True,
                )
                click("#studio-connection-guide-close")
                prior_model = len(f.reasoning.calls)
                turn(workflow.EXACT.replace(fixture.LIST, fixture.OTHER), js, click)
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes(\"isn't available under your separate saved Google Tasks read authorization\")"
                    ),
                    seconds=20,
                )
                assert len(f.reasoning.calls) == prior_model and test.action_count() == 0 and not http.calls
                mark(unadmitted_zero_model_provider=True)
                f.reasoning.response = Response(
                    {"reply": "", "action": {"name": tasks.TASKS_LIST, "arguments": fixture.TASK_ARGS}}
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
                    screenshot("tasks-review-timeout")
                    mark(review_timeout=True, model_calls=len(f.reasoning.calls), actions=test.action_count())
                    raise
                payload = js(
                    "Object.fromEntries(Array.from(document.querySelectorAll('.action-payload > div'),e=>[e.querySelector('dt').textContent,e.querySelector('dd').textContent]))"
                )
                assert payload == {"tasklist id": fixture.LIST, "max results": "2"}, payload
                assert not http.calls
                screenshot("tasks-exact-page-review")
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
                    f"(()=>{{const section=document.querySelector('#studio-action-region section.action-result');const thread=document.getElementById('thread');return section.innerText.includes('1 visible task')&&section.innerText.includes('partial result')&&section.innerText.includes('Hidden, deleted and assigned tasks were excluded')&&{json.dumps(PRIVATE_LITERALS)}.every(value=>!section.textContent.includes(value)&&!thread.textContent.includes(value));}})()"
                )
                paths = [
                    fixture.IDENTITY_PATH,
                    fixture.META_PATH,
                    fixture.PAGE_PATH,
                    fixture.META_PATH,
                    fixture.IDENTITY_PATH,
                ]
                assert [call["path"] for call in http.calls] == paths
                assert all(
                    call["method"] == "GET" and call["authorization"] == "Bearer " + fixture.TOKEN
                    for call in http.calls
                )
                assert (
                    http.calls[1]["params"] == http.calls[3]["params"] == {"fields": [tasks.METADATA_FIELDS]}
                )
                assert http.calls[2]["params"] == {
                    "fields": [tasks.TASK_FIELDS],
                    "maxResults": ["2"],
                    "showCompleted": ["true"],
                    "showHidden": ["false"],
                    "showDeleted": ["false"],
                    "showAssigned": ["false"],
                }
                saved = f.store.task(action)
                data = saved["result"]["data"]
                assert (
                    saved["state"] == "verified"
                    and data["complete"] is False
                    and data["partial_reason"] == "additional-page-reported"
                    and data["coverage"] == tasks._coverage(True)
                )
                assert (
                    data["tasks"][0]["due_date"] == "2026-11-29"
                    and data["tasks"][0]["notes"]["text"] == workflow.LITERAL
                )
                assert (
                    fixture.CONTINUATION not in json.dumps(saved)
                    and "2026-11-29T00:00:00.000Z" not in json.dumps(data)
                    and continuation_absent()
                )
                mark(
                    verified_counts_receipt=True,
                    official_shaped_gets=5,
                    date_only_projection=True,
                    partial_continuation_not_retained=True,
                )

                until(
                    lambda: js(
                        "Boolean(document.querySelector('#studio-tasks .task-state[data-state=verified]')&&document.querySelector('#studio-tasks .task-detail-toggle'))"
                    ),
                    seconds=20,
                )
                click("#studio-tasks .task-detail-toggle")
                until(
                    lambda: js(
                        "Boolean(document.querySelector('#studio-tasks .task-detail .source-preview h3'))"
                    ),
                    seconds=15,
                )
                assert js(
                    f"(()=>{{const p=document.querySelector('#studio-tasks .task-detail .source-preview');return p.textContent.includes({json.dumps(workflow.LITERAL)})&&p.textContent.includes({json.dumps(fixture.PRIVATE_TITLE)})&&p.textContent.includes('Due date 2026-11-29 (date only)')&&p.textContent.includes('Partial: the provider reported another page; it was not retrieved.')&&p.textContent.includes('Not an atomic snapshot, reminder or task modification')&&!p.querySelector('img')&&!p.querySelector('a')&&!document.getElementById('tasks-injected-fixture')&&!p.textContent.includes({json.dumps(fixture.CONTINUATION)});}})()"
                )
                js(
                    "document.querySelector('#studio-tasks .task-detail .source-preview').scrollIntoView({block:'center'})"
                )
                screenshot("tasks-inert-activity-date-and-coverage")
                for literal in PRIVATE_LITERALS:
                    assert literal not in json.dumps(f.reasoning.calls) and literal not in json.dumps(
                        f.store.history(f.account, for_reasoning=True)
                    )
                assert non_imported() == before_non_imported
                mark(
                    inert_activity=True,
                    no_raw_model_or_routine_reply=True,
                    no_task_import_or_local_reminder=True,
                )

                turn("Company on habitat", js, click)
                try:
                    until(lambda: private_hidden(js), seconds=20)
                except TimeoutError:
                    screenshot("tasks-private-timeout")
                    mark(
                        private_timeout=js(
                            "(()=>({tasksBadge:Boolean(document.getElementById('studio-google-tasks')),activityIds:document.querySelectorAll('#studio-tasks').length,directoryHidden:document.getElementById('studio-read-connections').hidden,taskRows:document.getElementById('studio-tasks').children.length,hasTaskNote:document.body.textContent.includes('tasks-injected-fixture')}))()"
                        )
                    )
                    raise
                screenshot("tasks-private-hidden")
                assert len(http.calls) == 5
                mark(private_context_hidden=True)
                turn("Company off", js, click)
                until(lambda: all_saved(js), seconds=20)
                assert f.store.task(action)["result"] is not None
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
                        screenshot("tasks-offline-isolation")
                        leave(js, click)
                    assert outbound.call_count == 0
            finally:
                offline.close()
            assert (
                test.manager.load(f.account) == prior
                and test.peers() == grants
                and peer_epochs() == epochs
                and len(http.calls) == 5
            )
            mark(offline_zero_model_provider=True)

            with room(f.pilot) as lab:
                connect_room(lab, rpc, js, click)
                until(lambda: all_saved(js))
                js("document.getElementById('studio-read-connections').open=true")
                selector = '#studio-read-connection-list button[data-namespace="google-tasks-read"]'
                click(selector)
                until(
                    lambda: js(
                        "!document.getElementById('studio-read-connection-review').hidden&&document.getElementById('studio-read-connection-target').textContent==='Google Tasks'"
                    )
                )
                click("#studio-read-connection-cancel")
                assert (
                    test.manager.load(f.account) == prior
                    and len(http.calls) == 5
                    and f.store.task(action)["result"] is not None
                )
                click(selector)
                until(lambda: js("!document.getElementById('studio-read-connection-confirm').disabled"))
                screenshot("tasks-exact-revoke-review")
                click("#studio-read-connection-confirm")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=25,
                )
                assert absent_from_dom(js)
            assert (
                test.manager.load(f.account) is None
                and f.store.task(action)["result"] is None
                and test.peers() == grants
                and peer_epochs() == epochs
            )
            mark(exact_revoke_and_result_retired=True, peer_grants_unchanged=True)
            with room(f.pilot) as lab:
                connect_room(lab, rpc, js, click)
                until(
                    lambda: js(
                        f"document.getElementById('{TASKS_BADGE}')?.textContent==='Not connected'&&{json.dumps(PEER_IDS)}.every(id=>document.getElementById(id)?.textContent==='Saved authorization')&&document.querySelectorAll('#studio-tasks').length===1"
                    ),
                    seconds=20,
                )
                assert absent_from_dom(js)
                screenshot("tasks-peers-preserved")
                leave(js, click)
            assert [call["path"] for call in http.calls] == paths
            mark(peer_directory_preserved=True, body_completed=True)

        markers = list(output.glob("browser-ownership-*.json"))
        assert len(markers) == 1
        ownership = json.loads(markers[0].read_text())
        assert (
            ownership["verified_closed"]
            and ownership["state"] == "closed"
            and ownership["body_state"] == "completed"
        )
        if ownership["mechanism"] == "windows-child-job":
            assert (
                ownership["after"]["active"] == 0
                and ownership["root_wait"] == 0
                and ownership["root_exit_code"] == 0
                and ownership["forced_job_termination"] is False
            )
        assert non_imported() == before_non_imported
        with f.store.read_db() as db:
            assert db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0] == 1
            assert db.execute("SELECT count(*) FROM tasks WHERE kind='sms'").fetchone()[0] == 0
        # The exact continuation is never retained, not even as a raw field in
        # the disposable journal or its current SQLite sidecars.
        assert continuation_absent()
        assert not f.sent and not f.google_http.calls
        mark(complete=True, owned_closure_verified=True, no_continuation_in_journal=True)
        (output / "report.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        return evidence
    finally:
        test.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
