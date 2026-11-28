"""Actual shared Studio speech → Qwen → Pocket → spoken correction.

Disposable synthetic owner and MediaStream only. Pinned actual model,
recognizer, expressive renderer, authenticated Studio, no provider/action.
No physical mic, real owner journal, substitute model or canned reply.
"""

from __future__ import annotations

import argparse
import audioop
import base64
from contextlib import contextmanager
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
import wave
from unittest.mock import patch

from websockets.sync.server import serve

from grade_pocket_stock_voices import edit_distance, words
from imperium.pilot import reasoning
from imperium.pilot.local_speech import PocketSpeech, LocalSpeechError
from imperium.pilot.local_voice import BrowserVoiceLab, _studio_reasoner
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.reasoning import ChatReasoner, Cancellation
from imperium.pilot.same_turn_repair import analyze
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import run_shared_voice_studio as studio


ROOT = Path(__file__).resolve().parents[1]
RATE = 16000
PHRASES = {
    "initial-prefix": "What is the capital of Italy,",
    "initial-correction": "Actually, Spain? Tell me the capital and one thing about the city.",
    "followup": "Actually, Germany instead. Same question.",
}
EXPECTED_INITIAL = PHRASES["initial-prefix"] + " " + PHRASES["initial-correction"]
EXPECTED_FOLLOWUP = PHRASES["followup"]
INSTALLED_RECIPE_FIELDS = frozenset(
    {
        "normalShortcut",
        "launcherMatches",
        "targetMatches",
        "vulkan",
        "noThreadsOrContextOverride",
        "normalFlags",
        "defaultSixThreadsFourK",
    }
)


