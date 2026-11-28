"""Actual disposable Chrome offline public reference reply/receipt fixture.

No native model, speaker, microphone, owner data or provider. The model
fixture is used only for the unchanged out-of-scope control route.
"""

import argparse
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from imperium.pilot.offline_reference_projection import answer, ROUTE
from imperium.pilot.offline_science_reference import TOPICS
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from test_pilot_reply_evidence import Model
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


NOW = "2026-11-28T19:00:00Z"
STALE = "2027-11-29T19:00:00Z"
REPAIR = "what is the capital of canada i meant australia tell me the capital and one thing about the city"
QUERIES = (
    REPAIR,
    "What's Canada's capital?",
    "Tell me one fact about Paris, France.",
    "Which city is the capital of Argentina? Give me one fact about the city.",
    "What is the capital of Kenya, actually Japan instead? Tell me one fact about the city.",
    "Tell me one interesting thing about the capital of Kenya.",
    "What is the capital of Norway?",
)
OBSERVE = r"""(()=>{
  const Native=window.WebSocket;window.qaReference={replies:[],sentAt:null};
  window.WebSocket=class extends Native {
    constructor(...args){super(...args);this.addEventListener('message',({data})=>{
      if(typeof data!=='string')return;const m=JSON.parse(data);
      if(m.type==='reply')qaReference.replies.push({text:m.text,action:m.action_id??null,generation:m.generation,
        sources:m.timing?.fact_sources??null,path:m.timing?.planning_path??null,model_ms:m.timing?.model_ms??null,
        elapsed_ms:qaReference.sentAt===null?null:performance.now()-qaReference.sentAt});
    });}
    send(data){if(typeof data==='string'&&JSON.parse(data).type==='text')qaReference.sentAt=performance.now();return super.send(data);}
  };
})()"""


