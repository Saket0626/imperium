"""Actual browser exact next-turn date clarification and reviewed synthetic task."""

import argparse
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from unittest.mock import patch
import time

from imperium.pilot import studio_tasks_create as host, studio_tasks_draft
from imperium.pilot.reasoning import ChatReasoner
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
import run_shared_voice_studio as studio
from test_pilot_tasks_create_workflow import TasksCreateWorkflow
from test_pilot_google_tasks_create import LIST, TASK
from test_pilot_reasoning import Response
from test_pilot_studio_tasks_draft_followup import QUESTION
from test_voice_studio_tasks_create import room
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until


def run(chrome, output, use_native):
    output.mkdir(parents=True, exist_ok=False)
    report = {"complete": False, "spend": 0, "native_model": use_native, "stages": []}

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")

    fixture = None
    if use_native:
        from benchmark_concise_spoken_answer import native

        model_context = native(output, report)
    else:
        fixture = ChatReasoner("http://127.0.0.1:8199/v1/chat/completions", "vance-local")
        model_context = nullcontext(fixture)
    streams = []
    from imperium.pilot import reasoning
    from imperium.pilot.contracts import ProviderError

    original_stream = reasoning._stream_local

    def traced(endpoint, request, *args, **kwargs):
        row = {
            "schema": request["response_format"]["json_schema"]["name"],
            "history": [m["content"] for m in request["messages"] if m["role"] == "user"],
        }
        streams.append(row)
        if not use_native:
            return (
                Response({"title": "Review the sensor layout"})
                if row["schema"] == "vance_tasks_draft"
                else Response({"reply": "Ordinary conversation.", "action": None})
            )
        try:
            result = original_stream(endpoint, request, *args, **kwargs)
            raw = json.loads(result.body.decode("utf8"))
            row["actual_content"] = raw["choices"][0]["message"]["content"]
            return result
        except ProviderError as e:
            row["error"] = e.code
            raise

    try:
        with model_context as model, patch.object(reasoning, "_stream_local", side_effect=traced):
            f = TasksCreateWorkflow()
            f.setUp()
            f.session.close()
            f.pilot.reasoner = model
            f.pilot.daily_model_calls = 20
            old_approval = host._approval

            def observe(*args):
                approved = old_approval(*args)
                f.provider.approval = approved
                return approved

            try:
                with (
                    f.provider.server(),
                    patch.object(host, "_approval", side_effect=observe),
                    browser(chrome, output, profile_prefix="vance-task-date-followup-chrome-") as (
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
                        seconds=25,
                    )
                    if js("!document.getElementById('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js(
                        "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))"
                    )
                    until(
                        lambda: js(
                            "document.body.dataset.stage==='room'&&!document.getElementById('send').disabled"
                        )
                    )
                    js(
                        """window.replies=[];window.reviews=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='reply')replies.push(v);if(v.type==='local-review')reviews.push(v)}catch{}});"""
                    )

                    def turn(text):
                        n = js("replies.length")
                        until(lambda: js("!document.getElementById('send').disabled"))
                        js(f"document.getElementById('text').value={json.dumps(text)}")
                        click("#send")
                        until(lambda: js(f"replies.length>{n}"), seconds=50)
                        return js("replies.at(-1)")

                    def displayed(text):
                        with f.store.read_db() as db:
                            return (
                                db.execute(
                                    "SELECT 1 FROM messages WHERE role='assistant' AND content=?", (text,)
                                ).fetchone()
                                is not None
                            )

                    first = turn(QUESTION)
                    assert (
                        first["text"] == studio_tasks_draft.DATE_QUESTION
                        and not streams
                        and "tasks_create_draft" not in first
                    )
                    until(lambda: displayed(studio_tasks_draft.DATE_QUESTION), seconds=10)
                    shot("01-displayed-question-no-model")
                    mark("actual-presented-date-question-no-model")
                    f.now += 1
                    expected = (
                        datetime.fromtimestamp(f.now, timezone.utc).date() + timedelta(days=1)
                    ).isoformat()
                    before = time.monotonic()
                    second = turn("Actually, use tomorrow.")
                    assert second.get("tasks_create_draft"), second
                    draft = second["tasks_create_draft"]
                    assert (
                        draft["due_date"] == expected
                        and "sensor" in draft["title"].casefold()
                        and "review" in draft["title"].casefold()
                    )
                    assert (
                        len(streams) == 1
                        and streams[0]["history"] == [QUESTION, "Actually, use tomorrow."]
                        and not f.provider.calls
                    )
                    until(
                        lambda: js(
                            "!document.getElementById('studio-tasks-create-draft').hidden&&!document.getElementById('studio-tasks-create-draft-edit').disabled"
                        )
                    )
                    shot("02-natural-next-turn-exact-date-draft")
                    mark(
                        "exact-next-turn-one-local-model-draft",
                        title=draft["title"],
                        date=expected,
                        model_ms=second["timing"]["model_ms"],
                        wall_ms=(time.monotonic() - before) * 1000,
                    )
                    click("#studio-tasks-create-draft-edit")
                    until(lambda: js("!!document.querySelector('#studio-tasks-create-entry-panel select')"))
                    args = {
                        "tasklist_id": LIST,
                        "title": "Review revised sensor layout",
                        "due_date": expected,
                    }
                    assert js("document.querySelector('#studio-tasks-create-entry-panel select').value==='' ")
                    js(
                        f"""(()=>{{const r=document.getElementById('studio-tasks-create-entry-panel');r.querySelector('select').value={json.dumps(LIST)};r.querySelector('textarea').value={json.dumps(args["title"])};for(const e of [r.querySelector('select'),r.querySelector('textarea')])e.dispatchEvent(new Event('input',{{bubbles:true}}));}})()"""
                    )
                    js(
                        "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).find(b=>b.textContent==='Preview exact task').click()"
                    )
                    until(
                        lambda: js(
                            "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).some(b=>b.textContent==='Request exact review')"
                        )
                    )
                    js(
                        "Array.from(document.querySelectorAll('#studio-tasks-create-entry-panel button')).find(b=>b.textContent==='Request exact review').click()"
                    )
                    until(
                        lambda: js(
                            "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                        )
                    )
                    review = js("reviews.at(-1).review")
                    action = review["action_id"]
                    assert review["arguments"] == args and not f.provider.calls
                    click(".action-controls button.primary")
                    until(lambda: f.store.task(action)["state"] == "verified")
                    assert (
                        f.provider.methods() == ["GET", "GET", "POST", "GET", "GET", "GET"]
                        and f.provider.created[TASK]["title"] == args["title"]
                    )
                    mark("owner-review-one-exact-insert", methods=f.provider.methods())
                    if not use_native:
                        # Explicit retirement frame stands in for browser hidden
                        # lifecycle; production V8 tests cover delayed ACK races.
                        third = turn(QUESTION)
                        assert third["text"] == studio_tasks_draft.DATE_QUESTION
                        until(lambda: js("replies.length>=3"))
                        js(
                            f"ws.send(JSON.stringify({{type:'studio-tasks-draft-followup-retire',generation:{third['generation']}}}))"
                        )
                        fourth = turn("Tomorrow.")
                        assert (
                            "tasks_create_draft" not in fourth
                            and fourth["text"] == studio_tasks_draft.STALE_DATE_QUESTION
                            and len(streams) == 1
                        )
                        assert len(f.provider.calls) == 6
                        mark("retired-generation-cannot-reuse-question")
                    click("#leave")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Session ended'"
                        )
                    )
            finally:
                f.doCleanups()
        mark("closed", complete=True)
    finally:
        if fixture is not None:
            fixture.close()
        report["streams"] = streams
        (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--native", action="store_true")
    a = p.parse_args()
    if a.native:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        try:
            if warm_host_active(studio.STUDIO / "warm-model"):
                raise studio.StudioError("warm-model-running")
            run(a.chrome, a.output, True)
        finally:
            lock.close()
    else:
        run(a.chrome, a.output, False)
