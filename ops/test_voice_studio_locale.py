"""Actual authenticated Studio with controlled local installed-voice API fixture.

No real speech device, network voice, microphone, external provider or user
data. Browser controller and actual persisted owner preference code are used.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from imperium.pilot.profiles import validate_communication, preview_profile
from test_voice_studio_first_turn import setup, journal
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


VOICE_FIXTURE = r"""
(()=>{
const local=[{name:'Fixture US',voiceURI:'fixture-us',lang:'en-US',localService:true,default:true},
             {name:'Fixture UK',voiceURI:'fixture-gb',lang:'en-GB',localService:true},
             {name:'Fixture MX',voiceURI:'fixture-es',lang:'es-MX',localService:true},
             {name:'Remote unused',voiceURI:'fixture-remote',lang:'fr-FR',localService:false}];
const state={local,utterances:[],current:null,epoch:0};window.localeFixture=state;
window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;this.rate=1;}};
Object.defineProperty(speechSynthesis,'getVoices',{configurable:true,value:()=>state.local.slice()});
Object.defineProperty(speechSynthesis,'speaking',{configurable:true,get:()=>state.current!==null});
Object.defineProperty(speechSynthesis,'speak',{configurable:true,value:u=>{
 const epoch=++state.epoch;state.current=u;state.utterances.push({text:u.text,voice:u.voice?.voiceURI,lang:u.lang});
 setTimeout(()=>{if(state.current===u&&state.epoch===epoch)u.onstart?.({})},2);
 setTimeout(()=>{if(state.current===u&&state.epoch===epoch){state.current=null;u.onend?.({})}},24);
}});
Object.defineProperty(speechSynthesis,'cancel',{configurable:true,value:()=>{state.epoch++;state.current=null;}});
})();
"""


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "passed": False,
        "evidence": "authenticated Chromium; synthetic local speech API descriptors/callbacks; no real heard speech",
        "stages": [],
    }

    def mark(name, **values):
        report["stages"].append(name)
        report.update(values)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    with TemporaryDirectory(prefix="vance-locale-fixture-") as folder:
        store, model, pilot = setup(Path(folder))
        model.plan = {"reply": "A quiet garden sounds pleasant.", "action": None}

        def voice():
            return validate_communication(store.account("owner")["preferences"].get("communication", {}))[
                "voice"
            ]

        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
                ) as outbound,
                browser(chrome, output, profile_prefix="vance-locale-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
                room(pilot, lifetime=180) as lab,
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=VOICE_FIXTURE)
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                    ),
                    seconds=25,
                )
                if js("!document.getElementById('studio-onboarding').hidden"):
                    click("#setup-skip")
                js(
                    "document.getElementById('studio-voice-locale').open=true;document.getElementById('speak').checked=true;document.getElementById('speak').dispatchEvent(new Event('change'))"
                )
                until(lambda: js("!document.getElementById('studio-locale-apply').disabled"), seconds=20)
                assert js("[...document.getElementById('voice').options].map(x=>x.value)") == [
                    "fixture-us",
                    "fixture-gb",
                    "fixture-es",
                ]
                baseline = journal(store)
                saved = voice()

                def select(language, region):
                    js(
                        f"document.getElementById('studio-locale-language').value={json.dumps(language)};document.getElementById('studio-locale-region').value={json.dumps(region)};document.getElementById('studio-locale-region').dispatchEvent(new Event('change'))"
                    )

                def utterances():
                    return js("window.localeFixture.utterances")

                def turn(text):
                    until(lambda: js("!document.getElementById('send').disabled"))
                    js(f"document.getElementById('text').value={json.dumps(text)}")
                    click("#send")

                select("en", "en-gb")
                click("#studio-locale-preview")
                until(
                    lambda: js(
                        "document.getElementById('studio-locale-status').textContent.includes('preview finished')"
                    )
                )
                assert utterances() == [
                    {"text": preview_profile("butler"), "voice": "fixture-gb", "lang": "en-GB"}
                ]
                assert voice() == saved and journal(store) == baseline and not model.calls
                js("document.getElementById('studio-voice-locale').scrollIntoView({block:'center'})")
                screenshot("locale-uk-preview-reference")
                mark("British local system preview exact reference; no save or model/provider")
                click("#studio-locale-apply")
                until(lambda: voice()["accent"] == "en-GB")
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes('Speaking locale saved')&&!speechSynthesis.speaking&&!document.getElementById('studio-locale-apply').disabled"
                    ),
                    seconds=20,
                )
                assert (
                    voice()["language"] == "en"
                    and voice()["language_explicit"]
                    and voice()["stock_voice_id"] == saved["stock_voice_id"]
                    and voice()["speed"] == saved["speed"]
                )
                assert utterances()[-1]["voice"] == "fixture-gb" and not model.calls
                js(
                    "document.getElementById('voice').value='fixture-es';document.getElementById('voice').dispatchEvent(new Event('change'))"
                )
                until(lambda: voice()["voice_id"] == "fixture-es")
                assert voice()["language"] == "en" and voice()["accent"] == "en-GB"
                mark("persisted separate language/region; system picker changes voice ID only")
                before = len(utterances())
                turn("Help me think about a quiet garden.")
                until(
                    lambda: (
                        len(model.calls) == 1
                        and js(
                            "document.getElementById('thread').textContent.includes('A quiet garden sounds pleasant.')&&!speechSynthesis.speaking"
                        )
                    ),
                    seconds=20,
                )
                assert len(utterances()) > before and utterances()[-1]["voice"] == "fixture-gb"
                select("es", "en-gb")
                assert js(
                    "document.getElementById('studio-locale-apply').disabled&&document.getElementById('studio-locale-preview').disabled"
                )
                mark(
                    "ordinary model response uses exact matching regional renderer, conflicting choices cannot apply"
                )
                # Retire a saved matching voice; never fall back to another region.
                js(
                    "window.localeFixture.local=window.localeFixture.local.filter(x=>x.voiceURI!=='fixture-gb');speechSynthesis.dispatchEvent(new Event('voiceschanged'))"
                )
                before = len(utterances())
                turn("Help me compare two quiet gardens.")
                until(
                    lambda: (
                        len(model.calls) == 2
                        and js(
                            "document.getElementById('status').textContent.includes('No compatible local voice')"
                        )
                    ),
                    seconds=20,
                )
                assert len(utterances()) == before and voice()["accent"] == "en-GB"
                js("document.getElementById('studio-voice-locale').scrollIntoView({block:'center'})")
                screenshot("locale-unavailable-text-only")
                mark("missing regional voice becomes text-only, no wrong region or preference mutation")
                select("es", "es-mx")
                click("#studio-locale-preview")
                assert js(
                    "document.getElementById('studio-locale-status').textContent.includes('Enter a short preview phrase')"
                )
                js("document.getElementById('studio-locale-sample').value='Hola, Vance.'")
                count = len(utterances())
                click("#studio-locale-preview")
                until(
                    lambda: (
                        len(utterances()) == count + 1
                        and js(
                            "document.getElementById('studio-locale-status').textContent.includes('preview finished')"
                        )
                    )
                )
                assert (
                    utterances()[-1] == {"text": "Hola, Vance.", "voice": "fixture-es", "lang": "es-MX"}
                    and voice()["accent"] == "en-GB"
                )
                click("#studio-locale-apply")
                until(lambda: voice()["accent"] == "es-MX")
                until(
                    lambda: js(
                        "!speechSynthesis.speaking&&!document.getElementById('studio-locale-reset').disabled"
                    )
                )
                assert voice()["language"] == "es"
                js("document.getElementById('studio-voice-locale').scrollIntoView({block:'center'})")
                screenshot("locale-es-saved")
                click("#studio-locale-reset")
                until(lambda: voice()["accent"] is None and not voice()["language_explicit"])
                until(
                    lambda: js(
                        "!speechSynthesis.speaking&&!document.getElementById('studio-locale-apply').disabled"
                    )
                )
                assert (
                    voice()["voice_id"] == "fixture-es"
                    and voice()["stock_voice_id"] == saved["stock_voice_id"]
                    and len(model.calls) == 2
                )
                mark("explicit multilingual user phrase preview, save and reset preserve voice/stock/style")
                js("document.getElementById('studio-locale-sample').value='Unsaved preview phrase'")
                click("#priority")
                until(
                    lambda: js(
                        "document.getElementById('studio-locale-sample').value===''&&document.getElementById('studio-locale-preview').disabled"
                    )
                )
                click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
                assert (
                    journal(store)["tasks"] == baseline["tasks"]
                    and journal(store)["provider_usage"] == 0
                    and len(model.calls) == 2
                )
                outbound.assert_not_called()
                mark(
                    "priority mute clears preview text and retires controls; session exit",
                    model_calls=2,
                    provider_requests=0,
                )
            owned = json.loads(next(output.glob("browser-ownership-*.json")).read_text())
            assert (
                owned["verified_closed"]
                and owned["after"]["active"] == 0
                and owned["root_exit_code"] == 0
                and owned["body_state"] == "completed"
            )
            mark("strict owned Chromium closure", passed=True)
        finally:
            pilot.close()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(args.chrome, args.output)