def run(chrome, output, *, expect_source_details=False, science=False):
    queries = (
        tuple("Saved science reference on " + topic.aliases[0] for topic in TOPICS)
        + ("Saved science reference on photosynthesis",)
        if science
        else QUERIES
    )
    primary = "Saved science reference on sky color" if science else REPAIR
    control_query = "Why is the sky blue?" if science else "What is the capital of Canada and Australia?"
    private_query = "Saved science reference on gravity" if science else "What is the capital of Kenya?"
    private_marker = "shorter visible wavelengths" if science else "Walter Burley Griffin"
    output.mkdir(parents=True, exist_ok=False)
    report = {"completed": False, "physical_audio": False, "native_model": False, "rows": []}
    with TemporaryDirectory(prefix="vance-reference-browser-") as folder:
        now = [datetime.fromisoformat(NOW.replace("Z", "+00:00")).timestamp()]
        store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: now[0])
        store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        model = Model()
        model.plan = {"action": None, "reply": "Ordinary model control fixture."}
        with (
            patch(
                "imperium.pilot.studio_owner.build_read_services",
                side_effect=AssertionError("provider constructor"),
            ),
            patch(
                "imperium.pilot.studio_owner.EncryptedTokenStore", side_effect=AssertionError("provider key")
            ),
        ):
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                model,
                "owner",
                allow_local_only=True,
                offline=True,
                daily_model_calls=20,
            )
        try:
            with (
                patch("requests.Session.send", side_effect=AssertionError("provider request")) as http,
                browser(chrome, output, profile_prefix="vance-offline-reference-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

                def connect(lab):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=20,
                    )
                    click("#setup-skip")
                    js("el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))")
                    until(
                        lambda: js(
                            "el('studio-account-note').textContent.includes('offline')&&el('studio-read-connections').hidden"
                        )
                    )

                def send(text):
                    until(lambda: js("!el('send').disabled"))
                    count = js("qaReference.replies.length")
                    js(f"el('text').value={json.dumps(text)}")
                    click("#send")
                    until(lambda: js(f"qaReference.replies.length==={count + 1}"), seconds=15)
                    return js("qaReference.replies.at(-1)")

                def check_reference(query, instant):
                    row = send(query)
                    expected = answer(query, {}, channel="voice", now=instant)
                    assert row["text"] == expected.text and row["sources"] == list(expected.sources)
                    assert row["action"] is None and row["path"] == ROUTE and row["model_ms"] == 0
                    until(lambda: js(f"el('thread').textContent.includes({json.dumps(expected.text)})"))
                    if expect_source_details:
                        # The separate UI renderer supplies current receipt details.
                        until(lambda: js("!el('offline-reference-sources').hidden"))
                        assert js(
                            f"el('offline-reference-sources').textContent.includes({json.dumps(expected.sources[0]['reviewed_on'])})"
                        )
                        for fact in expected.sources[0]["facts"]:
                            assert js(
                                f"Array.from(el('offline-reference-sources').querySelectorAll('a')).some(a=>a.href==={json.dumps(fact['url'])})"
                            )
                        assert js(
                            f"el('offline-reference-sources').querySelectorAll('a').length==={len(expected.sources[0]['facts'])}"
                        )
                    report["rows"].append(row)

                with room(pilot) as lab:
                    connect(lab)
                    for query in queries:
                        check_reference(query, NOW)
                    assert model.calls == 0
                    if science:
                        index = send("List saved science references")
                        assert index["sources"] == [] and index["model_ms"] == 0 and model.calls == 0
                        assert "floating ice" in index["text"]
                        assert js("el('offline-reference-sources').hidden")
                    # Covered current receipt then scope change must retire it.
                    check_reference(primary, NOW)
                    screenshot("offline-reference-covered")
                    if expect_source_details:
                        click("#offline-reference-sources summary")
                        assert js("el('offline-reference-sources').open")
                        screenshot("offline-reference-exact-sources")
                        # Simulated visibility event, not an actual owner window.
                        js(
                            "Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));delete document.hidden"
                        )
                        assert js(
                            "el('offline-reference-sources').hidden&&el('offline-reference-list').children.length===0"
                        )
                        check_reference(primary, NOW)
                    click("#stop")
                    until(lambda: js("el('status').textContent.includes('Paused')"))
                    if expect_source_details:
                        assert js("el('offline-reference-sources').hidden")
                    assert model.calls == 0
                    check_reference(primary, NOW)
                    control = send(control_query)
                    assert control["sources"] is None and model.calls == 1
                    if expect_source_details:
                        assert js("el('offline-reference-sources').hidden")
                    check_reference(primary, NOW)
                    send("Company on personal")
                    if expect_source_details:
                        assert js("el('offline-reference-sources').hidden")
                    assert js(f"!el('thread').textContent.includes({json.dumps(private_marker)})")
                    private = send(private_query)
                    assert private["sources"] is None and model.calls == 2
                    assert model.contexts[-1]["conversation_mode"] == "company"
                    send("Company off")
                    check_reference(primary, NOW)
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                    if expect_source_details:
                        assert js("el('offline-reference-sources').hidden")
                # Fresh session with a deliberately aged reference clock.
                now[0] = datetime.fromisoformat(STALE.replace("Z", "+00:00")).timestamp()
                with room(pilot) as lab:
                    connect(lab)
                    check_reference(primary, STALE)
                    screenshot("offline-reference-stale")
                    assert model.calls == 2
                    if expect_source_details:
                        click("#priority")
                        until(lambda: js("el('offline-reference-sources').hidden"))
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                assert not http.called
            with store.read_db() as db:
                assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                assert db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0] == 0
                assert (
                    db.execute("SELECT COUNT(*) FROM usage WHERE provider='reasoning-tokens'").fetchone()[0]
                    == 2
                )
            report["completed"] = True
            report["source_details_verified"] = expect_source_details
            report["science_pack"] = science
            report["model_control_calls"] = model.calls
        finally:
            pilot.close()
            markers = [
                json.loads(path.read_text(encoding="utf-8"))
                for path in output.glob("browser-ownership-*.json")
            ]
            report["chrome_owned_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
            report["completed"] = report["completed"] and report["chrome_owned_closed"]
            (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["completed"]
    print(json.dumps({key: value for key, value in report.items() if key != "rows"}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--source-details", action="store_true")
    parser.add_argument("--science", action="store_true")
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    run(args.chrome, args.out, expect_source_details=args.source_details, science=args.science)
