"""Synthetic bundle contracts and optional actual owned browser playback proof."""

from __future__ import annotations

import argparse
import base64
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

import build_pocket_cue_listening as study
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


class Manifest(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.data = ""

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == "data":
            self.active = True

    def handle_data(self, value):
        if self.active:
            self.data += value

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False


class PocketCueListeningTests(unittest.TestCase):
    def rows(self):
        return [
            {
                "item": item,
                "setting": {
                    "speed_factor": 0.9 if item["id"] in study.ADAPTED else 1.0,
                    "extra_silence_ms": 200 if item["id"] == "hesitation" else 0,
                },
                "source": study.wav((700 + i).to_bytes(2, "little", signed=True) * 480),
                "reply": study.wav((1300 + i).to_bytes(2, "little", signed=True) * 800),
            }
            for i, item in enumerate(study.SELECTED)
        ]

    def test_exact_same_bytes_blind_balance_controls_and_key(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "bundle"
            rows = self.rows()
            report = study.build(output, rows)
            self.assertEqual((report["pairs"], report["clips"], report["human_ratings"]), (7, 14, 0))
            page = (output / "listener/index.html").read_text(encoding="utf-8")
            parser = Manifest()
            parser.feed(page)
            public = json.loads(parser.data)
            key = json.loads((output / "private-key.json").read_text(encoding="utf-8"))
            self.assertEqual(public["bundle_id"], key["bundle_id"])
            self.assertEqual(key["listener_sha256"], sha256(page.encode()).hexdigest())
            self.assertNotIn("fixture-analysis", page)
            self.assertNotIn("private-key", page)
            self.assertIn("default-src 'none'", page)
            self.assertIn("player.playbackRate=rate", page)
            self.assertIn("stage(pair.reply,variant.rate", page)
            self.assertIn("stage(pair.input,1", page)
            self.assertEqual(public["gap_ms"], 600)
            adapted = []
            for item, pair in zip(rows, public["pairs"]):
                self.assertEqual(base64.b64decode(pair["input"].split(",", 1)[1]), item["source"])
                self.assertEqual(base64.b64decode(pair["reply"].split(",", 1)[1]), item["reply"])
                matched = [row for row in key["clips"] if row["pair"] == pair["id"]]
                self.assertEqual(len(matched), 2)
                self.assertEqual(matched[0]["reply_pcm_sha256"], matched[1]["reply_pcm_sha256"])
                self.assertEqual(matched[0]["contract_sha256"], matched[1]["contract_sha256"])
                self.assertEqual(matched[0]["voice"], matched[1]["voice"])
                if item["item"]["id"] in study.ADAPTED:
                    self.assertEqual(sorted(v["rate"] for v in pair["variants"]), [0.9, 1])
                    adapted.extend(v["label"] for v in pair["variants"] if v["rate"] == 0.9)
                else:
                    self.assertEqual([v["rate"] for v in pair["variants"]], [1, 1])
            self.assertEqual(sorted(adapted), ["A", "A", "B", "B"])

    def test_invalid_cue_or_unverified_wave_rejected(self):
        with TemporaryDirectory() as tmp:
            rows = self.rows()
            rows[0]["setting"]["speed_factor"] = 0.8
            with self.assertRaisesRegex(ValueError, "unexpected-fixture-cadence"):
                study.build(Path(tmp) / "wrong", rows)
            rows = self.rows()
            rows[0]["reply"] = b"not-wav"
            with self.assertRaises((ValueError, EOFError, study.wave.Error)):
                study.build(Path(tmp) / "bad-audio", rows)


OBSERVE = r"""(()=>{
const play=HTMLMediaElement.prototype.play;window.qa={calls:[],sources:[],playing:[]};
HTMLMediaElement.prototype.play=function(...args){const i=qa.sources.indexOf(this.src);if(i<0)qa.sources.push(this.src);qa.calls.push({rate:this.playbackRate,source:i<0?qa.sources.length-1:i,pitch:this.preservesPitch,time:performance.now()});return play.apply(this,args);};
document.addEventListener('playing',event=>{const media=event.target;if(media instanceof HTMLMediaElement)qa.playing.push({rate:media.playbackRate,source:qa.sources.indexOf(media.src),pitch:media.preservesPitch});},true);
})()"""


def browser_proof(chrome, listener, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {"completed": False, "gates": {}, "physical_hearing": False, "ratings": 0}
    try:
        with browser(chrome, output, profile_prefix="vance-pocket-cue-chrome-") as (
            rpc,
            js,
            click,
            screenshot,
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)
            rpc("Page.navigate", url=listener.resolve().as_uri())
            until(lambda: js("!!document.getElementById('play-A')&&!el('next').disabled"), seconds=20)
            assert js(
                "document.querySelectorAll('select').length===16&&[...document.querySelectorAll('select')].every(x=>x.disabled)"
            )
            for label in ("A", "B"):
                rpc(
                    "Runtime.evaluate",
                    expression=f"el('play-{label}').click()",
                    userGesture=True,
                    returnByValue=True,
                )
                until(lambda: js(f"el('state-{label}').textContent==='Playback completed.'"), seconds=30)
            calls = js("qa.calls")
            assert len(calls) == 4
            assert calls[0]["rate"] == calls[2]["rate"] == 1
            assert sorted([calls[1]["rate"], calls[3]["rate"]]) == [0.9, 1]
            assert calls[0]["source"] == calls[2]["source"] and calls[1]["source"] == calls[3]["source"]
            assert all(row["pitch"] for row in calls)
            playing = js("qa.playing")
            assert [(row["rate"], row["source"]) for row in playing] == [
                (row["rate"], row["source"]) for row in calls
            ]
            assert js("[...document.querySelectorAll('select')].every(x=>!x.disabled)")
            report["gates"]["actual_same_wave_rate_and_ended_qualification"] = True
            report["playback_calls"] = calls
            screenshot("pocket-cue-listening-desktop")
            click("#next")
            rpc("Runtime.evaluate", expression="el('play-A').click()", userGesture=True, returnByValue=True)
            until(lambda: js("el('state-A').textContent==='Between turns…'"), seconds=25)
            before = js("qa.calls.length")
            click("#stop")
            time.sleep(0.8)
            assert js("qa.calls.length") == before
            assert js(
                "player.paused&&el('state-A').textContent==='Playback stopped.'&&[...document.querySelectorAll('select')].every(x=>x.disabled)"
            )
            report["gates"]["stop_cancels_late_reply_and_no_credit"] = True
            click("#export")
            assert js("el('status').textContent.includes('Confirm you listened yourself')")
            assert js("performance.getEntriesByType('resource').every(x=>!/^https?:/.test(x.name))")
            report["gates"]["no_external_or_fake_ratings"] = True
            # Rate-1 control uses the same complete source and reply bytes.
            js("index=4;render();true")
            assert js("data.pairs[index].variants.every(v=>v.rate===1)")
            report["gates"]["unchanged_hesitation_control"] = True
            rpc("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
            assert js(
                "document.documentElement.scrollWidth<=innerWidth&&getComputedStyle(document.querySelector('.pair')).gridTemplateColumns.split(' ').length===1"
            )
            screenshot("pocket-cue-listening-mobile")
            report["gates"]["mobile_layout"] = True
            report["completed"] = all(report["gates"].values())
    finally:
        markers = [
            json.loads(path.read_text(encoding="utf-8")) for path in output.glob("browser-ownership-*.json")
        ]
        report["chrome_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        report["completed"] = report["completed"] and report["chrome_closed"]
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    assert report["completed"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listener", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    browser_proof(args.chrome, args.listener, args.out)
