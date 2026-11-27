"""Actual authenticated local browser normal-fact management, no carrier/model."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from test_voice_studio_memory import NoModel
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="vance-memory-edit-fixture-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        store.remember("owner", "Project", "Maple", "fixture-source")
        store.receive("owner", "synthetic-old-conversation", "This is prior conversation text.")
        pilot = build_owner_pilot(
            {"state_directory": folder},
            store,
            NoModel(),
            "owner",
            daily_model_calls=10,
            allow_local_only=True,
        )

        def facts():
            return {row["name"]: row["content"] for row in store.memories("owner")}

        def connect_room(lab, rpc, js, click):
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

        def inspect(js, click, expected):
            until(lambda: js("!document.getElementById('studio-memory-open').disabled"))
            click("#studio-memory-open")
            try:
                until(
                    lambda: js(
                        f"document.getElementById('studio-memory-facts').textContent.includes({json.dumps(expected)})"
                    )
                )
            except TimeoutError:
                print(
                    js(
                        "({status:document.getElementById('studio-memory-status').textContent,button:document.getElementById('studio-memory-open').textContent,panel:document.getElementById('studio-memory-content').hidden,feedback:document.getElementById('studio-memory-feedback').textContent,session:document.getElementById('status').textContent})"
                    ),
                    flush=True,
                )
                raise

        def select(js, name, operation):
            # Select the exact current fact's own control, not an array index
            # or an inferred name from model output.
            target = f"Array.from(document.querySelectorAll('#studio-memory-facts li')).find(li=>li.querySelector('strong').textContent==={json.dumps(name)})?.querySelector('[data-memory-action={operation}]')"
            until(lambda: js(f"Boolean({target})&&!({target}).disabled"))
            js(f"({target}).click()")

        with patch(
            "requests.Session.send", side_effect=AssertionError("unexpected provider request")
        ) as outbound:
            with room(pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                connect_room(lab, rpc, js, click)
                # A genuine normal Studio turn precedes management.
                until(lambda: js("!document.getElementById('studio-style-apply').disabled"))
                js("document.getElementById('studio-wording').value='robotic'")
                click("#studio-style-apply")
                until(
                    lambda: (
                        store.account("owner")["preferences"].get("communication", {}).get("wording_profile")
                        == "robotic"
                    )
                )
                inspect(js, click, "Maple")
                select(js, "Project", "save")
                assert js("document.getElementById('studio-memory-name').readOnly")
                js("document.getElementById('studio-memory-value').value='Birch'")
                js("document.getElementById('studio-memory-editor').scrollIntoView({block:'center'})")
                assert js(
                    "document.querySelector('.conversation').getBoundingClientRect().top>=0&&document.getElementById('form').getBoundingClientRect().bottom<=innerHeight"
                )
                screenshot("edit-exact-local-fact")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                js("document.getElementById('studio-memory-editor').scrollIntoView({block:'center'})")
                assert js("document.documentElement.scrollWidth<=innerWidth+1")
                screenshot("mobile-edit-exact-local-fact")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=1440,
                    height=1100,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                click("#studio-memory-save")
                until(lambda: facts().get("Project") == "Birch")
                until(lambda: js("document.getElementById('studio-memory-content').hidden"))
                inspect(js, click, "Birch")
                click("#studio-memory-add")
                js(
                    "document.getElementById('studio-memory-name').value='Retain';document.getElementById('studio-memory-value').value='Other fact';"
                )
                click("#studio-memory-save")
                until(lambda: facts().get("Retain") == "Other fact")
                until(lambda: js("document.getElementById('studio-memory-content').hidden"))
                inspect(js, click, "Other fact")

                # An authoritative separate local memory update lands after
                # the page was read. The old digest cannot replace it.
                store.remember("owner", "Project", "Newest fact", "fixture-new")
                select(js, "Project", "save")
                js("document.getElementById('studio-memory-value').value='Stale overwrite'")
                click("#studio-memory-save")
                until(
                    lambda: js(
                        "document.getElementById('studio-memory-feedback').textContent.includes('changed')"
                    )
                )
                assert facts()["Project"] == "Newest fact"
                click("#studio-memory-refresh")
                until(
                    lambda: js(
                        "document.getElementById('studio-memory-facts').textContent.includes('Newest fact')"
                    )
                )
                select(js, "Project", "forget")
                assert js("document.getElementById('studio-memory-forget-name').textContent==='Project'")
                assert facts()["Project"] == "Newest fact"
                js("document.getElementById('studio-memory-forget-panel').scrollIntoView({block:'center'})")
                screenshot("forget-confirmation")
                click("#studio-memory-forget-cancel")
                assert "Project" in facts()
                select(js, "Project", "forget")
                click("#studio-memory-forget-confirm")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state').textContent==='Session ended'"
                    ),
                    seconds=20,
                )
                assert facts() == {"Retain": "Other fact"}
                assert js("document.getElementById('studio-memory-facts').children.length===0")
            with room(pilot) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                connect_room(lab, rpc, js, click)
                inspect(js, click, "Other fact")
                assert js("!document.getElementById('studio-memory-facts').textContent.includes('Project')")
                click("#leave")
                until(
                    lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'")
                )
            assert outbound.call_count == 0
        with store.read_db() as db:
            assert db.execute("SELECT count(*) FROM messages WHERE account_id='owner'").fetchone()[0] == 0
            assert (
                db.execute("SELECT count(*) FROM activity WHERE event='studio-memory-saved'").fetchone()[0]
                == 2
            )
            assert (
                db.execute("SELECT count(*) FROM activity WHERE event='studio-memory-forgotten'").fetchone()[
                    0
                ]
                == 1
            )
            assert db.execute("SELECT count(*) FROM tasks WHERE kind='action'").fetchone()[0] == 0
        report = {
            "normal_local_edit_and_add": True,
            "stale_exact_digest_rejected": True,
            "explicit_forget_cancel_then_confirm": True,
            "forgotten_fact_and_conversation_not_returned_after_rejoin": True,
            "other_fact_retained": True,
            "model_provider_and_carrier_calls": 0,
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
    args = parser.parse_args()
    run(args.chrome, args.output)
