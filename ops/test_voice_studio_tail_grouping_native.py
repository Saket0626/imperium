"""Matched local speech-tail coalescing candidate in muted owner Studio.

Two synthetic literal replies, counterbalanced unchanged planner versus the exact
current or explicitly fixture-injected tail grouping candidate. No model inference, provider, microphone, or physical listener.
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
VOICE_PATH = "prototype/imperium/pilot/voice_lab/voice.js"
HELPER_PATH = "prototype/imperium/pilot/voice_lab/speech-boundary-refinements.js"
TAIL_PATH = "prototype/imperium/pilot/voice_lab/speech-tail-grouping.js"
PHRASES = (
    "Here's what I found. The first window is before lunch. The other is in the afternoon. I can draft both options. Nothing has been sent.",
    "A telescope collects light. The lens gathers incoming rays. The eyepiece magnifies the image.",
)
ORDER = (("baseline", 0), ("candidate", 0), ("candidate", 1), ("baseline", 1), ("stop", 0))
QUERIES = (
    "Read the first fixture sample.",
    "Read the first sample again.",
    "What does a telescope do in this sample?",
    "Describe that telescope mechanism again.",
    "Read the first sample aloud.",
)
BASELINE = (
    (
        "Here's what I found. ",
        "The first window is before lunch. ",
        "The other is in the afternoon. ",
        "I can draft both options. ",
        "Nothing has been sent.",
    ),
    ("A telescope collects light. ", "The lens gathers incoming rays. ", "The eyepiece magnifies the image."),
)
GROUPED = (
    (BASELINE[0][0], BASELINE[0][1] + BASELINE[0][2], BASELINE[0][3] + BASELINE[0][4]),
    (BASELINE[1][0], BASELINE[1][1] + BASELINE[1][2]),
)
INSERTION = "  if(useNeural&&neuralStreaming&&!balanced&&!smooth&&(voiceSettings.speed||1)===1&&delivery.speed_factor!==.9&&window.VancePcmSpeech?.ready())bounded=VanceSpeechTailGrouping.group(bounded,text);"


def speak_sources():
    source = (ROOT / VOICE_PATH).read_text(encoding="utf8")
    first = source.index("function speak(text,voiceSettings,")
    last = source.index("\nfunction ", first + 1)
    runtime = source[first:last].strip()
    anchor = "  const canSpeak=!invalidAliases"
    assert runtime.count(anchor) == 1
    assert runtime.count(INSERTION) <= 1
    baseline = runtime.replace(INSERTION + "\n", "")
    candidate = baseline.replace(anchor, INSERTION + "\n" + anchor)
    helper = (ROOT / TAIL_PATH).read_text(encoding="utf8")
    return runtime, baseline, candidate, helper


class FixtureReply:
    def __init__(self, order=ORDER):
        self.calls = 0
        self.order = order

    def respond(self, **_context):
        self.calls += 1
        return {"reply": PHRASES[self.order[self.calls - 1][1]], "action": None}, {"total_tokens": 0}


def pins():
    files = set(SOURCES) | {
        "ops/test_voice_studio_tail_grouping_native.py",
        "ops/test_voice_speech_tail_grouping.mjs",
        TAIL_PATH,
        HELPER_PATH,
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


def exercise(lab, renderer, store, chrome, output, report, *, integrated_smoke=False):
    with browser(chrome, output, profile_prefix="vance-tail-group-native-chrome-") as (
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

        # The disposable browser runs the same speak function and transport;
        # remove or insert exactly the proposed one-line grouping at the
        # local stream boundary. The baseline is the actual current function,
        # not a second speech implementation.
        runtime, baseline, candidate, helper = speak_sources()
        actual = js("speak.toString()").replace("\r\n", "\n")
        assert actual == runtime, "unexpected actual browser speak function"
        report["candidate_is_runtime"] = runtime == candidate
        report["baseline_speak_sha256"] = sha256(baseline.encode()).hexdigest()
        report["candidate_speak_sha256"] = sha256(candidate.encode()).hexdigest()
        report["tail_helper_sha256"] = sha256(helper.encode()).hexdigest()
        if report["candidate_is_runtime"]:
            assert js("typeof VanceSpeechTailGrouping==='object'")
        if integrated_smoke:
            assert report["candidate_is_runtime"], "production helper/guard not integrated"
            assert js(
                "typeof VanceSpeechTailGrouping.group==='function'&&el('neural').checked&&el('speak').checked&&neuralStreaming&&window.VancePcmSpeech.ready()&&!el('smooth-playback').checked&&!el('marius-volume-balance').checked"
            )
            report["production_stream_preconditions"] = True
            report["no_fixture_speak_override"] = True

        def switch(mode):
            if integrated_smoke:
                # This proof executes the actual loaded script, without
                # assigning/replacing speak or the shipped helper.
                assert mode == "candidate"
            elif mode == "baseline":
                js(f"speak=({baseline});true")
            elif report["candidate_is_runtime"]:
                js(f"speak=({candidate});true")
            else:
                js(f"speak=(()=>{{{helper}\nreturn ({candidate});}})();true")
            assert js("speak.toString()").replace("\r\n", "\n") == (
                baseline if mode == "baseline" else candidate
            )

        def send(query, phrase):
            until(lambda: js("!pending&&!replyIsPlaying()&&!el('send').disabled"), seconds=20)
            counters = js(
                "({frames:qa.clockFrames.length,events:qa.events.length,nodes:qa.nodes.length,media:qa.media.length,acks:qa.presentationAcks.length,installed:qa.installed,buffered:qa.buffered})"
            )
            native_start = len(renderer.rows)
            js(f"el('text').value={json.dumps(query)};true")
            click("#send")
            until(lambda: js("qa.clockFrames.length") > counters["frames"], seconds=12)
            frame = js("qa.clockFrames.at(-1)")
            assert frame["text"] == phrase and frame["action"] is None, frame
            return counters, native_start, frame

        actual_order = (("candidate", 0),) if integrated_smoke else ORDER[:4]
        actual_queries = (QUERIES[0],) if integrated_smoke else QUERIES[:4]
        for (mode, phrase_index), query in zip(actual_order, actual_queries, strict=True):
            phrase = PHRASES[phrase_index]
            expected = (BASELINE if mode == "baseline" else GROUPED)[phrase_index]
            switch(mode)
            planned = js(f"speechChunks({json.dumps(phrase)},null,[]).map(x=>x.text)")
            assert planned == list(BASELINE[phrase_index])
            counters, native_start, frame = send(query, phrase)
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
            assert [row["text"] for row in native] == list(expected) and "".join(expected) == phrase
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
            assert begin == len(phrase)
            saved = next(
                row for row in journal(store, lab.session.id)["turns"] if row["generation"] == generation
            )
            assert (
                saved["state"] == "played"
                and saved["heard"] == len(phrase)
                and saved["assistant"] == phrase
                and saved["user"] == query
                and saved["action_id"] is None
            )
            assert any(
                ack["type"] == "played"
                and ack["generation"] == generation
                and ack["complete"]
                and ack["heard"] == len(phrase)
                for ack in observed["acks"]
            )
            assert js(
                f"[...document.querySelectorAll('#thread .entry')].some(e=>e.textContent==={json.dumps('VANCE · generated reply: ' + phrase)})"
            )
            submits = [
                event["at"]
                for event in observed["events"]
                if event["kind"] == "send-text" and event["text"] == query
            ]
            signals = [node["signalAt"] for node in observed["nodes"] if node["signalAt"] is not None]
            ends = [node["finished"]["at"] for node in observed["nodes"]]
            assert len(submits) == 1 and signals and ends
            gaps = [
                round(b["signalAt"] - a["finished"]["at"], 2)
                for a, b in zip(observed["nodes"], observed["nodes"][1:])
                if b["signalAt"] is not None
            ]
            row = {
                "mode": mode,
                "phrase_index": phrase_index,
                "literal": phrase,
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
                "inter_range_signal_gap_ms": gaps,
                "sum_inter_range_signal_gap_ms": round(sum(gaps), 2),
                "ranges_without_significant_signal": len(expected) - len(signals),
                "exact_displayed_and_played": True,
            }
            report["rows"].append(row)
            (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
            print(json.dumps(row), flush=True)

        # Interrupt a merged tail range, not the first unmerged range.
        switch("candidate")
        phrase = PHRASES[0]
        counters, native_start, frame = send(QUERIES[4], phrase)
        generation = frame["generation"]
        until(
            lambda: js(
                f"qa.nodes.slice({counters['nodes']}).length>=2&&qa.nodes.slice({counters['nodes']})[1].signalAt!==null"
            ),
            seconds=25,
        )
        click("#stop")
        until(lambda: js("!pending&&!replyIsPlaying()&&qa.media.every(m=>m.closed)"), seconds=12)
        until(
            lambda: any(
                row["generation"] == generation and row["state"] == "interrupted"
                for row in journal(store, lab.session.id)["turns"]
            ),
            seconds=12,
        )
        saved = next(
            row for row in journal(store, lab.session.id)["turns"] if row["generation"] == generation
        )
        assert saved["heard"] == len(GROUPED[0][0])
        assert saved["assistant"] == phrase[: saved["heard"]]
        acks = js(f"qa.presentationAcks.slice({counters['acks']})")
        assert not any(
            row["type"] == "played" and row["generation"] == generation and row["complete"] for row in acks
        )
        native = renderer.rows[native_start:]
        assert len(native) == 2 and [row["text"] for row in native] == list(GROUPED[0][:2])
        report["stop"] = {
            "generation": generation,
            "state": saved["state"],
            "heard": saved["heard"],
            "planned_first_range": len(GROUPED[0][0]),
            "no_complete_ack": True,
            "media_closed": True,
            "requests_started": len(native),
            "stopped_on_merged_second_range": True,
        }


def run(chrome, output, stop, *, integrated_smoke=False):
    source = pins()
    report = {
        "complete": False,
        "source_sha256": source,
        "spend": 0,
        "provider_calls": 0,
        "model_inference": False,
        "physical_listener": False,
        "raw_pcm_stored": False,
        "mode": "integrated-smoke" if integrated_smoke else "matched",
        "matched_order": [["candidate", 0]] if integrated_smoke else [list(row) for row in ORDER[:4]],
        "rows": [],
        "native_close": {},
    }
    assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE)
    assert set(assets) == set(STOCK_VOICES)
    model = FixtureReply((("candidate", 0), ("stop", 0)) if integrated_smoke else ORDER)
    expected_turns = 2 if integrated_smoke else 5
    bank_port = None
    try:
        with TemporaryDirectory(prefix="vance-tail-group-native-") as folder, StockVoiceBank(assets) as bank:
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
                        exercise(
                            lab, renderer, store, chrome, output, report, integrated_smoke=integrated_smoke
                        )
                        state = journal(store, lab.session.id)
                        assert (
                            len(state["turns"]) == expected_turns
                            and state["tasks"] == state["schedules"] == 0
                            and model.calls == expected_turns
                            and outbound.call_count == 0
                        )
                        report["fixture_reply_calls"] = model.calls
                        report["no_work_or_provider_effect"] = True
            finally:
                pilot.close()
        report["bank_closed"] = bank_port is not None and studio.socket_closed(bank_port)
        report["complete"] = len(report["rows"]) == (1 if integrated_smoke else 4) and bool(
            report.get("stop")
        )
        report["matched_n"] = 0 if integrated_smoke else 2
        pairs = []
        for phrase_index in () if integrated_smoke else (0, 1):
            before = next(
                r for r in report["rows"] if r["mode"] == "baseline" and r["phrase_index"] == phrase_index
            )
            after = next(
                r for r in report["rows"] if r["mode"] == "candidate" and r["phrase_index"] == phrase_index
            )
            pairs.append(
                {
                    "phrase_index": phrase_index,
                    **{
                        key: round(after[key] - before[key], 2)
                        for key in (
                            "requests",
                            "first_signal_ms",
                            "drain_ms",
                            "underrun_ms",
                            "sum_inter_range_signal_gap_ms",
                        )
                    },
                }
            )
        report["matched_delta"] = pairs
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
        end = pins()
        report["source_unchanged"] = source == end
        report["changed_shared_files"] = [key for key in source if source[key] != end[key]]
        report["owned_and_media_unchanged"] = not any(
            key in report["changed_shared_files"]
            for key in (
                TAIL_PATH,
                HELPER_PATH,
                "ops/test_voice_studio_tail_grouping_native.py",
                "ops/test_voice_speech_tail_grouping.mjs",
                "prototype/imperium/pilot/local_speech.py",
                "prototype/imperium/pilot/voice_lab/speech-stream.js",
                "prototype/imperium/pilot/voice_lab/speech-worklet.js",
            )
        )
        _, end_baseline, end_candidate, _ = speak_sources()
        report["exact_speak_contract_unchanged"] = sha256(end_baseline.encode()).hexdigest() == report.get(
            "baseline_speak_sha256"
        ) and sha256(end_candidate.encode()).hexdigest() == report.get("candidate_speak_sha256")
        report["complete"] = bool(
            report["complete"]
            and all(
                report.get(key)
                for key in (
                    "chrome_closed",
                    "owned_and_media_unchanged",
                    "exact_speak_contract_unchanged",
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
        "--integrated-smoke",
        action="store_true",
        help="One actual shipped candidate turn and a Stop, no baseline or script injection.",
    )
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
            run(args.chrome, output, stop, integrated_smoke=args.integrated_smoke)
