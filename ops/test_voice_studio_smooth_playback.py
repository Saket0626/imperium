"""Actual disposable Chrome exact range playback, optional smooth local route."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import threading
import time
from unittest.mock import patch

from imperium.pilot.local_speech import LocalSpeechError
from imperium.pilot.studio_owner import build_owner_pilot
import test_pilot_revisions as fixture_module
from test_voice_studio_presentation import INSTRUMENT, room, journal
from test_voice_studio_spoken_wait import FixturePocket
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "prototype/imperium/pilot/voice_lab/index.html",
    "prototype/imperium/pilot/voice_lab/voice.js",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/voice_lab/speech-stream.js",
    "prototype/imperium/pilot/voice_lab/speech-worklet.js",
)
ANSWER = "A telescope gathers light. It lets us see distant stars."
OBSERVE = (
    INSTRUMENT
    + r""";
(()=>{
  const original=window.fetch,Media=window.Audio;qa.smoothHttp=[];qa.smoothAudio=[];
  window.fetch=async function(url,...args){const parsed=new URL(String(url),location.href),row=parsed.pathname==='/speech'?{generation:Number(parsed.searchParams.get('generation')),start:Number(parsed.searchParams.get('start')),end:Number(parsed.searchParams.get('end')),status:null}:null;if(row)qa.smoothHttp.push(row);try{const r=await original.call(this,url,...args);if(row)row.status=r.status;return r;}catch(e){if(row)row.aborted=true;throw e;}};
  window.Audio=class extends Media{constructor(url){super(url);this.record={started:false,ended:false};qa.smoothAudio.push(this.record);this.addEventListener('playing',()=>this.record.started=true);this.addEventListener('ended',()=>this.record.ended=true);}};
})();
"""
)


class Renderer(FixturePocket):
    def __init__(self):
        super().__init__()
        self.hold = False
        self.fail = False
        self.started = threading.Event()
        self.release = threading.Event()

    def render(self, text, *, current):
        if self.fail:
            self.fail = False
            raise LocalSpeechError("fixture-fallback")
        if self.hold:
            self.hold = False
            self.started.set()
            expires = time.monotonic() + 4
            while not self.release.wait(0.01) and time.monotonic() < expires:
                if not current():
                    raise LocalSpeechError("fixture-retired")
        return super().render(text, current=current)


def sources():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "complete": False,
        "spend": 0,
        "physical_hearing": False,
        "stages": [],
        "source_sha256": sources(),
    }
    fixture = fixture_module.RevisionTests()
    fixture.setUp()
    fixture.session.close()
    renderer = Renderer()
    fixture.model.plan = {"reply": ANSWER, "action": None}

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    try:
        with (
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected external provider")
            ) as outbound,
            browser(chrome, output, profile_prefix="vance-smooth-chrome-") as (rpc, js, click, screenshot),
        ):
            rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVE)

            def enter(lab):
                rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                until(
                    lambda: js(
                        "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                    ),
                    seconds=25,
                )
                if js("!el('studio-onboarding').hidden"):
                    click("#setup-skip")
                try:
                    until(
                        lambda: js(
                            "studioLocalReview&&!!neuralKey&&el('speak').checked&&!el('smooth-playback-option').hidden&&!el('smooth-playback').disabled"
                        ),
                        seconds=12,
                    )
                except TimeoutError:
                    report["readiness_diagnostic"] = js("({connected,closed,studioLocalReview,studioCompanyActive,companyMuted,browserMute,priorityPending,neuralKey:!!neuralKey,neuralStreaming,active:stockVoiceState?.active??null,saved:stockVoiceState?.saved??null,stockCanUse:stockCanUse(),localePocket:voiceLocalePlan(localeSaved||{},voices,el('voice').value).pocket,neural:el('neural').checked,speak:el('speak').checked,hidden:el('smooth-playback-option').hidden,disabled:el('smooth-playback').disabled,available:smoothPlaybackAvailable()})")
                    raise
                assert js("!el('smooth-playback').checked&&smoothPlayback===false")
                rpc(
                    "Runtime.evaluate",
                    expression="window.VancePcmSpeech.prepare()",
                    userGesture=True,
                    returnByValue=True,
                )
                until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)

            def submit(text):
                until(lambda: js("!el('send').disabled&&!pending&&!replyIsPlaying()"), seconds=15)
                n = js("qa.presentationFrames.length")
                js(f"el('text').value={json.dumps(text)};true")
                click("#send")
                until(lambda: js("qa.presentationFrames.length") > n, seconds=15)
                return js("qa.presentationFrames.at(-1)")

            def settle(lab, frame, state="played"):
                g = frame["generation"]
                until(
                    lambda: any(
                        row["generation"] == g and row["state"] == state
                        for row in journal(fixture.store, lab.session.id)["turns"]
                    ),
                    seconds=18,
                )
                until(lambda: js("!pending&&!replyIsPlaying()"), seconds=10)
                return next(
                    row for row in journal(fixture.store, lab.session.id)["turns"] if row["generation"] == g
                )

            def exact(lab, text, kind):
                media = js("qa.media.length")
                http = js("qa.smoothHttp.length")
                audio = js("qa.smoothAudio.length")
                before = len(renderer.records)
                frame = submit(text)
                row = settle(lab, frame)
                g = frame["generation"]
                assert row["assistant"] == ANSWER and row["heard"] == len(ANSWER)
                acks = js("qa.presentationAcks.filter(x=>x.type==='played'&&x.generation===" + str(g) + ")")
                assert acks[-1]["complete"] is True and acks[-1]["heard"] == len(ANSWER)
                records = renderer.records[before:]
                assert records and all(r["kind"] == kind for r in records)
                if kind == "stream":
                    assert js("qa.media.length") > media and js("qa.smoothHttp.length") == http
                else:
                    assert js("qa.media.length") == media
                    ranges = js(f"qa.smoothHttp.slice({http})")
                    voices = js(f"qa.smoothAudio.slice({audio})")
                    assert (
                        ranges
                        and ranges[0]["start"] == 0
                        and ranges[-1]["end"] == len(ANSWER)
                        and all(r["generation"] == g and r["status"] == 200 for r in ranges)
                    )
                    assert (
                        all(a["end"] == b["start"] for a, b in zip(ranges, ranges[1:]))
                        and len(voices) == len(ranges)
                        and all(v["started"] and v["ended"] for v in voices)
                    )
                return g

            with room(fixture.pilot, renderer, report) as lab:
                enter(lab)
                prefs = fixture.store.account("owner")["preferences"]
                exact(lab, "Tell me about a telescope.", "stream")
                until(lambda: js("!el('smooth-playback').disabled"))
                click("#smooth-playback")
                assert js("smoothPlayback===true&&el('smooth-playback').checked")
                exact(lab, "Tell me about an observatory.", "buffered")
                assert fixture.store.account("owner")["preferences"] == prefs
                js("el('smooth-playback').scrollIntoView({block:'center',behavior:'instant'});true")
                screenshot("01-smooth-desktop")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=False,
                )
                js("el('smooth-playback').scrollIntoView({block:'center',behavior:'instant'});true")
                assert js("document.documentElement.scrollWidth<=innerWidth")
                screenshot("02-smooth-mobile")
                rpc("Emulation.clearDeviceMetricsOverride")
                mark(
                    "default-stream-and-explicit-exact-buffered-range-ack-mobile",
                    normal_preferences_unchanged=True,
                )
                renderer.hold = True
                renderer.started.clear()
                renderer.release.clear()
                g = submit("Tell me about a quiet night.")["generation"]
                until(renderer.started.is_set, seconds=8)
                assert js("el('smooth-playback').disabled")
                click("#stop")
                renderer.release.set()
                row = settle(lab, {"generation": g}, "interrupted")
                assert (
                    row["heard"] == 0
                    and not row["assistant"]
                    and not js(
                        "qa.presentationAcks.some(x=>x.generation==="
                        + str(g)
                        + "&&x.type==='played'&&x.complete===true)"
                    )
                )
                until(lambda: js("!el('smooth-playback').disabled"), seconds=10)
                assert js("smoothPlayback===true")
                mark("stop-during-buffering-no-complete-ack-or-hidden-tail")
                renderer.fail = True
                before = js("qa.installed")
                frame = submit("Tell me about a bright star.")
                g = frame["generation"]
                until(
                    lambda: js("qa.smoothHttp.some(x=>x.generation===" + str(g) + "&&x.status===503)"),
                    seconds=8,
                )
                # Windows installed synthesis in unattended muted Chrome may
                # not deliver an end callback. Observe actual fallback routing,
                # then use the existing Stop control rather than claim hearing.
                until(
                    lambda: js("qa.installed") > before
                    or js("el('status').textContent.includes('available as text')"),
                    seconds=8,
                )
                if js("replyIsPlaying()||speechSynthesis.speaking"):
                    click("#stop")
                    until(lambda: js("!pending&&!replyIsPlaying()"), seconds=10)
                assert js("smoothPlayback===true")
                until(lambda: js("!el('smooth-playback').disabled"), seconds=10)
                click("#smooth-playback")
                assert js("smoothPlayback===false")
                exact(lab, "Tell me about the stars.", "stream")
                mark("buffered-failure-existing-fallback-and-switch-back-stream")
                frame = submit("Company on private-fixture")
                settle(lab, frame)
                assert js("el('smooth-playback-option').hidden")
                frame = submit("Company off")
                settle(lab, frame)
                until(lambda: js("!el('smooth-playback-option').hidden"))
                click("#leave")
                until(lambda: js("closed"))
                assert js("smoothPlayback===false")
                mark("company-ineligible-end-retires")
            assert report["relay_closed"] and report["relay_worker_closed"]
            offline = build_owner_pilot(
                {"state_directory": str(Path(fixture.store.path).parent)},
                fixture.store,
                fixture.model,
                "owner",
                allow_local_only=True,
                daily_model_calls=30,
                offline=True,
            )
            try:
                with room(offline, renderer, report) as lab:
                    enter(lab)
                    click("#smooth-playback")
                    exact(lab, "Tell me about a local telescope.", "buffered")
                    click("#leave")
                    until(lambda: js("closed"))
                    mark("offline-explicit-same-buffered-route-fresh-session-default")
            finally:
                offline.close()
            assert not outbound.called and not fixture.calendar.writes
            assert js("qa.requests===0")
    finally:
        renderer.release.set()
        fixture.pilot.close()
        fixture.doCleanups()
        markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"] = (
            len(markers) == 1
            and markers[0]["verified_closed"]
            and markers[0]["after"]["active"] == 0
            and markers[0]["body_state"] == "completed"
        )
        report["sources_unchanged"] = sources() == report["source_sha256"]
        report["complete"] = len(report["stages"]) == 5 and all(
            report.get(k)
            for k in ("relay_closed", "relay_worker_closed", "chrome_closed", "sources_unchanged")
        )
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    assert report["complete"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output), indent=2))
