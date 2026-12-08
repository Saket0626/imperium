"""Check the shipped audio, offline playback, group selection and shortlist."""
from argparse import ArgumentParser
from array import array
from hashlib import sha256
import json
from pathlib import Path
import wave

from test_voice_studio_workflow import browser
from test_voice_studio_ui import until


def run(folder, evidence, chrome):
    catalog = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    digests = set()
    seconds = 0
    for group in catalog["groups"]:
        for voice in group["voices"]:
            assert set(voice["takes"]) == set(catalog["scenes"])
            for take in voice["takes"].values():
                path = folder / take["file"]
                digest = sha256(path.read_bytes()).hexdigest()
                assert digest == take["sha256"] and digest not in digests, path
                digests.add(digest)
                with wave.open(str(path)) as wav:
                    assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 24000)
                    duration = wav.getnframes() / wav.getframerate()
                    samples = array("h", wav.readframes(wav.getnframes()))
                    assert abs(duration - take["seconds"]) <= .006 and duration > .7, path
                    assert 3000 < max(map(abs, samples)) < 31200, path
                    seconds += duration
    assert len(digests) == 105
    evidence.mkdir(parents=True, exist_ok=False)
    players = "Array.from(document.querySelectorAll('audio'))"
    with browser(chrome, evidence, profile_prefix="vance-casting-check-") as (rpc, js, click, screenshot):
        rpc("Page.navigate", url=(folder / "index.html").as_uri())
        until(lambda: js("document.querySelectorAll('#groups button').length===7"), seconds=20)
        for group in catalog["groups"]:
            click(f"[data-id='{group['id']}']")
            for scene in catalog["scenes"]:
                js(f"get('scene').value='{scene}';get('scene').dispatchEvent(new Event('change'))")
                until(lambda: js(f"{players}.length===3&&{players}.every(a=>a.readyState>=1&&Number.isFinite(a.duration))"), seconds=8)
                actual = js(f"{players}.map(a=>[a.getAttribute('src'),a.duration])")
                expected = [v["takes"][scene] for v in group["voices"]]
                assert all(src == take["file"] and abs(duration - take["seconds"]) < .01
                           for (src, duration), take in zip(actual, expected, strict=True))
        click("[data-id='fm']")
        js("get('scene').value='match';get('scene').dispatchEvent(new Event('change'))")
        for index in (0, 1):
            rpc("Runtime.evaluate", expression=f"{players}[{index}].play()", userGesture=True)
            until(lambda: js(f"{players}[{index}].currentTime>.12"), seconds=8)
        assert js(f"{players}[0].paused && !{players}[1].paused")
        click("[data-pick='fm-2']")
        js("get('note').value='Keep the pace';get('note').dispatchEvent(new Event('input'))")
        click("[data-id='rn']")
        click("#none")
        rpc("Page.reload")
        until(lambda: js("document.querySelector('[data-pick=\"fm-2\"]')?.getAttribute('aria-pressed')==='true'"), seconds=10)
        assert js("get('note').value==='Keep the pace'&&get('list').textContent.includes('Robotic / Neutral — Pass')")
        assert js("performance.getEntriesByType('resource').every(e=>!/^https?:/.test(e.name))")
        screenshot("desktop")
        rpc("Emulation.setDeviceMetricsOverride", width=360, height=800, deviceScaleFactor=1, mobile=True)
        assert js("document.documentElement.scrollWidth<=innerWidth")
        screenshot("mobile")
    result = {"unique_wavs": len(digests), "seconds": round(seconds, 1), "browser_metadata_checks": 105,
              "playback_advanced": True, "shortlist_reload": True, "physical_hearing_test": False}
    (evidence / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args = parser.parse_args()
    run(args.folder.resolve(), args.evidence.resolve(), args.chrome)
