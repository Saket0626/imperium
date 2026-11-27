"""Production local Studio saved-fact inspector in a real Chromium browser."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot


class NoModel:
    def respond(self, **_context):
        raise AssertionError("saved fact inspection and controls must not call a model")


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="vance-memory-fixture-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        normal = "Normal note <b>literal</b>"
        company = "Company note <img src=x>"
        store.remember("owner", "Normal", normal, "fixture-memory")
        pilot = build_owner_pilot(
            {"state_directory": folder},
            store,
            NoModel(),
            "owner",
            daily_model_calls=10,
            allow_local_only=True,
        )
        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected provider request")
        ) as outbound:
            with room(pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                    )
                )
                click("#setup-skip")
                js(
                    "document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));document.getElementById('studio-memory-panel').closest('details').open=true;"
                )

                def voice_settings():
                    return store.account("owner")["preferences"].get("communication", {}).get("voice", {})

                until(lambda: js("!document.getElementById('studio-speed-apply').disabled"))
                js("document.getElementById('studio-voice-speed').value='0.85'")
                click("#studio-speed-apply")
                until(lambda: voice_settings().get("speed") == 0.85)
                until(
                    lambda: js(
                        "document.getElementById('studio-voice-speed-status').textContent.includes('0.85×') && !document.getElementById('studio-style-apply').disabled"
                    )
                )
                js("document.getElementById('studio-wording').value='butler'")
                click("#studio-style-apply")
                until(
                    lambda: (
                        store.account("owner")["preferences"]["communication"]["wording_profile"] == "butler"
                    )
                )
                assert voice_settings()["speed"] == 0.85
                until(lambda: js("!document.getElementById('studio-speed-normal').disabled"))
                click("#studio-speed-normal")
                until(lambda: voice_settings().get("speed") == 1)
                until(lambda: js("!document.getElementById('studio-pronunciation-save').disabled"))
                js(
                    "document.getElementById('studio-pronunciation').open=true;document.getElementById('studio-pronunciation-name').value='José';document.getElementById('studio-pronunciation-guide').value='ho-ZAY';"
                )
                click("#studio-pronunciation-save")
                until(lambda: voice_settings().get("pronunciations", {}).get("José") == "ho-ZAY")
                until(lambda: js("!document.getElementById('studio-pronunciation-preview').disabled"))
                click("#studio-pronunciation-preview")
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes('José') && !document.getElementById('studio-pronunciation-reset').disabled"
                    )
                )
                assert voice_settings()["pronunciations"]["José"] == "ho-ZAY"
                js("document.getElementById('studio-pronunciation').scrollIntoView({block:'center'})")
                screenshot("voice-personalization-controls")
                click("#studio-pronunciation-reset")
                until(lambda: not voice_settings().get("pronunciations"))
                until(lambda: js("!document.getElementById('studio-memory-open').disabled"))

                def open_facts(expected):
                    until(lambda: js("!document.getElementById('studio-memory-open').disabled"))
                    click("#studio-memory-open")
                    try:
                        until(
                            lambda: js(
                                f"document.getElementById('studio-memory-facts').textContent.includes({json.dumps(expected)})"
                            )
                        )
                    except TimeoutError:
                        screenshot("memory-inspection-timeout")
                        print(
                            js(
                                "({status:document.getElementById('studio-memory-status').textContent,button:document.getElementById('studio-memory-open').textContent,panel:document.getElementById('studio-memory-content').hidden,session:document.getElementById('status').textContent})"
                            ),
                            flush=True,
                        )
                        raise

                def turn(text):
                    until(lambda: js("!document.getElementById('send').disabled"))
                    js(f"document.getElementById('text').value={json.dumps(text)}")
                    click("#send")

                open_facts(normal)
                assert js("!document.querySelector('#studio-memory-facts b')")
                assert js(
                    "document.getElementById('studio-memory-status').textContent.includes('Normal assistant')"
                )
                js("document.getElementById('studio-memory-panel').scrollIntoView({block:'center'})")
                screenshot("normal-saved-facts")
                # A cross-channel context change while the inspector is open
                # invalidates the UI without relying on a subsequent chat turn.
                assert store.receive("owner", "other-channel-private", "Company on personal") == "accepted"
                until(
                    lambda: js(
                        "document.getElementById('studio-memory-content').hidden&&document.getElementById('studio-memory-facts').children.length===0"
                    )
                )
                with store.db() as db:
                    db.execute(
                        "INSERT INTO company_facts VALUES(?,?,?,?,?,?)",
                        ("owner", "personal", "Company", company, "fixture-company", store.clock()),
                    )
                open_facts(company)
                assert js("!document.querySelector('#studio-memory-facts img')")
                assert js(
                    f"!document.getElementById('studio-memory-facts').textContent.includes({json.dumps(normal)})"
                )
                js("document.getElementById('studio-memory-panel').scrollIntoView({block:'center'})")
                screenshot("private-saved-facts")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                js("document.getElementById('studio-memory-panel').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=window.innerWidth+1")
                screenshot("mobile-saved-facts")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=1100,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                turn("Remember Company: Corrected fact")
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes('Remembered in personal')"
                    )
                )
                open_facts("Corrected fact")
                turn("Forget Company")
                until(
                    lambda: js("document.getElementById('thread').textContent.includes('Removed that fact')")
                )
                until(lambda: js("document.getElementById('studio-memory-content').hidden"))
                until(lambda: js("!document.getElementById('studio-memory-open').disabled"))
                click("#studio-memory-open")
                until(
                    lambda: js(
                        "document.getElementById('studio-memory-status').textContent.includes('No saved facts')"
                    )
                )
                turn("Company off")
                until(
                    lambda: js(
                        "document.getElementById('thread').textContent.includes('normal assistant context') && !document.getElementById('send').disabled"
                    )
                )
                open_facts(normal)
                click("#leave")
                until(
                    lambda: js(
                        "document.getElementById('studio-memory-panel').hidden&&document.getElementById('studio-memory-facts').children.length===0"
                    )
                )
                assert outbound.call_count == 0
            with store.read_db() as db:
                assert (
                    db.execute("SELECT COUNT(*) FROM company_facts WHERE account_id='owner'").fetchone()[0]
                    == 0
                )
                assert db.execute("SELECT COUNT(*) FROM memories WHERE account_id='owner'").fetchone()[0] == 1
                assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == 0
        report = {
            "normal_context": True,
            "idle_cross_channel_scope_reset": True,
            "private_isolation": True,
            "confirmed_correction_and_forget": True,
            "end_clears_dom": True,
            "independent_voice_speed_and_profile": True,
            "pronunciation_save_preview_reset": True,
            "model_and_provider_calls": 0,
            "spend": 0,
        }
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    run(options.chrome, options.output)
