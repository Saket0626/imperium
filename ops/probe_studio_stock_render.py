"""Actual native Pocket comparison through owned Windows browser render output.

Uses only the fixed public sample phrase and disposable owner, no microphone,
owner data, model, provider, system-wide audio capture, gain or volume change.
Only aggregate levels and timestamps leave the process-scoped capture.
"""

from argparse import ArgumentParser
from contextlib import ExitStack
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_speech import STOCK_PREVIEW_TEXT
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.profiles import validate_communication
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.supervision import RuntimeLock
from imperium.pilot.studio_warm_model import warm_host_active
from owned_process_audio import RATE, clock_ms, measure
import probe_pocket_smoothness as pocket
import run_shared_voice_studio as studio
from test_voice_studio_stock_comparison import NoModel, room
from test_voice_studio_smooth_native import MeasuredPocket
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def summarize(packets, start, end):
    signal = [p for p in packets if start <= p[0] <= end and p[3] > 8]
    if not signal:
        return {"signal_packets": 0}
    return {
        "signal_packets": len(signal),
        "first_signal_ms": round(signal[0][0] - start, 1),
        "signal_ms": round(signal[-1][0] + signal[-1][1] * 1000 / RATE - signal[0][0], 1),
        "median_packet_rms": round(median(p[3] for p in signal), 1),
        "peak": max(p[4] for p in signal),
    }