def source_hashes():
    paths = (
        "ops/probe_shared_spoken_correction.py",
        "ops/run_shared_voice_studio.py",
        "ops/vance-owner-studio.ps1",
        "prototype/imperium/pilot/reasoning.py",
        "prototype/imperium/pilot/same_turn_repair.py",
        "prototype/imperium/pilot/reply_guard.py",
        "prototype/imperium/pilot/local_voice.py",
        "prototype/imperium/pilot/voice_conversation.py",
        "prototype/imperium/pilot/model_runtime.py",
        "prototype/imperium/pilot/local_speech.py",
        "prototype/imperium/pilot/store.py",
        "prototype/imperium/pilot/voice_lab/voice.js",
    )
    return {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


def installed_recipe():
    """Verify the normal shortcut on-host; do not read its owner/config fields."""
    shell = shutil.which("pwsh")
    if not shell:
        raise RuntimeError("powershell-unavailable")
    script = r"""
$ErrorActionPreference='Stop'
$p=Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)) 'VANCE Studio\VANCE Studio.lnk'
if (!(Test-Path -LiteralPath $p -PathType Leaf)) { throw 'normal shortcut unavailable' }
$w=New-Object -ComObject WScript.Shell
try {
  $s=$w.CreateShortcut($p); $a=$s.Arguments
  $launcher=Join-Path (Get-Location) 'ops\vance-owner-studio.ps1'
  $expected='(?:^|\s)-File\s+"'+[regex]::Escape($launcher)+'"(?=\s|$)'
  [pscustomobject]@{
     normalShortcut=$true
     launcherMatches=([regex]::IsMatch($a,$expected,'IgnoreCase'))
     targetMatches=($s.TargetPath -ieq (Get-Command pwsh -CommandType Application | Select-Object -First 1).Source)
     vulkan=($a -match '(?i)(?:^|\s)-Device\s+vulkan(?=\s|$)')
     noThreadsOrContextOverride=($a -notmatch '(?i)(?:^|\s)-(?:Threads|ContextSize)(?=\s|$)')
     normalFlags=($a -notmatch '(?i)(?:^|\s)-(?:Offline|QuantizeSpeech|WarmModel|PreferWarmModel|RecognitionReview|ReconnectGoogle)(?=\s|$)')
  } | ConvertTo-Json -Compress
} finally { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($w) }
"""
    process = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", script],
        cwd=ROOT,
        env=studio.isolated_environment(),
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if process.returncode:
        raise RuntimeError("installed-normal-shortcut-read-failed")
    proof = json.loads(process.stdout)
    wrapper = (ROOT / "ops/vance-owner-studio.ps1").read_text(encoding="utf-8")
    proof["defaultSixThreadsFourK"] = bool(
        re.search(r"\[int\]\$Threads\s*=\s*6,", wrapper)
        and re.search(r"\[int\]\$ContextSize\s*=\s*4096,", wrapper)
    )
    if set(proof) != INSTALLED_RECIPE_FIELDS or not all(value is True for value in proof.values()):
        raise RuntimeError("installed-normal-shortcut-recipe-changed")
    return proof


def fixtures(output):
    environment = studio.isolated_environment()
    environment["VANCE_SYNTH_FIXTURE_DIR"] = str(output.resolve())
    command = [
        "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;",
        "$s.SelectVoice('Microsoft Zira Desktop'); $s.Rate=0; $s.Volume=100;",
        "$format=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono); try {",
    ]
    for name, phrase in PHRASES.items():
        command.append(
            f"$s.SetOutputToWaveFile((Join-Path $env:VANCE_SYNTH_FIXTURE_DIR '{name}.wav'),$format); $s.Speak('{phrase.replace(chr(39), chr(39) * 2)}'); $s.SetOutputToNull();"
        )
    command.append("} finally { $s.Dispose() }")
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", " ".join(command)],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=True,
        timeout=20,
    )
    pcm = {}
    block = RATE * 2 // 100
    for name in PHRASES:
        with wave.open(str(output / f"{name}.wav"), "rb") as source:
            assert (source.getnchannels(), source.getsampwidth(), source.getframerate()) == (1, 2, RATE)
            data = source.readframes(source.getnframes())
        active = [i for i in range(0, len(data), block) if audioop.rms(data[i : i + block], 2) >= 100]
        assert active
        pcm[name] = data[max(0, active[0] - 2 * block) : min(len(data), active[-1] + 3 * block)]
    initial = pcm["initial-prefix"] + bytes(RATE * 2 * 650 // 1000) + pcm["initial-correction"]
    followup = pcm["followup"]
    for name, data in (("initial", initial), ("followup", followup)):
        with wave.open(str(output / f"{name}-combined.wav"), "wb") as dest:
            dest.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            dest.writeframes(data)
    return (
        initial,
        followup,
        {
            "voice": "Microsoft Zira Desktop",
            "pause_ms": 650,
            "initial_ms": len(initial) / 32,
            "followup_ms": len(followup) / 32,
            "initial_sha256": hashlib.sha256(initial).hexdigest(),
            "followup_sha256": hashlib.sha256(followup).hexdigest(),
            "expected_initial": EXPECTED_INITIAL,
            "expected_followup": EXPECTED_FOLLOWUP,
        },
    )


def direct_asr(vosk_model, pcm):
    from vosk import KaldiRecognizer

    decoder = KaldiRecognizer(vosk_model, RATE)
    parts = []
    for offset in range(0, len(pcm), 3200):
        if decoder.AcceptWaveform(pcm[offset : offset + 3200]):
            parts.append(json.loads(decoder.Result())["text"])
    parts.append(json.loads(decoder.FinalResult())["text"])
    return " ".join(part for part in parts if part)


class ObservedPocket(PocketSpeech):
    def __init__(self, port):
        super().__init__(port)
        self.records = []

    def stream(self, text, *, current, _preview_voice=None):
        row = {
            "text": text,
            "voice": self.stock_voice,
            "samples": 0,
            "first_pcm_ms": None,
            "complete": False,
            "error": None,
        }
        begun = time.monotonic()
        self.records.append(row)
        try:
            for pcm in super().stream(text, current=current, _preview_voice=_preview_voice):
                if row["first_pcm_ms"] is None:
                    row["first_pcm_ms"] = round((time.monotonic() - begun) * 1000, 1)
                row["samples"] += len(pcm) // 2
                yield pcm
            row["complete"] = True
        except LocalSpeechError as error:
            row["error"] = str(error)
            raise
        except GeneratorExit:
            row["error"] = "retired"
            raise
        finally:
            row["wall_ms"] = round((time.monotonic() - begun) * 1000, 1)


@contextmanager
def native(output, report):
    port, speech_port = studio.ports(2)
    key = secrets.token_urlsafe(36)
    stop = threading.Event()
    environment = studio.isolated_environment(key)
    python, child_environment = studio.python_executable(environment)
    owner_recipe = report.get("owner_recipe", False)
    device, context_size = ("vulkan", 4096) if owner_recipe else ("cpu", 8192)
    config = studio.model_configuration(output / "model-state", port, 6, context_size, device)
    report["native_recipe"] = {"device": device, "threads": 6, "context_size": context_size}
    config_path = output / "model.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    studio.validate_pocket(stop)
    lifetime = WindowsLifetime()
    model = speech = None
    try:
        began = time.monotonic()
        model = studio.start_process(
            [python, "-m", "imperium.pilot.cli", "--config", str(config_path), "model-run", "--supervised"],
            child_environment,
            input_pipe=True,
        )
        studio.wait_until(
            lambda: model_health(config, environment=environment)["ready"],
            [model],
            stop,
            180,
            "shared-model-not-ready",
        )
        report["model_transport_ready_ms"] = round((time.monotonic() - began) * 1000, 1)
        canary = time.monotonic()
        report["actual_model_readiness"] = studio.probe_with_stop(
            synthetic_probe, config, key, stop, model, Cancellation()
        )
        report["model_canary_ms"] = round((time.monotonic() - canary) * 1000, 1)
        speech = studio.start_process(
            [
                str(studio.POCKET_EXE),
                "serve",
                "--host",
                "127.0.0.1",
                "--port",
                str(speech_port),
                "--config",
                str(studio.POCKET_CONFIG),
                "--default-voice",
                str(studio.POCKET_VOICE),
            ],
            studio.isolated_environment(),
        )
        studio.wait_until(
            lambda: studio.pocket_health(speech_port), [model, speech], stop, 45, "shared-pocket-not-ready"
        )
        renderer = ObservedPocket(speech_port)
        warmup = renderer.render("Ready.", current=lambda: True)
        with wave.open(BytesIO(warmup)) as wav:
            assert wav.getframerate() == 24000 and wav.getnframes() > 0
        report["speech_readiness"] = renderer.records.pop()
        if owner_recipe:
            # Same constructor the normal owner launcher calls; no private
            # research opt-in or actual owner config enters the fixture.
            reasoner = _studio_reasoner(
                config["reasoning"],
                key,
                None,
                owner_local_review=True,
                owner_offline=False,
                crew_timezone=None,
            )
            report["default_factory_selected_derived"] = (
                reasoner._same_turn_repair_rewrite and not reasoner._same_turn_repair
            )
            if not report["default_factory_selected_derived"]:
                reasoner.close()
                raise RuntimeError("normal-studio-repair-default-not-admitted")
        else:
            reasoner = ChatReasoner(
                config["reasoning"]["endpoint"],
                "vance-local",
                api_key=key,
                timeout=60,
                max_tokens=384,
                _compact_local_clock=True,
                _same_turn_repair_rewrite=report.get("repair_rewrite", False),
            )
        try:
            if report.get("repair_rewrite"):
                # Observation only: delegate the exact real request to the
                # pinned transport. Synthetic owner utterances are test data.
                original_stream = reasoning._stream_local
                report["actual_model_owner_messages"] = []

                def observe(endpoint, request, *args, **kwargs):
                    report["actual_model_owner_messages"].append(
                        [row["content"] for row in request["messages"] if row["role"] == "user"]
                    )
                    return original_stream(endpoint, request, *args, **kwargs)

                if owner_recipe:
                    # Request metrics are optional, bounded numbers only. The
                    # delegated request, response and authority are unchanged.
                    original_respond = reasoner.respond
                    report["actual_model_stages"] = []

                    def observe_stages(**context):
                        metrics = {}
                        try:
                            return original_respond(**context, metrics=metrics)
                        finally:
                            report["actual_model_stages"].append(
                                {
                                    name: value
                                    for name, value in metrics.items()
                                    if name
                                    in {
                                        "provider_prompt_ms",
                                        "provider_output_ms",
                                        "provider_prompt_tokens",
                                        "provider_prompt_evaluated_tokens",
                                        "provider_cached_tokens",
                                        "provider_output_tokens",
                                    }
                                }
                            )

                    with (
                        patch.object(reasoning, "_stream_local", side_effect=observe),
                        patch.object(reasoner, "respond", side_effect=observe_stages),
                    ):
                        yield config, reasoner, renderer
                else:
                    with patch.object(reasoning, "_stream_local", side_effect=observe):
                        yield config, reasoner, renderer
            else:
                yield config, reasoner, renderer
        finally:
            reasoner.close()
    finally:
        studio.stop_process(speech, timeout=12)
        studio.stop_process(model, cooperative=True, timeout=15)
        report["children_reaped"] = {
            "model": model is not None and model.poll() is not None,
            "speech": speech is not None and speech.poll() is not None,
        }
        report["port_cleanup"] = studio.confirm_port_cleanup(
            {
                "model": port if model is not None else None,
                "speech": speech_port if speech is not None else None,
            }
        )
        if (
            (model is None or report["children_reaped"]["model"])
            and (speech is None or report["children_reaped"]["speech"])
            and report["port_cleanup"]["closed"]
        ):
            lifetime.close()
        else:
            raise RuntimeError("shared native cleanup unverified")


OBSERVATION = r"""(()=>{
  if(!navigator.mediaDevices||typeof window.AudioContext!=='function')return;
  const qa=window.qa={events:[],media:[],nodes:[],installed:0,buffered:0,requests:0};
  const Native=window.AudioContext,NativeSocket=window.WebSocket,NativeNode=window.AudioWorkletNode;
  const event=(kind,extra={})=>qa.events.push({kind,at:performance.now(),...extra});
  navigator.mediaDevices.getUserMedia=async()=>{qa.requests++;const ctx=new Native(),dest=ctx.createMediaStreamDestination();await ctx.resume();qa.input={ctx,dest,track:dest.stream.getAudioTracks()[0]};return dest.stream;};
  window.playSynthetic=(label,encoded)=>{const raw=atob(encoded),n=raw.length/2,buffer=qa.input.ctx.createBuffer(1,n,16000),samples=buffer.getChannelData(0);
    for(let i=0;i<n;i++){const v=raw.charCodeAt(i*2)|(raw.charCodeAt(i*2+1)<<8);samples[i]=(v>=32768?v-65536:v)/32768;}
    const source=qa.input.ctx.createBufferSource();source.buffer=buffer;source.connect(qa.input.dest);source.onended=()=>event('fixture-end',{label});event('fixture-start',{label});source.start();return true;};
  window.WebSocket=class extends NativeSocket {
    constructor(url,...args){super(url,...args);this.media=String(url).endsWith('/speech-stream');
      if(this.media){this.record={range:null,frames:0,samples:0,closed:false,wireEnd:null};qa.media.push(this.record);
        this.addEventListener('close',()=>this.record.closed=true);this.addEventListener('message',({data})=>{if(data instanceof ArrayBuffer){this.record.frames++;this.record.samples+=(data.byteLength-4)/2;}else{const m=JSON.parse(data);if(m.type==='speech-end')this.record.wireEnd={frames:m.frames,samples:m.samples};}});
      }else this.addEventListener('message',({data})=>{if(typeof data!=='string')return;const m=JSON.parse(data);if(['turn','reply','speech-confirmed','interrupted','recognition-state','capture-error'].includes(m.type))event(m.type,{generation:m.generation??null,text:m.type==='reply'||m.type==='turn'?m.text:null,state:m.state??null,source_samples:m.source_samples??null,review_required:m.review_required??null});if(m.type==='transcript'&&m.final)event('transcript',{text:m.text,timing:m.timing??null});});}
    send(data){if(typeof data==='string'){const m=JSON.parse(data);if(this.media&&m.type==='render')this.record.range={generation:m.generation,start:m.start,end:m.end};
      else if(['mic-start','mic-finish','mic-cancel','interrupt','played','text'].includes(m.type))event('send-'+m.type,{generation:m.generation??null,heard:m.heard??null,complete:m.complete??null,text:m.type==='text'?m.text:null,watch:m.watch??null});}return super.send(data);}
  };
  window.AudioWorkletNode=class extends NativeNode{constructor(ctx,name,...args){super(ctx,name,...args);if(name==='vance-pcm-speech'){this.record={signalAt:null,playingAt:null,finished:null,disconnectAt:null};qa.nodes.push(this.record);this.port.addEventListener('message',({data})=>{if(data.type==='signal')this.record.signalAt=performance.now();if(data.type==='playing')this.record.playingAt=performance.now();if(data.type==='finished')this.record.finished={samples:data.samples,underrun_samples:data.underrun_samples,at:performance.now()};});this.port.start();}}
    disconnect(...args){if(this.record)this.record.disconnectAt=performance.now();return super.disconnect(...args);}};
  const originalFetch=window.fetch;window.fetch=(url,...args)=>{if(String(url).startsWith('/speech?'))qa.buffered++;return originalFetch.call(window,url,...args);};
  speechSynthesis.speak=()=>{qa.installed++;};
})()"""


def journal(store):
    with store.read_db() as db:
        turns = [
            dict(row)
            for row in db.execute(
                "SELECT t.generation,t.state,t.heard,t.action_id,u.content AS user,a.content AS assistant FROM local_voice_turns t LEFT JOIN messages u ON u.account_id=t.account_id AND u.event_id=t.event_id AND u.role='user' LEFT JOIN messages a ON a.account_id=t.account_id AND a.event_id=t.event_id AND a.role='assistant' ORDER BY t.created,t.generation"
            )
        ]
        usage = [
            dict(row)
            for row in db.execute(
                "SELECT provider,unit,outcome,COUNT(*) AS count FROM usage GROUP BY provider,unit,outcome"
            )
        ]
        return {
            "turns": turns,
            "usage": usage,
            "tasks": db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
            "schedules": db.execute("SELECT COUNT(*) FROM schedules").fetchone()[0],
        }


def grade_transcript(text, expected):
    return {
        "recognized": text,
        "expected": expected,
        "words": len(words(expected)),
        "word_errors": edit_distance(words(expected), words(text)),
    }


def acceptance(report):
    browser = report["browser"]
    saved = report["journal"]
    replies = [row for row in browser["events"] if row["kind"] == "reply"]
    if len(replies) != 2 or len(saved["turns"]) != 2:
        return {"two_exact_turns": False}
    first, second = replies
    first_turn, second_turn = saved["turns"]
    first_generation, second_generation = first["generation"], second["generation"]
    observed = list(zip(browser["media"], browser["nodes"], strict=True))
    completed_ranges = [(media, node) for media, node in observed if node["finished"] is not None]
    first_prefix = max(
        (
            media["range"]["end"]
            for media, _ in completed_ranges
            if media["range"]["generation"] == first_generation
        ),
        default=0,
    )
    second_range_end = max(
        (
            media["range"]["end"]
            for media, _ in completed_ranges
            if media["range"]["generation"] == second_generation
        ),
        default=0,
    )
    correction_start = next(
        (
            row["at"]
            for row in browser["events"]
            if row["kind"] == "fixture-start" and row.get("label") == "followup"
        ),
        None,
    )
    confirmation = next(
        (
            row
            for row in browser["events"]
            if row["kind"] == "speech-confirmed"
            and correction_start is not None
            and row["at"] >= correction_start
        ),
        None,
    )
    interrupt = next(
        (
            row
            for row in browser["events"]
            if row["kind"] == "send-interrupt"
            and confirmation is not None
            and row["at"] >= confirmation["at"]
        ),
        None,
    )
    retired = [
        node
        for media, node in observed
        if media["range"]["generation"] == first_generation
        and node["finished"] is None
        and node["disconnectAt"] is not None
    ]
    if confirmation is not None and retired:
        report["interruption"] = {
            "correction_source_start_to_confirm_ms": round(confirmation["at"] - correction_start, 1),
            "confirm_to_renderer_disconnect_ms": round(
                min(node["disconnectAt"] for node in retired) - confirmation["at"], 1
            ),
            "source_samples": confirmation["source_samples"],
            "late_original_ack_count": sum(
                row["kind"] == "send-played"
                and row["generation"] == first_generation
                and interrupt is not None
                and row["at"] > interrupt["at"]
                for row in browser["events"]
            ),
        }
    return {
        "actual_two_model_turns": len(browser["timing"]) == 2
        and all(row.get("model_ms", 0) > 0 for row in browser["timing"])
        and sum(
            row["count"]
            for row in saved["usage"]
            if row["provider"] == "reasoning-tokens" and row["outcome"] == "completed"
        )
        == 2,
        "actual_asr_unedited": first_turn["user"] == report["initial_asr"]["recognized"]
        and second_turn["user"] == report["followup_asr"]["recognized"],
        "exact_asr_words": report["initial_asr"]["word_errors"] == report["followup_asr"]["word_errors"] == 0,
        "no_provider_or_actions": saved["tasks"] == saved["schedules"] == 0
        and all(row["action_id"] is None for row in saved["turns"]),
        "recognition_confirmed_active_interruption": confirmation is not None
        and interrupt is not None
        and bool(retired)
        and first_turn["state"] == "interrupted"
        and first_turn["heard"] == first_prefix,
        "first_persisted_prefix_exact": first_turn["heard"] == first_prefix
        and (first_turn["assistant"] or "") == first["text"][:first_prefix],
        "corrected_full_drain_exact": second_turn["state"] == "played"
        and second_turn["heard"] == second_range_end == len(second["text"])
        and second_turn["assistant"] == second["text"],
        "exact_wire_worklet_parity": bool(completed_ranges)
        and all(
            media["wireEnd"] is not None
            and media["samples"] == media["wireEnd"]["samples"] == node["finished"]["samples"]
            and media["frames"] == media["wireEnd"]["frames"]
            for media, node in completed_ranges
        ),
        "no_late_ack_or_fallback": report.get("interruption", {}).get("late_original_ack_count") == 0
        and browser["installed"] == browser["buffered"] == 0
        and all(media["closed"] for media in browser["media"]),
    }


def derived_acceptance(report):
    result = acceptance(report)
    source = report["initial_asr"]["recognized"]
    followup = report["followup_asr"]["recognized"]
    derived = analyze(source)
    requests = report.get("actual_model_owner_messages", [])
    first = report.get("first_reply", "").casefold()
    second = report.get("second_reply", "").casefold()
    result.update(
        derived_current_owner_exact=(
            derived is not None and len(requests) == 2 and requests[0] == [derived.derived]
        ),
        prior_source_not_rewritten=(len(requests) == 2 and requests[1] == [source, followup]),
        first_corrected_fact_and_remainder=(
            "madrid" in first and "rome" not in first and "italy" not in first and len(first.split()) >= 10
        ),
        second_corrected_fact=("berlin" in second and "madrid" not in second and "rome" not in second),
    )
    return result


def owner_recipe_acceptance(report):
    result = derived_acceptance(report)
    result.update(
        installed_default_recipe=(
            report.get("native_recipe") == {"device": "vulkan", "threads": 6, "context_size": 4096}
            and report.get("default_factory_selected_derived") is True
            and set(report.get("installed_normal_recipe", {})) == INSTALLED_RECIPE_FIELDS
            and all(value is True for value in report["installed_normal_recipe"].values())
        ),
        actual_bounded_model_stage_metrics=(
            len(report.get("actual_model_stages", ())) == 2
            and all(
                row.get("provider_prompt_tokens", 0) > 0
                and row.get("provider_output_tokens", 0) > 0
                and row.get("provider_prompt_ms", 0) > 0
                and row.get("provider_output_ms", 0) > 0
                for row in report["actual_model_stages"]
            )
        ),
    )
    return result


def browser_turns(lab, store, renderer, initial, followup, chrome, output, report):
    with browser(chrome, output, profile_prefix="vance-shared-spoken-correction-chrome-") as (
        rpc,
        js,
        click,
        screenshot,
    ):
        rpc("Page.addScriptToEvaluateOnNewDocument", source=OBSERVATION)
        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
        until(
            lambda: js(
                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
            ),
            seconds=20,
        )
        click("#setup-skip")
        until(lambda: js("recognitionAvailable&&!el('mic').disabled&&neuralStreaming"), seconds=40)
        js("el('auto').checked=false;el('barge').checked=true;el('barge').dispatchEvent(new Event('change'))")
        rpc("Runtime.evaluate", expression="el('mic').click()", userGesture=True, returnByValue=True)
        until(lambda: js("transcribing&&!!wireCapture&&stream&&window.VancePcmSpeech.ready()"), seconds=8)
        try:
            js(f"playSynthetic('initial',{json.dumps(base64.b64encode(initial).decode('ascii'))})")
            until(lambda: js("qa.events.some(e=>e.kind==='fixture-end'&&e.label==='initial')"), seconds=15)
            click("#finish")
            until(
                lambda: js(
                    "!!transcriptReview&&el('text').value&&el('status').textContent.includes('Review the transcript')"
                ),
                seconds=15,
            )
            transcript = js("el('text').value")
            report["initial_asr"] = grade_transcript(transcript, EXPECTED_INITIAL)
            screenshot("spoken-self-correction-review")
            if not all(word in words(transcript) for word in ("italy", "spain", "capital", "actually")):
                report["failure"] = "initial-critical-asr-mismatch"
                return
            click("#send")  # exact reviewed ASR, no oracle correction
            until(lambda: js("qa.events.some(e=>e.kind==='reply')"), seconds=85)
            first = js("qa.events.find(e=>e.kind==='reply')")
            report["first_reply"] = first["text"]
            report["first_model_timing"] = js("samples.at(-1)")
            first_text = (first["text"] or "").casefold()
            if "madrid" not in first_text or (
                report.get("repair_rewrite")
                and ("rome" in first_text or "italy" in first_text or len(first_text.split()) < 10)
            ):
                report["failure"] = "actual-model-self-correction-mismatch"
                return
            until(
                lambda: js("qa.nodes.some(n=>n.signalAt!==null)&&!!neuralStream&&wireCapture?.watch===true"),
                seconds=35,
            )
            js(f"playSynthetic('followup',{json.dumps(base64.b64encode(followup).decode('ascii'))})")
            until(lambda: js("qa.events.some(e=>e.kind==='fixture-end'&&e.label==='followup')"), seconds=12)
            if not js("transcribing&&wireCapture?.confirmed===true"):
                report["failure"] = "spoken-correction-watch-not-confirmed"
                return
            click("#finish")
            until(
                lambda: js(
                    "!!transcriptReview&&el('text').value&&el('status').textContent.includes('Review the transcript')"
                ),
                seconds=15,
            )
            transcript = js("el('text').value")
            report["followup_asr"] = grade_transcript(transcript, EXPECTED_FOLLOWUP)
            screenshot("spoken-interruption-review")
            if not all(word in words(transcript) for word in ("germany", "question")):
                report["failure"] = "followup-critical-asr-mismatch"
                return
            click("#send")
            until(lambda: js("qa.events.filter(e=>e.kind==='reply').length===2"), seconds=85)
            second = js("qa.events.filter(e=>e.kind==='reply').at(-1)")
            report["second_reply"] = second["text"]
            second_text = (second["text"] or "").casefold()
            if "berlin" not in second_text or (
                report.get("repair_rewrite") and ("madrid" in second_text or "rome" in second_text)
            ):
                report["failure"] = "actual-model-spoken-context-correction-mismatch"
                return
            until(lambda: journal(store)["turns"][-1]["state"] == "played", seconds=40)
            until(lambda: js("qa.media.every(m=>m.closed)&&!neuralStream"), seconds=8)
            screenshot("actual-shared-voice-correction-completed")
            report["completed"] = True
        except TimeoutError:
            report["failure"] = "actual-chain-deadline"
        finally:
            report["browser"] = js(
                "({events:qa.events,media:qa.media,nodes:qa.nodes,installed:qa.installed,buffered:qa.buffered,requests:qa.requests,timing:samples})"
            )
            report["journal"] = journal(store)
            report["speech_records"] = list(renderer.records)
            if report["completed"]:
                grader = (
                    owner_recipe_acceptance
                    if report.get("owner_recipe")
                    else derived_acceptance
                    if report.get("repair_rewrite")
                    else acceptance
                )
                report["gates"] = grader(report)
                report["completed"] = all(report["gates"].values())
                if not report["completed"]:
                    report["failure"] = "end-to-end-acceptance-gate"
            if js("!el('leave').disabled"):
                click("#leave")
            until(
                lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"),
                seconds=5,
            )
            js("qa.input.track.stop();qa.input.ctx.close()")


def run(chrome, output, *, repair_rewrite=False, owner_recipe=False):
    from vosk import Model, SetLogLevel

    output.mkdir(parents=True, exist_ok=False)
    report = {
        "physical_mic": False,
        "physical_listener": False,
        "completed": False,
        "provider_calls": 0,
        "repair_rewrite": repair_rewrite or owner_recipe,
        "owner_recipe": owner_recipe,
    }
    if owner_recipe:
        report["installed_normal_recipe"] = installed_recipe()
        report["source_sha256"] = source_hashes()
    initial, followup, report["fixture"] = fixtures(output)
    SetLogLevel(-1)
    vosk_model = Model(str(studio.VOSK))
    report["direct_synthetic_asr"] = [
        grade_transcript(direct_asr(vosk_model, initial), EXPECTED_INITIAL),
        grade_transcript(direct_asr(vosk_model, followup), EXPECTED_FOLLOWUP),
    ]
    relay_port = None
    try:
        with (
            native(output, report) as (config, reasoner, renderer),
            TemporaryDirectory(prefix="vance-shared-spoken-correction-") as folder,
        ):
            store = Store(Path(folder) / "pilot.sqlite3")
            store.register("owner", "+13125550101", "+13125550102", "AC" + "1" * 32, "America/Chicago")
            store.set_provisioned("owner", verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot = build_owner_pilot(
                {"state_directory": folder},
                store,
                reasoner,
                "owner",
                daily_model_calls=20,
                allow_local_only=True,
            )
            assert pilot.sms_adapter is None and pilot.connector is None
            lab = BrowserVoiceLab(
                pilot, "owner", port=0, lifetime=360, model=vosk_model, speech_renderer=renderer
            )
            try:
                with (
                    patch(
                        "requests.Session.send", side_effect=AssertionError("unexpected external provider")
                    ) as outbound,
                    serve(
                        lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2
                    ) as server,
                ):
                    relay_port = lab.port = server.socket.getsockname()[1]
                    lab.origin = f"http://127.0.0.1:{lab.port}"
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        browser_turns(lab, store, renderer, initial, followup, chrome, output, report)
                        assert lab.idle.wait(8)
                    finally:
                        if lab.connection is not None:
                            lab.connection.close()
                        server.shutdown()
                        thread.join(5)
                        assert not thread.is_alive()
                    assert not outbound.called
                report["recognition_worker_closed"] = (
                    lab.recognition is not None and not lab.recognition.thread.is_alive()
                )
                assert report["recognition_worker_closed"]
            finally:
                pilot.close()
    except Exception as error:
        report["error_type"] = type(error).__name__
        raise
    finally:
        report["relay_cleanup"] = studio.confirm_port_cleanup({"relay": relay_port})
        markers = [json.loads(p.read_text(encoding="utf-8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_owned_closed"] = len(markers) == 1 and markers[0]["verified_closed"]
        if owner_recipe:
            report["sources_unchanged"] = report["source_sha256"] == source_hashes()
            report["completed"] = report["completed"] and report["sources_unchanged"]
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert report["relay_cleanup"]["closed"] and report["chrome_owned_closed"]
    print(
        json.dumps(
            {
                "completed": report["completed"],
                "failure": report.get("failure"),
                "initial_asr": report.get("initial_asr"),
                "followup_asr": report.get("followup_asr"),
                "replies": [report.get("first_reply"), report.get("second_reply")],
                "children_reaped": report["children_reaped"],
                "chrome_owned_closed": report["chrome_owned_closed"],
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--repair-rewrite", action="store_true", help="isolated candidate recipe only")
    modes.add_argument(
        "--owner-recipe", action="store_true", help="actual installed normal Vulkan recipe, synthetic owner"
    )
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    args = parser.parse_args()
    if args.owner_recipe:
        output = studio.private_file(args.out)
        lock = RuntimeLock(studio.STUDIO / "studio.lock")
        if not lock.claim():
            raise studio.StudioError("another-owned-studio-is-running")
        try:
            if warm_host_active(studio.STUDIO / "warm-model"):
                raise studio.StudioError("warm-model-running")
            run(args.chrome, output, owner_recipe=True)
        finally:
            lock.close()
    else:
        run(args.chrome, args.out, repair_rewrite=args.repair_rewrite)
