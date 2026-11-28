"""Owned muted Chrome checks of the standalone listener, not human hearing."""

import argparse
import json
from pathlib import Path
import tempfile

from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def run(chrome, listener, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {"complete": False, "spend": 0, "human_ratings": 0,
              "evidence": "owned muted Chromium synthetic stock WAV playback / layout", "stages": []}

    def mark(name, **facts):
        report["stages"].append(name)
        report.update(facts)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    with tempfile.TemporaryDirectory(prefix="vance-stock-rating-download-") as downloads:
        with browser(chrome, output, profile_prefix="vance-stock-listening-chrome-") as (rpc, js, click, screenshot):
            rpc("Emulation.setDeviceMetricsOverride", width=1440, height=1000, deviceScaleFactor=1, mobile=False)
            rpc("Page.navigate", url=listener.resolve().as_uri())
            until(lambda: js("Boolean(document.getElementById('audio-A')?.src.startsWith('data:audio/wav;base64,'))"))
            assert js("[...document.querySelectorAll('audio')].length===4&&document.querySelectorAll('.card').length===4")
            assert js("document.documentElement.scrollWidth<=innerWidth&&document.title==='VANCE · A listening check'")
            assert js("[...document.querySelectorAll('audio')].every(a=>a.paused)&&!document.getElementById('scenario-script').open")
            screenshot("listening-desktop")
            mark("blinded-initial-layout-no-autoplay")

            def play(label):
                result = rpc("Runtime.evaluate", expression=f"document.getElementById('audio-{label}').play().then(()=>true)",
                             awaitPromise=True, returnByValue=True, userGesture=True)
                assert "exceptionDetails" not in result and result["result"]["value"] is True, "media play refused"
                until(lambda: js(f"!document.getElementById('audio-{label}').paused"))

            play("A")
            until(lambda: js("document.getElementById('audio-A').currentTime>0.15"))
            play("B")
            until(lambda: js("document.getElementById('audio-A').paused&&document.getElementById('audio-A').currentTime===0"))
            until(lambda: js("document.getElementById('heard-B').textContent==='Playback ended'"), seconds=10)
            assert js("document.getElementById('heard-A').textContent==='Not yet ended'")
            click("#take-B-1")
            assert js("document.getElementById('take-B-1').getAttribute('aria-pressed')==='true'&&document.getElementById('heard-B').textContent==='Not yet ended'")
            click("#take-B-0")
            assert js("document.getElementById('heard-B').textContent==='Playback ended'")
            click("#scenario-1")
            assert js("document.getElementById('scenario-1').getAttribute('aria-pressed')==='true'&&[...document.querySelectorAll('audio')].every(a=>a.paused)&&!document.getElementById('scenario-script').open")
            click("#scenario-script summary")
            assert js("document.getElementById('scenario-script').open&&document.getElementById('scenario-text').textContent.includes('twelve and two thirty')")
            play("C")
            click("#stop")
            assert js("[...document.querySelectorAll('audio')].every(a=>a.paused)&&document.getElementById('status').textContent==='Playback stopped.'")
            mark("actual-media-play-exclusive-end-take-switch-stop", fixture_playback_ended=True, physical_hearing=False)

            rpc("Page.setDownloadBehavior", behavior="allow", downloadPath=str(Path(downloads).resolve()))
            js("document.querySelector('input[name=favorite][value=B]').checked=true;document.getElementById('clarity-B').value='4';document.getElementById('comfort-B').value='5';true")
            click("#export")
            result_path = Path(downloads) / "vance-voice-ratings.json"
            until(result_path.exists, seconds=10)
            rating = json.loads(result_path.read_text(encoding="utf-8"))
            assert rating["self_reported_listening"] is False and rating["choice"] == "B"
            assert rating["ratings"][1] == {"label": "B", "clarity": 4, "comfort": 5}
            assert rating["completed_playback"] == ["B:0:0"]
            assert js("performance.getEntriesByType('resource').every(x=>!/^https?:/.test(x.name))")
            mark("explicit-local-fixture-download-no-human-rating", fixture_download=True, page_http_resources=False)

            rpc("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
            js("window.scrollTo(0,0);true")
            assert js("document.documentElement.scrollWidth<=innerWidth&&getComputedStyle(document.querySelector('.grid')).gridTemplateColumns.split(' ').length===1")
            screenshot("listening-mobile")
            js("document.querySelector('.card').scrollIntoView({block:'start'});true")
            screenshot("listening-mobile-card")
            assert js("document.querySelector('a.reveal').getAttribute('href')==='../voice-key.html'")
            mark("responsive-mobile-and-separate-key", mobile_no_overflow=True)
        mark("closed", complete=True, owner_browser_closed=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    parser.add_argument("--listener", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.listener, args.output), indent=2))


if __name__ == "__main__":
    main()