def run(chrome, output, stop, *, cached_replay=False):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "physical_hearing": False,
        "actual_native_synthesis": False,
        "raw_pcm_stored": False,
        "browser_muted": False,
        "process_scoped_levels_only": True,
        "cached_replay": cached_replay,
        "rows": [],
        "native_close": {},
    }
    capture = {"packets": []}
    ended = threading.Event()
    ready = threading.Event()
    worker = None
    root = {}
    bank_port = None
    try:
        with (
            TemporaryDirectory(prefix="vance-native-stock-render-") as directory,
            StockVoiceBank(installed_voices(studio.PRIVATE, studio.POCKET_VOICE)) as bank,
        ):
            bank_port = bank._server.server_port
            store = Store(Path(directory) / "pilot.sqlite3")
            store.register(
                "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
            )
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            store.set_preferences(
                "owner", {"communication": {"wording_profile": "butler", "voice": {"speed": 1.0}}}
            )
            pilot = build_owner_pilot(
                {"state_directory": directory},
                store,
                NoModel(),
                "owner",
                allow_local_only=True,
                daily_model_calls=0,
            )
            try:
                with pocket.native("float32-default", stop, report["native_close"]) as port:
                    renderer = MeasuredPocket(port, stock_bank=bank, cache_stock_previews=cached_replay)
                    with (
                        room(pilot, renderer) as lab,
                        patch(
                            "requests.Session.send", side_effect=AssertionError("external provider forbidden")
                        ) as provider,
                        browser(
                            chrome,
                            output,
                            profile_prefix="vance-stock-render-chrome-",
                            mute_audio=False,
                            on_root=lambda pid: root.update(pid=pid),
                        ) as (rpc, js, click, _screenshot),
                    ):
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof el==='function'"
                            ),
                            seconds=25,
                        )
                        if js("!el('studio-onboarding').hidden"):
                            click("#setup-skip")
                        js(
                            "el('voice').closest('details').open=true;el('speak').checked=false;el('speak').dispatchEvent(new Event('change'))"
                        )
                        until(
                            lambda: js("!el('stock-voice-panel').hidden&&!el('studio-stock-compare').hidden")
                        )
                        js("el('studio-stock-compare').open=true")
                        until(lambda: js("!el('studio-stock-compare-play-a').disabled"))
                        baseline = validate_communication(
                            store.account("owner")["preferences"]["communication"]
                        )
                        worker = threading.Thread(
                            target=measure,
                            args=(root["pid"], ready, ended, capture),
                            name="owned-stock-render-levels",
                            daemon=True,
                        )
                        worker.start()
                        if not ready.wait(12) or capture.get("error"):
                            raise RuntimeError("owned-process-render-capture-unavailable")
                        # Short reference tone confirms the exact owned process
                        # actually reaches Windows digital rendering before speech.
                        before = clock_ms()
                        rpc(
                            "Runtime.evaluate",
                            expression="(async()=>{const c=new AudioContext();await c.resume();const o=c.createOscillator(),g=c.createGain();o.frequency.value=440;g.gain.value=.08;o.connect(g).connect(c.destination);o.start();o.stop(c.currentTime+.25);await new Promise(r=>o.onended=r);await c.close();return true})()",
                            userGesture=True,
                            awaitPromise=True,
                            returnByValue=True,
                        )
                        time.sleep(0.35)
                        report["tone_control"] = summarize(capture["packets"], before, clock_ms())
                        if not report["tone_control"]["signal_packets"]:
                            raise RuntimeError("owned-process-tone-no-digital-signal")
                        comparisons = [("a", "pocket-george", False), ("b", "pocket-alba", False)]
                        if cached_replay:
                            comparisons += [("a", "pocket-george", True), ("b", "pocket-alba", True)]
                        originals = {}
                        for lane, voice, replay in comparisons:
                            if stop.is_set():
                                raise RuntimeError("probe-stopped")
                            if lane == "b":
                                js(
                                    "el('studio-stock-compare-candidate').value='pocket-alba';el('studio-stock-compare-candidate').dispatchEvent(new Event('change',{bubbles:true}))"
                                )
                            before = clock_ms()
                            prior_renders = len(renderer.rows)
                            rpc(
                                "Runtime.evaluate",
                                expression=f"el('studio-stock-compare-play-{lane}').click()",
                                userGesture=True,
                                returnByValue=True,
                            )
                            until(
                                lambda: js(
                                    f"!stockPreview&&el('studio-stock-compare-{lane}-status').textContent==='Browser playback finished'"
                                ),
                                seconds=25,
                            )
                            time.sleep(0.3)
                            if replay:
                                assert len(renderer.rows) == prior_renders
                                row = originals[voice]
                            else:
                                assert len(renderer.rows) == prior_renders + 1
                                row = renderer.rows[-1]
                                originals[voice] = row
                            assert (
                                row["complete"]
                                and row["voice"] == voice
                                and row["text"] == STOCK_PREVIEW_TEXT
                            )
                            report["actual_native_synthesis"] = True
                            rendered = summarize(capture["packets"], before, clock_ms())
                            if not rendered["signal_packets"]:
                                raise RuntimeError("native-voice-no-digital-render-signal")
                            report["rows"].append(
                                {
                                    "voice": voice,
                                    "replayed_without_new_native_synthesis": replay,
                                    "native_samples": row["samples"],
                                    "native_peak": row["peak"],
                                    "native_first_pcm_ms": row["first_pcm_ms"],
                                    "native_pcm_sha256": row["pcm_sha256"],
                                    "browser_completed": True,
                                    "digital_render": rendered,
                                }
                            )
                            time.sleep(0.3)
                        assert provider.call_count == 0
                        report["provider_calls"] = 0
                        report["no_preference_change"] = (
                            validate_communication(store.account("owner")["preferences"]["communication"])
                            == baseline
                        )
                        ended.set()
                        worker.join(5)
                        if worker.is_alive() or capture.get("error"):
                            raise RuntimeError("owned-render-capture-cleanup-unverified")
            finally:
                ended.set()
                if worker is not None:
                    worker.join(5)
                pilot.close()
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["browser_closed"] = len(markers) == 1 and markers[0].get("verified_closed") is True
        report["bank_closed"] = bank_port is not None and studio.socket_closed(bank_port)
        report["capture_closed"] = worker is not None and not worker.is_alive() and not capture.get("error")
        report["complete"] = (
            len(report["rows"]) == (4 if cached_replay else 2)
            and report["browser_closed"]
            and report["bank_closed"]
            and report["capture_closed"]
            and report["native_close"].get("child_exited")
            and report["native_close"].get("port_closed")
            and report["no_preference_change"]
        )
    except Exception as error:
        report["failure_type"] = type(error).__name__
        report["failure_code"] = str(error) if type(error) is RuntimeError else None
        raise
    finally:
        ended.set()
        if worker is not None:
            worker.join(5)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["complete"]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--cached-replay", action="store_true")
    p.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = p.parse_args()
    output = studio.private_file(args.output)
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
            run(args.chrome, output, stop, cached_replay=args.cached_replay)
