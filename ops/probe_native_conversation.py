"""Matched real LFM3 synthetic hesitation/correction through the isolated lab.

One exact pinned local process and one owned muted Chromium. No user mic,
account, external tool, new download, or paid provider. Synthetic input and
model outputs are saved only to the explicit ignored evidence directory.
"""

from __future__ import annotations

import argparse
import audioop
import base64
from contextlib import contextmanager
from functools import partial
import hashlib
import http.client
import json
from pathlib import Path
import secrets
import socket
import subprocess
import threading
import time
import wave

from websockets.sync.server import serve

from imperium.pilot.model_runtime import WindowsLifetime
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
from vance_native_voice_lab import session, static
import run_shared_voice_studio as studio


ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / ".vance/assets/ollama-v0.40.16-cpu/lib/ollama/llama-server.exe"
MODEL = ROOT / ".vance/lfm3-audio-gguf/LFM3-Audio-2B-Q4_K_M.gguf"
PROJECTOR = ROOT / ".vance/lfm3-audio-gguf/mmproj-LFM3-Audio-2B-Q4_K_M.gguf"
ARTIFACTS = {
    EXE: "740af7a7897cc7848cc9d8ee58e91889c10341f364c437f9b62bf4e254b4e7ac",
    MODEL: "9a773289bd321ed879cd3a76545f6aca506e403851a45fb315420aee45625be2",
    PROJECTOR: "1a3a895160aad17c1f52117a6ee4cea8e68988651ea5a33c5b990539e8eae81d",
}
RATE = 16000
PAUSE_MS = 1050
LITERALS = {
    "prefix": "For a fictional practice time, let's choose Thursday at noon, uh,",
    "suffix": "Actually, Friday at two thirty in the afternoon. What is the final choice?",
    "correction": "Wait, actually Saturday at three in the afternoon. What day and time did we settle on?",
}


def wav_write(path, pcm, rate):
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        output.writeframes(pcm)


