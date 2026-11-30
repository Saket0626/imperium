"""Disposable Chromium consent-page and actual loopback callback, no live provider."""
import argparse
import json
from pathlib import Path
import threading
import unittest

from test_voice_studio_workflow import browser
from test_voice_studio_ui import until
from test_pilot_todoist_setup import (
    AdmissionFixture, OAuthPeer, setup, identity, proof, ACCOUNT, SUBJECT, TARGETS,
    TOKEN, REFRESH, PRIVATE, PROJECT_NAME, CODE, TOKEN_PATH, IDENTITY_PATH,
    PROJECT_PATH, TASKS_PATH,
)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    case = unittest.TestCase()
    fixture = AdmissionFixture(case)
    report = {"complete": False, "real_provider_calls": 0, "spend": 0,
              "evidence": "actual isolated Chromium synthetic consent and HTTP loopback callback; no live provider"}
    try:
        with browser(chrome, output, profile_prefix="vance-todoist-auth-chrome-") as (rpc, js, click, screenshot):
            peer = OAuthPeer(case, [identity(), *proof()])
            peer.fixture_browser = True

            def launch(url):
                peer.validate_authorization(url)
                def navigate():
                    try:
                        rpc("Page.navigate", url=f"http://127.0.0.1:{peer.server.server_port}/fixture-consent")
                        until(lambda: js("!!document.getElementById('fixture-approve')"), seconds=15)
                        assert js("document.body.textContent.includes('Synthetic Todoist read-only consent')")
                        assert peer.calls == []
                        screenshot("synthetic-consent")
                        click("#fixture-approve")
                        until(lambda: js("document.body.textContent.includes('Sign-in response received')"), seconds=15)
                        assert js("location.hostname==='localhost' && location.pathname==='/vance-todoist'")
                        assert js(f"{json.dumps([CODE, TOKEN, REFRESH])}.every(v=>!document.body.textContent.includes(v))")
                        screenshot("local-callback")
                        report["browser_callback_verified"] = True
                    except BaseException as exc:
                        peer.error = exc
                peer.browser = threading.Thread(target=navigate, daemon=True)
                peer.browser.start()
                return True

            with peer.session() as transport, setup.TodoistSetup(
                fixture.store, fixture.manager, ACCOUNT, peer.client, launch_browser=launch,
                expected_subject=SUBJECT, session=transport, clock=lambda: fixture.now,
            ) as pending:
                account = pending.start(owner_authorized=True)
                assert account["subject"] == SUBJECT and account["scopes"] == ["data:read"]
                assert all(v not in json.dumps(account) for v in (CODE, TOKEN, REFRESH))
                pending.confirm_account(account["digest"])
                review = pending.prepare(TARGETS)
                assert peer.calls == [("POST", TOKEN_PATH), ("GET", IDENTITY_PATH)]
                assert fixture.manager.load(ACCOUNT) is None
                result = pending.confirm(review["digest"])
                assert result["connected"] and result["admitted_targets"] == 1
                assert peer.calls == [("POST", TOKEN_PATH), ("GET", IDENTITY_PATH), ("GET", IDENTITY_PATH),
                                      ("GET", PROJECT_PATH), ("GET", TASKS_PATH), ("GET", PROJECT_PATH), ("GET", IDENTITY_PATH)]
                grant = fixture.manager.load(ACCOUNT)
                assert grant is not None and grant.targets == tuple(TARGETS)
                with fixture.store.read_db() as db:
                    dump = "\n".join(db.iterdump())
                assert all(v not in dump for v in (TOKEN, REFRESH, PRIVATE, PROJECT_NAME))
                assert fixture.revoke() == 2
                assert fixture.manager.load(ACCOUNT) is None
                report.update(fixture_http_exchange=1, fixture_http_reads=6, exact_review=True,
                              encrypted_publication_verified=True, local_revocation_verified=True)
            assert report.get("browser_callback_verified") is True
        markers = [json.loads(path.read_text()) for path in output.glob("browser-ownership-*.json")]
        assert len(markers) == 1 and markers[0]["verified_closed"] is True
        report.update(complete=True, owner_browser_closed=True)
        return report
    finally:
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        case.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
