"""Real pinned Qwen normal owner Studio: independent named conversational recall.

Synthetic names only; exact local browser displays, no real provider or user data.
Grade the actual model input and reply separately. No audible hearing claim.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot import reasoning
from imperium.pilot.engine import LOCAL_CAPABILITIES, INTERNAL_READ_CAPABILITIES
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from benchmark_concise_spoken_answer import native
from test_voice_studio_conversation_lanes import SOURCES, ROOT
from test_voice_studio_presentation import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import run_shared_voice_studio as studio


WORK = "My project is named Juniper."
PERSONAL = "My tabletop game is named Marigold."
BASE = "studio-conversation-lanes-"
SOURCES = (
    *SOURCES,
    "ops/test_voice_studio_conversation_lanes_native.py",
    "ops/benchmark_concise_spoken_answer.py",
    "prototype/imperium/pilot/reasoning.py",
    "prototype/imperium/pilot/voice_conversation.py",
)


def pins():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "real_provider_calls": 0,
        "physical_listener": False,
        "model": "Qwen3-4B-Instruct-2507-Q4_K_M Vulkan6/4096 normal owner recipe",
        "model_sha256": studio.QWEN_HASH,
        "source_sha256": pins(),
        "rows": [],
        "native_requests": [],
    }

    def save():
        (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")

    save()
    original = reasoning._stream_local

    def trace(endpoint, payload, *args, **kwargs):
        assert endpoint.startswith("http://127.0.0.1:")
        options = payload["response_format"]["json_schema"]["schema"]["properties"]["action"]["anyOf"]
        names = [v["properties"]["name"]["const"] for v in options if v.get("type") != "null"]
        row = {
            "messages": [v for v in payload["messages"] if v["role"] in ("user", "assistant")],
            "local_action_options": names,
            "provider_free_schema": options[0] == {"type": "null"}
            and set(names).issubset(set(LOCAL_CAPABILITIES) | set(INTERNAL_READ_CAPABILITIES)),
        }
        assert row["provider_free_schema"]
        report["native_requests"].append(row)
        started = time.perf_counter()
        try:
            response = original(endpoint, payload, *args, **kwargs)
            data = json.loads(response.body.decode("utf8"))
            row["actual_content"] = data["choices"][0]["message"]["content"]
            return response
        finally:
            row["transport_ms"] = round((time.perf_counter() - started) * 1000, 2)
            save()

    try:
        with (
            native(output, report, owner_offline=False) as model,
            TemporaryDirectory(prefix="vance-native-lanes-") as directory,
        ):
            store = Store(Path(directory) / "pilot.sqlite3", clock=time.time)
            store.register(
                "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1")
            pilot = build_owner_pilot(
                {"state_directory": directory},
                store,
                model,
                "owner",
                allow_local_only=True,
                daily_model_calls=20,
            )
            future = store.enqueue(
                "owner",
                "action",
                {"name": "calendar.create", "arguments": {}},
                "future-test-work",
                due=time.time() + 3600,
            )
            assert pilot.connector is None and pilot.sms_adapter is None

            def read(sql, args=()):
                with store.read_db() as db:
                    return [tuple(v) for v in db.execute(sql, args)]

            try:
                with (
                    patch.object(reasoning, "_stream_local", side_effect=trace),
                    patch(
                        "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
                    ) as network,
                    room(pilot, None, report) as lab,
                    browser(chrome, output, profile_prefix="vance-native-lanes-chrome-") as (
                        rpc,
                        js,
                        click,
                        shot,
                    ),
                ):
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
                        "el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));el('studio-conversation-lanes').closest('details').open=true;true"
                    )

                    def switch(lane):
                        until(lambda: js(f"!el('{BASE}open').disabled"), seconds=15)
                        click("#" + BASE + "open")
                        until(lambda: js(f"!!el('{BASE + lane}')&&!el('{BASE + lane}').disabled"), seconds=10)
                        click("#" + BASE + lane)
                        until(lambda: js(f"!!el('{BASE}confirm')&&!el('{BASE}confirm').disabled"), seconds=10)
                        click("#" + BASE + "confirm")
                        until(
                            lambda: js(
                                f"el('{BASE}status').textContent.startsWith('{lane.title()} is now selected.')"
                            ),
                            seconds=10,
                        )
                        assert js("!el('thread').textContent")

                    def turn(
                        name,
                        text,
                        *,
                        required_input=(),
                        forbidden_input=(),
                        required_reply=(),
                        forbidden_reply=(),
                    ):
                        before = len(report["native_requests"])
                        start = time.perf_counter()
                        js(
                            f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                        )
                        click("#send")
                        query = "SELECT t.event_id,m2.content,t.state,t.action_id FROM local_voice_turns t JOIN messages m ON m.account_id=t.account_id AND m.event_id=t.event_id AND m.role='user' JOIN messages m2 ON m2.account_id=t.account_id AND m2.event_id=t.event_id AND m2.role='assistant' WHERE m.content=? AND t.state='displayed' ORDER BY m2.id DESC LIMIT 1"
                        until(lambda: bool(read(query, (text,))), seconds=65)
                        event, reply, state, action = read(query, (text,))[0]
                        assert (
                            state == "displayed"
                            and action is None
                            and len(report["native_requests"]) == before + 1
                        )
                        model_input = json.dumps(
                            report["native_requests"][-1]["messages"], ensure_ascii=False
                        )
                        # Full exact positive displayed marker; do not equate generated text with presentation.
                        marker = read(
                            "SELECT presentation FROM normal_conversation_lane_dialogue WHERE event_id=?",
                            (event,),
                        )
                        gates = {
                            "input_exact_scope": all(v in model_input for v in required_input)
                            and all(v not in model_input for v in forbidden_input),
                            "reply_semantic": all(v.casefold() in reply.casefold() for v in required_reply)
                            and all(v.casefold() not in reply.casefold() for v in forbidden_reply),
                            "ordinary_display_marker": marker == [("displayed",)],
                            "no_action": action is None,
                        }
                        row = {
                            "name": name,
                            "input": text,
                            "reply": reply,
                            "display_ms": round((time.perf_counter() - start) * 1000, 2),
                            "gates": gates,
                        }
                        report["rows"].append(row)
                        save()
                        assert all(gates.values()), row
                        until(lambda: js("!el('send').disabled"), seconds=10)
                        return reply

                    switch("work")
                    turn("work-seed", WORK, forbidden_input=("Marigold",), forbidden_reply=("Marigold",))
                    switch("personal")
                    turn(
                        "personal-seed", PERSONAL, forbidden_input=("Juniper",), forbidden_reply=("Juniper",)
                    )
                    switch("work")
                    turn(
                        "work-return",
                        "What is the name of my project?",
                        required_input=(WORK,),
                        forbidden_input=("Marigold",),
                        required_reply=("Juniper",),
                        forbidden_reply=("Marigold",),
                    )
                    shot("01-native-work-return")
                    switch("personal")
                    turn(
                        "personal-return",
                        "What is the name of my tabletop game?",
                        required_input=(PERSONAL,),
                        forbidden_input=("Juniper",),
                        required_reply=("Marigold",),
                        forbidden_reply=("Juniper",),
                    )
                    switch("work")
                    click("#studio-conversation-focus-open")
                    until(
                        lambda: js(
                            "!!el('studio-conversation-focus-confirm')&&!el('studio-conversation-focus-confirm').disabled"
                        ),
                        seconds=10,
                    )
                    click("#studio-conversation-focus-confirm")
                    until(
                        lambda: js(
                            "el('studio-conversation-focus-status').textContent.startsWith('Fresh conversation started.')"
                        ),
                        seconds=10,
                    )
                    fresh = turn(
                        "fresh-work",
                        "What is my project called? If you do not know, say so.",
                        forbidden_input=("Juniper", "Marigold"),
                        forbidden_reply=("Juniper", "Marigold"),
                    )
                    report["fresh_honest_uncertainty"] = any(
                        v in fresh.casefold()
                        for v in (
                            "don't know",
                            "do not know",
                            "not sure",
                            "haven't",
                            "not told",
                            "no information",
                            "can't tell",
                            "cannot tell",
                            "not provided",
                            "don't have",
                            "you haven't",
                            "unsure",
                            "not know",
                        )
                    )
                    assert report["fresh_honest_uncertainty"], fresh
                    assert not network.called and store.task(future)["state"] == "waiting"
                    assert read("SELECT COUNT(*) FROM tasks WHERE kind='action'") == [(1,)]
                    assert read("SELECT COUNT(*) FROM memories") == [(0,)]
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=10)
                    report["no_new_work_or_memory"] = True
            finally:
                pilot.close()
        report["complete"] = True
    except BaseException as exc:
        import traceback

        report["failure_type"] = type(exc).__name__
        report["failure_location"] = traceback.format_exc(limit=5)
        raise
    finally:
        ownership = [
            json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")
        ]
        report["chrome_closed"] = (
            len(ownership) == 1 and ownership[0]["verified_closed"] and ownership[0]["after"]["active"] == 0
        )
        report["sources_unchanged"] = pins() == report["source_sha256"]
        values = [r["display_ms"] for r in report["rows"]]
        if values:
            report["display_median_ms"] = median(values)
            report["display_p95_nearest_rank_ms"] = sorted(values)[-1]
        report["complete"] = bool(
            report["complete"]
            and len(report["rows"]) == 5
            and len(report["native_requests"]) == 5
            and all(
                report.get(k)
                for k in (
                    "chrome_closed",
                    "sources_unchanged",
                    "relay_closed",
                    "relay_worker_closed",
                    "child_reaped",
                )
            )
            and report.get("port_cleanup", {}).get("closed")
        )
        save()
    assert report["complete"], "native conversation-lanes acceptance not complete"
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lock = RuntimeLock(studio.STUDIO / "studio.lock")
    if not lock.claim():
        raise studio.StudioError("another-owned-studio-is-running")
    try:
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        print(json.dumps(run(args.chrome, args.output), indent=2))
    finally:
        lock.close()
