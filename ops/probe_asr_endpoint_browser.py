"""Actual isolated Chrome fake microphone -> production Studio -> Vosk.

A/B only the endpoint policy, against the same synthetic PCM and frozen
Studio build. The reply is a controlled fixture, not model evidence. No owner
account, real microphone, external provider, credentials, or audio upload.
"""

from __future__ import annotations

import argparse
from contextlib import suppress
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import threading
import types
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler
import wave

from websockets.sync.client import connect
from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.store import Store

from probe_asr_endpoint_quality import (
    CASES,
    RATE,
    ROOT,
    SOURCE_PATH,
    create_case,
    old_policy,
    read_synthetic,
    sha,
)
from probe_shared_voice_studio import CDP, CHROME, wait_for


VOICE = "Microsoft David Desktop"
SELECTED = ("ordinary-finished", "long-if-gap", "long-please-gap", "existing-hesitation")
OBSERVE = """
window.qaEndpoint={events:[]};
const Socket=WebSocket;
window.WebSocket=class extends Socket {
  constructor(url,...args){super(url,...args);
    if(String(url).endsWith('/session'))this.addEventListener('message',e=>{
      if(typeof e.data!=='string')return;
      const v=JSON.parse(e.data);
      if(v.type==='end-decision')qaEndpoint.events.push({event:'decision',at:performance.now(),finish:v.finish,reason:v.reason,required_ms:v.required_silence_ms});
      if(v.type==='transcript'&&v.final)qaEndpoint.events.push({event:'final',at:performance.now(),text:v.text});
      if(v.type==='capture-error')qaEndpoint.events.push({event:'error',code:v.code});
    });
  }
  send(value){
    if(typeof value==='string'){
      const v=JSON.parse(value);
      if(v.type==='mic-start'||v.type==='mic-finish')qaEndpoint.events.push({event:v.type,at:performance.now()});
    }
    return super.send(value);
  }
};
"""


def source_policy():
    source = (ROOT / SOURCE_PATH).read_bytes()
    module = types.ModuleType("imperium.pilot._endpoint_candidate_fixture")
    module.__package__ = "imperium.pilot"
    exec(compile(source, SOURCE_PATH, "exec"), module.__dict__)
    return module.EndpointPolicy, sha(source)


def prepare_corpus(corpus, output):
    plan = json.loads((corpus / "render-plan.json").read_text(encoding="utf-8"))
    parts = {
        (job["voice"], job["parts"][0]["text"]): read_synthetic(corpus / "corpus" / job["file"])
        for job in plan["jobs"]
        if job["voice"] == VOICE
    }
    rows = []
    for case in (item for item in CASES if item.name in SELECTED):
        pcm, left_end, right_start, speech_end = create_case(parts, case, VOICE, "clean")
        # One second lead silence gives Chrome capture/worklet time to settle.
        fake = output / f"{case.name}.wav"
        with wave.open(str(fake), "wb") as wave_file:
            wave_file.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            wave_file.writeframes(bytes(RATE * 2) + pcm)
        rows.append((case, fake, sha(fake.read_bytes()), left_end, right_start, speech_end))
    return rows


def run_browser(chrome, lab, fake):
    with TemporaryDirectory(prefix="vance-endpoint-chromium-", ignore_cleanup_errors=True) as profile:
        command = [
            str(chrome),
            "--headless=new",
            "--no-first-run",
            "--disable-background-networking",
            "--disable-component-update",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            f"--use-file-for-fake-audio-capture={fake}%noloop",
            "--mute-audio",
            "--remote-debugging-port=0",
            f"--user-data-dir={profile}",
            "about:blank",
        ]
        process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            active = Path(profile) / "DevToolsActivePort"
            wait_for(active.exists, 20, "Chrome not ready")
            port = int(active.read_text().splitlines()[0])
            opener = build_opener(ProxyHandler({}))
            with opener.open(f"http://127.0.0.1:{port}/json/list", timeout=3) as response:
                pages = json.load(response)
            debug_url = next(page["webSocketDebuggerUrl"] for page in pages if page["type"] == "page")
            with connect(debug_url, proxy=None, max_size=8 * 1024 * 1024) as wire:
                cdp = CDP(wire)
                cdp.rpc("Page.enable")
                cdp.rpc("Runtime.enable")
                cdp.rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)
                cdp.rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                wait_for(
                    lambda: cdp.evaluate(
                        "document.querySelector('#send')&&!document.querySelector('#send').disabled"
                    ),
                    30,
                    "Studio handshake",
                )
                cdp.evaluate("document.querySelector('#setup-skip').click();true")
                wait_for(
                    lambda: cdp.evaluate("!document.querySelector('#mic').disabled"), 20, "Recognizer ready"
                )
                cdp.evaluate(
                    "document.querySelector('#auto').checked=true;document.querySelector('#barge').checked=false;document.querySelector('#speak').checked=false;true"
                )
                cdp.click("#mic")
                wait_for(
                    lambda: cdp.evaluate("qaEndpoint.events.some(e=>e.event==='final'||e.event==='error')"),
                    20,
                    "Automatic end or capture failure",
                )
                events = cdp.evaluate("qaEndpoint.events")
                assert not any(event["event"] == "error" for event in events), events
                assert len([event for event in events if event["event"] == "final"]) == 1
                assert len([event for event in events if event["event"] == "mic-finish"]) == 1
                assert any(event.get("finish") is True for event in events if event["event"] == "decision")
                wait_for(
                    lambda: cdp.evaluate(
                        "document.querySelector('#thread').textContent.includes('Fixture voice captured.')"
                    ),
                    10,
                    "Fixture local reply",
                )
                state = cdp.evaluate("document.querySelector('#status').textContent")
                cdp.evaluate("document.querySelector('#leave').click();true")
                return events, state
        finally:
            process.terminate()
            with suppress(subprocess.TimeoutExpired):
                process.wait(4)
            if process.poll() is None:
                process.kill()
                process.wait(3)


