"""Actual owned muted Chrome of exact local blinded rater, never human ratings."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from imperium.pilot import audio_decisions_raters as rater, audio_decisions as decision
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / ".vance/phone-listening-source"
SOURCES = [
    "prototype/imperium/pilot/audio_decisions_raters.py",
    "prototype/imperium/pilot/audio_decisions.py",
    "prototype/imperium/pilot/voice_lab/decision-rater.html",
    "prototype/imperium/pilot/voice_lab/decision-rater.js",
    "ops/test_audio_decisions_raters_browser.py",
    "prototype/tests/test_pilot_audio_decisions_raters.py",
]


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    page = rater.build_page(BUNDLE)
    manifest = rater.verified_manifest(BUNDLE)

    def pins():
        return {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in SOURCES}

    before = pins()
    page_sha = sha256(page.read_bytes()).hexdigest()
    old_sha = sha256((BUNDLE / "listener/index.html").read_bytes()).hexdigest()
    report = {
        "complete": False,
        "evidence": "Actual owned muted Chromium local synthetic WAV playback / automated fixture rater export, no physical hearing.",
        "human_ratings": 0,
        "real_provider_calls": 0,
        "spend": 0,
        "source_sha256": before,
        "manifest_sha256": manifest.digest,
        "stages": [],
    }

    def mark(stage, **facts):
        report["stages"].append(stage)
        report.update(facts)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-rater-fixture-download-") as downloads:
        with browser(chrome, output, profile_prefix="vance-decisions-rater-chrome-") as (
            rpc,
            js,
            click,
            shot,
        ):
            rpc("Page.navigate", url=page.as_uri())
            until(lambda: js("document.querySelectorAll('.variant').length===2"), seconds=10)
            assert js(
                "document.querySelectorAll('select:disabled').length===16&&[...document.querySelectorAll('audio')].every(x=>x.hidden&&!x.getAttribute('src'))"
            )
            assert js(
                "!document.getElementById('consent').checked&&document.getElementById('export').disabled"
            )
            assert js(
                "!document.getElementById('data').textContent.includes('fixture-analysis')&&!document.getElementById('data').textContent.includes('analysis-off')"
            )
            assert js(
                "document.querySelectorAll('[data-field=interruption]').length===2&&document.querySelectorAll('[data-field=rush]').length===2"
            )
            shot("01-blind-opt-in-desktop")
            mark("blinded page no playback/no rating before optional consent")
            click("#consent")
            until(lambda: js("[...document.querySelectorAll('audio')].every(a=>a.src.startsWith('file:'))"))
            assert js("document.querySelectorAll('select:disabled').length===16")

            def play(idx):
                v = rpc(
                    "Runtime.evaluate",
                    expression=f"document.querySelectorAll('audio')[{idx}].play().then(()=>true)",
                    awaitPromise=True,
                    returnByValue=True,
                    userGesture=True,
                )
                assert "exceptionDetails" not in v and v["result"]["value"] is True, (
                    "actual local playback refused"
                )

            play(0)
            until(lambda: js("document.querySelector('audio').currentTime>0.10"), seconds=8)
            js("(()=>{const a=document.querySelector('audio');a.currentTime=a.duration-.12;return true})()")
            until(lambda: js("document.querySelector('audio').ended"), seconds=8)
            assert js("document.querySelectorAll('select:disabled').length===16")
            mark("seek-to-end does not earn full playback credit")
            js("document.querySelector('audio').currentTime=0")
            play(0)
            until(
                lambda: js(
                    "document.querySelectorAll('.variant')[0].querySelectorAll('select:disabled').length===0"
                ),
                seconds=15,
            )
            assert js(
                "document.querySelectorAll('.variant')[1].querySelectorAll('select:disabled').length===8"
            )
            play(1)
            until(lambda: js("document.querySelectorAll('select:disabled').length===0"), seconds=15)
            assert js("[...document.querySelectorAll('audio')].every(a=>a.ended&&a.playbackRate===1)")
            rpc(
                "Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=False
            )
            js("document.querySelector('.variant').scrollIntoView({block:'start'})")
            assert js(
                "document.documentElement.scrollWidth<=innerWidth+2&&getComputedStyle(document.querySelector('.pair')).gridTemplateColumns.split(' ').length===1"
            )
            shot("02-mobile-exact-rubric-not-yet-rated")
            rpc("Emulation.clearDeviceMetricsOverride")
            mark(
                "both actual full normal-speed local WAVs played separately; mobile no overflow; no human hearing claim"
            )
            rpc("Page.setDownloadBehavior", behavior="allow", downloadPath=downloads)
            # Automated fixture-only export. Never persist/grade as human.
            js(
                "[...document.querySelectorAll('select')].forEach((s,i)=>{s.value=i%4===0?'na':'0';s.dispatchEvent(new Event('change',{bubbles:true}));})"
            )
            assert js(
                "document.getElementById('completed').textContent==='1 completed'&&!document.getElementById('listened').checked"
            )
            click("#export")
            assert "confirm" in js("document.getElementById('status').textContent").lower()
            assert not list(Path(downloads).glob("*.json"))
            click("#listened")
            click("#export")
            result = until(lambda: next(iter(Path(downloads).glob("*.json")), None), seconds=8)
            panel = rater.import_ratings(manifest, (result.read_bytes(),), source="fixture")
            summary = rater.summarize(panel)
            assert (
                summary["automated_fixture_clip_rows"] == 2
                and summary["self_reported_human_clip_rows"] == 0
                and summary["rated_pairs"] == 1
            )
            assert (
                summary["dimensions"]["interruption"]["unscorable_rows"] == 2
                and summary["dimensions"]["felt_listened_to"]["unscorable_rows"] == 2
            )
            assert summary["verified_human_hearing"] is False
            del panel, summary
            # Temporary directory automatically retires the sole automated raw fixture export.
            mark(
                "explicit attestation then local fixture-only pair download and exact importer; NA retained",
                fixture_exported_pair_count=1,
                fixture_rating_rows=2,
            )
            click("#next")
            assert js("document.querySelectorAll('select:disabled').length===16")
            click("#consent")
            assert js(
                "document.getElementById('completed').textContent==='0 completed'&&document.getElementById('export').disabled&&[...document.querySelectorAll('audio')].every(a=>!a.getAttribute('src'))"
            )
            assert js("performance.getEntriesByType('resource').every(x=>!/^https?:/.test(x.name))")
            mark("skip and end participation clear transient ratings and playback; no external resource")
    markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
    assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
    assert (
        pins() == before
        and sha256(page.read_bytes()).hexdigest() == page_sha
        and sha256((BUNDLE / "listener/index.html").read_bytes()).hexdigest() == old_sha
    )
    assert rater.verified_manifest(BUNDLE).digest == manifest.digest
    mark(
        "closed and original sealed bundle unchanged",
        complete=True,
        owned_browser_closed=True,
        source_unchanged=True,
        new_audio_artifacts=0,
        raw_fixture_exports_retained=0,
        fixed_rubric_sha256=decision.RUBRIC_SHA256,
    )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(run(a.chrome, a.output), indent=2))
