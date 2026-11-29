"""Measure actual pinned Pocket speech for exact local clock/date turns.

Browser timing uses synthetic owner input and real native speech. No model,
provider, microphone, carrier, listening subject or intelligibility claim.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import statistics
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import PocketSpeech
from imperium.pilot.pocket_voice_catalog import STOCK_VOICES, StockVoiceBank, installed_voices
from imperium.pilot.store import Store
from probe_sealed_dialogue_prefetch import serve_pocket
from run_shared_voice_studio import PRIVATE, POCKET_VOICE, socket_closed
from test_voice_studio_presentation import INSTRUMENT, room, journal
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "ops/test_voice_studio_clock_native.py",
    "prototype/imperium/pilot/quick_replies.py",
    "prototype/imperium/pilot/profiles.py",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/voice_conversation.py",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "prototype/imperium/pilot/voice_lab/speech-stream.js",
    "prototype/imperium/pilot/voice_lab/speech-worklet.js",
)
INSTRUMENT_CLOCK = (
    INSTRUMENT
    + r""";
(()=>{
 const Native=window.WebSocket;qa.clockFrames=[];
 window.WebSocket=class extends Native{
   constructor(...args){super(...args);if(this.media)return;
    this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const m=JSON.parse(data);
      if(m.type==='reply')qa.clockFrames.push({generation:m.generation,at:performance.now(),text:m.text,timing:m.timing,action:m.action_id??null});});
   }
 };
})()
"""
)


class NoModel:
    def __init__(self):
        self.calls = 0

    def respond(self, **_):
        self.calls += 1
        raise AssertionError("Clock answer attempted model inference")


def hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def summary(values):
    return {
        "n": len(values),
        "median_ms": round(statistics.median(values), 2),
        "p95_ms": round(sorted(values)[-1], 2),
    }


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "physical_listener": False,
        "intelligibility_verified": False,
        "real_provider_calls": 0,
        "spend": 0,
        "source_sha256": hashes(),
        "rows": [],
        "latency_definition": "browser synthetic text submit to actual native Pocket streamed PCM first rendered signal; not end-of-microphone or intelligible audio",
    }
    assets = installed_voices(PRIVATE, POCKET_VOICE)
    assert set(assets) == set(STOCK_VOICES)
    model = NoModel()
    pocket_port = None
    try:
        with TemporaryDirectory(prefix="vance-native-clock-") as directory, StockVoiceBank(assets) as bank:
            clock = datetime(2026, 11, 18, 3, 15, tzinfo=timezone.utc).timestamp()
            store = Store(Path(directory) / "pilot.sqlite3", clock=lambda: clock)
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot = Pilot(store, reasoner=model, sms_adapter=None, daily_model_calls=0, capabilities={})
            try:
                with serve_pocket(threading.Event()) as port:
                    pocket_port = port
                    renderer = PocketSpeech(port, stock_bank=bank)
                    renderer.render("Ready.", current=lambda: True)
                    with (
                        room(pilot, renderer, report) as lab,
                        patch(
                            "requests.Session.send", side_effect=AssertionError("external provider")
                        ) as outbound,
                        browser(chrome, output, profile_prefix="vance-clock-native-chrome-") as (
                            rpc,
                            js,
                            click,
                            screenshot,
                        ),
                    ):
                        rpc("Page.addScriptToEvaluateOnNewDocument", source=INSTRUMENT_CLOCK)
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            ),
                            seconds=25,
                        )
                        click("#setup-skip")
                        until(lambda: js("!!neuralKey&&el('speak').checked"), seconds=15)
                        rpc(
                            "Runtime.evaluate",
                            expression="window.VancePcmSpeech.prepare()",
                            userGesture=True,
                            returnByValue=True,
                        )
                        until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)
                        for query, expected, zone in [
                            (
                                "What time is it in Chicago?",
                                "9:15 PM Central Standard Time",
                                "America/Chicago",
                            ),
                            ("What day is it?", "Tuesday, November 17, 2026", "America/Chicago"),
                            ("What's the time in UTC?", "3:15 AM UTC", "UTC"),
                            (
                                "Could you tell me what time it is?",
                                "9:15 PM Central Standard Time",
                                "America/Chicago",
                            ),
                            ("What date is it in UTC?", "Wednesday, November 18, 2026", "UTC"),
                            (
                                "What time is it in Chicago right now?",
                                "9:15 PM Central Standard Time",
                                "America/Chicago",
                            ),
                        ]:
                            until(lambda: js("!pending&&!replyIsPlaying()&&!el('send').disabled"), seconds=20)
                            first = js(
                                "({frames:qa.clockFrames.length,events:qa.events.length,nodes:qa.nodes.length,media:qa.media.length,buffered:qa.buffered,installed:qa.installed})"
                            )
                            js(f"el('text').value={json.dumps(query)};true")
                            click("#send")
                            until(lambda: js("qa.clockFrames.length") > first["frames"], seconds=12)
                            frame = js("qa.clockFrames.at(-1)")
                            gen = frame["generation"]
                            assert expected in frame["text"] and frame["action"] is None
                            assert frame["timing"]["model_ms"] == 0 and frame["timing"][
                                "reply_route"
                            ].startswith("vance-host-clock-v3:")
                            assert frame["timing"]["fact_sources"][0]["timezone"] == zone
                            until(
                                lambda: any(
                                    row["generation"] == gen and row["state"] == "played"
                                    for row in journal(store, lab.session.id)["turns"]
                                ),
                                seconds=30,
                            )
                            until(lambda: js("!pending&&!replyIsPlaying()"), seconds=12)
                            observed = js(f"""(()=>({{
                              events:qa.events.slice({first["events"]}),nodes:qa.nodes.slice({first["nodes"]}),
                              media:qa.media.slice({first["media"]}),buffered:qa.buffered,installed:qa.installed
                            }}))()""")
                            assert (
                                observed["buffered"] == first["buffered"]
                                and observed["installed"] == first["installed"]
                            )
                            sends = [
                                e["at"]
                                for e in observed["events"]
                                if e["kind"] == "send-text" and e["text"] == query
                            ]
                            signals = [
                                row["signalAt"] for row in observed["nodes"] if row["signalAt"] is not None
                            ]
                            ends = [
                                row["finished"]["at"]
                                for row in observed["nodes"]
                                if row["finished"] is not None
                            ]
                            assert len(sends) == 1 and signals and ends and observed["media"]
                            assert all(
                                row["frames"] > 0 and row["samples"] > 0 and row["wireEnd"]
                                for row in observed["media"]
                            )
                            row = {
                                "query": query,
                                "reply": frame["text"],
                                "zone": zone,
                                "model_ms": 0,
                                "submit_to_reply_ms": round(frame["at"] - sends[0], 2),
                                "submit_to_first_signal_ms": round(min(signals) - sends[0], 2),
                                "reply_to_first_signal_ms": round(min(signals) - frame["at"], 2),
                                "submit_to_playback_end_ms": round(max(ends) - sends[0], 2),
                                "native_stream_chunks": len(observed["media"]),
                            }
                            assert all(
                                row[key] >= 0
                                for key in (
                                    "submit_to_reply_ms",
                                    "submit_to_first_signal_ms",
                                    "reply_to_first_signal_ms",
                                )
                            )
                            report["rows"].append(row)
                            (output / "report.json").write_text(
                                json.dumps(report, indent=2), encoding="utf-8"
                            )
                        screenshot("native-clock-local-studio")
                        assert model.calls == 0 and not outbound.called and js("qa.requests===0")
                        with store.read_db() as db:
                            assert db.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == 0
                            assert (
                                db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0]
                                == 0
                            )
                        report["native_pcm_playback_complete"] = True
            finally:
                pilot.close()
        report["pocket_closed"] = pocket_port is not None and socket_closed(pocket_port)
        report["benchmarks"] = {
            key: summary([row[key] for row in report["rows"]])
            for key in (
                "submit_to_reply_ms",
                "submit_to_first_signal_ms",
                "reply_to_first_signal_ms",
                "submit_to_playback_end_ms",
            )
        }
        report["complete"] = len(report["rows"]) == 6 and report["pocket_closed"]
    finally:
        report["pocket_closed"] = pocket_port is not None and socket_closed(pocket_port)
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = (
            len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["after"]["active"] == 0
        )
        report["sources_unchanged"] = hashes() == report["source_sha256"]
        report["complete"] = report["complete"] and all(
            report.get(key)
            for key in ("chrome_closed", "relay_closed", "relay_worker_closed", "sources_unchanged")
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["complete"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