def run_trial(chrome, model, fake, policy):
    with TemporaryDirectory(prefix="vance-endpoint-browser-db-") as directory:
        store = Store(Path(directory) / "fixture.sqlite3")
        store.register("fixture", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
        store.set_provisioned("fixture", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='fixture'")
        pilot = Pilot(store, reasoner=None, sms_adapter=None, daily_model_calls=0)
        lab = BrowserVoiceLab(pilot, "fixture", port=0, lifetime=90, model=model)
        with (
            patch("imperium.pilot.local_voice.EndpointPolicy", policy),
            patch("imperium.pilot.local_voice.respond", return_value=("Fixture voice captured.", None)),
            patch(
                "requests.Session.send", side_effect=AssertionError("external request forbidden")
            ) as outbound,
            serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server,
        ):
            lab.port = server.socket.getsockname()[1]
            lab.origin = f"http://127.0.0.1:{lab.port}"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                try:
                    events, state = run_browser(chrome, lab, fake)
                except Exception as exc:
                    cleanup_complete = lab.idle.wait(5)
                    with store.read_db() as db:
                        counts = {
                            table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                            for table in ("tasks", "usage", "messages")
                        }
                    assert not outbound.called and not counts["tasks"] and not counts["usage"]
                    raise RuntimeError(
                        json.dumps(
                            {
                                "fixture_failure": str(exc),
                                "cleanup_complete": cleanup_complete,
                                "recognizer": lab.recognition_stats,
                                "capture": lab.capture_stats,
                                "endpoint": lab.endpoint_stats,
                                "rows": counts,
                                "external_requests": 0,
                            }
                        )
                    ) from exc
                assert lab.idle.wait(5), "fixture cleanup incomplete"
                history = store.history("fixture")
                user = next(message["content"] for message in history if message["role"] == "user")
                final = next(event["text"] for event in events if event["event"] == "final")
                assert user == final
                with store.read_db() as db:
                    assert db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
                    assert db.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == 0
                assert not outbound.called
                start = next(event["at"] for event in events if event["event"] == "mic-start")
                finish = next(event["at"] for event in events if event["event"] == "mic-finish")
                return {
                    "events": events,
                    "final_transcript": final,
                    "browser_start_to_finish_ms": finish - start,
                    "final_presented_state": state,
                    "endpoint": lab.endpoint_stats,
                    "cleanup": lab.cleanup_stats,
                    "model_calls": 0,
                    "external_requests": 0,
                    "external_tasks": 0,
                }
            finally:
                server.shutdown()
                thread.join(5)
                assert not thread.is_alive()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chrome", type=Path, default=CHROME)
    parser.add_argument("--vosk", type=Path, default=ROOT / ".vance/assets/vosk-model-small-en-us-0.15")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(args.vosk))
    baseline, baseline_hash = old_policy()
    candidate, candidate_hash = source_policy()
    assert baseline_hash != candidate_hash
    # The imported production Studio may be a frozen source tree or wheel.
    # Record exact assets rather than pretending a different build was used.
    from importlib.resources import files

    asset_hashes = {
        name: sha(files("imperium.pilot").joinpath("voice_lab", name).read_bytes())
        for name in ("voice.js", "capture.js", "index.html", "studio.js")
    }
    rows = []
    for case, fake, digest, left_end, right_start, speech_end in prepare_corpus(args.corpus, args.output):
        row = {
            "name": case.name,
            "reference": (case.before + " " + case.after).strip(),
            "sha256": digest,
            "artificial_gap_ms": case.gap_ms,
            "source_end_ms_after_lead_silence": speech_end / 16,
        }
        for name, policy in (("baseline", baseline), ("candidate", candidate)):
            try:
                row[name] = run_trial(args.chrome, model, fake.resolve(), policy)
            except Exception as exc:
                (args.output / "failure.json").write_text(
                    json.dumps(
                        {
                            "case": case.name,
                            "policy": name,
                            "reason": str(exc),
                            "completed": rows,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                raise
        rows.append(row)
        print(
            json.dumps(
                {
                    "name": case.name,
                    "baseline": row["baseline"]["final_transcript"],
                    "candidate": row["candidate"]["final_transcript"],
                }
            ),
            flush=True,
        )
        with (args.output / "completed.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")
    report = {
        "evidence": "Actual muted Chromium fake local microphone, production Studio/worklet and WebSocket, real Vosk. Only policy varies; controlled response, no human audio or model/provider proof.",
        "imported_asset_sha256": asset_hashes,
        "baseline_policy_sha256": baseline_hash,
        "candidate_policy_sha256": candidate_hash,
        "rows": rows,
        "spend": 0,
    }
    (args.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