def fixture_inputs(output):
    """Render synthetic local Desktop SAPI with no actual mic or network."""
    environment = studio.isolated_environment()
    environment["VANCE_NATIVE_FIXTURE_DIR"] = str(output.resolve())
    commands = [
        "Add-Type -AssemblyName System.Speech;",
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;",
        "$s.SelectVoice('Microsoft Zira Desktop'); $s.Rate=0; $s.Volume=100;",
        "$format=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono);",
        "try {",
    ]
    for name, literal in LITERALS.items():
        text = literal.replace("'", "''")
        commands.append(
            f"$s.SetOutputToWaveFile((Join-Path $env:VANCE_NATIVE_FIXTURE_DIR '{name}.wav'),$format); $s.Speak('{text}'); $s.SetOutputToNull();"
        )
    commands.append("} finally { $s.Dispose() }")
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", " ".join(commands)],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=True,
        timeout=20,
    )
    pcm = {}
    for name in LITERALS:
        with wave.open(str(output / f"{name}.wav"), "rb") as clip:
            assert (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) == (1, 2, RATE)
            raw = clip.readframes(clip.getnframes())
        # Bound the deliberately inserted quiet window, while retaining a
        # small low-energy margin at both ends of every spoken segment.
        block = RATE * 2 // 100
        signal = [at for at in range(0, len(raw), block) if audioop.rms(raw[at : at + block], 2) >= 100]
        assert signal
        pcm[name] = raw[max(0, signal[0] - 2 * block) : min(len(raw), signal[-1] + 3 * block)]
    initial = pcm["prefix"] + bytes(2 * RATE * PAUSE_MS // 1000) + pcm["suffix"]
    correction = pcm["correction"]
    assert len(initial) <= 20 * RATE * 2 and len(correction) <= 10 * RATE * 2
    wav_write(output / "initial-paused.wav", initial, RATE)
    wav_write(output / "correction-trimmed.wav", correction, RATE)
    return (
        initial,
        correction,
        {
            "voice": "Microsoft Zira Desktop",
            "pause_ms": PAUSE_MS,
            "prefix_ms": len(pcm["prefix"]) / 32,
            "suffix_ms": len(pcm["suffix"]) / 32,
            "correction_ms": len(correction) / 32,
            "literals": LITERALS,
            "initial_sha256": hashlib.sha256(initial).hexdigest(),
            "correction_sha256": hashlib.sha256(correction).hexdigest(),
        },
    )


def artifacts():
    result = {}
    for path, expected in ARTIFACTS.items():
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        assert digest == expected, f"pinned artifact changed: {path.name}"
        result[path.name] = digest
    return result


@contextmanager
def model_process(output, result):
    port, key = studio.ports(1)[0], secrets.token_urlsafe(32)
    lifetime = WindowsLifetime()
    child = None
    start = time.monotonic()
    try:
        command = [
            str(EXE),
            "--model",
            str(MODEL),
            "--mmproj",
            str(PROJECTOR),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--ctx-size",
            "4096",
            "--parallel",
            "1",
            "--threads",
            "6",
            "--n-gpu-layers",
            "0",
            "--no-mmproj-offload",
            "--no-webui",
        ]
        with (output / "native.log").open("xb") as log:
            environment = studio.isolated_environment()
            environment["LLAMA_API_KEY"] = key
            child = subprocess.Popen(
                command,
                cwd=ROOT,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                close_fds=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

            def health():
                if child.poll() is not None:
                    raise RuntimeError("native LFM3 child exited")
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    connection.request("GET", "/health", headers={"Authorization": f"Bearer {key}"})
                    with connection.getresponse() as response:
                        return response.status == 200
                except OSError:
                    return False
                finally:
                    connection.close()

            until(health, seconds=90)
            result["native_health_ms"] = round((time.monotonic() - start) * 1000, 1)
            yield port, key
    finally:
        studio.stop_process(child, timeout=12)
        result["native_child_reaped"] = child is not None and child.poll() is not None
        result["native_port_cleanup"] = studio.confirm_port_cleanup(
            {"model": port if child is not None else None}
        )
        if result["native_child_reaped"] and result["native_port_cleanup"]["closed"]:
            lifetime.close()
        else:
            raise RuntimeError("native cleanup unverified")


OBSERVATION = r"""(()=>{
  if(!navigator.mediaDevices||typeof window.AudioContext!=='function')return;
  const NativeContext=window.AudioContext,NativeSocket=window.WebSocket;
  const qa=window.qa={events:[],finishes:[],responses:[],inputFrames:0,requests:0,sources:[],output:null};
  const now=()=>performance.now(),event=(kind,extra={})=>qa.events.push({kind,at:now(),...extra});
  const active=()=>qa.responses.at(-1);
  window.AudioContext=class extends NativeContext{constructor(...args){super(...args);qa.output=this;}};
  navigator.mediaDevices.getUserMedia=async()=>{
    qa.requests++;const ctx=new NativeContext(),dest=ctx.createMediaStreamDestination();await ctx.resume();
    qa.input={ctx,dest,track:dest.stream.getAudioTracks()[0]};return dest.stream;
  };
  window.playFixture=(label,encoded)=>{
    const raw=atob(encoded),n=raw.length/2,buf=qa.input.ctx.createBuffer(1,n,16000),samples=buf.getChannelData(0);
    for(let i=0;i<n;i++){const v=raw.charCodeAt(i*2)|(raw.charCodeAt(i*2+1)<<8);samples[i]=(v>=32768?v-65536:v)/32768;}
    const source=qa.input.ctx.createBufferSource();source.buffer=buf;source.connect(qa.input.dest);qa.sources.push(source);
    source.onended=()=>event('fixture-end',{label});event('fixture-start',{label});source.start();return true;
  };
  const sourceStart=AudioBufferSourceNode.prototype.start,sourceStop=AudioBufferSourceNode.prototype.stop;
  AudioBufferSourceNode.prototype.start=function(...args){if(this.context===qa.output&&active()){
    const r=active();r.schedules.push({at:now(),planned_delay_ms:Math.max(0,((args[0]??this.context.currentTime)-this.context.currentTime)*1000)});
  }return sourceStart.apply(this,args);};
  AudioBufferSourceNode.prototype.stop=function(...args){if(this.context===qa.output&&active())active().stops.push(now());return sourceStop.apply(this,args);};
  window.WebSocket=class extends NativeSocket{
    constructor(url,...args){super(url,...args);this.addEventListener('message',({data})=>{
      if(typeof data==='string'){
        const m=JSON.parse(data);
        if(m.type==='reply-start'){const r={finishAt:qa.finishes[qa.responses.length]?.at??null,createdAt:now(),firstPcmAt:null,text:'',status:null,doneAt:null,cancelAt:null,schedules:[],stops:[],chunks:[],lateBytes:0};qa.responses.push(r);}
        if(m.type==='text'&&active()&&active().cancelAt===null)active().text+=m.delta;
        if(m.type==='reply-end'&&active()){active().status=m.status;active().doneAt=now();}
        if(m.type==='error'||m.type==='busy')event('relay-'+m.type);
      }else if(data instanceof ArrayBuffer&&active()){
        const r=active();if(r.cancelAt!==null){r.lateBytes+=data.byteLength;return;}
        if(r.firstPcmAt===null)r.firstPcmAt=now();const bytes=new Uint8Array(data);let ascii='';for(const b of bytes)ascii+=String.fromCharCode(b);r.chunks.push(btoa(ascii));
      }
    });}
    send(value){if(value instanceof ArrayBuffer)qa.inputFrames++;
      else if(value==='finish'){const frame={at:now(),inputFrames:qa.inputFrames};qa.finishes.push(frame);event('finish');}
      else if(value==='interrupt'){if(active())active().cancelAt=now();event('interrupt');}
      return super.send(value);}
  };
})()"""


def acoustic_summary(pcm, rate=24000):
    if not pcm:
        return {"samples": 0}
    block = rate * 2 // 50
    energy = [audioop.rms(pcm[i : i + block], 2) for i in range(0, len(pcm), block)]
    signal = [i for i, v in enumerate(energy) if v >= 300]
    longest = current = 0
    if signal:
        for v in energy[signal[0] : signal[-1] + 1]:
            current = current + 1 if v < 300 else 0
            longest = max(longest, current)
    return {
        "samples": len(pcm) // 2,
        "duration_ms": round(len(pcm) / 48, 1),
        "peak": audioop.max(pcm, 2),
        "rms": audioop.rms(pcm, 2),
        "longest_internal_low_energy_ms": longest * 20,
    }


def graded_arm(mode, source, output):
    responses = []
    for index, row in enumerate(source["responses"], 1):
        pcm = b"".join(base64.b64decode(chunk, validate=True) for chunk in row.pop("chunks"))
        assert len(pcm) <= 30 * 24000 * 2 and len(pcm) % 2 == 0
        if pcm:
            wav_write(output / f"{mode}-response-{index}.wav", pcm, 24000)
        first = row["firstPcmAt"]
        finish = row["finishAt"]
        row["finish_to_first_pcm_ms"] = (
            round(first - finish, 1) if first is not None and finish is not None else None
        )
        row["finish_to_first_schedule_ms"] = (
            round(row["schedules"][0]["at"] - finish, 1) if row["schedules"] and finish is not None else None
        )
        row["cancel_to_done_ms"] = (
            round(row["doneAt"] - row["cancelAt"], 1)
            if row["doneAt"] is not None and row["cancelAt"] is not None
            else None
        )
        row["late_schedules_after_cancel"] = (
            sum(x["at"] > row["cancelAt"] for x in row["schedules"]) if row["cancelAt"] is not None else 0
        )
        row["acoustics"] = acoustic_summary(pcm)
        responses.append(row)
    events = source["events"]
    initial_end = next(
        (e["at"] for e in events if e["kind"] == "fixture-end" and e.get("label") == "initial"), None
    )
    correction_start = next(
        (e["at"] for e in events if e["kind"] == "fixture-start" and e.get("label") == "correction"), None
    )
    correction_end = next(
        (e["at"] for e in events if e["kind"] == "fixture-end" and e.get("label") == "correction"), None
    )
    before_end = (
        sum(f["at"] < initial_end - 100 for f in source["finishes"]) if initial_end is not None else None
    )
    stops = [
        at
        for row in responses
        for at in row["stops"]
        if correction_start is not None and at >= correction_start
    ]
    final = responses[-1]["text"].casefold() if responses else ""
    return {
        "mode": mode,
        "events": events,
        "finishes": source["finishes"],
        "responses": responses,
        "inputFrames": source["inputFrames"],
        "premature_initial_finishes": before_end,
        "correction_start_to_stop_ms": round(min(stops) - correction_start, 1) if stops else None,
        "final_answer_saturday_three": "saturday" in final and ("three" in final or "3" in final),
        "correction_clip_ended": correction_end is not None,
    }


def browser_arm(mode, lab_url, initial, correction, rpc, js, click, output):
    rpc("Page.navigate", url="about:blank")
    until(lambda: js("location.href==='about:blank'"))
    rpc("Page.navigate", url=lab_url)
    until(lambda: js("typeof start==='function'&&document.getElementById('room')!==null"))
    if js("!byId('onboarding').hidden"):
        click("#setup-skip")
    js(f"byId('pace').value={json.dumps(mode)};byId('pace').dispatchEvent(new Event('change'))")
    rpc("Runtime.evaluate", expression="byId('start').click()", userGesture=True, returnByValue=True)
    until(lambda: js("byId('status').textContent==='Listening…'&&micFrames>0"), seconds=45)
    assert js("qa.requests===1")
    arm_error = None
    try:
        js(f"playFixture('initial',{json.dumps(base64.b64encode(initial).decode('ascii'))})")
        # Wait for the reply to the whole initial waveform, not a premature
        # prefix response, and inject correction while output is scheduled.
        until(
            lambda: js(
                "(()=>{const end=qa.events.find(e=>e.kind==='fixture-end'&&e.label==='initial');const r=qa.responses.at(-1);return !!end&&!!r&&r.finishAt>=end.at-100&&r.schedules.length>0&&playing.size>0;})()"
            ),
            seconds=35,
        )
        js(f"playFixture('correction',{json.dumps(base64.b64encode(correction).decode('ascii'))})")
        until(
            lambda: js(
                "(()=>{const end=qa.events.find(e=>e.kind==='fixture-end'&&e.label==='correction');const r=qa.responses.at(-1);return !!end&&!!r&&r.finishAt>=end.at-100&&r.status!==null&&!busy&&!utterance&&!playing.size;})()"
            ),
            seconds=40,
        )
    except TimeoutError:
        # A missed timing/response gate is a result, not permission to
        # retry that arm. Preserve its raw rows and independently run the
        # other matched arm only after verified session cleanup.
        arm_error = "conversation-deadline"
    finally:
        raw = js(
            "({events:qa.events,finishes:qa.finishes,responses:qa.responses,inputFrames:qa.inputFrames})"
        )
        graded = graded_arm(mode, raw, output)
        graded["arm_status"] = "partial" if arm_error else "completed"
        graded["arm_error"] = arm_error
        (output / f"{mode}.json").write_text(json.dumps(graded, indent=2), encoding="utf-8")
        if js("!byId('end').disabled"):
            click("#end")
        until(lambda: js("!socket&&!context&&byId('thread').childElementCount===0"))
        js("qa.input.track.stop();qa.input.ctx.close()")
    return graded


def run(chrome, output, order):
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "artifacts": artifacts(),
        "order": order,
        "physical_mic": False,
        "physical_listener": False,
        "arms": [],
    }
    initial, correction, report["fixture"] = fixture_inputs(output)
    relay_port = None
    try:
        with model_process(output, report) as (port, key), socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            relay_port = listener.getsockname()[1]
            origin = f"http://127.0.0.1:{relay_port}"
            token = secrets.token_urlsafe(24)
            slot = threading.Lock()
            with serve(
                partial(session, port, key, token, slot, None),
                sock=listener,
                origins=[origin],
                process_request=partial(static, origin),
                compression=None,
                max_size=4096,
                close_timeout=1,
            ) as lab:
                thread = threading.Thread(target=lab.serve_forever, daemon=True)
                thread.start()
                try:
                    with browser(chrome, output, profile_prefix="vance-lfm3-conversation-chrome-") as (
                        rpc,
                        js,
                        click,
                        _screenshot,
                    ):
                        rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVATION)
                        for mode in order:
                            report["arms"].append(
                                browser_arm(
                                    mode, f"{origin}/#{token}", initial, correction, rpc, js, click, output
                                )
                            )
                            until(lambda: not slot.locked(), seconds=8)
                finally:
                    lab.shutdown()
                    thread.join(5)
                    assert not thread.is_alive() and not slot.locked()
    except Exception as error:
        report["error_type"] = type(error).__name__
        raise
    finally:
        report["lab_port_cleanup"] = studio.confirm_port_cleanup({"relay": relay_port})
        markers = [
            json.loads(path.read_text(encoding="utf-8")) for path in output.glob("browser-ownership-*.json")
        ]
        report["chrome_owned_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["lab_port_cleanup"]["closed"] and report["chrome_owned_closed"]
    print(
        json.dumps(
            {
                "arms": [
                    {
                        "mode": a["mode"],
                        "premature_initial_finishes": a["premature_initial_finishes"],
                        "final_answer_saturday_three": a["final_answer_saturday_three"],
                        "correction_start_to_stop_ms": a["correction_start_to_stop_ms"],
                    }
                    for a in report["arms"]
                ],
                "native_child_reaped": report["native_child_reaped"],
                "chrome_owned_closed": report["chrome_owned_closed"],
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--order", choices=("patient-first", "quick-first"), default="patient-first")
    args = parser.parse_args()
    run(
        args.chrome, args.out, ["patient", "quick"] if args.order == "patient-first" else ["quick", "patient"]
    )
