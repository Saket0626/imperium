"""Matched native Pocket sentence repair in actual muted authenticated Studio.

One synthetic fixture reply, original sentence/token planner versus production
planner. No model inference, provider, microphone, or physical listener.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import STOCK_VOICES, StockVoiceBank, installed_voices
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
import probe_pocket_smoothness as pocket
import run_shared_voice_studio as studio
from test_voice_studio_clock_native import INSTRUMENT_ATTRIBUTION, SOURCES
from test_voice_studio_presentation import journal, room
from test_voice_studio_smooth_native import MeasuredPocket
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
PHRASE = "The observation starts at 2:30 p.m. Central time. The reading is 3.14."
BASELINE = ("The observation starts at 2:30 p.", "m. ", "Central time. ", "The reading is 3.", "14.")
REPAIRED = ("The observation starts at 2:30 p.m. Central time. ", "The reading is 3.14.")
QUERIES = (
    "Describe the observatory example.",
    "Describe the observatory sample again.",
    "Read the observatory example aloud.",
)


class FixtureReply:
    def __init__(self):
        self.calls = 0

    def respond(self, **_context):
        self.calls += 1
        return {"reply": PHRASE, "action": None}, {"total_tokens": 0}


def pins():
    files = set(SOURCES) | {
        "ops/test_voice_studio_sentence_parts_native.py",
        "ops/test_voice_sentence_parts.mjs",
        "ops/test_voice_studio_smooth_native.py",
        "ops/probe_pocket_smoothness.py",
        "ops/test_voice_studio_workflow.py",
        "ops/studio_fixture_process.py",
        "prototype/imperium/pilot/engine.py",
        "prototype/imperium/pilot/voice_lab/index.html",
        "prototype/imperium/pilot/voice_lab/studio.js",
        "prototype/imperium/pilot/voice_lab/studio.css",
        "prototype/imperium/pilot/pocket_voice_catalog.py",
        "prototype/imperium/pilot/studio_owner.py",
        "prototype/imperium/pilot/store.py",
    }
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in sorted(files)}


def exercise(lab, renderer, store, chrome, output, report):
    with browser(chrome, output, profile_prefix="vance-sentence-native-chrome-") as (
        rpc,
        js,
        click,
        _screenshot,
    ):
        rpc("Page.addScriptToEvaluateOnNewDocument", source=INSTRUMENT_ATTRIBUTION)
        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
        until(
            lambda: js(
                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
            ),
            seconds=25,
        )
        click("#setup-skip")
        until(lambda: js("studioLocalReview&&!!neuralKey&&el('speak').checked"), seconds=15)
        rpc(
            "Runtime.evaluate",
            expression="window.VancePcmSpeech.prepare()",
            userGesture=True,
            returnByValue=True,
        )
        until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)
        assert js("!el('smooth-playback').checked&&!el('marius-volume-balance').checked")

        # Restore exactly the former two operations for the baseline in this
        # disposable browser only. The server/source/authority/transport are
        # identical. The next turn restores the actual production functions.
        js(r"""window.qaOriginalParts=speechSentenceParts;window.qaOriginalTokens=speechLiteralTokens;
        speechSentenceParts=text=>text.match(/[^.!?]*[.!?]+\s*|[^.!?]+$/gu)||[text];
        speechLiteralTokens=text=>text.match(/\S+|\s+/gu)||[];true""")

        def send(query):
            until(lambda: js("!pending&&!replyIsPlaying()&&!el('send').disabled"), seconds=20)
            counters = js(
                "({frames:qa.clockFrames.length,events:qa.events.length,nodes:qa.nodes.length,media:qa.media.length,acks:qa.presentationAcks.length,installed:qa.installed,buffered:qa.buffered})"
            )
            native_start = len(renderer.rows)
            js(f"el('text').value={json.dumps(query)};true")
            click("#send")
            until(lambda: js("qa.clockFrames.length") > counters["frames"], seconds=12)
            frame = js("qa.clockFrames.at(-1)")
            assert frame["text"] == PHRASE and frame["action"] is None
            return counters, native_start, frame

        for mode, expected, query in (("baseline", BASELINE, QUERIES[0]), ("repaired", REPAIRED, QUERIES[1])):
            if mode == "repaired":
                js(
                    "speechSentenceParts=window.qaOriginalParts;speechLiteralTokens=window.qaOriginalTokens;delete window.qaOriginalParts;delete window.qaOriginalTokens;true"
                )
            planned = js(f"speechChunks({json.dumps(PHRASE)},null,[]).map(x=>x.text)")
            assert planned == list(expected)
            counters, native_start, frame = send(query)
            generation = frame["generation"]
            until(
                lambda: any(
                    row["generation"] == generation and row["state"] == "played"
                    for row in journal(store, lab.session.id)["turns"]
                ),
                seconds=55,
            )
            until(lambda: js("!pending&&!replyIsPlaying()&&qa.media.every(m=>m.closed)"), seconds=12)
            observed = js(
                f"""({{events:qa.events.slice({counters["events"]}),nodes:qa.nodes.slice({counters["nodes"]}),media:qa.media.slice({counters["media"]}),acks:qa.presentationAcks.slice({counters["acks"]}),installed:qa.installed,buffered:qa.buffered}})"""
            )
            assert (
                observed["installed"] == counters["installed"]
                and observed["buffered"] == counters["buffered"]
            )
            native = renderer.rows[native_start:]
            assert len(native) == len(observed["media"]) == len(observed["nodes"]) == len(expected)
            assert [row["text"] for row in native] == list(expected) and "".join(expected) == PHRASE
            begin = 0
            for text, rendered, media, node in zip(
                expected, native, observed["media"], observed["nodes"], strict=True
            ):
                end = begin + len(text)
                assert rendered["complete"] and rendered["samples"] > 0 and rendered["peak"] > 0
                assert rendered["voice"] == "pocket-george" and media["closed"]
                assert media["range"] == {"generation": generation, "start": begin, "end": end}
                assert (
                    media["wireEnd"]["samples"]
                    == media["samples"]
                    == node["finished"]["samples"]
                    == rendered["samples"]
                )
                assert media["frames"] == media["wireEnd"]["frames"] > 0
                begin = end
            assert begin == len(PHRASE)
            saved = next(
                row for row in journal(store, lab.session.id)["turns"] if row["generation"] == generation
            )
            assert (
                saved["state"] == "played"
                and saved["heard"] == len(PHRASE)
                and saved["assistant"] == PHRASE
                and saved["user"] == query
                and saved["action_id"] is None
            )
            assert any(
                ack["type"] == "played"
                and ack["generation"] == generation
                and ack["complete"]
                and ack["heard"] == len(PHRASE)
                for ack in observed["acks"]
            )
            assert js(
                f"[...document.querySelectorAll('#thread .entry')].some(e=>e.textContent==={json.dumps('VANCE · generated reply: ' + PHRASE)})"
            )
            submits = [
                event["at"]
                for event in observed["events"]
                if event["kind"] == "send-text" and event["text"] == query
            ]
            signals = [node["signalAt"] for node in observed["nodes"] if node["signalAt"] is not None]
            ends = [node["finished"]["at"] for node in observed["nodes"]]
            assert len(submits) == 1 and signals and ends
            row = {
                "mode": mode,
                "literal": PHRASE,
                "generation": generation,
                "exact_ranges": list(expected),
                "requests": len(native),
                "native": native,
                "first_signal_ms": round(min(signals) - submits[0], 2),
                "reply_to_first_signal_ms": round(min(signals) - frame["at"], 2),
                "drain_ms": round(max(ends) - submits[0], 2),
                "underrun_ms": round(
                    sum(node["finished"]["underrun_samples"] for node in observed["nodes"]) / 24, 2
                ),
                "exact_displayed_and_played": True,
            }
            report["rows"].append(row)
            (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
            print(json.dumps(row), flush=True)

        # Interrupt the actual repaired turn after its first rendered signal.
        # Only exact fully drained ranges may be recorded in durable history.
        counters, native_start, frame = send(QUERIES[2])
        generation = frame["generation"]
        until(lambda: js(f"qa.nodes.slice({counters['nodes']}).some(n=>n.signalAt!==null)"), seconds=20)
        click("#stop")
        until(lambda: js("!pending&&!replyIsPlaying()&&qa.media.every(m=>m.closed)"), seconds=12)
        until(
            lambda: any(
                row["generation"] == generation and row["state"] in {"interrupted", "cancelled"}
                for row in journal(store, lab.session.id)["turns"]
            ),
            seconds=12,
        )
        saved = next(
            row for row in journal(store, lab.session.id)["turns"] if row["generation"] == generation
        )
        acks = js(f"qa.presentationAcks.slice({counters['acks']})")
        assert saved["heard"] < len(PHRASE) and saved["heard"] in {0, len(REPAIRED[0])}
        assert saved["assistant"] == PHRASE[: saved["heard"]] or (
            saved["heard"] == 0 and saved["assistant"] is None
        )
        assert not any(
            row["type"] == "played" and row["generation"] == generation and row["complete"] for row in acks
        )
        report["stop"] = {
            "generation": generation,
            "state": saved["state"],
            "heard": saved["heard"],
            "no_complete_ack": True,
            "media_closed": True,
            "requests_started": len(renderer.rows[native_start:]),
        }


def run(chrome, output, stop):
    source = pins()
    report = {
        "complete": False,
        "source_sha256": source,
        "spend": 0,
        "provider_calls": 0,
        "model_inference": False,
        "physical_listener": False,
        "raw_pcm_stored": False,
        "matched_order": ["baseline", "repaired"],
        "rows": [],
        "native_close": {},
    }
    assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE)
    assert set(assets) == set(STOCK_VOICES)
    model = FixtureReply()
    bank_port = None
    try:
        with TemporaryDirectory(prefix="vance-sentence-native-") as folder, StockVoiceBank(assets) as bank:
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                model,
                "owner",
                daily_model_calls=12,
                allow_local_only=True,
            )
            try:
                with pocket.native("float32-default", stop, report["native_close"]) as port:
                    bank_port = bank._server.server_port
                    renderer = MeasuredPocket(port, stock_bank=bank)
                    renderer.render("Ready.", current=lambda: not stop.is_set())
                    renderer.rows.clear()
                    with (
                        room(pilot, renderer, report) as lab,
                        patch(
                            "requests.Session.send", side_effect=AssertionError("unexpected outbound HTTP")
                        ) as outbound,
                    ):
                        exercise(lab, renderer, store, chrome, output, report)
                        state = journal(store, lab.session.id)
                        assert (
                            len(state["turns"]) == 3
                            and state["tasks"] == state["schedules"] == 0
                            and model.calls == 3
                            and outbound.call_count == 0
                        )
                        report["fixture_reply_calls"] = model.calls
                        report["no_work_or_provider_effect"] = True
            finally:
                pilot.close()
        report["bank_closed"] = bank_port is not None and studio.socket_closed(bank_port)
        report["complete"] = len(report["rows"]) == 2 and bool(report.get("stop"))
    except Exception as error:
        report["failure_type"] = type(error).__name__
        raise
    finally:
        report["bank_closed"] = bank_port is not None and studio.socket_closed(bank_port)
        markers = [
            json.loads(path.read_text(encoding="utf8")) for path in output.glob("browser-ownership-*.json")
        ]
        report["chrome_closed"] = (
            len(markers) == 1
            and markers[0]["verified_closed"]
            and markers[0]["after"]["active"] == 0
            and markers[0]["root_wait"] == 0
        )
        report["source_unchanged"] = source == pins()
        report["complete"] = bool(
            report["complete"]
            and all(
                report.get(key)
                for key in (
                    "chrome_closed",
                    "source_unchanged",
                    "bank_closed",
                    "relay_closed",
                    "relay_worker_closed",
                    "no_work_or_provider_effect",
                )
            )
            and report["native_close"].get("child_exited")
            and report["native_close"].get("port_closed")
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    output = studio.private_file(args.output)
    output.mkdir()
    with ExitStack() as guards:
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        guards.callback(lock.close)
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        lifetime = WindowsLifetime()
        guards.callback(lifetime.close)
        with stop_event() as stop:
            run(args.chrome, output, stop)
