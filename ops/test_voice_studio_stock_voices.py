"""Real Chromium, one native Pocket server, public stock voice preview and save."""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading

from websockets.sync.server import serve

from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import PocketSpeech
from imperium.pilot.local_voice import BrowserVoiceLab
from imperium.pilot.pocket_voice_catalog import STOCK_VOICES, StockVoiceBank, installed_voices
from imperium.pilot.profiles import validate_communication
from imperium.pilot.store import Store
from probe_sealed_dialogue_prefetch import serve_pocket
from run_shared_voice_studio import POCKET_VOICE, PRIVATE
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


class Reasoner:
    def respond(self, **_context):
        return {"reply": "Good morning. We can get some work done today.", "action": None}, {
            "total_tokens": 12
        }


@contextmanager
def room(pilot, speech):
    lab = BrowserVoiceLab(pilot, "owner", port=0, lifetime=120, speech_renderer=speech)
    with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield lab
        finally:
            lab.idle.wait(5)
            server.shutdown()
            thread.join(3)


def run(chrome: Path, output: Path):
    output.mkdir(parents=True, exist_ok=False)
    assets = installed_voices(PRIVATE, POCKET_VOICE)
    assert set(assets) == set(STOCK_VOICES)
    with TemporaryDirectory(prefix="vance-stock-voice-browser-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        store.set_preferences(
            "owner", {"communication": {"wording_profile": "butler", "voice": {"speed": 1.0}}}
        )
        pilot = Pilot(store, reasoner=Reasoner(), sms_adapter=None, daily_model_calls=12, capabilities={})

        def voice_preferences():
            return validate_communication(store.account("owner")["preferences"].get("communication", {}))

        def navigate(
            lab, rpc, js, click, *, exercise_setup=False, screenshot=None, choices=tuple(STOCK_VOICES)
        ):
            rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
            until(
                lambda: js(
                    "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                )
            )
            if exercise_setup:
                click("#setup-next")
                until(
                    lambda: js(
                        "!document.querySelector('[data-step=Audio]').hidden&&!document.getElementById('setup-stock-voice').hidden"
                    )
                )
                rpc(
                    "Runtime.evaluate",
                    expression="document.getElementById('setup-stock-preview').click()",
                    userGesture=True,
                    returnByValue=True,
                )
                until(
                    lambda: js(
                        "document.getElementById('setup-stock-voice-status').textContent.includes('Playing George')"
                    ),
                    seconds=15,
                )
                if screenshot:
                    screenshot("actual-onboarding-voice-preview")
                click("#setup-next")
                until(lambda: js("stockPreview===null&&!document.querySelector('[data-step=Rhythm]').hidden"))
            click("#setup-skip")
            until(lambda: js("!document.getElementById('stock-voice-panel').hidden"))
            js(
                "document.querySelector('.settings-panel').open=true;document.getElementById('stock-voice-panel').scrollIntoView({block:'center'})"
            )
            assert js("Array.from(document.getElementById('stock-voice').options,e=>e.value)") == list(
                choices
            )

        try:
            with StockVoiceBank(assets) as bank, serve_pocket(threading.Event()) as port:
                speech = PocketSpeech(port, stock_bank=bank)
                with room(pilot, speech) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                    navigate(lab, rpc, js, click, exercise_setup=True, screenshot=screenshot)
                    original = voice_preferences()
                    assert original["voice"]["stock_voice_id"] == "pocket-george"
                    assert original["wording_profile"] == "butler"
                    assert js("document.getElementById('stock-voice').value") == "pocket-george"
                    js("document.getElementById('stock-voice').value='pocket-alba'")
                    rpc(
                        "Runtime.evaluate",
                        expression="document.getElementById('stock-voice-preview').click()",
                        userGesture=True,
                        returnByValue=True,
                    )
                    until(
                        lambda: js(
                            "document.getElementById('stock-voice-status').textContent.includes('Playing Alba')"
                        ),
                        seconds=15,
                    )
                    screenshot("actual-local-stock-preview")
                    assert voice_preferences() == original and speech.stock_voice == "pocket-george"
                    assert bank.served_counts()["pocket-alba"] == 1
                    click("#stock-voice-preview")
                    until(
                        lambda: js(
                            "document.getElementById('stock-voice-status').textContent.includes('Preview stopped')"
                        )
                    )
                    js("document.getElementById('stock-voice').value='pocket-marius'")
                    click("#stock-voice-apply")
                    until(
                        lambda: js(
                            "document.getElementById('stock-voice-status').textContent.startsWith('Marius selected')"
                        )
                    )
                    selected = voice_preferences()
                    assert selected["voice"]["stock_voice_id"] == "pocket-marius"
                    assert selected["wording_profile"] == original["wording_profile"]
                    assert selected["voice"] == {**original["voice"], "stock_voice_id": "pocket-marius"}
                    assert speech.stock_voice == "pocket-marius"
                    screenshot("actual-stock-saved")
                    # Unknown and unauthenticated preview calls fail before synthesis.
                    assert js("fetch('/stock-preview?voice=pocket-alba').then(r=>r.status)") == 403
                    assert (
                        js(
                            "fetch('/stock-preview?voice=https%3A%2F%2Fexample.invalid%2Fother.safetensors',{headers:{'X-Vance-Speech-Key':neuralKey}}).then(r=>r.status)"
                        )
                        == 400
                    )
                    # An actual browser conversation renders the chosen voice, not just the dropdown.
                    rpc(
                        "Runtime.evaluate",
                        expression="document.getElementById('text').value='Good morning';document.getElementById('send').click()",
                        userGesture=True,
                        returnByValue=True,
                    )
                    until(
                        lambda: js(
                            "document.getElementById('thread').textContent.includes('We can get some work done today')"
                        )
                    )
                    until(lambda: bank.served_counts()["pocket-marius"] >= 1, seconds=15)
                    until(lambda: js("document.getElementById('status').textContent==='Ready.'"), seconds=20)
                    click("#leave")
                # A missing optional asset does not silently change the saved choice.
                with StockVoiceBank({"pocket-george": assets["pocket-george"]}) as limited:
                    fallback = PocketSpeech(port, stock_bank=limited)
                    with (
                        room(pilot, fallback) as lab,
                        browser(chrome, output) as (rpc, js, click, screenshot),
                    ):
                        navigate(lab, rpc, js, click, choices=("pocket-george",))
                        assert js(
                            "document.getElementById('stock-voice-status').textContent.includes('Saved voice unavailable here')"
                        )
                        assert voice_preferences()["voice"]["stock_voice_id"] == "pocket-marius"
                        assert fallback.stock_voice == "pocket-george"
                        click("#leave")
                # A different room reloads persisted choice without a model or provider effect.
                second = PocketSpeech(port, stock_bank=bank)
                with room(pilot, second) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                    navigate(lab, rpc, js, click)
                    assert js("document.getElementById('stock-voice').value") == "pocket-marius"
                    assert second.stock_voice == "pocket-marius"
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=True,
                    )
                    js("document.getElementById('stock-voice-panel').scrollIntoView({block:'center'})")
                    screenshot("actual-stock-mobile-rejoin")
                    assert js("document.documentElement.scrollWidth<=window.innerWidth")
                    click("#stock-voice-reset")
                    until(
                        lambda: js(
                            "document.getElementById('stock-voice-status').textContent.startsWith('George selected')"
                        )
                    )
                    assert voice_preferences() == original and second.stock_voice == "pocket-george"
                    click("#leave")
                served = bank.served_counts()
            report = {
                "actual_browser": True,
                "actual_native_pocket": True,
                "onboarding_voice_sample_and_navigation_stop": True,
                "preview_without_save": True,
                "preview_stopped_without_action": True,
                "selected_voice_render_and_rejoin": True,
                "missing_optional_stock_does_not_change_saved_choice": True,
                "reset_preserves_wording_and_other_voice_values": True,
                "unavailable_or_unauthenticated_preview_rejected": True,
                "mobile_width_fits": True,
                "public_asset_responses": served,
                "physical_hearing_verified": False,
                "live_provider_calls": 0,
                "spend": 0,
            }
            (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(report), flush=True)
        finally:
            pilot.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)
