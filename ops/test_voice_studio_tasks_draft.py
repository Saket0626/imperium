"""Actual browser model-proposed wording to separate owner-reviewed task."""

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import time
from unittest.mock import patch

from imperium.pilot import studio_tasks_create as host, tasks_draft
from imperium.pilot.reasoning import ChatReasoner
from imperium.pilot.supervision import RuntimeLock
from imperium.pilot.studio_warm_model import warm_host_active
import run_shared_voice_studio as studio
from test_pilot_tasks_create_workflow import TasksCreateWorkflow
from test_pilot_google_tasks_create import ARGS, LIST, TASK
from test_pilot_reasoning import Response
from test_pilot_studio_tasks_draft import TEXT, DRAFT
from test_voice_studio_tasks_create import room
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until


def run(chrome, output, use_native=False):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "native_model": use_native,
        "stages": [],
        "evidence": "actual authenticated Chrome + exact disposable Tasks HTTP, native local model"
        if use_native
        else "actual authenticated Chrome + exact disposable Tasks HTTP, closed model response fixture",
    }

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")

    fixture = None
    if use_native:
        from benchmark_concise_spoken_answer import native
        from imperium.pilot import reasoning
        from imperium.pilot.contracts import ProviderError

        native_context = native(output, report)
        original_stream = reasoning._stream_local

        def observe_stream(endpoint, request, *args, **kwargs):
            if request.get("response_format", {}).get("json_schema", {}).get("name") != "vance_tasks_draft":
                return original_stream(endpoint, request, *args, **kwargs)
            row = {"input": request["messages"][-1]["content"]}
            start = time.monotonic()
            try:
                response = original_stream(endpoint, request, *args, **kwargs)
                raw = json.loads(response.body.decode("utf-8"))
                row.update(
                    model_content=raw["choices"][0]["message"]["content"],
                    usage=raw.get("usage"),
                    timings=raw.get("timings"),
                )
                return response
            except ProviderError as e:
                row["error"] = e.code
                raise
            finally:
                row["wall_ms"] = (time.monotonic() - start) * 1000
                report.setdefault("native_streams", []).append(row)

        native_observation = patch.object(reasoning, "_stream_local", side_effect=observe_stream)
    else:
        fixture = ChatReasoner("http://127.0.0.1:8199/v1/chat/completions", "vance-local")
        native_context = nullcontext(fixture)
    try:
        with (
            native_context as model,
            (
                native_observation
                if use_native
                else patch(
                    "imperium.pilot.reasoning._stream_local",
                    return_value=Response({"title": DRAFT["title"]}),
                )
            ),
        ):
            if use_native:
                warm_text = "Please draft a Google task for returning the library books."
                mark("native-draft-wire-probe-started")
                value, _ = model.respond(
                    history=[{"role": "user", "content": warm_text}],
                    memories=[],
                    capabilities={},
                    now="2026-11-29T16:00:00Z",
                    timezone="America/Chicago",
                    channel="voice",
                    conversation_mode="tasks-draft",
                )
                warm = value["tasks_draft"]
                assert (
                    warm is not None
                    and warm["due_date"] is None
                    and all(x in warm["title"].casefold() for x in ("return", "library", "books"))
                ), value
                mark("native-draft-wire-probe-passed", native_initial=warm)
            f = TasksCreateWorkflow()
            f.setUp()
            f.session.close()
            f.pilot.reasoner = model
            f.pilot.daily_model_calls = 20
            original = host._approval

            def observe(*args):
                record = original(*args)
                f.provider.approval = record
                return record

            def count():
                with f.store.read_db() as db:
                    return {
                        kind: db.execute("SELECT count(*) FROM tasks WHERE kind=?", (kind,)).fetchone()[0]
                        for kind in ("action", "sms")
                    }

            try:
                with (
                    f.provider.server(),
                    patch.object(host, "_approval", side_effect=observe),
                    browser(chrome, output, profile_prefix="vance-tasks-draft-chrome-") as (
                        rpc,
                        js,
                        click,
                        shot,
                    ),
                    room(f.pilot) as lab,
                ):
                    rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=30,
                    )
                    if js("!document.getElementById('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js(
                        "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
                    )
                    until(
                        lambda: js(
                            "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                        ),
                        seconds=20,
                    )
                    js(
                        """window.wire=[];window.replies=[];window.reviews=[];const send0=WebSocket.prototype.send;WebSocket.prototype.send=function(data){try{wire.push(JSON.parse(data))}catch{}return send0.call(this,data)};ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='reply')replies.push(v);if(v.type==='local-review')reviews.push(v)}catch{}});"""
                    )
                    js(f"document.getElementById('text').value={json.dumps(TEXT)}")
                    started = time.monotonic()
                    click("#send")
                    try:
                        until(lambda: js("replies.length>0"), seconds=50)
                        until(
                            lambda: js(
                                "!document.getElementById('studio-tasks-create-draft').hidden&&!!document.getElementById('studio-tasks-create-draft-edit')&&!document.getElementById('studio-tasks-create-draft-edit').disabled"
                            ),
                            seconds=8,
                        )
                    except TimeoutError:
                        report["browser_failure"] = js(
                            "({replies,thread:document.getElementById('thread')?.textContent,status:document.getElementById('status')?.textContent})"
                        )
                        shot("draft-failure")
                        raise
                    reply = js("replies.at(-1)")
                    draft = reply["tasks_create_draft"]
                    assert reply["action_id"] is None and draft["due_date"] == DRAFT["due_date"]
                    lower = draft["title"].casefold()
                    assert all(x in lower for x in ("call", "mia", "prototype")), draft
                    assert not f.provider.calls and count() == {"action": 0, "sms": 0}
                    assert js("wire.filter(w=>w.type==='studio-tasks-create-lists').length===0")
                    assert draft["title"] not in json.dumps(reply["timing"])
                    js(
                        "document.getElementById('studio-tasks-create-draft').scrollIntoView({block:'center'})"
                    )
                    shot("01-inert-model-draft")
                    mark(
                        "model-draft-no-tool",
                        model_title=draft["title"],
                        date=draft["due_date"],
                        model_ms=reply["timing"]["model_ms"],
                        browser_turn_ms=(time.monotonic() - started) * 1000,
                    )
                    click("#studio-tasks-create-draft-edit")
                    until(lambda: js("!!document.querySelector('#studio-tasks-create-entry-panel select')"))
                    assert js(
                        f"document.querySelector('#studio-tasks-create-entry-panel textarea').value==={json.dumps(draft['title'])}&&document.querySelector('#studio-tasks-create-entry-panel input[type=date]').value==={json.dumps(draft['due_date'])}&&document.querySelector('#studio-tasks-create-entry-panel select').value==='' "
                    )
                    assert not f.provider.calls and count()["action"] == 0
                    shot("02-editable-prefilled-no-list")
                    edited = ARGS | {"title": "Call Mia about the revised prototype"}
                    js(
                        f"""(()=>{{const root=document.getElementById('studio-tasks-create-entry-panel'),s=root.querySelector('select'),t=root.querySelector('textarea');s.value={json.dumps(LIST)};t.value={json.dumps(edited["title"])};for(const e of [s,t])e.dispatchEvent(new Event('input',{{bubbles:true}}));}})()"""
                    )
                    js(
                        "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).find(b=>b.textContent==='Preview exact task').click()"
                    )
                    until(
                        lambda: js(
                            "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).some(b=>b.textContent==='Request exact review')"
                        )
                    )
                    js("document.getElementById('text').value='unsent chat draft'")
                    js(
                        "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).find(b=>b.textContent==='Request exact review').click()"
                    )
                    assert js(
                        "document.getElementById('text').value==='unsent chat draft'&&!document.getElementById('studio-tasks-create-entry-panel').hidden"
                    )
                    assert count()["action"] == 0 and not f.provider.calls
                    js("document.getElementById('text').value=''")
                    js(
                        "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).find(b=>b.textContent==='Request exact review').click()"
                    )
                    until(
                        lambda: js(
                            "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                        ),
                        seconds=20,
                    )
                    review = js("reviews.at(-1).review")
                    action = review["action_id"]
                    assert review["arguments"] == edited and count()["action"] == 1 and not f.provider.calls
                    shot("03-owner-corrected-review")
                    mark("owner-list-selection-and-correction-before-exact-review")
                    click(".action-controls button.primary")
                    until(lambda: f.store.task(action)["state"] == "verified", seconds=20)
                    assert (
                        f.provider.methods() == ["GET", "GET", "POST", "GET", "GET", "GET"]
                        and f.provider.created[TASK]["title"] == edited["title"]
                    )
                    assert count() == {"action": 1, "sms": 0}
                    with f.store.read_db() as db:
                        model_calls = db.execute(
                            "SELECT count(*) FROM usage WHERE provider='reasoning-tokens'"
                        ).fetchone()[0]
                    assert model_calls == 1
                    mark(
                        "one-model-call-one-owner-reviewed-insert",
                        methods=f.provider.methods(),
                        model_calls=model_calls,
                    )
                    until(
                        lambda: js("!document.getElementById('studio-tasks-create-open').disabled"),
                        seconds=15,
                    )
                    click('[data-workspace-destination="activity"]')
                    click("#studio-tasks-create-open")
                    until(lambda: js("!!document.querySelector('#studio-tasks-create-entry-panel select')"))
                    assert js(
                        "document.querySelector('#studio-tasks-create-entry-panel textarea').value===''&&document.querySelector('#studio-tasks-create-entry-panel select').value==='' "
                    )
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Session ended'"
                        )
                    )
                    mark("new-manual-form-remains-blank")
            finally:
                f.doCleanups()
            if use_native:
                for text, required, expected in (
                    (
                        "Could you add a task to Google Tasks to review the CAD sensor layout tomorrow?",
                        ("review", "cad", "sensor", "layout"),
                        "2026-11-30",
                    ),
                    (
                        "Please draft a Google task for returning the library books.",
                        ("return", "library", "books"),
                        None,
                    ),
                ):
                    intent = tasks_draft.select(text, now="2026-11-29T16:00:00Z", timezone="America/Chicago")
                    assert intent is not None and intent.due_date == expected
                    metrics = {}
                    start = time.monotonic()
                    value, _ = model.respond(
                        history=[{"role": "user", "content": text}],
                        memories=[],
                        capabilities={},
                        now="2026-11-29T16:00:00Z",
                        timezone="America/Chicago",
                        channel="voice",
                        conversation_mode="tasks-draft",
                        metrics=metrics,
                    )
                    draft = value["tasks_draft"]
                    ok = bool(
                        draft
                        and draft["due_date"] == expected
                        and all(w in draft["title"].casefold() for w in required)
                        and value["action"] is None
                    )
                    report.setdefault("native_holdout", []).append(
                        {
                            "input": text,
                            "draft": draft,
                            "wall_ms": (time.monotonic() - start) * 1000,
                            "metrics": metrics,
                            "passed": ok,
                        }
                    )
                    assert ok, (text, draft)
                mark("native-holdout-2")
        mark("closed", complete=True)
    finally:
        if fixture is not None:
            fixture.close()
        (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    if args.native:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        try:
            if warm_host_active(studio.STUDIO / "warm-model"):
                raise studio.StudioError("warm-model-running")
            run(args.chrome, args.output, True)
        finally:
            lock.close()
    else:
        run(args.chrome, args.output)
