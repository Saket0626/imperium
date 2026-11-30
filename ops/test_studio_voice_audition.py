"""Actual muted Chromium + authenticated stock-preview endpoint; pinned speech bytes."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import wave

from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech, STOCK_PREVIEW_TEXT
from imperium.pilot.store import Store
from test_pilot_offline_owner import OfflineOwnerTests
from test_voice_studio_stock_voices import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


PINNED_SHA256 = "1e9f5b05592bc918b26e0829ec4d6ed258e9abf2875171c607034ddd138e2d70"
INSTRUMENT = r"""(()=>{
  const Native=window.Audio,originalTimeout=window.setTimeout.bind(window);
  window.qaAudition={mode:'normal',media:[],deadline:[],accelerate:false,requests:[]};
  window.setTimeout=(callback,delay,...args)=>{
    if(delay===25000&&qaAudition.accelerate){qaAudition.deadline.push(delay);return originalTimeout(callback,220,...args);}
    return originalTimeout(callback,delay,...args);
  };
  const fetchActual=window.fetch.bind(window);
  window.fetch=async(url,...args)=>{
    const path=new URL(String(url),location.href).pathname;
    const response=await fetchActual(url,...args);
    if(path==='/stock-preview')qaAudition.requests.push({status:response.status,path});
    return response;
  };
  window.Audio=class extends Native{
    constructor(url){super(url);this.row={playing:0,ended:0,paused:0,mode:qaAudition.mode};qaAudition.media.push(this.row);
      this.addEventListener('playing',()=>this.row.playing++);
      this.addEventListener('ended',()=>this.row.ended++);
    }
    play(){if(qaAudition.mode==='reject')return Promise.reject(Error('fixture output rejected'));if(qaAudition.mode==='hang')return new Promise(()=>{});return super.play();}
    pause(){this.row.paused++;return super.pause();}
  };
})()"""


class NoModel:
    def respond(self, **_context):
        raise AssertionError("unexpected model call")


class PinnedPocket(PocketSpeech):
    """Real preview path and closed WAV; substitute only a known public stock PCM clip."""

    def __init__(self, clip):
        super().__init__(65535)
        assert sha256(clip).hexdigest() == PINNED_SHA256
        with wave.open(BytesIO(clip), "rb") as source:
            assert (source.getnchannels(), source.getsampwidth(), source.getframerate()) == (1, 2, 24000)
            self.pcm = source.readframes(source.getnframes())
        self.calls = []
        self.fail = False

    @property
    def stock_voices(self):
        return ("pocket-george",)

    def stream(self, text, *, current, _preview_voice=None):
        assert text == STOCK_PREVIEW_TEXT and _preview_voice == "pocket-george" and current()
        self.calls.append({"voice": _preview_voice, "identical_request": True, "failed": self.fail})
        if self.fail:
            raise LocalSpeechError("fixture-renderer-unavailable")
        yield self.pcm


def run(chrome, output, audio):
    output.mkdir(parents=True, exist_ok=False)
    speech = PinnedPocket(audio.read_bytes())
    report = {
        "complete": False,
        "spend": 0,
        "stages": [],
        "physical_hearing_verified": False,
        "pinned_wav_sha256": PINNED_SHA256,
        "pinned_pcm_sha256": sha256(speech.pcm).hexdigest(),
        "actual_new_synthesis": False,
        "browser_muted": True,
    }

    def mark(stage, **fields):
        report["stages"].append(stage)
        report.update(fields)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    with TemporaryDirectory(prefix="vance-voice-audition-owner-") as directory:
        store = Store(Path(directory) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        pilot = Pilot(store, reasoner=NoModel(), sms_adapter=None, daily_model_calls=0, capabilities={})
        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("external HTTP forbidden")
                ) as external,
                browser(chrome, output, profile_prefix="vance-voice-audition-chrome-") as (
                    rpc,
                    js,
                    click,
                    screenshot,
                ),
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=INSTRUMENT)

                def gesture(selector):
                    rpc(
                        "Runtime.evaluate",
                        expression=f"document.querySelector({json.dumps(selector)}).click()",
                        userGesture=True,
                        returnByValue=True,
                    )

                def connect(lab):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'&&typeof el==='function'"
                        ),
                        seconds=25,
                    )
                    assert js("document.body.dataset.stage==='welcome'")
                    click("#setup-next")
                    until(
                        lambda: js(
                            "document.body.dataset.stage==='audio'&&!el('setup-stock-voice').hidden&&!el('setup-stock-preview').disabled"
                        )
                    )

                def hidden():
                    return js("el('setup-voice-audition').hidden&&el('setup-voice-audition-feedback').hidden")

                def audition():
                    gesture("#setup-stock-preview")
                    until(
                        lambda: js(
                            "!stockPreview&&el('setup-voice-audition-status').textContent==='Browser sample finished. How did the speech sound?'"
                        ),
                        seconds=15,
                    )
                    assert js(
                        "!el('setup-voice-audition-feedback').hidden&&el('setup-voice-audition-recovery').hidden&&qaAudition.media.at(-1).playing>=1&&qaAudition.media.at(-1).ended===1"
                    )

                def recover(expected):
                    assert js(
                        f"!el('setup-voice-audition-recovery').hidden&&el('setup-voice-audition-feedback').hidden&&el('setup-voice-audition-recovery').dataset.outcome==={json.dumps(expected)}&&!el('setup-next').disabled"
                    )

                with room(pilot, speech) as lab:
                    connect(lab)
                    before = store.account("owner")["preferences"]
                    assert hidden() and not speech.calls and js("qaAudition.media.length===0")
                    gesture("#speaker-check")
                    until(lambda: js("!el('speaker-check-feedback').hidden"))
                    click("#speaker-heard")
                    audition()
                    assert js(
                        "el('speaker-check-status').textContent==='You reported hearing the test sound.'"
                    )
                    screenshot("voice-browser-complete-awaiting-user")
                    click("#setup-voice-silent")
                    recover("silent")
                    assert js(
                        "el('speaker-check-status').textContent==='You reported hearing the test sound.'&&el('setup-voice-audition-status').textContent==='You reported no audible voice.'"
                    )
                    screenshot("voice-silent-recovery-desktop")
                    audition()
                    click("#setup-voice-clear")
                    assert js(
                        "el('setup-voice-audition-status').textContent==='You reported hearing the voice clearly.'&&el('setup-voice-audition-recovery').hidden"
                    )
                    mark("actual-muted-playback-tone-and-voice-independent-explicit-report")

                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=320,
                        height=568,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    audition()
                    buttons = js(
                        "[...el('setup-voice-audition-feedback').querySelectorAll('button')].map(b=>{const box=b.getBoundingClientRect(),r=document.createRange();r.selectNodeContents(b);return {width:box.width,height:box.height,text_fits:[...r.getClientRects()].every(t=>t.left>=box.left-1&&t.right<=box.right+1&&t.top>=box.top-1&&t.bottom<=box.bottom+1)};})"
                    )
                    assert all(b["width"] >= 44 and b["height"] >= 44 and b["text_fits"] for b in buttons)
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    js("el('setup-voice-audition-feedback').scrollIntoView({block:'center'})")
                    screenshot("voice-feedback-mobile")
                    click("#setup-voice-quiet")
                    recover("quiet")
                    js("el('setup-voice-audition-recovery').scrollIntoView({block:'center'})")
                    screenshot("voice-quiet-recovery-mobile")
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    rpc("Emulation.clearDeviceMetricsOverride")
                    mark("mobile-quiet-recovery-touch-size-no-overflow", mobile_buttons=buttons)

                    speech.fail = True
                    gesture("#setup-stock-preview")
                    until(lambda: js("!stockPreview&&qaAudition.requests.at(-1)?.status===503"))
                    recover("unavailable")
                    assert js("el('setup-voice-audition-status').textContent.includes('could not complete')")
                    speech.fail = False
                    js("qaAudition.mode='reject'")
                    gesture("#setup-stock-preview")
                    until(lambda: js("!stockPreview&&qaAudition.media.at(-1)?.mode==='reject'"))
                    recover("unavailable")
                    js("qaAudition.mode='hang';qaAudition.accelerate=true")
                    gesture("#setup-stock-preview")
                    until(lambda: js("!stockPreview&&qaAudition.deadline.at(-1)===25000"))
                    recover("timeout")
                    assert js(
                        "el('setup-stock-preview').textContent==='Hear VANCE'&&el('setup-stock-voice-status').textContent.includes('timed out')&&qaAudition.media.at(-1)?.mode==='hang'&&qaAudition.media.at(-1).paused>=1"
                    )
                    js("qaAudition.mode='normal';qaAudition.accelerate=false")
                    mark(
                        "actual-renderer-http-failure-output-rejection-and-scaled-deadline",
                        timing_fixture="25000ms requested; accelerated to 220ms for hung play",
                    )

                    audition()
                    click("#setup-next")
                    assert hidden()
                    click("#setup-back")
                    assert hidden()
                    gesture("#setup-stock-preview")
                    until(lambda: js("stockPreview?.player"))
                    js("window.retiredStockCallback=stockPreview.player.onended")
                    click("#setup-stock-preview")
                    assert hidden() and js("!stockPreview")
                    js("window.retiredStockCallback();delete window.retiredStockCallback")
                    assert hidden()
                    audition()
                    js(
                        "Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'))"
                    )
                    assert hidden()
                    js("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
                    js("el('setup-voice-clear').dispatchEvent(new Event('click'))")
                    assert hidden()
                    audition()
                    click("#setup-skip")
                    assert hidden() and js("!el('studio-room').hidden")
                    js("el('stock-voice-panel').closest('details').open=true")
                    gesture("#stock-voice-preview")
                    until(
                        lambda: js(
                            "!stockPreview&&el('stock-voice-status').textContent.includes('sample finished')"
                        ),
                        seconds=15,
                    )
                    assert hidden() and store.account("owner")["preferences"] == before
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                    assert hidden()
                    mark("retired-replay-stop-hidden-navigation-normal-preview-and-session-end")

                offline = OfflineOwnerTests()
                offline.setUp()
                try:
                    offline.build_offline()
                    offline.session.close()
                    with room(offline.pilot, speech) as lab:
                        connect(lab)
                        assert js("studioOwnerOffline===true")
                        audition()
                        click("#setup-voice-clear")
                        assert js(
                            "el('setup-voice-audition-status').textContent==='You reported hearing the voice clearly.'"
                        )
                        click("#setup-exit")
                        until(lambda: js("el('studio-header-state').textContent==='Session ended'"))
                        assert hidden()
                    assert not offline.model.calls
                    mark("offline-owner-separate-session-explicit-report")
                finally:
                    offline.doCleanups()
                assert external.call_count == 0

            markers = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
            assert (
                len(markers) == 1
                and markers[0]["verified_closed"] is True
                and markers[0]["body_state"] == "completed"
            )
            mark(
                "closed",
                complete=True,
                browser_closed=True,
                provider_calls=0,
                model_calls=0,
                exact_preview_requests=len(speech.calls),
            )
            return report
        finally:
            pilot.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--chrome", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument(
        "--audio", type=Path, default=Path(".vance/stock-voice-default-probe/pocket-george-0.wav")
    )
    args = cli.parse_args()
    print(json.dumps(run(args.chrome, args.output, args.audio), indent=2))
